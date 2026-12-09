"""Alert sinks: local, simulated delivery only. Dispatch happens strictly after the step commits.

A sink failure never rolls back or hides an alert: the alert stays in the DB and the failed
attempt is recorded in `dispatches`. No external notification, emergency contact or drone control.
"""

from __future__ import annotations

import logging
from typing import Protocol

from sentinel.repository import Repository
from sentinel.schemas import Alert

log = logging.getLogger("sentinel.alerts")


class AlertSink(Protocol):
    def deliver(self, alert: Alert) -> None: ...


class LocalLogSink:
    """Simulated local delivery: a structured log line plus an in-memory record (bounded)."""

    def __init__(self, keep: int = 200):
        self.delivered: list[str] = []
        self.keep = keep

    def deliver(self, alert: Alert) -> None:
        log.info(
            "alert delivered (local simulated sink) alert_id=%s rule=%s severity=%s",
            alert.alert_id,
            alert.rule_id,
            alert.severity,
        )
        self.delivered = [*self.delivered, alert.alert_id][-self.keep :]


def dispatch_pending(repo: Repository, mission_id: str, sink: AlertSink) -> dict[str, int]:
    """Deliver committed, not-yet-delivered alerts. Each outcome is its own short transaction."""
    counts = {"delivered": 0, "failed": 0}
    for aid in repo.pending_dispatch(mission_id):
        alert = repo.get_alert(mission_id, aid)
        if alert is None:  # reset between commit and dispatch
            continue
        try:
            sink.deliver(alert)
            status, error = "delivered", None
        except Exception as e:  # noqa: BLE001 - any sink failure is recorded, never raised
            status, error = "failed", f"{type(e).__name__}"
            log.warning("alert dispatch failed alert_id=%s error=%s", aid, error)
        repo.begin()
        try:
            repo.record_dispatch(aid, status, error)
            repo.commit()
        except Exception:
            repo.rollback()
            raise
        counts[status] += 1
    return counts
