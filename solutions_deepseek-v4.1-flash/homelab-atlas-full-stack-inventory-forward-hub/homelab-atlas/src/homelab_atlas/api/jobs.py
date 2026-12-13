"""Command enqueueing with idempotent replay (jobs.db is written by the API)."""

from __future__ import annotations

from typing import Callable

from ..broker import publish
from ..broker.command_log import (
    ReplayConflict, create_command, record_replay, replay,
)
from ..broker.topology import ensure_topology
from ..settings import Settings
from ..store import db
from .problems import Problem


def enqueue(
    settings: Settings,
    *,
    kind: str,
    endpoint: str,
    request_body: dict,
    data: dict | None = None,
    idempotency_key: str | None = None,
    route: str | None = None,
    message: Callable[[str], dict] | None = None,
) -> dict:
    """Create a command row and publish its broker message atomically."""
    conn = db.connect_jobs(settings.jobs_db)
    try:
        ensure_topology(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            if idempotency_key:
                stored = replay(conn, endpoint, idempotency_key, request_body)
                if stored is not None:
                    conn.execute("COMMIT")
                    return stored["body"]
            command_id = create_command(conn, kind, endpoint, request_body)
            if route is not None:
                payload = message(command_id) if message else {"commandId": command_id}
                publish.publish(conn, "atlas.ingest", route, payload,
                                headers={"commandId": command_id})
            elif kind == "forward.verify":
                publish.publish(conn, "atlas.forwards", "verify", {
                    "commandId": command_id, "kind": kind,
                    "data": data or {},
                }, headers={"commandId": command_id})
            else:
                publish.publish(conn, "atlas.commands", "apply", {
                    "commandId": command_id, "kind": kind,
                    "data": data or {},
                }, headers={"commandId": command_id})
            body = {"commandId": command_id}
            if idempotency_key:
                record_replay(conn, endpoint, idempotency_key, request_body, 202, body)
            conn.execute("COMMIT")
            return body
        except ReplayConflict as exc:
            conn.execute("ROLLBACK")
            raise Problem(409, "conflict", str(exc))
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
