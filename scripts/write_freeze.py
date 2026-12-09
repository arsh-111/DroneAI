"""Write artifacts/evaluation/freeze.json for the single held-out run (Phase 5, D-028).

Refuses on a dirty tree. Lives outside sentinel/ so writing the freeze does not change the frozen
tree hash. Reads no label values: the manifest check compares file hashes only.

Usage: python scripts/write_freeze.py
"""

from __future__ import annotations

import json
import platform
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinel.config import POLICY, policy_hash  # noqa: E402
from sentinel.evaluation import FREEZE, MANIFEST, ROOT, TOLERANCE_S, _git, manifest_ok  # noqa: E402

if _git("status", "--porcelain"):
    sys.exit("refused: working tree is not clean")

freeze = {
    "purpose": "Freeze record for the single Experiment A held-out run (Phase 5)",
    "commit": _git("rev-parse", "HEAD"),
    "sentinel_tree": _git("rev-parse", "HEAD:sentinel"),
    "policy_version": POLICY.version,
    "policy_hash": policy_hash(),
    "label_policy_alias": "heldout_labels.json says demo-1, a documented alias of policy-v1 (D-021)",
    "label_manifest": {
        "file": MANIFEST.relative_to(ROOT).as_posix(),
        "check": "ok" if manifest_ok() else "FAILED",
        "manifest_sha256_entries": [
            line.split()[1].lstrip("*")
            for line in MANIFEST.read_text("utf-8").splitlines()
            if line.strip()
        ],
    },
    "scorer": {
        "matching_key": ["scenario", "rule_id", "zone"],
        "held_out_time_rule": "prediction inside the label's inclusive fire_window",
        "dev_tolerance_s": TOLERANCE_S,
        "one_to_one": "greedy, closest to window centre first",
    },
    "run_command": "python -m sentinel.evaluation --split heldout --frozen-policy <policy_hash> "
    "--out artifacts/evaluation/expA_heldout_raw.json",
    "rule": "Any later change to rules, thresholds, scorer or loader makes a re-run exploratory.",
    "created_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    "environment": {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "platform": platform.platform(),
    },
}
if freeze["label_manifest"]["check"] != "ok":
    sys.exit("refused: label manifest check failed")
FREEZE.parent.mkdir(parents=True, exist_ok=True)
FREEZE.write_text(json.dumps(freeze, indent=2) + "\n", encoding="utf-8")
print(FREEZE.read_text("utf-8"))
