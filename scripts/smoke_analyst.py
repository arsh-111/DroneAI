"""Single real-API analyst smoke test (human-approved, one query). Prints sanitized fields only.

Never prints keys or model IDs. Requires --yes so it cannot run by accident (it costs money).

    LLM_SPEND_CAP_USD=1.00 LLM_PROVIDER=anthropic python scripts/smoke_analyst.py --yes \
        --out artifacts/evaluation/phase3_smoke_anthropic.json
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sentinel.agent import answer, build_runtime  # noqa: E402
from sentinel.config import settings  # noqa: E402
from sentinel.evaluation import run_stateful  # noqa: E402

QUESTION = "How many distinct visits did the blue Ford F150 make, and when?"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="confirm one billed provider call")
    ap.add_argument("--scenario", default="D2")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    if not args.yes:
        print("refusing: pass --yes to make one billed provider call")
        return 2
    rt = build_runtime(settings, None)  # in-memory ledger; the cap still applies
    _, repo, mid, _ = run_stateful(args.scenario)
    r = answer(repo, repo.get_mission(mid), QUESTION, rt)
    out = {
        "run_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "scenario": args.scenario,
        "question": QUESTION,
        "provider_selected": settings.llm_provider,
        "runtime_disabled_reason": rt.disabled_reason,
        "mode": r.mode,
        "provider": r.provider,
        "fallback_reason": r.fallback_reason,
        "retry_after_s": r.retry_after_s,
        "rounds": r.rounds,
        "tool_calls": r.tool_calls,
        "input_tokens": r.input_tokens,
        "output_tokens": r.output_tokens,
        "estimated_cost_usd": round(rt.ledger.total(), 6),
        "latency_ms": r.latency_ms,
        "referenced_ids": r.referenced_ids,
        "citations_removed": r.citations_removed,
        "truncated": r.truncated,
        "answer": r.answer,
        "python": platform.python_version(),
    }
    text = json.dumps(out, indent=2, ensure_ascii=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", "utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
