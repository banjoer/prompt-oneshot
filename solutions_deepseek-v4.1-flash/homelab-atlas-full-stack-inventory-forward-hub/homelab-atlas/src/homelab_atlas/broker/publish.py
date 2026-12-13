"""Publishing: route one message through bindings into one message per queue."""

from __future__ import annotations

import json
import sqlite3

from ..core.ids import new_ulid
from ..core.time import now_iso

from . import topology


def publish(
    conn: sqlite3.Connection,
    exchange_name: str,
    routing_key: str,
    payload: dict,
    *,
    headers: dict | None = None,
    available_at: str | None = None,
) -> list[str]:
    """Publish to every queue bound to this exchange/routing key."""
    exchange = conn.execute(
        "SELECT id FROM exchanges WHERE name = ?", (exchange_name,)
    ).fetchone()
    if exchange is None:
        raise RuntimeError(f"unknown exchange {exchange_name}")
    bindings = conn.execute(
        "SELECT queue_id FROM bindings WHERE exchange_id = ? AND routing_key = ?",
        (exchange["id"], routing_key),
    ).fetchall()
    stamp = now_iso()
    available = available_at or stamp
    payload_json = json.dumps(payload, sort_keys=True)
    headers_json = json.dumps(headers or {}, sort_keys=True)
    message_ids: list[str] = []
    for binding in bindings:
        queue_id = binding["queue_id"]
        conn.execute(
            "INSERT INTO queue_offsets (queue_id, next_offset) VALUES (?, 1) "
            "ON CONFLICT(queue_id) DO UPDATE SET next_offset = next_offset + 1",
            (queue_id,),
        )
        offset = conn.execute(
            "SELECT next_offset FROM queue_offsets WHERE queue_id = ?", (queue_id,)
        ).fetchone()[0]
        message_id = new_ulid()
        conn.execute(
            "INSERT INTO messages (id, exchange_id, queue_id, routing_key, payload, headers, "
            "published_at, available_at, attempts, state, queue_offset) "
            "VALUES (?,?,?,?,?,?,?,?,0,'ready',?)",
            (message_id, exchange["id"], queue_id, routing_key, payload_json,
             headers_json, stamp, available, offset),
        )
        message_ids.append(message_id)
    return message_ids


def publish_ingest(
    conn: sqlite3.Connection,
    route: str,
    payload: dict,
    *,
    command_id: str | None = None,
) -> list[str]:
    return publish(conn, "atlas.ingest", route, payload,
                   headers={"commandId": command_id} if command_id else None)


def publish_apply(conn: sqlite3.Connection, payload: dict, command_id: str) -> list[str]:
    return publish(conn, "atlas.ingest", "apply", payload,
                   headers={"commandId": command_id})


def publish_command(conn: sqlite3.Connection, command_id: str, kind: str,
                    data: dict) -> list[str]:
    if kind == "forward.verify":
        exchange, route = "atlas.forwards", "verify"
    else:
        exchange, route = "atlas.commands", "apply"
    return publish(conn, exchange, route,
                   {"commandId": command_id, "kind": kind, "data": data},
                   headers={"commandId": command_id})


def dead_letter(conn: sqlite3.Connection, message: sqlite3.Row, reason: str) -> None:
    payload = json.loads(message["payload"])
    headers = json.loads(message["headers"]) if message["headers"] else {}
    headers = {**headers, "deadLetteredReason": reason,
               "originalQueue": message["queue_id"], "attempts": message["attempts"]}
    publish(conn, "atlas.dlx", "dead", payload, headers=headers)


def ensure_and_publish(settings, exchange_name: str, routing_key: str,
                       payload: dict, headers: dict | None = None) -> list[str]:
    """Open jobs.db, ensure topology, publish, close."""
    from ..store.db import connect_jobs

    conn = connect_jobs(settings.jobs_db)
    try:
        topology.ensure_topology(conn)
        return publish(conn, exchange_name, routing_key, payload, headers=headers)
    finally:
        conn.close()
