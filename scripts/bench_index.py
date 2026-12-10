"""Experiment B: indexing and scaling of the frame index (Phase 5).

Generates 100 / 1,000 / 10,000 synthetic text frames (seeded, no rendering, never a demo session),
ingests them through the real pipeline (validation, perception, tracking, rules, persistence) into a
fresh file-backed SQLite DB, then times the real `Repository.query_frames` search path on the same
DB with its indexes and on a copy with the secondary indexes dropped. Results must be identical.

Run one tier per process, each under its own hard timeout (see docs/EVALUATION.md):
  python scripts/bench_index.py --size 100      (then 1000, then 10000)
Each tier has a 600 s budget (ingest + all query loops). Every SQL statement is aborted by SQLite's
progress handler when its loop's deadline passes, so no single query can overrun the budget. The
tier file is rewritten after every loop, then all finished tiers are merged into
artifacts/evaluation/expB_results.json and expB_summary.csv.
"""

# ruff: noqa: S311 - seeded synthetic benchmark data, not security
from __future__ import annotations

import argparse
import csv
import ctypes
import json
import os
import platform
import random
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.config import POLICY  # noqa: E402
from sentinel.ingestion import ingest_frame, ingest_telemetry  # noqa: E402
from sentinel.repository import Repository, connect  # noqa: E402
from sentinel.schemas import Mission  # noqa: E402
from sentinel.spatial import PROPERTY  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "artifacts" / "evaluation"
START = datetime.fromisoformat("2027-01-04T08:00:00+05:30")
CADENCE_S = 30
BUDGET_S = 60.0  # max per (variant, query) loop
TIER_CAP_S = 600.0  # hard budget per tier: ingest + all query loops (approved plan)
IDENTITY_BOUND = "total + first page (50 IDs) of the first parameter set, per query"
BATCH = 20  # frames per transaction, as one replay step
SEED = 20261210
TEXTS = [  # (description, zone) - varied phrasing, objects, empties, negation
    ("Garage area quiet.", "garage"),
    ("A blue Ford F150 is parked near the garage.", "garage"),
    ("A white van drives in through the main gate.", "main_gate"),
    ("A person in a dark jacket stands at the main gate.", "main_gate"),
    ("Driveway clear, no vehicles.", "driveway"),
    ("Two people walk along the perimeter fence.", "perimeter"),
    ("A silver sedan leaves through the main gate.", "main_gate"),
    ("No smoke visible near the warehouse.", "warehouse"),
    ("Dock pad clear.", "dock"),
    ("A red truck is parked on the driveway.", "driveway"),
    ("", "perimeter"),
]
QUERIES = {  # name -> query_frames kwargs builder (rng, n) ; time windows are 1 hour
    "time_1h": lambda r, n: _window(r, n),
    "object_truck": lambda r, n: {"object_type": "truck"},
    "object_person_1h": lambda r, n: {"object_type": "person", **_window(r, n)},
    "zone_garage": lambda r, n: {"zone": "garage"},
}


def _window(r: random.Random, n: int) -> dict:
    span = max(1, n * CADENCE_S - 3600)
    s = START + timedelta(seconds=r.randrange(0, span))
    return {"start": s, "end": s + timedelta(hours=1)}


def ram_bytes() -> int | None:
    if os.name != "nt":
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")

    class Mem(ctypes.Structure):
        _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (f, ctypes.c_ulonglong) for f in ("tot", "avail", "pf", "apf", "vt", "av", "ave")
        ]

    m = Mem()
    m.l = ctypes.sizeof(Mem)
    return m.tot if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, max(0, int(round(q * len(xs))) - 1))], 3)


def build(path: Path, n: int) -> dict:
    repo = Repository(connect(path, 2 * 1024**3))
    mid = f"bench{n}"
    end = START + timedelta(seconds=n * CADENCE_S)
    repo.create_mission(
        Mission(
            mission_id=mid,
            scenario_id="BENCH",
            property_id=PROPERTY.property_id,
            property_version=PROPERTY.version,
            display_timezone=POLICY.timezone,
            started_at=START,
            ended_at=end,
            policy_version=POLICY.version,
            revision=0,
            cursor=0,
        )
    )
    mission = repo.get_mission(mid)
    rng = random.Random(SEED)
    per_frame: list[float] = []
    t0 = time.perf_counter()
    for i in range(n):
        if i % BATCH == 0:
            repo.begin()
        at = START + timedelta(seconds=i * CADENCE_S)
        text, zone = rng.choice(TEXTS)
        f0 = time.perf_counter()
        ingest_telemetry(
            repo,
            mid,
            {
                "observed_at": at.isoformat(),
                "lat": -30.0,
                "lon": -20.0,
                "altitude_m": 35.0,
                "heading_deg": 90.0,
                "battery_percent": 80.0,
                "zone": zone,
                "drone_state": "patrolling",
            },
            mission,
        )
        status = ingest_frame(
            repo,
            mid,
            {"frame_id": f"B{n}-{i:06d}", "captured_at": at.isoformat(), "raw_description": text},
            mission,
        )
        per_frame.append((time.perf_counter() - f0) * 1000)
        if status == "rejected":
            sys.exit(f"refused: generated frame {i} was rejected")
        if i % BATCH == BATCH - 1 or i == n - 1:
            repo.commit()
    total_s = time.perf_counter() - t0
    c = repo.conn
    counts = {
        t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: S608 - fixed table names
        for t in ("frames", "observations", "telemetry", "events", "alerts")
    }
    size = (
        c.execute("PRAGMA page_count").fetchone()[0] * c.execute("PRAGMA page_size").fetchone()[0]
    )
    c.close()
    return {
        "mission_id": mid,
        "ingest_total_s": round(total_s, 3),
        "frames_per_s": round(n / total_s, 1),
        "per_frame_ms": {
            "p50": pct(per_frame, 0.5),
            "p95": pct(per_frame, 0.95),
            "max": round(max(per_frame), 3),
        },
        "rows": counts,
        "db_bytes": size,
        "db_file_bytes": path.stat().st_size,
    }


def drop_secondary_indexes(path: Path) -> list[str]:
    c = sqlite3.connect(path)
    names = [
        r[0]
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'ix_%'")
    ]
    for name in names:
        c.execute(f'DROP INDEX "{name}"')
    c.commit()
    c.close()
    return names


def open_repo(path: Path, schema: bool) -> Repository:
    """schema=False opens without connect()'s CREATE INDEX IF NOT EXISTS (keeps dropped indexes dropped)."""
    if schema:
        return Repository(connect(path, 2 * 1024**3))
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    return Repository(conn)


class Capped(Exception):
    """A loop's deadline passed (raised by SQLite's progress handler, or checked between reps)."""


def run_capped(repo: Repository, deadline: float, fn):
    """Run fn() with every SQL statement aborted once `deadline` (perf_counter) passes."""
    repo.conn.set_progress_handler(lambda: 1 if time.perf_counter() > deadline else 0, 10_000)
    try:
        return fn()
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e):
            raise Capped from e
        raise
    finally:
        repo.conn.set_progress_handler(None, 0)


def time_query(
    path: Path, mid: str, n: int, name: str, reps: int, schema: bool, deadline: float
) -> dict:
    rng = random.Random(SEED + 1)
    args = [QUERIES[name](rng, n) for _ in range(reps + 1)]
    res: dict = {"reps_requested": reps, "loop_budget_s": round(deadline - time.perf_counter(), 1)}
    repo = open_repo(path, schema)
    sqls: list[str] = []
    ms: list[float] = []
    try:
        # cold = first call on a newly opened connection (OS file cache NOT cleared); its result is
        # also the bounded identity sample and its SQL is captured for EXPLAIN QUERY PLAN
        repo.conn.set_trace_callback(sqls.append)
        t0 = time.perf_counter()
        items, total = run_capped(
            repo, deadline, lambda: repo.query_frames(mid, limit=50, **args[0])
        )
        res["cold_ms"] = round((time.perf_counter() - t0) * 1000, 3)
        repo.conn.set_trace_callback(None)
        res["identity_sample"] = {"total": total, "ids": [f.frame_id for f in items]}
        run_capped(repo, deadline, lambda: repo.query_frames(mid, limit=50, **args[0]))  # warm-up
        for a in args[1:]:
            if time.perf_counter() > deadline:
                raise Capped
            t0 = time.perf_counter()
            run_capped(repo, deadline, lambda a=a: repo.query_frames(mid, limit=50, **a))
            ms.append((time.perf_counter() - t0) * 1000)
        res["capped"] = None
    except Capped:
        res["capped"] = (
            f"loop budget of {res['loop_budget_s']} s reached (min of {BUDGET_S:.0f} s and the remaining tier budget / loops left)"
        )
    finally:
        repo.conn.set_trace_callback(None)
    plan = {}
    for s in sqls:  # the two frame-search statements; per-row telemetry lookups are skipped
        if "FROM frames WHERE" in s and s.lstrip().upper().startswith("SELECT"):
            kind = "count" if "COUNT(*)" in s else "page"
            plan[kind] = [r[3] for r in repo.conn.execute("EXPLAIN QUERY PLAN " + s)]
    repo.conn.close()
    res.update(
        reps=len(ms),
        p50_ms=pct(ms, 0.5) if ms else None,
        p95_ms=pct(ms, 0.95) if ms else None,
        mean_ms=round(statistics.fmean(ms), 3) if ms else None,
        query_plan=plan,
    )
    return res


def merge_outputs(env: dict) -> None:
    tiers = {}
    for f in sorted(OUT.glob("expB_tier_*.json"), key=lambda f: int(f.stem.split("_")[-1])):
        t = json.loads(f.read_text("utf-8"))
        tiers[str(t["frames"])] = t
    (OUT / "expB_results.json").write_text(
        json.dumps({"environment": env, "identity_bound": IDENTITY_BOUND, "tiers": tiers}, indent=2)
        + "\n",
        "utf-8",
    )
    with (OUT / "expB_summary.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "frames",
                "query",
                "variant",
                "cold_ms",
                "p50_ms",
                "p95_ms",
                "mean_ms",
                "reps",
                "capped",
                "identical_sample",
                "tier_complete",
            ]
        )
        for n, t in tiers.items():
            for variant in ("indexed", "unindexed"):
                for name, q in t["queries"].get(variant, {}).items():
                    w.writerow(
                        [
                            n,
                            name,
                            variant,
                            q.get("cold_ms"),
                            q["p50_ms"],
                            q["p95_ms"],
                            q["mean_ms"],
                            q["reps"],
                            q["capped"] or "",
                            t["identity"].get(name, ""),
                            t["complete"],
                        ]
                    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, required=True)
    ap.add_argument("--reps", type=int, default=200)
    args = ap.parse_args()
    n = args.size
    tier_deadline = time.perf_counter() + TIER_CAP_S
    env = {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "ram_bytes": ram_bytes(),
        "storage": "temporary directory on the local disk (file-backed SQLite, default journal)",
        "seed": SEED,
        "cadence_s": CADENCE_S,
        "batch_frames_per_txn": BATCH,
        "tier_cap_s": TIER_CAP_S,
        "loop_max_s": BUDGET_S,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    tier_file = OUT / f"expB_tier_{n}.json"
    tier: dict = {"frames": n, "complete": False, "queries": {}, "identity": {}}

    def save() -> None:
        tier_file.write_text(json.dumps(tier, indent=2) + "\n", "utf-8")

    with tempfile.TemporaryDirectory(prefix="sentinel-bench-") as tmp:
        idx = Path(tmp) / f"bench_{n}.db"
        tier["ingest"] = build(idx, n)  # shortcut: ingest is not interruptible; ~100 s at 10k
        noidx = Path(tmp) / f"bench_{n}_noidx.db"
        shutil.copyfile(idx, noidx)
        tier["dropped_indexes"] = drop_secondary_indexes(noidx)
        c = open_repo(noidx, schema=False).conn
        left = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")]
        c.close()
        if any(x.startswith("ix_") for x in left):
            sys.exit("refused: unindexed copy still has secondary indexes")
        tier["unindexed_remaining_indexes"] = left
        save()
        mid = tier["ingest"]["mission_id"]
        loops = [(v, q) for v in ("indexed", "unindexed") for q in QUERIES]
        for i, (variant, name) in enumerate(loops):
            share = (tier_deadline - time.perf_counter()) / (len(loops) - i)
            deadline = time.perf_counter() + max(0.0, min(BUDGET_S, share))
            path, schema = (idx, True) if variant == "indexed" else (noidx, False)
            tier["queries"].setdefault(variant, {})[name] = time_query(
                path, mid, n, name, args.reps, schema, deadline
            )
            save()
        for name in QUERIES:
            a = tier["queries"]["indexed"][name].get("identity_sample")
            b = tier["queries"]["unindexed"][name].get("identity_sample")
            if a is None or b is None:
                tier["identity"][name] = "not checked: a cold call was capped"
            elif a != b:
                sys.exit(f"refused: indexed and unindexed results differ for {name} at n={n}")
            else:
                tier["identity"][name] = "identical"
        for v in tier["queries"].values():
            for q in v.values():
                q.pop("identity_sample", None)
        tier["identity_bound"] = IDENTITY_BOUND
        tier["elapsed_s"] = round(TIER_CAP_S - (tier_deadline - time.perf_counter()), 1)
        tier["complete"] = True
        save()
    merge_outputs(env)
    print(f"n={n}: done in {tier['elapsed_s']} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
