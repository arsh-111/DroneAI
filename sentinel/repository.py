"""SQLite persistence: one database file per viewer session (D-012). Parameterized SQL only."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sentinel.schemas import (
    Alert,
    Event,
    Evidence,
    Frame,
    FrameStatus,
    Mission,
    MissionCounters,
    Observation,
    Telemetry,
    TelemetryIn,
    Track,
)

SCHEMA_VERSION = 3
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
CREATE TABLE IF NOT EXISTS observations (
    mission_id TEXT NOT NULL,
    observation_id TEXT NOT NULL,
    frame_id TEXT NOT NULL,
    captured_at_utc TEXT NOT NULL,
    captured_at_raw TEXT NOT NULL,
    object_class TEXT NOT NULL,
    category TEXT NOT NULL,
    attributes_json TEXT NOT NULL,
    action TEXT,
    zone TEXT,
    zone_source TEXT,
    evidence_text TEXT NOT NULL,
    extraction_mode TEXT NOT NULL,
    uncertainty TEXT,
    track_id TEXT,
    PRIMARY KEY (mission_id, observation_id),
    FOREIGN KEY (mission_id, frame_id) REFERENCES frames(mission_id, frame_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_obs_frame ON observations (mission_id, frame_id);
CREATE INDEX IF NOT EXISTS ix_obs_class_time ON observations (mission_id, object_class, captured_at_utc);
CREATE INDEX IF NOT EXISTS ix_obs_category_time ON observations (mission_id, category, captured_at_utc);
CREATE INDEX IF NOT EXISTS ix_obs_zone_time ON observations (mission_id, zone, captured_at_utc);
CREATE INDEX IF NOT EXISTS ix_obs_track ON observations (mission_id, track_id, captured_at_utc);
CREATE TABLE IF NOT EXISTS tracks (
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    track_id TEXT NOT NULL,
    object_class TEXT NOT NULL,
    category TEXT NOT NULL,
    attributes_json TEXT NOT NULL,
    zone TEXT,
    first_seen_utc TEXT NOT NULL,
    first_seen_raw TEXT NOT NULL,
    last_seen_utc TEXT NOT NULL,
    last_seen_raw TEXT NOT NULL,
    state TEXT NOT NULL,
    ambiguous INTEGER NOT NULL DEFAULT 0,
    entry_frame_id TEXT,
    exit_frame_id TEXT,
    closed_reason TEXT,
    ended_at_raw TEXT,
    PRIMARY KEY (mission_id, track_id)
);
CREATE INDEX IF NOT EXISTS ix_tracks_state ON tracks (mission_id, state, category);
CREATE TABLE IF NOT EXISTS events (
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    event_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    track_id TEXT,
    object_class TEXT,
    category TEXT,
    attributes_json TEXT NOT NULL,
    zone TEXT,
    started_at_utc TEXT NOT NULL,
    started_at_raw TEXT NOT NULL,
    ended_at_raw TEXT,
    last_seen_raw TEXT NOT NULL,
    status TEXT NOT NULL,
    provenance TEXT NOT NULL,
    frame_id TEXT,
    observed_span_s REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (mission_id, event_id)
);
CREATE INDEX IF NOT EXISTS ix_events_time ON events (mission_id, started_at_utc);
CREATE INDEX IF NOT EXISTS ix_events_kind_time ON events (mission_id, kind, started_at_utc);
CREATE INDEX IF NOT EXISTS ix_events_track ON events (mission_id, track_id);
CREATE TABLE IF NOT EXISTS alerts (
    alert_id TEXT PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    rule_id TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    severity TEXT NOT NULL,
    incident_key TEXT NOT NULL,
    zone TEXT,
    event_time_utc TEXT NOT NULL,
    event_time_raw TEXT NOT NULL,
    processed_at TEXT NOT NULL,
    status TEXT NOT NULL,
    rationale TEXT NOT NULL,
    recommendation TEXT NOT NULL,
    dispatch_status TEXT NOT NULL DEFAULT 'pending',
    UNIQUE (mission_id, rule_id, incident_key)
);
CREATE INDEX IF NOT EXISTS ix_alerts_time ON alerts (mission_id, event_time_utc);
CREATE INDEX IF NOT EXISTS ix_alerts_severity_time ON alerts (mission_id, severity, event_time_utc);
CREATE TABLE IF NOT EXISTS alert_evidence (
    alert_id TEXT NOT NULL REFERENCES alerts(alert_id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    kind TEXT NOT NULL,
    ref TEXT NOT NULL,
    at_raw TEXT,
    summary TEXT NOT NULL,
    PRIMARY KEY (alert_id, seq)
);
CREATE INDEX IF NOT EXISTS ix_evidence_ref ON alert_evidence (kind, ref);
CREATE TABLE IF NOT EXISTS dispatches (
    dispatch_id INTEGER PRIMARY KEY,
    alert_id TEXT NOT NULL REFERENCES alerts(alert_id) ON DELETE CASCADE,
    attempted_at TEXT NOT NULL,
    status TEXT NOT NULL,
    error TEXT
);
CREATE TABLE IF NOT EXISTS health_incidents (
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    seq INTEGER NOT NULL,
    status TEXT NOT NULL,
    level TEXT,
    opened_at_raw TEXT NOT NULL,
    closed_at_raw TEXT,
    PRIMARY KEY (mission_id, kind, seq)
);
CREATE TABLE IF NOT EXISTS replay_requests (
    seq INTEGER PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    request_id TEXT NOT NULL,
    response_json TEXT NOT NULL,
    UNIQUE (mission_id, request_id)
);
CREATE TABLE IF NOT EXISTS analyst_turns (
    seq INTEGER PRIMARY KEY,
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    mode TEXT NOT NULL,
    provider TEXT,
    referenced_ids TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS summaries (
    mission_id TEXT NOT NULL REFERENCES missions(mission_id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    PRIMARY KEY (mission_id, revision)
);
-- Per-session LLM attempts; deliberately NOT cleared by mission reset (budget, not state).
CREATE TABLE IF NOT EXISTS llm_budget (
    kind TEXT PRIMARY KEY,
    used INTEGER NOT NULL
);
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
    # Every statement is IF NOT EXISTS, so older session files gain the new tables on open.
    conn.executescript(_SCHEMA)
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    if row is None:
        conn.execute("INSERT INTO schema_version VALUES (?)", (SCHEMA_VERSION,))
    elif row[0] < SCHEMA_VERSION:
        conn.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION,))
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
        derived = (
            "alerts",
            "events",
            "tracks",
            "observations",
            "health_incidents",
            "analyst_turns",
            "summaries",
        )
        for table in (*derived, "frames", "rejected_inputs", "telemetry"):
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

    def telemetry_range(
        self, mission_id: str, start: datetime | None, end: datetime | None, zone: str | None
    ) -> list[Telemetry]:
        """All accepted samples in [start, end] (bounded by the mission's size), oldest first."""
        q, args = "SELECT * FROM telemetry WHERE mission_id = ?", [mission_id]
        if start is not None:
            q += " AND observed_at_utc >= ?"
            args.append(utc_key(start))
        if end is not None:
            q += " AND observed_at_utc <= ?"
            args.append(utc_key(end))
        if zone is not None:
            q += " AND zone = ?"
            args.append(zone)
        rows = self.conn.execute(q + " ORDER BY observed_at_utc LIMIT 5000", args).fetchall()
        return [_telemetry(r) for r in rows]

    def mission_statistics(
        self, mission_id: str, start: datetime | None, end: datetime | None
    ) -> dict:
        """SQL aggregates over processed (non-late) data, optionally within [start, end]."""
        lo = utc_key(start) if start else ""
        hi = utc_key(end) if end else "9999"
        f_where = "mission_id = ? AND status != 'late' AND captured_at_utc BETWEEN ? AND ?"
        args = (mission_id, lo, hi)
        frames = self.conn.execute(
            f"SELECT COUNT(*), MIN(captured_at_utc), MAX(captured_at_utc) FROM frames WHERE {f_where}",  # noqa: S608
            args,
        ).fetchone()
        with_obj = self.conn.execute(
            f"SELECT COUNT(*) FROM frames WHERE {f_where} AND EXISTS (SELECT 1 FROM observations o"  # noqa: S608
            " WHERE o.mission_id = frames.mission_id AND o.frame_id = frames.frame_id)",
            args,
        ).fetchone()[0]
        obs = self.conn.execute(
            "SELECT o.category, COUNT(*) FROM observations o JOIN frames f ON f.mission_id ="
            " o.mission_id AND f.frame_id = o.frame_id WHERE f.mission_id = ? AND f.status != 'late'"
            " AND f.captured_at_utc BETWEEN ? AND ? GROUP BY o.category ORDER BY o.category",
            args,
        ).fetchall()
        events = self.conn.execute(
            "SELECT kind, category, COUNT(*) FROM events WHERE mission_id = ?"
            " AND started_at_utc BETWEEN ? AND ? GROUP BY kind, category ORDER BY kind, category",
            args,
        ).fetchall()
        alerts = self.conn.execute(
            "SELECT rule_id, severity, status, COUNT(*) FROM alerts WHERE mission_id = ?"
            " AND event_time_utc BETWEEN ? AND ? GROUP BY rule_id, severity, status ORDER BY rule_id",
            args,
        ).fetchall()
        late = self.conn.execute(
            "SELECT COUNT(*) FROM frames WHERE mission_id = ? AND status = 'late'", (mission_id,)
        ).fetchone()[0]
        rejected = self.conn.execute(
            "SELECT COUNT(*) FROM rejected_inputs WHERE mission_id = ?", (mission_id,)
        ).fetchone()[0]
        tel = self.conn.execute(
            "SELECT COUNT(*) FROM telemetry WHERE mission_id = ? AND observed_at_utc BETWEEN ? AND ?",
            args,
        ).fetchone()[0]

        def parse(v: str | None) -> datetime | None:
            return datetime.strptime(v, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC) if v else None

        return {
            "frames_processed": frames[0],
            "frames_with_objects": with_obj,
            "frames_empty": frames[0] - with_obj,
            "frames_late_quarantined": late,
            "inputs_rejected": rejected,
            "first_frame_at": parse(frames[1]),
            "last_frame_at": parse(frames[2]),
            "observations_by_object": {r[0]: r[1] for r in obs},
            "episodes_by_kind_and_object": [
                {"kind": r[0], "object": r[1], "count": r[2]} for r in events
            ],
            "alerts": [
                {"rule": r[0], "severity": r[1], "status": r[2], "count": r[3]} for r in alerts
            ],
            "telemetry_samples": tel,
        }

    # -- analyst --------------------------------------------------------------------------------
    def add_turn(
        self,
        mission_id: str,
        question: str,
        answer: str,
        mode: str,
        provider: str | None,
        referenced_ids: list[str],
        keep: int,
    ) -> None:
        self.conn.execute(
            "INSERT INTO analyst_turns (mission_id, question, answer, mode, provider, referenced_ids)"
            " VALUES (?,?,?,?,?,?)",
            (mission_id, question, answer, mode, provider, json.dumps(referenced_ids)),
        )
        self.conn.execute(
            "DELETE FROM analyst_turns WHERE mission_id = ? AND seq NOT IN"
            " (SELECT seq FROM analyst_turns WHERE mission_id = ? ORDER BY seq DESC LIMIT ?)",
            (mission_id, mission_id, keep),
        )

    def recent_turns(self, mission_id: str, limit: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT question, answer, mode, provider, referenced_ids FROM analyst_turns"
            " WHERE mission_id = ? ORDER BY seq DESC LIMIT ?",
            (mission_id, limit),
        ).fetchall()
        return [
            {**dict(r), "referenced_ids": json.loads(r["referenced_ids"])} for r in reversed(rows)
        ]

    def cached_summary(self, mission_id: str, revision: int) -> str | None:
        r = self.conn.execute(
            "SELECT response_json FROM summaries WHERE mission_id = ? AND revision = ?",
            (mission_id, revision),
        ).fetchone()
        return r[0] if r else None

    def save_summary(self, mission_id: str, revision: int, response_json: str) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO summaries (mission_id, revision, response_json) VALUES (?,?,?)",
            (mission_id, revision, response_json),
        )

    def take_llm_budget(self, kind: str, limit: int) -> bool:
        """Atomically consumes one LLM attempt of `kind`; False when the session budget is spent."""
        self.conn.execute("INSERT OR IGNORE INTO llm_budget (kind, used) VALUES (?, 0)", (kind,))
        cur = self.conn.execute(
            "UPDATE llm_budget SET used = used + 1 WHERE kind = ? AND used < ?", (kind, limit)
        )
        return cur.rowcount == 1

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

    def set_frame_status(
        self, mission_id: str, frame_id: str, status: FrameStatus, reason: str | None
    ) -> None:
        self.conn.execute(
            "UPDATE frames SET status = ?, status_reason = ? WHERE mission_id = ? AND frame_id = ?",
            (status.value, reason, mission_id, frame_id),
        )

    def query_frames(
        self,
        mission_id: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        keyword: str | None = None,
        status: FrameStatus | None = None,
        object_type: str | None = None,
        zone: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Frame], int]:
        """Time/object/zone/keyword/status search, ordered by event time. Bounded; never raw SQL from callers.

        `object_type` matches an observation's class (person, vehicle, ...) or category (truck, van, ...).
        `zone` matches an observation zone (text-named or telemetry fallback) or the frame's telemetry zone.
        """
        _bounds(limit, offset)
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
        if object_type is not None:
            where.append(
                "EXISTS (SELECT 1 FROM observations o WHERE o.mission_id = frames.mission_id"
                " AND o.frame_id = frames.frame_id AND (o.object_class = ? OR o.category = ?))"
            )
            args += [object_type, object_type]
        if zone is not None:
            where.append(
                "(EXISTS (SELECT 1 FROM observations o WHERE o.mission_id = frames.mission_id"
                " AND o.frame_id = frames.frame_id AND o.zone = ?)"
                " OR telemetry_sample_id IN (SELECT sample_id FROM telemetry WHERE zone = ?))"
            )
            args += [zone, zone]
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

    # -- observations ---------------------------------------------------------------------------
    def insert_observation(self, o: Observation) -> None:
        self.conn.execute(
            "INSERT INTO observations (mission_id, observation_id, frame_id, captured_at_utc, captured_at_raw,"
            " object_class, category, attributes_json, action, zone, zone_source, evidence_text,"
            " extraction_mode, uncertainty, track_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                o.mission_id,
                o.observation_id,
                o.frame_id,
                utc_key(o.captured_at),
                o.captured_at.isoformat(),
                o.object_class.value,
                o.category,
                json.dumps(o.attributes, sort_keys=True),
                o.action,
                o.zone,
                o.zone_source,
                o.evidence_text,
                o.extraction_mode.value,
                o.uncertainty,
                o.track_id,
            ),
        )

    def set_observation_track(self, mission_id: str, observation_id: str, track_id: str) -> None:
        self.conn.execute(
            "UPDATE observations SET track_id = ? WHERE mission_id = ? AND observation_id = ?",
            (track_id, mission_id, observation_id),
        )

    def observations(
        self,
        mission_id: str,
        *,
        frame_id: str | None = None,
        track_id: str | None = None,
        limit: int = 10_000,
    ) -> list[Observation]:
        where, args = ["mission_id = ?"], [mission_id]
        if frame_id is not None:
            where.append("frame_id = ?")
            args.append(frame_id)
        if track_id is not None:
            where.append("track_id = ?")
            args.append(track_id)
        rows = self.conn.execute(
            f"SELECT * FROM observations WHERE {' AND '.join(where)}"  # noqa: S608 - fixed fragments
            " ORDER BY captured_at_utc, observation_id LIMIT ?",
            (*args, limit),
        ).fetchall()
        return [_observation(r) for r in rows]

    # -- tracks (one row = one episode) ---------------------------------------------------------
    def next_id(self, mission_id: str, table: str, prefix: str) -> str:
        if table not in ("tracks", "events"):  # fixed names only
            raise ValueError(table)
        n = self.conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE mission_id = ?",  # noqa: S608 - fixed table name
            (mission_id,),
        ).fetchone()[0]
        return f"{prefix}{n + 1:04d}"

    def save_track(self, t: Track) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO tracks (mission_id, track_id, object_class, category, attributes_json,"
            " zone, first_seen_utc, first_seen_raw, last_seen_utc, last_seen_raw, state, ambiguous,"
            " entry_frame_id, exit_frame_id, closed_reason, ended_at_raw) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                t.mission_id,
                t.track_id,
                t.object_class.value,
                t.category,
                json.dumps(t.attributes, sort_keys=True),
                t.zone,
                utc_key(t.first_seen),
                t.first_seen.isoformat(),
                utc_key(t.last_seen),
                t.last_seen.isoformat(),
                t.state.value,
                int(t.ambiguous),
                t.entry_frame_id,
                t.exit_frame_id,
                t.closed_reason,
                t.ended_at.isoformat() if t.ended_at else None,
            ),
        )

    def tracks(self, mission_id: str, state: str | None = None) -> list[Track]:
        q, args = "SELECT * FROM tracks WHERE mission_id = ?", [mission_id]
        if state is not None:
            q += " AND state = ?"
            args.append(state)
        rows = self.conn.execute(q + " ORDER BY first_seen_utc, track_id", args).fetchall()
        return [_track(r) for r in rows]

    # -- events ---------------------------------------------------------------------------------
    def save_event(self, e: Event) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO events (mission_id, event_id, kind, track_id, object_class, category,"
            " attributes_json, zone, started_at_utc, started_at_raw, ended_at_raw, last_seen_raw, status,"
            " provenance, frame_id, observed_span_s) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                e.mission_id,
                e.event_id,
                e.kind.value,
                e.track_id,
                e.object_class.value if e.object_class else None,
                e.category,
                json.dumps(e.attributes, sort_keys=True),
                e.zone,
                utc_key(e.started_at),
                e.started_at.isoformat(),
                e.ended_at.isoformat() if e.ended_at else None,
                e.last_seen.isoformat(),
                e.status,
                e.provenance,
                e.frame_id,
                e.observed_span_s,
            ),
        )

    def episode_event(self, mission_id: str, track_id: str) -> Event | None:
        r = self.conn.execute(
            "SELECT * FROM events WHERE mission_id = ? AND track_id = ? AND kind IN ('presence', 'visit')",
            (mission_id, track_id),
        ).fetchone()
        return _event(r) if r else None

    def query_events(
        self,
        mission_id: str,
        *,
        kind: str | None = None,
        zone: str | None = None,
        object_class: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Event], int]:
        _bounds(limit, offset)
        where, args = ["mission_id = ?"], [mission_id]
        for col, val in (("kind", kind), ("zone", zone)):
            if val is not None:
                where.append(f"{col} = ?")
                args.append(val)
        if object_class is not None:
            where.append("(object_class = ? OR category = ?)")
            args += [object_class, object_class]
        if start is not None:
            where.append("started_at_utc >= ?")
            args.append(utc_key(start))
        if end is not None:
            where.append("started_at_utc <= ?")
            args.append(utc_key(end))
        cond = " AND ".join(where)
        total = self.conn.execute(f"SELECT COUNT(*) FROM events WHERE {cond}", args).fetchone()[0]  # noqa: S608
        rows = self.conn.execute(
            f"SELECT * FROM events WHERE {cond} ORDER BY started_at_utc, event_id LIMIT ? OFFSET ?",  # noqa: S608
            (*args, limit, offset),
        ).fetchall()
        return [_event(r) for r in rows], total

    # -- alerts ---------------------------------------------------------------------------------
    def insert_alert(self, a: Alert) -> bool:
        """Idempotent on (mission, rule, incident key): returns False if it already existed."""
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO alerts (alert_id, mission_id, rule_id, policy_version, severity,"
            " incident_key, zone, event_time_utc, event_time_raw, processed_at, status, rationale,"
            " recommendation, dispatch_status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                a.alert_id,
                a.mission_id,
                a.rule_id,
                a.policy_version,
                a.severity.value,
                a.incident_key,
                a.zone,
                utc_key(a.event_time),
                a.event_time.isoformat(),
                a.processed_at.isoformat(),
                a.status.value,
                a.rationale,
                a.recommendation,
                a.dispatch_status.value,
            ),
        )
        if cur.rowcount == 0:
            return False
        self.conn.executemany(
            "INSERT INTO alert_evidence (alert_id, seq, kind, ref, at_raw, summary) VALUES (?,?,?,?,?,?)",
            [
                (a.alert_id, i, ev.kind, ev.ref, ev.at.isoformat() if ev.at else None, ev.summary)
                for i, ev in enumerate(a.evidence)
            ],
        )
        return True

    def set_alert_status(self, alert_id: str, status: str) -> None:
        self.conn.execute("UPDATE alerts SET status = ? WHERE alert_id = ?", (status, alert_id))

    def get_alert(self, mission_id: str, alert_id: str) -> Alert | None:
        r = self.conn.execute(
            "SELECT * FROM alerts WHERE mission_id = ? AND alert_id = ?", (mission_id, alert_id)
        ).fetchone()
        return self._alert(r) if r else None

    def query_alerts(
        self,
        mission_id: str,
        *,
        severity: str | None = None,
        rule_id: str | None = None,
        zone: str | None = None,
        status: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Alert], int]:
        _bounds(limit, offset)
        where, args = ["mission_id = ?"], [mission_id]
        for col, val in (
            ("severity", severity),
            ("rule_id", rule_id),
            ("zone", zone),
            ("status", status),
        ):
            if val is not None:
                where.append(f"{col} = ?")
                args.append(val)
        if start is not None:
            where.append("event_time_utc >= ?")
            args.append(utc_key(start))
        if end is not None:
            where.append("event_time_utc <= ?")
            args.append(utc_key(end))
        cond = " AND ".join(where)
        total = self.conn.execute(f"SELECT COUNT(*) FROM alerts WHERE {cond}", args).fetchone()[0]  # noqa: S608
        rows = self.conn.execute(
            f"SELECT * FROM alerts WHERE {cond} ORDER BY event_time_utc, alert_id LIMIT ? OFFSET ?",  # noqa: S608
            (*args, limit, offset),
        ).fetchall()
        return [self._alert(r) for r in rows], total

    def _alert(self, r: sqlite3.Row) -> Alert:
        ev = self.conn.execute(
            "SELECT * FROM alert_evidence WHERE alert_id = ? ORDER BY seq", (r["alert_id"],)
        ).fetchall()
        return Alert(
            alert_id=r["alert_id"],
            mission_id=r["mission_id"],
            rule_id=r["rule_id"],
            policy_version=r["policy_version"],
            severity=r["severity"],
            incident_key=r["incident_key"],
            zone=r["zone"],
            event_time=datetime.fromisoformat(r["event_time_raw"]),
            processed_at=datetime.fromisoformat(r["processed_at"]),
            status=r["status"],
            rationale=r["rationale"],
            recommendation=r["recommendation"],
            evidence=[
                Evidence(
                    kind=e["kind"],
                    ref=e["ref"],
                    at=datetime.fromisoformat(e["at_raw"]) if e["at_raw"] else None,
                    summary=e["summary"],
                )
                for e in ev
            ],
            dispatch_status=r["dispatch_status"],
        )

    def pending_dispatch(self, mission_id: str) -> list[str]:
        return [
            r[0]
            for r in self.conn.execute(
                "SELECT alert_id FROM alerts WHERE mission_id = ? AND dispatch_status = 'pending'"
                " ORDER BY event_time_utc, alert_id",
                (mission_id,),
            )
        ]

    def record_dispatch(self, alert_id: str, status: str, error: str | None) -> None:
        self.conn.execute(
            "INSERT INTO dispatches (alert_id, attempted_at, status, error) VALUES (?,?,?,?)",
            (alert_id, datetime.now(UTC).isoformat(), status, error),
        )
        self.conn.execute(
            "UPDATE alerts SET dispatch_status = ? WHERE alert_id = ?", (status, alert_id)
        )

    def dispatches(self, alert_id: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT status, error FROM dispatches WHERE alert_id = ? ORDER BY dispatch_id",
            (alert_id,),
        ).fetchall()

    # -- drone-health incidents -----------------------------------------------------------------
    def open_incident(self, mission_id: str, kind: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM health_incidents WHERE mission_id = ? AND kind = ? AND status = 'open'",
            (mission_id, kind),
        ).fetchone()

    def open_new_incident(self, mission_id: str, kind: str, level: str | None, at: datetime) -> int:
        seq = (
            self.conn.execute(
                "SELECT COUNT(*) FROM health_incidents WHERE mission_id = ? AND kind = ?",
                (mission_id, kind),
            ).fetchone()[0]
            + 1
        )
        self.conn.execute(
            "INSERT INTO health_incidents (mission_id, kind, seq, status, level, opened_at_raw)"
            " VALUES (?,?,?,'open',?,?)",
            (mission_id, kind, seq, level, at.isoformat()),
        )
        return seq

    def update_incident(
        self,
        mission_id: str,
        kind: str,
        seq: int,
        *,
        level: str | None = None,
        closed_at: datetime | None = None,
    ) -> None:
        if level is not None:
            self.conn.execute(
                "UPDATE health_incidents SET level = ? WHERE mission_id = ? AND kind = ? AND seq = ?",
                (level, mission_id, kind, seq),
            )
        if closed_at is not None:
            self.conn.execute(
                "UPDATE health_incidents SET status = 'closed', closed_at_raw = ?"
                " WHERE mission_id = ? AND kind = ? AND seq = ?",
                (closed_at.isoformat(), mission_id, kind, seq),
            )

    # -- replay idempotency ---------------------------------------------------------------------
    def replay_response(self, mission_id: str, request_id: str) -> str | None:
        r = self.conn.execute(
            "SELECT response_json FROM replay_requests WHERE mission_id = ? AND request_id = ?",
            (mission_id, request_id),
        ).fetchone()
        return r[0] if r else None

    def save_replay_response(
        self, mission_id: str, request_id: str, response_json: str, keep: int
    ) -> None:
        self.conn.execute(
            "INSERT INTO replay_requests (mission_id, request_id, response_json) VALUES (?,?,?)",
            (mission_id, request_id, response_json),
        )
        self.conn.execute(
            "DELETE FROM replay_requests WHERE mission_id = ? AND seq NOT IN"
            " (SELECT seq FROM replay_requests WHERE mission_id = ? ORDER BY seq DESC LIMIT ?)",
            (mission_id, mission_id, keep),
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


def _bounds(limit: int, offset: int) -> None:
    if not 1 <= limit <= MAX_PAGE_LIMIT or not 0 <= offset <= MAX_OFFSET:
        raise ValueError("limit/offset out of bounds")


def _observation(r: sqlite3.Row) -> Observation:
    return Observation(
        observation_id=r["observation_id"],
        mission_id=r["mission_id"],
        frame_id=r["frame_id"],
        captured_at=datetime.fromisoformat(r["captured_at_raw"]),
        object_class=r["object_class"],
        category=r["category"],
        attributes=json.loads(r["attributes_json"]),
        action=r["action"],
        zone=r["zone"],
        zone_source=r["zone_source"],
        evidence_text=r["evidence_text"],
        extraction_mode=r["extraction_mode"],
        uncertainty=r["uncertainty"],
        track_id=r["track_id"],
    )


def _track(r: sqlite3.Row) -> Track:
    return Track(
        track_id=r["track_id"],
        mission_id=r["mission_id"],
        object_class=r["object_class"],
        category=r["category"],
        attributes=json.loads(r["attributes_json"]),
        zone=r["zone"],
        first_seen=datetime.fromisoformat(r["first_seen_raw"]),
        last_seen=datetime.fromisoformat(r["last_seen_raw"]),
        state=r["state"],
        ambiguous=bool(r["ambiguous"]),
        entry_frame_id=r["entry_frame_id"],
        exit_frame_id=r["exit_frame_id"],
        closed_reason=r["closed_reason"],
        ended_at=datetime.fromisoformat(r["ended_at_raw"]) if r["ended_at_raw"] else None,
    )


def _event(r: sqlite3.Row) -> Event:
    return Event(
        event_id=r["event_id"],
        mission_id=r["mission_id"],
        kind=r["kind"],
        track_id=r["track_id"],
        object_class=r["object_class"],
        category=r["category"],
        attributes=json.loads(r["attributes_json"]),
        zone=r["zone"],
        started_at=datetime.fromisoformat(r["started_at_raw"]),
        ended_at=datetime.fromisoformat(r["ended_at_raw"]) if r["ended_at_raw"] else None,
        last_seen=datetime.fromisoformat(r["last_seen_raw"]),
        status=r["status"],
        provenance=r["provenance"],
        frame_id=r["frame_id"],
        observed_span_s=r["observed_span_s"],
    )
