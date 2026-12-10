"""The Experiment B cap must abort a running SQL statement, not only stop between reps."""

import importlib.util
import sqlite3
import time
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "bench_index", Path(__file__).parents[1] / "scripts" / "bench_index.py"
)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)


class _Repo:
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")


def test_run_capped_interrupts_a_long_statement():
    repo = _Repo()
    slow = "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) SELECT max(x) FROM c"
    t0 = time.perf_counter()
    with pytest.raises(bench.Capped):
        bench.run_capped(repo, t0 + 0.2, lambda: repo.conn.execute(slow).fetchone())
    assert time.perf_counter() - t0 < 5
    assert repo.conn.execute("SELECT 1").fetchone() == (1,)  # handler removed afterwards
