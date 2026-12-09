"""Viewer sessions (opaque cookie -> one SQLite file) and mission ownership."""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import Request, Response
from starlette.exceptions import HTTPException

from sentinel.repository import Repository, connect
from sentinel.schemas import Mission

COOKIE = "sid"
_SID_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # secrets.token_urlsafe(32)


class CapacityError(Exception):
    pass


@dataclass(frozen=True)
class SessionLimits:
    max_sessions: int = 50
    idle_s: int = 2 * 3600
    max_db_bytes: int = 25 * 1024 * 1024


class SessionManager:
    def __init__(self, root: Path, limits: SessionLimits = SessionLimits()):
        self.root = root
        self.limits = limits
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()
        root.mkdir(parents=True, exist_ok=True)

    def db_path(self, sid: str) -> Path:
        if not _SID_RE.fullmatch(sid):  # also prevents any path traversal via the cookie
            raise ValueError("bad session id")
        return self.root / f"{sid}.db"

    def resolve(self, cookie: str | None) -> tuple[str, bool]:
        """Returns (sid, is_new). Known or on-disk sessions are reused (survives restarts)."""
        now = time.time()
        with self._lock:
            if (
                cookie
                and _SID_RE.fullmatch(cookie)
                and (cookie in self._seen or self.db_path(cookie).exists())
            ):
                self._seen[cookie] = now
                return cookie, False
            self._expire_idle(now)
            if len(self._seen) + self._orphans() >= self.limits.max_sessions:
                raise CapacityError
            sid = secrets.token_urlsafe(32)
            self._seen[sid] = now
            return sid, True

    def _orphans(self) -> int:
        return sum(1 for p in self.root.glob("*.db") if p.stem not in self._seen)

    def _expire_idle(self, now: float) -> None:
        """Deletes only sessions idle longer than the limit; active ones are never touched."""
        for sid, last in list(self._seen.items()):
            if now - last > self.limits.idle_s:
                del self._seen[sid]
                self.db_path(sid).unlink(missing_ok=True)
        for p in self.root.glob("*.db"):
            if p.stem not in self._seen and now - p.stat().st_mtime > self.limits.idle_s:
                p.unlink(missing_ok=True)

    def repository(self, sid: str) -> Repository:
        return Repository(connect(self.db_path(sid), self.limits.max_db_bytes))


@dataclass
class Session:
    sid: str
    repo: Repository


def get_session(request: Request, response: Response) -> Iterator[Session]:
    manager: SessionManager = request.app.state.sessions
    try:
        sid, is_new = manager.resolve(request.cookies.get(COOKIE))
    except CapacityError:
        raise HTTPException(503, "Demo is at session capacity; try again later") from None
    response.set_cookie(
        COOKIE,
        sid,
        max_age=manager.limits.idle_s,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )
    repo = manager.repository(sid)
    try:
        yield Session(sid=sid, repo=repo)
    finally:
        repo.conn.close()


def require_mission(mission_id: str, session: Session) -> Mission:
    """Ownership check: a mission is only visible inside the session that created it.

    Unknown and foreign mission IDs both return 404 (no existence leak).
    """
    mission = session.repo.get_mission(mission_id) if len(mission_id) <= 64 else None
    if mission is None:
        raise HTTPException(404, "Mission not found")
    return mission


def check_origin(request: Request) -> None:
    """Mutating requests from a browser must come from this origin (or an allowed dev origin).

    Requests without an Origin header (non-browser clients) are allowed; the session cookie is
    SameSite=lax and bodies must be JSON, so cross-site forms cannot drive replay either.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return
    own = f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}"
    if origin != own and origin not in request.app.state.allowed_origins:
        raise HTTPException(403, "Origin not allowed")


@contextmanager
def mission_lock(request: Request, sid: str, mission_id: str, purpose: str = "replay"):
    """Serializes one purpose (replay | analyst) per mission; an overlap is refused, never queued."""
    registry: dict[str, threading.Lock] = request.app.state.mission_locks
    with request.app.state.mission_locks_guard:
        lock = registry.setdefault(f"{purpose}:{sid}:{mission_id}", threading.Lock())
    if not lock.acquire(blocking=False):
        raise HTTPException(409, f"A {purpose} request for this mission is already in progress")
    try:
        yield
    finally:
        lock.release()
