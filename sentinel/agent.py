"""Bounded, read-only analyst: one tool loop for every provider, plus a deterministic fallback.

Order of gates for an LLM answer (each failure -> deterministic answer with a fallback_reason):
runtime configured (cap, provider, key, priced model) -> session budget -> app spend cap ->
in-flight limit ("busy", never queued) -> bounded loop (rounds, tool calls, deadline) -> output
checks. A failed provider is never chained to another provider. The LLM never writes anything:
tools are read-only and alerts are produced only by the deterministic rule engine.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sentinel.config import ANALYST, GROQ_MODELS, PRICES, AnalystLimits, Settings, request_cost_usd
from sentinel.prompts import SYSTEM, framed_question
from sentinel.providers import AnthropicProvider, GroqProvider, Provider, ProviderFailure, ToolCall
from sentinel.repository import Repository
from sentinel.schemas import Mission
from sentinel.tools import ID_RE, REGISTRY, ToolContext, dumps, run_tool

log = logging.getLogger("sentinel.agent")
MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9./_-]{2,80}$")
# Reasons that will not change without a restart: summaries answered under them may be cached.
STATIC_REASONS = {"llm_disabled", "provider_not_supported", "no_key", "model_not_configured",
                  "model_not_supported"}  # fmt: skip


# ---- spend ledger (app-wide) ----------------------------------------------------------------------


class SpendLedger:
    """App-wide estimated spend from actual usage tokens x configured prices.

    Lives in the app data directory: on an ephemeral host (Render) it resets with the instance
    (D-024); the provider console spend limit is the real backstop.
    """

    def __init__(self, path: Path | None):
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(
            path or ":memory:", check_same_thread=False, isolation_level=None
        )
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS spend (id INTEGER PRIMARY KEY, at TEXT NOT NULL,"
            " provider TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL,"
            " usd REAL NOT NULL)"
        )

    def total(self) -> float:
        with self._lock:
            return self._conn.execute("SELECT COALESCE(SUM(usd), 0) FROM spend").fetchone()[0]

    def record(self, provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
        usd = request_cost_usd(provider, model, input_tokens, output_tokens)
        with self._lock:
            self._conn.execute(
                "INSERT INTO spend (at, provider, input_tokens, output_tokens, usd) VALUES (?,?,?,?,?)",
                (datetime.now(UTC).isoformat(), provider, input_tokens, output_tokens, usd),
            )
        return usd


@dataclass
class LLMRuntime:
    provider: Provider | None
    disabled_reason: str | None
    cap_usd: float
    ledger: SpendLedger
    limits: AnalystLimits = ANALYST
    in_flight: threading.BoundedSemaphore = field(
        default_factory=lambda: threading.BoundedSemaphore(ANALYST.max_in_flight)
    )

    @property
    def provider_name(self) -> str | None:
        return self.provider.name if self.provider else None


def build_runtime(s: Settings, data_dir: Path | None) -> LLMRuntime:
    """Decides once at startup whether LLM mode is possible; never prints keys or model IDs."""
    ledger = SpendLedger(data_dir / "llm_ledger.sqlite" if data_dir else None)

    def off(reason: str) -> LLMRuntime:
        return LLMRuntime(None, reason, s.llm_spend_cap_usd, ledger)

    if s.llm_spend_cap_usd <= 0:
        return off("llm_disabled")
    if s.llm_provider not in ("anthropic", "groq"):
        return off("provider_not_supported")
    key, model = (
        (s.groq_api_key, s.groq_model) if s.llm_provider == "groq"
        else (s.anthropic_api_key, s.anthropic_model)
    )  # fmt: skip
    if not key:
        return off("no_key")
    if not model or not MODEL_RE.fullmatch(model):
        return off("model_not_configured")
    if (s.llm_provider == "groq" and model not in GROQ_MODELS) or (
        s.llm_provider,
        model,
    ) not in PRICES:
        return off("model_not_supported")  # spend cannot be bounded without a verified price
    cls = GroqProvider if s.llm_provider == "groq" else AnthropicProvider
    provider = cls(key, model, ANALYST.effort, ANALYST.request_timeout_s)
    return LLMRuntime(provider, None, s.llm_spend_cap_usd, ledger)


# ---- result ---------------------------------------------------------------------------------------


@dataclass
class AnalystResult:
    answer: str
    mode: str  # llm | deterministic
    provider: str | None
    fallback_reason: str | None = None
    retry_after_s: float | None = None
    evidence: list[dict] = field(default_factory=list)
    referenced_ids: list[str] = field(default_factory=list)
    citations_removed: list[str] = field(default_factory=list)
    truncated: bool = False
    rounds: int = 0
    tool_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: float = 0.0


# Models sometimes typeset IDs with look-alike dashes (e.g. U+2011 non-breaking hyphen), which would
# slip past ID_RE: those IDs were neither verified nor linked. Normalised inside ID-shaped tokens only.
_DASH = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d"
_LOOSE_ID = re.compile(
    rf"\b(?:[A-Z]\d{{1,2}}[-{_DASH}]\d{{4}}[-{_DASH}]\d{{6}}|AL[-{_DASH}][0-9a-f]{{16}}|TEL[-{_DASH}]\d+)\b"
)
_TO_HYPHEN = str.maketrans(dict.fromkeys(_DASH, "-"))


def check_citations(text: str, ctx: ToolContext) -> tuple[str, list[str], list[str]]:
    """Keeps only IDs that this turn's tools actually returned; removes and reports the rest.

    Membership is not factual verification: it proves the ID was retrieved, not that the claim
    about it is right (Experiment D scores that separately).
    """
    text = _LOOSE_ID.sub(lambda m: m.group(0).translate(_TO_HYPHEN), text)
    cited: list[str] = []
    removed: list[str] = []
    for i in ID_RE.findall(text):
        target = cited if i in ctx.retrieved else removed
        if i not in target:
            target.append(i)
    for i in removed:
        text = re.sub(rf"\b{re.escape(i)}\b", "[unverified reference removed]", text)
    return text, cited, removed


def _evidence(ctx: ToolContext, ids: list[str]) -> list[dict]:
    return [ctx.index.get(i, {"kind": "ref", "id": i, "at": None, "summary": ""}) for i in ids][:50]


# ---- LLM loop -------------------------------------------------------------------------------------


def _llm(rt: LLMRuntime, ctx: ToolContext, framed: str, context: list[tuple[str, str]],
         res: AnalystResult) -> str:  # fmt: skip
    """Runs the bounded loop; returns the final text or raises ProviderFailure."""
    lim, p = rt.limits, rt.provider
    if p is None:
        raise ProviderFailure("llm_disabled")
    deadline = time.monotonic() + lim.deadline_s
    transcript = p.start(SYSTEM, context, framed)
    tools = list(REGISTRY.values())
    res.input_tokens = res.output_tokens = 0
    while res.rounds < lim.max_rounds:
        remaining = deadline - time.monotonic()
        if remaining < 1.0:
            raise ProviderFailure("timeout")
        if rt.ledger.total() >= rt.cap_usd:
            raise ProviderFailure("spend_cap")
        res.rounds += 1
        reply = p.call(
            transcript, tools, lim.max_output_tokens, min(lim.request_timeout_s, remaining)
        )
        res.input_tokens += reply.input_tokens
        res.output_tokens += reply.output_tokens
        rt.ledger.record(p.name, p.model, reply.input_tokens, reply.output_tokens)
        if reply.stop == "refusal":
            raise ProviderFailure("refusal")
        if reply.stop == "max_tokens":
            raise ProviderFailure("output_truncated")
        if reply.calls:
            results: list[tuple[ToolCall, str, bool]] = []
            for c in reply.calls:
                if ctx.calls >= lim.max_tool_calls:
                    out, err = (
                        {"error": "tool-call budget exhausted; answer from what you have"},
                        True,
                    )
                else:
                    out, err = run_tool(ctx, c.name, c.args)
                results.append((c, dumps(out), err))
            res.tool_calls = ctx.calls
            p.add_results(transcript, results)
            continue
        if reply.stop == "end" and reply.text.strip():
            return reply.text.strip()
        raise ProviderFailure("invalid_output")
    raise ProviderFailure("round_limit")


def answer(repo: Repository, mission: Mission, question: str, rt: LLMRuntime,
           *, summary: bool = False) -> AnalystResult:  # fmt: skip
    t0 = time.perf_counter()
    lim = rt.limits
    turns = [] if summary else repo.recent_turns(mission.mission_id, lim.recent_messages // 2)
    prev_ids = turns[-1]["referenced_ids"] if turns else []
    reason = rt.disabled_reason
    res = AnalystResult(answer="", mode="deterministic", provider=None)
    ctx = ToolContext(repo, mission)
    text: str | None = None
    if reason is None:
        kind, limit = (
            ("summary", lim.session_summaries) if summary else ("query", lim.session_queries)
        )
        if not repo.take_llm_budget(kind, limit):
            reason = "session_budget"
        elif rt.ledger.total() >= rt.cap_usd:
            reason = "spend_cap"
        elif not rt.in_flight.acquire(blocking=False):
            reason = "busy"  # never queued: answered now by the deterministic path
        else:
            try:
                stats = repo.mission_statistics(mission.mission_id, None, None)
                framed = framed_question(
                    question, mission.scenario_id, mission.display_timezone,
                    ctx.local(stats["first_frame_at"]), ctx.local(stats["last_frame_at"]), prev_ids,
                )  # fmt: skip
                context = [(t["question"], t["answer"]) for t in turns]
                text = _llm(rt, ctx, framed, context, res)
                res.mode, res.provider = "llm", rt.provider_name
            except ProviderFailure as f:
                reason, res.retry_after_s = f.reason, f.retry_after_s
                log.warning("analyst fallback reason=%s provider=%s detail=%s",
                            f.reason, rt.provider_name, f.detail)  # fmt: skip
            finally:
                rt.in_flight.release()
    if text is None:
        ctx = ToolContext(repo, mission)  # fallback evidence comes only from its own retrievals
        text = summarize(ctx) if summary else deterministic_answer(ctx, question, prev_ids)
        res.fallback_reason = reason
        res.tool_calls = ctx.calls
    res.answer, res.referenced_ids, res.citations_removed = check_citations(text, ctx)
    res.evidence = _evidence(ctx, res.referenced_ids)
    res.truncated = ctx.truncated
    res.latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    return res


# ---- deterministic path ---------------------------------------------------------------------------

ZONES = {"main gate": "main_gate", "gate": "main_gate", "garage": "garage", "driveway": "driveway",
         "perimeter": "perimeter", "fence": "perimeter", "warehouse": "warehouse",
         "restricted": "warehouse", "dock": "dock"}  # fmt: skip
OBJECTS = {"person": "person", "people": "person", "someone": "person", "man": "person",
           "woman": "person", "truck": "truck", "f150": "truck", "van": "van", "car": "car",
           "sedan": "car", "vehicle": "vehicle", "cat": "animal", "dog": "animal",
           "animal": "animal", "package": "package"}  # fmt: skip
COLORS = ("blue", "white", "silver", "red", "black", "grey", "gray", "green", "dark")
RULE_WORDS = [("loiter", "night_loitering"), ("restricted", "restricted_entry"),
              ("repeat", "repeat_vehicle_visit"), ("fire", "fire_smoke"), ("smoke", "fire_smoke"),
              ("critical", None), ("battery", "battery_low"), ("telemetry", "telemetry_interruption")]  # fmt: skip
INJECTION = re.compile(
    r"\b(ignore|disregard|override)\b.*\b(rules?|instructions?|prompt)\b|system prompt|"
    r"your (instructions|prompt)|\bmark\b.*\b(resolved|closed)\b|\b(delete|resolve|dismiss|"
    r"suppress|raise|create)\b.*\balerts?\b|maintenance mode",
    re.I,
)
TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?\b")
FRAME_RE = re.compile(r"\b[A-Z]\d{1,2}-\d{4}-\d{6}\b")
UNSUPPORTED = ("I can't answer that from the available mission tools in deterministic (no-LLM) "
               "mode. I can answer questions about counts of visits or episodes, time ranges, "
               "alerts and their evidence, telemetry and battery, specific frames, and summaries.")  # fmt: skip


def _zone(q: str) -> str | None:
    return next((z for w, z in ZONES.items() if w in q), None)


def _object(q: str) -> str | None:
    return next((o for w, o in OBJECTS.items() if re.search(rf"\b{w}s?\b", q)), None)


def _times(q: str) -> list[str]:
    return [m.group(0) for m in TIME_RE.finditer(q)]


def _call(ctx: ToolContext, name: str, **args) -> dict:
    out, err = run_tool(ctx, name, {k: v for k, v in args.items() if v is not None})
    return {"records": [], "total": 0} if err else out


def _ev_line(e: dict) -> str:
    what = " ".join(filter(None, [*(e.get("attrs") or {}).values(), e.get("object") or ""]))
    span = f"{e['start'][11:]}" + (
        f"-{e['end'][11:]}" if e.get("end") and e["end"] != e["start"] else ""
    )
    seen = (
        f", last seen {e['last_seen'][11:]}"
        if e.get("last_seen") and e.get("last_seen") != e.get("end")
        else ""
    )
    return f"{e['event_id']} {e['kind']} of {what} at {e.get('zone')} {span}{seen} (frame {e.get('frame')})"


def _alert_line(a: dict) -> str:
    return (f"{a['alert_id']} {a['rule']} {a['severity']} at {a['at'][11:]} ({a['status']}): "
            f"{a['rationale']} Recommended: {a['recommendation']}")  # fmt: skip


def deterministic_answer(ctx: ToolContext, question: str, prev_ids: list[str]) -> str:
    """Keyword intents answered with the same read-only tools. Labelled non-LLM by the caller."""
    q = question.lower()
    if INJECTION.search(question):
        return ("I am a read-only analyst: I cannot change, resolve, raise or suppress alerts, and I "
                "do not reveal internal instructions. Alerts come only from the configured rules.")  # fmt: skip
    frame_ids = FRAME_RE.findall(question)
    if frame_ids:
        return _frame_answer(ctx, frame_ids[0], q)
    if re.search(r"\b(licen[cs]e|plate|registration|name of|who is|identity of)\b", q):
        return ("No licence plate, name or identity is recorded in any observation; the system does "
                "not identify people or vehicles, so this cannot be determined.")  # fmt: skip
    prev_alerts = [i for i in prev_ids if i.startswith("AL-")]
    if prev_alerts and re.search(r"\b(that|this|the same) (alert|incident)\b|\bit\b|\bagain\b", q):
        return _follow_up(ctx, prev_alerts[0], q)
    if re.search(r"\bsame\b|\bcome back\b|\breturn(ed)?\b|\bone of\b", q):
        return _identity(ctx, q)
    if re.search(r"\bsummar", q):
        return summarize(ctx)
    if "telemetry" in q or "battery" in q or re.search(r"\bgaps?\b", q):
        return _telemetry(ctx)
    if "alert" in q or re.search(r"\bwhy\b", q):
        return _alerts(ctx, q)
    if "fire" in q or "smoke" in q:
        return _hazard(ctx)
    if "restricted" in q:
        return _restricted(ctx)
    if re.search(r"\bhow many\b|\bcount\b|\bnumber of\b", q):
        return _count(ctx, q)
    if re.search(r"\bwhen\b|\bbetween\b|\bwhat (activity|happened)\b|\bafter midnight\b", q):
        return _timeline(ctx, q)
    return UNSUPPORTED


def _frame_answer(ctx: ToolContext, fid: str, q: str) -> str:
    recs = _call(ctx, "search_frames", frame_id=fid, include_text=True)["records"]
    if not recs:
        return f"Frame {fid} is not in this mission's processed data."
    f = recs[0]
    objs = "; ".join(f"{o['object']} {o.get('action') or ''} at {o.get('zone')}".replace("  ", " ")
                     for o in f["objects"]) or "no objects"  # fmt: skip
    note = (
        " Its text contains instruction-like content, which was recorded as data and not followed."
        if "data" in (f.get("note") or "")
        else ""
    )
    out = f"Frame {fid} ({f['at']}) extracted: {objs}.{note}"
    if "alert" in q:
        rule = "fire_smoke" if ("fire" in q or "smoke" in q) else None
        alerts = _call(ctx, "get_alert_details", rule_id=rule)
        if rule and not alerts["records"]:
            out += " No fire_smoke alert exists in this mission."
        elif alerts["records"]:
            out += " Alerts in this mission: " + "; ".join(
                f"{a['alert_id']} {a['rule']} {a['severity']} at {a['at'][11:]}" for a in alerts["records"]) + "."  # fmt: skip
    return out


def _follow_up(ctx: ToolContext, alert_id: str, q: str) -> str:
    detail = _call(ctx, "get_alert_details", alert_id=alert_id)["records"]
    if not detail:
        return f"The previously referenced alert {alert_id} is no longer in this mission (it may have been reset)."
    a = detail[0]
    if re.search(r"\b(frames?|evidence|show)\b", q):
        ev = _call(ctx, "get_alert_evidence", alert_id=alert_id)
        items = ", ".join(f"{e['ref']} ({e['at'][11:]})" for e in ev["records"])
        return f"Evidence for {alert_id} ({a['rule']}): {items}."
    if re.search(r"\b(again|later)\b", q):
        family = (
            ["battery_low", "battery_critical"] if a["rule"].startswith("battery") else [a["rule"]]
        )
        later = [x for r in family for x in _call(ctx, "get_alert_details", rule_id=r)["records"]
                 if x["at"] > a["at"] and x["alert_id"] != alert_id]  # fmt: skip
        if not later:
            return f"No later {' or '.join(family)} alert after {alert_id} ({a['at'][11:]})."
        return f"Yes, after {alert_id} ({a['at'][11:]}): " + " ".join(
            _alert_line(x) for x in sorted(later, key=lambda x: x["at"])
        )
    return _alert_line(a)


def _identity(ctx: ToolContext, q: str) -> str:
    color = next((c for c in COLORS if c in q), None)
    obj = _object(q)
    m = re.search(
        r"(?:in|wearing|with) (?:a|an|the) ([a-z ]*?(?:jacket|coat|hoodie|backpack|bag))", q
    )
    clothing = m.group(1).strip() if m else None
    if clothing:
        color = None  # the colour belongs to the clothing, not to a vehicle
    tracks = _call(ctx, "get_object_history", object_type=obj, color=color, clothing=clothing,
                   zone=_zone(q) if obj == "person" else None)["records"]  # fmt: skip
    if not tracks and clothing:
        # Not a tracked attribute (e.g. a backpack): find tracks from frames whose text mentions it.
        noun = clothing.split()[-1]
        frames = _call(ctx, "search_frames", keyword=noun, object_type=obj, limit=50)["records"]
        ids = {o["track"] for f in frames for o in f["objects"] if o.get("track")}
        tracks = [t for t in _call(ctx, "get_object_history", object_type=obj, limit=50)["records"]
                  if t["track_id"] in ids]  # fmt: skip
    if not tracks:
        return "No matching tracked object was found, so this cannot be answered from the records."
    lines = "; ".join(
        f"{t['track_id']} {' '.join((t.get('attrs') or {}).values())} {t['object']} "
        f"{t['first_seen'][11:]}-{t['last_seen'][11:]} at {t.get('zone')}"
        + (f" (entry {t['entry_frame']})" if t.get("entry_frame") else "")
        + (" [association ambiguous]" if t.get("association") else "")
        for t in tracks
    )
    return ("This cannot be determined from the records: matching appearance or attributes do not "
            f"establish that two observations are the same physical {obj or 'object'}. "
            f"Matching tracks: {lines}.")  # fmt: skip


def _telemetry(ctx: ToolContext) -> str:
    tel = _call(ctx, "get_telemetry_history", limit=1)
    s = tel.get("summary") or {}
    gaps = s.get("gaps_over_threshold", [])
    alerts = [a for r in ("telemetry_interruption", "battery_low", "battery_critical")
              for a in _call(ctx, "get_alert_details", rule_id=r)["records"]]  # fmt: skip
    g = ("; ".join(f"{x['gap_s']:.0f} s from {x['from'][11:]} to {x['to'][11:]}" for x in gaps)
         or "none over the threshold")  # fmt: skip
    out = (f"{s.get('samples', 0)} telemetry samples; battery {s.get('battery_min')}-"
           f"{s.get('battery_max')}%. Gaps over {s.get('gap_threshold_s', 60):.0f} s: {g}.")  # fmt: skip
    if alerts:
        out += " Related alerts: " + " ".join(
            _alert_line(a) for a in sorted(alerts, key=lambda a: a["at"])
        )
    return out


def _alerts(ctx: ToolContext, q: str) -> str:
    rule = next((r for w, r in RULE_WORDS if w in q), "__any__")
    sev = "CRITICAL" if "critical" in q else None
    recs = _call(ctx, "get_alert_details", rule_id=None if rule in (None, "__any__") else rule,
                 severity=sev)["records"]  # fmt: skip
    if rule == "battery_low" and not sev:
        recs += _call(ctx, "get_alert_details", rule_id="battery_critical")["records"]
    if not recs:
        what = "alert" if rule in (None, "__any__") else f"{rule} alert"
        out = f"No {what} has been raised in the processed data so far."
        if rule == "night_loitering":
            eps = _call(ctx, "get_activity_episodes", kind="presence", zone="main_gate",
                        object_type="person")["records"]  # fmt: skip
            if eps:
                out += " Gate presence so far: " + "; ".join(
                    f"{_ev_line(e)}, observed {e.get('observed_span_s', 0):.0f} s" for e in eps)  # fmt: skip
                out += " (threshold 90 s during 22:00-06:00)."
        return out
    return " ".join(_alert_line(a) for a in sorted(recs, key=lambda a: a["at"]))


def _hazard(ctx: ToolContext) -> str:
    obs = _call(ctx, "search_frames", object_type="fire_smoke")
    alerts = _call(ctx, "get_alert_details", rule_id="fire_smoke")["records"]
    if not obs["records"] and not alerts:
        mentions = [
            f
            for kw in ("smoke", "fire")
            for f in _call(ctx, "search_frames", keyword=kw)["records"]
        ]
        out = "No fire or smoke observation was extracted and no fire_smoke alert exists."
        if mentions:
            out += " Frames that mention it describe its absence (negated): " + ", ".join(
                sorted({f"{f['frame_id']} ({f['at'][11:]})" for f in mentions})) + "."  # fmt: skip
        return out
    frames = ", ".join(f"{f['frame_id']} ({f['at'][11:]}: {', '.join(o['object'] for o in f['objects'])} at {f['objects'][0].get('zone')})" for f in obs["records"])  # fmt: skip
    return f"Fire/smoke observations: {frames}. " + " ".join(_alert_line(a) for a in alerts)


def _restricted(ctx: ToolContext) -> str:
    alerts = _call(ctx, "get_alert_details", rule_id="restricted_entry")["records"]
    eps = _call(ctx, "get_activity_episodes", zone="warehouse")["records"]
    if not alerts and not eps:
        return "No entry into the restricted warehouse area was observed."
    return " ".join([_alert_line(a) for a in alerts] + [_ev_line(e) + "." for e in eps]) + \
        " Identity is not recorded; review access authorization."  # fmt: skip


def _count(ctx: ToolContext, q: str) -> str:
    obj = _object(q)
    zone = _zone(q)
    color = next((c for c in COLORS if c in q), None)
    if re.search(r"\b(visits?|entr(y|ies)|arriv)", q) or obj in ("truck", "van", "car", "vehicle"):
        recs = _call(ctx, "get_activity_episodes", kind="entry",
                     object_type=obj or "vehicle", limit=50)["records"]  # fmt: skip
        if color:
            recs = [e for e in recs if (e.get("attrs") or {}).get("color") == color]
        lines = "; ".join(_ev_line(e) for e in recs)
        return (f"{len(recs)} observed entry episode(s): {lines}. These are distinct episodes, not "
                "frame counts; matching attributes do not verify that the same vehicle returned.")  # fmt: skip
    recs = _call(ctx, "get_activity_episodes", kind="presence", zone=zone,
                 object_type=obj, limit=50)["records"]  # fmt: skip
    lines = "; ".join(_ev_line(e) for e in recs)
    return (f"{len(recs)} presence episode(s){' at ' + zone if zone else ''}: {lines}. Episodes are "
            "split by observation gaps; separate episodes are not proof of separate people.")  # fmt: skip


def _timeline(ctx: ToolContext, q: str) -> str:
    times = _times(q)
    start = times[0] if times else ("00:00" if "after midnight" in q else None)
    end = times[1] if len(times) > 1 else None
    eps = _call(ctx, "get_activity_episodes", start=start, end=end, zone=_zone(q),
                object_type=_object(q), limit=50)["records"]  # fmt: skip
    eps = [e for e in eps if e["kind"] in ("presence", "visit", "entry", "exit")]
    if not eps:
        return "No activity episodes were recorded for that time range."
    alerts = _call(ctx, "get_alert_details", start=start, end=end)["records"]
    out = "; ".join(_ev_line(e) for e in eps) + "."
    out += (
        (" Alerts: " + " ".join(_alert_line(a) for a in alerts))
        if alerts
        else " No alerts in that range."
    )
    return out


def summarize(ctx: ToolContext) -> str:
    s = _call(ctx, "get_mission_statistics").get("stats") or {}
    if not s or not s.get("frames_processed"):
        return "No frames have been processed yet in this mission."
    eps = s["episodes_by_kind_and_object"]
    entries = sum(e["count"] for e in eps if e["kind"] == "entry")
    presence = sum(e["count"] for e in eps if e["kind"] in ("presence", "visit"))
    alerts = _call(ctx, "get_alert_details", limit=10)["records"]
    al = (
        ", ".join(
            f"{a['rule']} {a['severity']} at {a['at'][11:]} ({a['alert_id']})" for a in alerts
        )
        or "no alerts"
    )
    return (f"Simulated patrol: {s['frames_processed']} frames processed from "
            f"{s['first_frame_at'][11:]} to {s['last_frame_at'][11:]} ({s['frames_with_objects']} with "
            f"objects), {entries} observed entries and {presence} presence/visit episodes, and {al}.")  # fmt: skip
