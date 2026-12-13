"""Durable publish: route one message through bindings into one message per queue."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..core.ids import new_ulid
from ..core.time import iso_now


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _matches(pattern: str, routing_key: str) -> bool:
    if pattern == "#":
        return True
    if pattern == routing_key:
        return True
    pattern_parts = pattern.split(".")
    key_parts = routing_key.split(".")
    if len(pattern_parts) != len(key_parts):
        return False
    return all(p == "*" or p == k for p, k in zip(pattern_parts, key_parts))


def publish(
    conn: sqlite3.Connection,
    exchange_name: str,
    routing_key: str,
    payload: Any,
    headers: dict[str, Any] | None = None,
    available_at: str | None = None,
) -> list[str]:
    """Publish and return the resulting per-queue message ids."""
    now = iso_now()
    when = available_at or now
    exchange = conn.execute("SELECT * FROM exchanges WHERE name=?", (exchange_name,)).fetchone()
    if exchange is None:
        raise KeyError(f"unknown exchange {exchange_name}")
    rows = conn.execute(
        "SELECT q.id AS queue_id, q.name AS queue_name, b.routing_key AS pattern "
        "FROM bindings b JOIN queues q ON q.id = b.queue_id WHERE b.exchange_id=?",
        (exchange["id"],),
    ).fetchall()
    targets = [row for row in rows if _matches(row["pattern"], routing_key)]
    if not targets:
        return []
    payload_text = canonical_json(payload)
    base_headers = dict(headers or {})
    created: list[str] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        for target in targets:
            message_id = new_ulid()
            queue_headers = dict(base_headers)
            queue_headers["_queue"] = target["queue_name"]
            queue_headers["_queueId"] = target["queue_id"]
            queue_headers["_routingKey"] = routing_key
            conn.execute(
                "INSERT INTO messages(id, exchange_id, routing_key, payload, headers, published_at, "
                "available_at, attempts, state) VALUES (?,?,?,?,?,?,?,0,'ready')",
                (
                    message_id,
                    exchange["id"],
                    routing_key,
                    payload_text,
                    canonical_json(queue_headers),
                    now,
                    when,
                ),
            )
            created.append(message_id)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return created


def publish_in_transaction(
    conn: sqlite3.Connection,
    exchange_name: str,
    routing_key: str,
    payload: Any,
    headers: dict[str, Any] | None = None,
) -> list[str]:
    """Publish without opening a transaction; caller owns BEGIN IMMEDIATE."""
    now = iso_now()
    exchange = conn.execute("SELECT * FROM exchanges WHERE name=?", (exchange_name,)).fetchone()
    if exchange is None:
        raise KeyError(f"unknown exchange {exchange_name}")
    rows = conn.execute(
        "SELECT q.id AS queue_id, q.name AS queue_name, b.routing_key AS pattern "
        "FROM bindings b JOIN queues q ON q.id = b.queue_id WHERE b.exchange_id=?",
        (exchange["id"],),
    ).fetchall()
    payload_text = canonical_json(payload)
    created = []
    for target in rows:
        if not _matches(target["pattern"], routing_key):
            continue
        message_id = new_ulid()
        queue_headers = dict(headers or {})
        queue_headers["_queue"] = target["queue_name"]
        queue_headers["_queueId"] = target["queue_id"]
        queue_headers["_routingKey"] = routing_key
        conn.execute(
            "INSERT INTO messages(id, exchange_id, routing_key, payload, headers, published_at, "
            "available_at, attempts, state) VALUES (?,?,?,?,?,?,?,0,'ready')",
            (
                message_id,
                exchange["id"],
                routing_key,
                payload_text,
                canonical_json(queue_headers),
                now,
                now,
            ),
        )
        created.append(message_id)
    return created
