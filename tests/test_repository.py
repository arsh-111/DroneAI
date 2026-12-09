import sqlite3
from datetime import datetime

import pytest

from sentinel.ingestion import MAX_BATCH_FRAMES, create_mission, ingest_frame, step
from sentinel.repository import SCHEMA_VERSION, Repository, connect


def _replayed(repo, sid="D2"):
    mid = create_mission(repo, sid).mission_id
    while not step(repo, mid, MAX_BATCH_FRAMES).done:
        pass
    return mid


def test_foreign_keys_and_schema_version(repo):
    assert repo.conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert (
        repo.conn.execute("SELECT version FROM schema_version").fetchone()[0] == SCHEMA_VERSION == 2
    )
    with pytest.raises(sqlite3.IntegrityError):
        repo.conn.execute(
            "INSERT INTO frames VALUES ('nope','f','t','t','x','accepted',NULL,NULL,NULL)"
        )


def test_time_query_uses_index(repo):
    plan = " ".join(
        r[3]
        for r in repo.conn.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM frames WHERE mission_id = ? AND captured_at_utc >= ?"
            " ORDER BY captured_at_utc, frame_id LIMIT 10",
            ("m", "2026"),
        )
    )
    assert "ix_frames_time" in plan or "ix_frames_status_time" in plan


def test_time_range_query_and_pagination(repo):
    mid = _replayed(repo)
    start = datetime.fromisoformat("2026-12-06T11:59:00+05:30")
    end = datetime.fromisoformat("2026-12-06T12:03:00+05:30")
    page1, total = repo.query_frames(mid, start=start, end=end, limit=5)
    page2, _ = repo.query_frames(mid, start=start, end=end, limit=5, offset=5)
    assert total == 9 and len(page1) == 5 and len(page2) == 4
    times = [f.captured_at for f in page1 + page2]
    assert times == sorted(times) and times[0] == start and times[-1] == end


def test_keyword_search_is_literal_and_bounded(repo):
    mid = create_mission(repo, "D1").mission_id
    ingest_frame(
        repo,
        mid,
        {
            "frame_id": "a",
            "captured_at": "2026-12-05T09:00:00+05:30",
            "raw_description": "100% clear",
        },
    )
    ingest_frame(
        repo,
        mid,
        {
            "frame_id": "b",
            "captured_at": "2026-12-05T09:00:30+05:30",
            "raw_description": "1000 clear",
        },
    )
    assert [f.frame_id for f in repo.query_frames(mid, keyword="100%")[0]] == ["a"]
    assert repo.query_frames(mid, keyword="'; DROP TABLE frames; --")[1] == 0
    assert repo.query_frames(mid, keyword="CLEAR")[1] == 2
    for bad in ({"limit": 0}, {"limit": 101}, {"offset": -1}, {"keyword": "x" * 101}):
        with pytest.raises(ValueError):
            repo.query_frames(mid, **bad)


def test_truck_frames_searchable_by_keyword_and_time(repo):
    mid = _replayed(repo)
    hits, total = repo.query_frames(mid, keyword="Ford F150")
    assert total == 13 and all("Ford F150" in f.raw_description for f in hits)
    assert hits[0].frame_id == "D2-1206-115900"


def test_db_size_cap_enforced(tmp_path):
    r = Repository(connect(tmp_path / "small.db", 256 * 1024))  # schema alone is ~30 pages
    mid = create_mission(r, "D1").mission_id
    with pytest.raises(sqlite3.OperationalError, match="full"):
        for i in range(2000):
            ingest_frame(
                r,
                mid,
                {
                    "frame_id": f"f{i}",
                    "captured_at": f"2026-12-05T09:{i // 60 % 60:02d}:{i % 60:02d}+05:30",
                    "raw_description": "x" * 500,
                },
            )


def test_fts5_availability_is_recorded(repo):
    try:
        repo.conn.execute("CREATE VIRTUAL TABLE temp.fts_probe USING fts5(x)")
        available = True
    except sqlite3.OperationalError:
        available = False
    print(
        f"FTS5 available: {available}"
    )  # informational; keyword search uses bounded LIKE either way
