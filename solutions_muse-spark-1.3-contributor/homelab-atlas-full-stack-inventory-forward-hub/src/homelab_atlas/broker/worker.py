"""Worker plumbing: claim, lease heartbeat, ack/reject."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

from ..core.time import iso_now
from ..core.forwards import DeclarationInvalid
from ..log import get
from ..store.db import connect_write
from . import claim as claim_mod
from . import command_log

log = get("broker")


class LeaseHeartbeat(threading.Thread):
    def __init__(self, jobs_db: Path, lease_id: str, token: str, lease_seconds: int):
        super().__init__(daemon=True, name=f"lease-{lease_id[:8]}")
        self.jobs_db = jobs_db
        self.lease_id = lease_id
        self.token = token
        self.interval = max(0.2, lease_seconds / 2)
        self.stop_event = threading.Event()

    def run(self) -> None:
        while not self.stop_event.wait(self.interval):
            try:
                conn = connect_write(self.jobs_db)
                try:
                    claim_mod.renew(conn, self.lease_id, self.token, int(self.interval * 2))
                finally:
                    conn.close()
            except Exception as exc:  # pragma: no cover - defensive
                log.warning("lease renew failed: %s", exc.__class__.__name__)
                return

    def stop(self) -> None:
        self.stop_event.set()


def process_one(
    jobs_db: Path,
    queue: str,
    handler: Callable[[Any, claim_mod.Claim], dict[str, Any] | None],
    lease_seconds: int = 60,
) -> bool:
    """Claim and process one message. Returns False when the queue is empty."""
    conn = connect_write(jobs_db)
    try:
        item = claim_mod.claim(conn, queue, lease_seconds)
    finally:
        conn.close()
    if item is None:
        return False

    command_id = item.headers.get("commandId") if isinstance(item.headers, dict) else None
    if command_id:
        conn = connect_write(jobs_db)
        try:
            command_log.mark_running(conn, str(command_id))
        finally:
            conn.close()

    heartbeat = LeaseHeartbeat(jobs_db, item.lease_id, item.claim_token, lease_seconds)
    heartbeat.start()
    try:
        result = handler(item.payload, item)
        conn = connect_write(jobs_db)
        try:
            claim_mod.ack(conn, item.lease_id, item.claim_token)
        finally:
            conn.close()
        if command_id and result is not None and result.get("commandTerminal"):
            conn = connect_write(jobs_db)
            try:
                command_log.set_status(
                    conn,
                    str(command_id),
                    "applied",
                    result.get("result"),
                    None,
                )
            finally:
                conn.close()
        return True
    except Exception as exc:
        log.exception("queue %s handler failed", queue)
        fatal = isinstance(exc, (ValueError, KeyError, DeclarationInvalid))
        conn = connect_write(jobs_db)
        try:
            if fatal:
                claim_mod.ack(conn, item.lease_id, item.claim_token)
                outcome = "fatal"
            else:
                outcome = claim_mod.reject(conn, item.lease_id, item.claim_token, str(exc.__class__.__name__))
        except Exception:
            outcome = "lost"
        finally:
            conn.close()
        if command_id and (outcome == "dead" or outcome == "fatal"):
            conn = connect_write(jobs_db)
            try:
                command_log.set_status(
                    conn,
                    str(command_id),
                    "failed",
                    None,
                    {
                        "code": "internal_error",
                        "title": "Command failed",
                        "status": 500,
                        "detail": (
                            str(exc)[:300]
                            if outcome == "fatal"
                            else "The command exhausted its retries."
                        ),
                    },
                )
            finally:
                conn.close()
        return True
    finally:
        heartbeat.stop()


def record_runtime(jobs_db: Path, seat: str, event: str, detail: str | None = None) -> None:
    conn = connect_write(jobs_db)
    try:
        conn.execute(
            "INSERT INTO runtime_events(seat, event, at, detail) VALUES (?,?,?,?)",
            (seat, event, iso_now(), detail),
        )
    finally:
        conn.close()
