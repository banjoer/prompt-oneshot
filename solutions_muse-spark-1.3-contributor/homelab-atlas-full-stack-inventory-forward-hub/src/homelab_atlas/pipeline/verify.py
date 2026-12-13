"""Forward verification stage: read-back only, never optimistic."""

from __future__ import annotations

from typing import Any

from ..core.forwards import observed_listener, status_for
from ..core.time import iso_now
from ..log import get
from ..settings import Settings
from ..store.db import connect_write
from ..store.repository import clock_offset, event

log = get("pipeline.verify")


def verify_forward(settings: Settings, payload: dict[str, Any], claim: Any) -> dict[str, Any]:
    forward_id = str(payload.get("forwardId") or "")
    conn = connect_write(settings.app_db)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            now = iso_now(clock_offset(conn))
            forward = conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()
            if forward is None:
                conn.execute("ROLLBACK")
                raise ValueError("forward not found")
            listener = observed_listener(conn, forward["bind_addr"], int(forward["bind_port"]))
            if listener is not None:
                conn.execute(
                    "UPDATE forwards SET last_verified_at=?, updated_at=? WHERE id=?",
                    (now, now, forward_id),
                )
                forward = conn.execute("SELECT * FROM forwards WHERE id=?", (forward_id,)).fetchone()
            status = status_for(forward, listener, now)
            event(
                conn,
                now,
                forward["device_id"],
                "forward_verified" if listener is not None else "forward_unverified",
                {
                    "forwardId": forward_id,
                    "status": status,
                    "listenerObserved": listener is not None,
                    "sessionId": listener["session_id"] if listener else None,
                },
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    log.info("verified forward %s -> %s", forward_id, status)
    return {
        "commandTerminal": True,
        "result": {
            "forwardId": forward_id,
            "status": status,
            "listenerObserved": listener is not None,
        },
    }
