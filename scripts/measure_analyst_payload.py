"""Estimate analyst input size per query: compact tool results vs full-record dumps.

Offline, no provider calls. For each Experiment D dev question, the deterministic path's tool calls
stand in for what an LLM would retrieve. Input = system prompt + tool schemas + framed question +
tool results. "full" re-serializes every returned record as the complete stored model (all fields,
raw frame text) -- the naive design the compact records replace. Tokens are ESTIMATED as chars / 4;
real counts come only from provider usage fields (see the smoke test).

    python scripts/measure_analyst_payload.py --out artifacts/evaluation/phase3_payload.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sentinel.agent as agent  # noqa: E402
from sentinel.agent import LLMRuntime, SpendLedger, answer  # noqa: E402
from sentinel.evaluation import run_stateful  # noqa: E402
from sentinel.ingestion import create_mission, step  # noqa: E402
from sentinel.prompts import SYSTEM, framed_question  # noqa: E402
from sentinel.repository import Repository, connect  # noqa: E402
from sentinel.tools import REGISTRY, dumps, run_tool  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "data" / "evaluation" / "analyst_questions_dev.json"


def full_record(repo: Repository, mid: str, rec: dict) -> dict:
    """The complete stored model behind a compact record (what a naive tool would return)."""
    if "frame_id" in rec:
        f = repo.get_frame(mid, rec["frame_id"])
        obs = repo.observations(mid, frame_id=rec["frame_id"])
        return {
            **f.model_dump(mode="json"),
            "observations": [o.model_dump(mode="json") for o in obs],
        }
    if "event_id" in rec:
        events, _ = repo.query_events(mid, limit=100)
        return next(e.model_dump(mode="json") for e in events if e.event_id == rec["event_id"])
    if "alert_id" in rec:
        return repo.get_alert(mid, rec["alert_id"]).model_dump(mode="json")
    if "track_id" in rec:
        t = next(t for t in repo.tracks(mid) if t.track_id == rec["track_id"])
        obs = repo.observations(mid, track_id=t.track_id)
        return {
            **t.model_dump(mode="json"),
            "observations": [o.model_dump(mode="json") for o in obs],
        }
    if str(rec.get("ref", "")).startswith("TEL-"):
        sid = int(rec["ref"][4:])
        s = next(s for s in repo.telemetry_range(mid, None, None, None) if s.sample_id == sid)
        return s.model_dump(mode="json")
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    qs = json.loads(QUESTIONS.read_text("utf-8"))["questions"]
    tools_json = json.dumps(
        [
            {"name": t.name, "description": t.description, "input_schema": t.schema()}
            for t in REGISTRY.values()
        ]
    )
    fixed = len(SYSTEM) + len(tools_json)
    rt = LLMRuntime(None, "llm_disabled", 0.0, SpendLedger(None))
    cache: dict[str, tuple] = {}
    rows = []
    for q in qs:
        if q["replay_until"]:
            repo = Repository(connect(Path(":memory:"), 512 * 1024 * 1024))
            repo.begin()
            mid = create_mission(repo, q["scenario"]).mission_id
            repo.commit()
            while repo.get_frame(mid, q["replay_until"]) is None:
                step(repo, mid, 1)
        else:
            if q["scenario"] not in cache:
                cache[q["scenario"]] = run_stateful(q["scenario"])[1:3]
            repo, mid = cache[q["scenario"]]
        mission = repo.get_mission(mid)
        if q["follows"]:
            prev = next(x for x in qs if x["id"] == q["follows"])
            r0 = answer(repo, mission, prev["question"], rt)
            repo.add_turn(mid, prev["question"], r0.answer, r0.mode, None, r0.referenced_ids, 12)
        trace: list[dict] = []

        def recording(ctx, name, raw, _trace=trace):
            out, err = run_tool(ctx, name, raw)
            _trace.append(out)
            return out, err

        agent.run_tool = recording
        try:
            answer(repo, mission, q["question"], rt)
        finally:
            agent.run_tool = run_tool
        framed = len(framed_question(q["question"], mission.scenario_id, mission.display_timezone,
                                     "2026-01-01 00:00:00", "2026-01-01 00:00:00", []))  # fmt: skip
        compact = sum(len(dumps(t)) for t in trace)
        full = sum(
            len(dumps({**t, "records": [full_record(repo, mid, r) for r in t.get("records", [])]}))
            for t in trace
        )
        rows.append({"id": q["id"], "tool_calls": len(trace), "tool_chars_compact": compact,
                     "tool_chars_full": full, "input_chars_compact": fixed + framed + compact,
                     "input_chars_full": fixed + framed + full})  # fmt: skip

    def stats(key: str) -> dict:
        toks = sorted(r[key] / 4 for r in rows)
        return {"median_tokens_est": round(statistics.median(toks)),
                "p90_tokens_est": round(toks[int(0.9 * (len(toks) - 1))]), "max_tokens_est": round(toks[-1])}  # fmt: skip

    result = {
        "method": "chars/4 estimate over the deterministic tool trace of each dev question; one pass of tool results (an LLM loop re-sends history each round, so real input is larger)",
        "fixed_chars_system_plus_tool_schemas": fixed,
        "n_questions": len(rows),
        "compact": stats("input_chars_compact"),
        "full_records": stats("input_chars_full"),
        "rows": rows,
    }  # fmt: skip
    text = json.dumps(result, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", "utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
