"""Publish messages through bindings: one message row per bound queue."""

from __future__ import annotations

import json
import sqlite3

from homelab_atlas.broker.topology import exchange_id, queue_ids
from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import iso_now
from homelab_atlas.store.db import transaction


def publish(
    conn: sqlite3.Connection,
    routing_key: str,
    payload: dict,
    *,
    headers: dict | None = None,
    available_at: str | None = None,
) -> list[str]:
    """Publish a payload. Returns the message ids created, one per queue."""
    now = iso_now()
    body = json.dumps(payload, separators=(",", ":"))
    header_json = json.dumps(headers or {}, separators=(",", ":"))
    created: list[str] = []
    with transaction(conn):
        exchange = exchange_id(conn)
        bindings = conn.execute(
            "SELECT b.queue_id, b.routing_key, q.name FROM bindings b"
            " JOIN queues q ON q.id = b.queue_id"
            " WHERE b.exchange_id = ? AND b.routing_key = ?",
            (exchange, routing_key),
        ).fetchall()
        for binding in bindings:
            queue_id = binding["queue_id"]
            conn.execute(
                "INSERT OR IGNORE INTO queue_offsets(queue_id, next_offset) VALUES(?, 0)",
                (queue_id,),
            )
            row = conn.execute(
                "SELECT next_offset FROM queue_offsets WHERE queue_id = ?", (queue_id,)
            ).fetchone()
            offset = int(row["next_offset"])
            conn.execute(
                "UPDATE queue_offsets SET next_offset = ? WHERE queue_id = ?",
                (offset + 1, queue_id),
            )
            message_id = new_ulid()
            conn.execute(
                "INSERT INTO messages(id, exchange_id, queue_id, routing_key, payload, headers,"
                " published_at, available_at, attempts, state, offset)"
                " VALUES(?, ?, ?, ?, ?, ?, ?, ?, 0, 'ready', ?)",
                (
                    message_id,
                    exchange,
                    queue_id,
                    routing_key,
                    body,
                    header_json,
                    now,
                    available_at or now,
                    offset,
                ),
            )
            created.append(message_id)
    return created


def publish_to_queue(conn: sqlite3.Connection, queue_name: str, routing_key: str, payload: dict) -> str:
    """Publish directly to a named queue (used for dead-lettering)."""
    now = iso_now()
    body = json.dumps(payload, separators=(",", ":"))
    with transaction(conn):
        queues = queue_ids(conn)
        queue_id = queues.get(queue_name)
        if queue_id is None:
            raise RuntimeError(f"unknown queue {queue_name}")
        exchange = exchange_id(conn)
        conn.execute(
            "INSERT OR IGNORE INTO queue_offsets(queue_id, next_offset) VALUES(?, 0)",
            (queue_id,),
        )
        row = conn.execute(
            "SELECT next_offset FROM queue_offsets WHERE queue_id = ?", (queue_id,)
        ).fetchone()
        offset = int(row["next_offset"])
        conn.execute(
            "UPDATE queue_offsets SET next_offset = ? WHERE queue_id = ?",
            (offset + 1, queue_id),
        )
        message_id = new_ulid()
        conn.execute(
            "INSERT INTO messages(id, exchange_id, queue_id, routing_key, payload, headers,"
            " published_at, available_at, attempts, state, offset)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, ?, 0, 'ready', ?)",
            (message_id, exchange, queue_id, routing_key, body, "{}", now, now, offset),
        )
    return message_id
