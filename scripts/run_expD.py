"""Experiment D runner: asks a fixed question set against fresh dev-mission replays (Phase 5).

Deterministic mode (default) forces the no-LLM path with a zero spend cap: no provider call is
possible. LLM mode needs --llm --yes, uses the configured provider under its spend cap (must be
<= 1.00 USD), logs actual tokens and ledger cost per answer, and stops at the first spend-cap or
budget fallback. The prompt and the analyst code are used unchanged.

Correctness is scored by hand afterwards; this script records answers and the automatic metrics
(citation validity and coverage, latency).

Usage:
  python scripts/run_expD.py --questions data/evaluation/analyst_questions_dev.json \
      --out artifacts/evaluation/expD_table1_deterministic.json
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinel.agent import answer, build_runtime  # noqa: E402
from sentinel.config import settings  # noqa: E402
from sentinel.ingestion import create_mission, step  # noqa: E402
from sentinel.repository import Repository, connect  # noqa: E402

CAP_USD = 1.00


def replay(scenario: str, until: str | None) -> tuple[Repository, str]:
    repo = Repository(connect(Path(":memory:"), 512 * 1024 * 1024))
    repo.begin()
    mid = create_mission(repo, scenario).mission_id
    repo.commit()
    while True:
        res = step(repo, mid, 1)
        if res.done or (until and repo.get_frame(mid, until) is not None):
            return repo, mid


def citation_keys(repo: Repository, mid: str, tz: ZoneInfo, ids: list[str]) -> set[str]:
    keys = set(ids)
    for i in ids:
        if i.startswith("AL-"):
            a = repo.get_alert(mid, i)
            if a is not None:
                keys.add(f"alert:{a.rule_id}@{a.event_time.astimezone(tz):%H:%M:%S}")
    return keys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--llm", action="store_true", help="use the configured LLM provider (billed)")
    ap.add_argument("--yes", action="store_true", help="confirm billed calls in --llm mode")
    ap.add_argument(
        "--expected", type=Path, help="separate expected file with required_citations per id"
    )
    ap.add_argument("--pace-s", type=float, default=0.0, help="--llm: wait between questions")
    args = ap.parse_args(argv)
    if args.llm:
        if not args.yes:
            sys.exit("refusing: --llm makes billed calls; pass --yes")
        if not 0 < settings.llm_spend_cap_usd <= CAP_USD:
            sys.exit(f"refusing: LLM_SPEND_CAP_USD must be > 0 and <= {CAP_USD:.2f}")
        rt = build_runtime(settings, None)
        if rt.disabled_reason:
            sys.exit(f"refusing: LLM mode unavailable ({rt.disabled_reason})")
    else:
        rt = build_runtime(replace(settings, llm_spend_cap_usd=0.0), None)
        if rt.disabled_reason != "llm_disabled":
            sys.exit("refusing: deterministic runtime was not forced")

    qs = json.loads(args.questions.read_text("utf-8"))["questions"]
    expected = json.loads(args.expected.read_text("utf-8"))["expected"] if args.expected else {}
    sessions: dict[str, tuple[Repository, str]] = {}
    rows: list[dict] = []
    stopped = None
    for q in qs:
        root = q.get("follows") or q["id"]
        if root not in sessions:
            sessions[root] = replay(q["scenario"], q.get("replay_until"))
        repo, mid = sessions[root]
        if args.llm and args.pace_s and rows:
            time.sleep(args.pace_s)  # provider tokens-per-minute limit
        mission = repo.get_mission(mid)
        r = answer(repo, mission, q["question"], rt)
        repo.begin()
        repo.add_turn(mid, q["question"], r.answer, r.mode, r.provider, r.referenced_ids,
                      rt.limits.recent_messages)  # fmt: skip
        repo.commit()
        cited = len(r.referenced_ids) + len(r.citations_removed)
        groups = (expected.get(q["id"]) or q).get("required_citations") or []
        keys = citation_keys(repo, mid, ZoneInfo(mission.display_timezone), r.referenced_ids)
        rows.append(
            {
                "id": q["id"],
                "category": q.get("category"),
                "scenario": q["scenario"],
                "question": q["question"],
                "answer": r.answer,
                "mode": r.mode,
                "provider": r.provider,
                "fallback_reason": r.fallback_reason,
                "referenced_ids": r.referenced_ids,
                "citations_removed": r.citations_removed,
                "citation_validity": f"{len(r.referenced_ids)}/{cited}" if cited else "n/a (0/0)",
                "citation_coverage": (
                    f"{sum(1 for g in groups if keys & set(g))}/{len(groups)}"
                    if groups
                    else "n/a (no groups)"
                ),
                "truncated": r.truncated,
                "rounds": r.rounds,
                "tool_calls": r.tool_calls,
                "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens,
                "ledger_total_usd": round(rt.ledger.total(), 6),
                "latency_ms": r.latency_ms,
            }
        )
        print(f"{q['id']} {r.mode} {r.fallback_reason or ''} {r.latency_ms} ms", flush=True)
        if args.llm and r.fallback_reason in ("spend_cap", "session_budget"):
            stopped = f"stopped after {q['id']}: {r.fallback_reason}"
            break
    lat = sorted(x["latency_ms"] for x in rows)
    out = {
        "run_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "questions_file": args.questions.as_posix(),
        "mode_requested": "llm" if args.llm else "deterministic",
        "spend_cap_usd": rt.cap_usd,
        "ledger_total_usd": round(rt.ledger.total(), 6),
        "stopped": stopped,
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "latency_ms": {
            "n": len(lat),
            "p50": statistics.median(lat) if lat else None,
            "p95": lat[max(0, round(0.95 * len(lat)) - 1)] if lat else None,
        },
        "rows": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
