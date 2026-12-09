"""SQLite persistence: one database file per viewer session (D-012). Parameterized SQL only."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sentinel.schemas import Frame, FrameStatus, Mission, MissionCounters, Telemetry, TelemetryIn

SCHEMA_VERSION = 1
MAX_PAGE_LIMIT = 100
MAX_OFFSET = 10_000
MAX_KEYWORD_LEN = 100
RAW_REJECT_CHARS = 4000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS missions (
    mission_id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    property_id TEXT NOT NULL,
    property_version INTEGER NOT NULL,
    display_timezone TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    policy_version TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    cursor INTEGER NOT NULL DEFAULT 0,
    frames_duplicate_ignored INTEGER NOT NULL DEFAULT 0,
    telemetry_duplicate_ignored INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS telemetry (
    sample_id INTEGER PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    observed_at_utc TEXT NOT NULL,
    observed_at_raw TEXT NOT NULL,
    lat REAL, lon REAL, altitude_m REAL, heading_deg REAL, battery_percent REAL,
    zone TEXT,
    drone_state TEXT NOT NULL,
    UNIQUE (mission_id, observed_at_utc)
);
CREATE TABLE IF NOT EXISTS frames (
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    frame_id TEXT NOT NULL,
    captured_at_utc TEXT NOT NULL,
    captured_at_raw TEXT NOT NULL,
    raw_description TEXT NOT NULL,
    status TEXT NOT NULL,
    status_reason TEXT,
    telemetry_sample_id INTEGER REFERENCES telemetry(sample_id),
    telemetry_skew_s REAL,
    PRIMARY KEY (mission_id, frame_id)
);
CREATE INDEX IF NOT EXISTS ix_frames_time ON frames (mission_id, captured_at_utc);
CREATE INDEX IF NOT EXISTS ix_frames_status_time ON frames (mission_id, status, captured_at_utc);
CREATE TABLE IF NOT EXISTS rejected_inputs (
    reject_id INTEGER PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    ref TEXT,
    reason TEXT NOT NULL,
    raw_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rejected_mission ON rejected_inputs (mission_id, kind);
"""


def utc_key(dt: datetime) -> str:
    """Fixed-width UTC string: lexicographic order == time order."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def connect(path: Path, max_bytes: int) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=5, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    page = conn.execute("PRAGMA page_size").fetchone()[0]
    # Hard per-session size cap: SQLite raises "database or disk is full" beyond it.
    conn.execute(f"PRAGMA max_page_count = {max(1, max_bytes // page)}")
    if not conn.execute("SELECT name FROM sqlite_master WHERE name = 'schema_version'").fetchone():
        conn.executescript(_SCHEMA)
        conn.execute("INSERT INTO schema_version VALUES (?)", (SCHEMA_VERSION,))
    return conn


class Repository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # -- transactions -----------------------------------------------------------------------------
    def begin(self) -> None:
        self.conn.execute("BEGIN IMMEDIATE")

    def commit(self) -> None:
        self.conn.execute("COMMIT")

    def rollback(self) -> None:
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")

    # -- missions -------------------------------------------------------------------------------
    def create_mission(self, m: Mission) -> None:
        self.conn.execute(
            "INSERT INTO missions (mission_id, scenario_id, property_id, property_version,"
            " display_timezone, started_at, ended_at, policy_version, revision, cursor)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                m.mission_id,
                m.scenario_id,
                m.property_id,
                m.property_version,
                m.display_timezone,
                m.started_at.isoformat(),
                m.ended_at.isoformat() if m.ended_at else None,
                m.policy_version,
                m.revision,
                m.cursor,
            ),
        )

    def get_mission(self, mission_id: str) -> Mission | None:
        r = self.conn.execute(
            "SELECT * FROM missions WHERE mission_id = ?", (mission_id,)
        ).fetchone()
        if r is None:
            return None
        return Mission(
            mission_id=r["mission_id"],
            scenario_id=r["scenario_id"],
            property_id=r["property_id"],
            property_version=r["property_version"],
            display_timezone=r["display_timezone"],
            started_at=datetime.fromisoformat(r["started_at"]),
            ended_at=datetime.fromisoformat(r["ended_at"]) if r["ended_at"] else None,
            policy_version=r["policy_version"],
            revision=r["revision"],
            cursor=r["cursor"],
        )

    def set_progress(self, mission_id: str, cursor: int) -> int:
        self.conn.execute(
            "UPDATE missions SET cursor = ?, revision = revision + 1 WHERE mission_id = ?",
            (cursor, mission_id),
        )
        return self.conn.execute(
            "SELECT revision FROM missions WHERE mission_id = ?", (mission_id,)
        ).fetchone()[0]

    def bump_duplicate(self, mission_id: str, kind: str) -> None:
        col = {"frame": "frames_duplicate_ignored", "telemetry": "telemetry_duplicate_ignored"}[
            kind
        ]
        # col comes from the fixed mapping above, never from input
        sql = f"UPDATE missions SET {col} = {col} + 1 WHERE mission_id = ?"  # noqa: S608
        self.conn.execute(sql, (mission_id,))

    def reset_mission(self, mission_id: str) -> int:
        """Deletes only this mission's derived rows; other missions/sessions are untouched."""
        for table in ("frames", "rejected_inputs", "telemetry"):
            self.conn.execute(f"DELETE FROM {table} WHERE mission_id = ?", (mission_id,))  # noqa: S608
        self.conn.execute(
            "UPDATE missions SET frames_duplicate_ignored = 0, telemetry_duplicate_ignored = 0"
            " WHERE mission_id = ?",
            (mission_id,),
        )
        return self.set_progress(mission_id, 0)

    # -- telemetry ------------------------------------------------------------------------------
    def find_telemetry_at(self, mission_id: str, observed_at: datetime) -> Telemetry | None:
        r = self.conn.execute(
            "SELECT * FROM telemetry WHERE mission_id = ? AND observed_at_utc = ?",
            (mission_id, utc_key(observed_at)),
        ).fetchone()
        return _telemetry(r) if r else None

    def insert_telemetry(self, mission_id: str, t: TelemetryIn) -> int:
        cur = self.conn.execute(
            "INSERT INTO telemetry (mission_id, observed_at_utc, observed_at_raw, lat, lon, altitude_m,"
            " heading_deg, battery_percent, zone, drone_state) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                mission_id,
                utc_key(t.observed_at),
                t.observed_at.isoformat(),
                t.lat,
                t.lon,
                t.altitude_m,
                t.heading_deg,
                t.battery_percent,
                t.zone,
                t.drone_state.value,
            ),
        )
        return int(cur.lastrowid)

    def nearest_telemetry(
        self, mission_id: str, at: datetime, max_skew_s: float
    ) -> tuple[Telemetry, float] | None:
        rows = self.conn.execute(
            "SELECT * FROM telemetry WHERE mission_id = ? AND observed_at_utc BETWEEN ? AND ?",
            (
                mission_id,
                utc_key(at - timedelta(seconds=max_skew_s)),
                utc_key(at + timedelta(seconds=max_skew_s)),
            ),
        ).fetchall()
        best = min(
            (
                (
                    _telemetry(r),
                    abs((datetime.fromisoformat(r["observed_at_raw"]) - at).total_seconds()),
                )
                for r in rows
            ),
            key=lambda x: (x[1], x[0].observed_at),
            default=None,
        )
        return best

    def telemetry_until(
        self, mission_id: str, until: datetime | None, limit: int
    ) -> list[Telemetry]:
        """Most recent accepted samples up to `until` (no future data), oldest first, bounded."""
        q = "SELECT * FROM telemetry WHERE mission_id = ?"
        args: list = [mission_id]
        if until is not None:
            q += " AND observed_at_utc <= ?"
            args.append(utc_key(until))
        rows = self.conn.execute(
            q + " ORDER BY observed_at_utc DESC LIMIT ?", (*args, min(limit, 1000))
        ).fetchall()
        return [_telemetry(r) for r in reversed(rows)]

    # -- frames ---------------------------------------------------------------------------------
    def get_frame(self, mission_id: str, frame_id: str) -> Frame | None:
        r = self.conn.execute(
            "SELECT * FROM frames WHERE mission_id = ? AND frame_id = ?",
            (mission_id, frame_id),
        ).fetchone()
        return self._frame(r) if r else None

    def insert_frame(
        self,
        mission_id: str,
        frame_id: str,
        captured_at: datetime,
        text: str,
        status: FrameStatus,
        reason: str | None,
        sample_id: int | None,
        skew_s: float | None,
    ) -> None:
        self.conn.execute(
            "INSERT INTO frames (mission_id, frame_id, captured_at_utc, captured_at_raw, raw_description,"
            " status, status_reason, telemetry_sample_id, telemetry_skew_s) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                mission_id,
                frame_id,
                utc_key(captured_at),
                captured_at.isoformat(),
                text,
                status.value,
                reason,
                sample_id,
                skew_s,
            ),
        )

    def query_frames(
        self,
        mission_id: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        keyword: str | None = None,
        status: FrameStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Frame], int]:
        """Time/keyword/status search, ordered by event time. Bounded; never raw SQL from callers."""
        if not 1 <= limit <= MAX_PAGE_LIMIT or not 0 <= offset <= MAX_OFFSET:
            raise ValueError("limit/offset out of bounds")
        if keyword is not None and len(keyword) > MAX_KEYWORD_LEN:
            raise ValueError("keyword too long")
        where, args = ["mission_id = ?"], [mission_id]
        if start is not None:
            where.append("captured_at_utc >= ?")
            args.append(utc_key(start))
        if end is not None:
            where.append("captured_at_utc <= ?")
            args.append(utc_key(end))
        if status is not None:
            where.append("status = ?")
            args.append(status.value)
        if keyword:
            escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("raw_description LIKE ? ESCAPE '\\'")
            args.append(f"%{escaped}%")
        cond = " AND ".join(where)
        total = self.conn.execute(f"SELECT COUNT(*) FROM frames WHERE {cond}", args).fetchone()[0]  # noqa: S608
        rows = self.conn.execute(
            f"SELECT * FROM frames WHERE {cond} ORDER BY captured_at_utc, frame_id LIMIT ? OFFSET ?",  # noqa: S608
            (*args, limit, offset),
        ).fetchall()
        return [self._frame(r) for r in rows], total

    def _frame(self, r: sqlite3.Row) -> Frame:
        tel = None
        if r["telemetry_sample_id"] is not None:
            t = self.conn.execute(
                "SELECT * FROM telemetry WHERE sample_id = ?", (r["telemetry_sample_id"],)
            ).fetchone()
            tel = _telemetry(t)
        return Frame(
            mission_id=r["mission_id"],
            frame_id=r["frame_id"],
            captured_at=datetime.fromisoformat(r["captured_at_raw"]),
            raw_description=r["raw_description"],
            status=FrameStatus(r["status"]),
            status_reason=r["status_reason"],
            telemetry=tel,
        )

    # -- rejects and counters -------------------------------------------------------------------
    def reject(self, mission_id: str, kind: str, ref: str | None, reason: str, raw: object) -> None:
        self.conn.execute(
            "INSERT INTO rejected_inputs (mission_id, kind, ref, reason, raw_json) VALUES (?,?,?,?,?)",
            (mission_id, kind, ref, reason, json.dumps(raw, default=str)[:RAW_REJECT_CHARS]),
        )

    def processed_watermark(self, mission_id: str) -> datetime | None:
        """Latest captured_at among accepted (non-late) frames: the online-state event-time frontier."""
        row = self.conn.execute(
            "SELECT captured_at_raw FROM frames WHERE mission_id = ? AND status != 'late'"
            " ORDER BY captured_at_utc DESC LIMIT 1",
            (mission_id,),
        ).fetchone()
        return datetime.fromisoformat(row[0]) if row else None

    def rejects(self, mission_id: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT kind, ref, reason FROM rejected_inputs WHERE mission_id = ? ORDER BY reject_id",
            (mission_id,),
        ).fetchall()

    def counters(self, mission_id: str) -> MissionCounters:
        def one(q: str):
            row = self.conn.execute(q, (mission_id,)).fetchone()
            return row[0] if row else None

        m = self.conn.execute(
            "SELECT * FROM missions WHERE mission_id = ?", (mission_id,)
        ).fetchone()
        wm = self.processed_watermark(mission_id)
        twm = one(
            "SELECT observed_at_raw FROM telemetry WHERE mission_id = ? ORDER BY observed_at_utc DESC LIMIT 1"
        )
        return MissionCounters(
            frames_accepted=one(
                "SELECT COUNT(*) FROM frames WHERE mission_id = ? AND status != 'late'"
            ),
            frames_late=one("SELECT COUNT(*) FROM frames WHERE mission_id = ? AND status = 'late'"),
            frames_duplicate_ignored=m["frames_duplicate_ignored"],
            frames_rejected=one(
                "SELECT COUNT(*) FROM rejected_inputs WHERE mission_id = ? AND kind = 'frame'"
            ),
            telemetry_accepted=one("SELECT COUNT(*) FROM telemetry WHERE mission_id = ?"),
            telemetry_duplicate_ignored=m["telemetry_duplicate_ignored"],
            telemetry_rejected=one(
                "SELECT COUNT(*) FROM rejected_inputs WHERE mission_id = ? AND kind = 'telemetry'"
            ),
            processed_watermark=wm,
            telemetry_watermark=datetime.fromisoformat(twm) if twm else None,
        )


def _telemetry(r: sqlite3.Row) -> Telemetry:
    return Telemetry(
        sample_id=r["sample_id"],
        observed_at=datetime.fromisoformat(r["observed_at_raw"]),
        lat=r["lat"],
        lon=r["lon"],
        altitude_m=r["altitude_m"],
        heading_deg=r["heading_deg"],
        battery_percent=r["battery_percent"],
        zone=r["zone"],
        drone_state=r["drone_state"],
    )
