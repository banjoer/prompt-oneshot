"""Publish: route one payload through bindings to one message per queue."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from homelab_atlas.broker.topology import EXCHANGE_ID, EXCHANGE_NAME
from homelab_atlas.core.ids import ulid
from homelab_atlas.core.time import iso_now


@dataclass(slots=True)
class Published:
    message_ids: list[str]
    queues: list[str]


def publish(
    conn: sqlite3.Connection,
    routing_key: str,
    payload: dict,
    *,
    headers: dict | None = None,
    available_at: str | None = None,
) -> Published:
    """Insert a copy of the message into every bound queue.

    The message row carries its queue in ``headers.queueId`` so the fixed
    broker schema can address a message per queue while keeping the public
    columns intact.
    """
    now = iso_now()
    avail = available_at or now
    payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    rows = conn.execute(
        "SELECT q.id AS queue_id, q.name AS queue_name "
        "FROM bindings b JOIN queues q ON q.id = b.queue_id "
        "WHERE b.exchange_id = ? AND b.routing_key = ?",
        (EXCHANGE_ID, routing_key),
    ).fetchall()
    message_ids: list[str] = []
    queue_names: list[str] = []
    for row in rows:
        message_id = ulid()
        raw_headers = dict(headers or {})
        raw_headers["queueId"] = row["queue_id"]
        raw_headers["queueName"] = row["queue_name"]
        raw_headers.setdefault("routingKey", routing_key)
        conn.execute(
            "INSERT INTO messages(id, exchange_id, routing_key, payload, headers, "
            "published_at, available_at, attempts, state) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'ready')",
            (
                message_id,
                EXCHANGE_ID,
                routing_key,
                payload_json,
                json.dumps(raw_headers, separators=(",", ":"), sort_keys=True),
                now,
                avail,
            ),
        )
        conn.execute(
            "INSERT OR IGNORE INTO queue_offsets(queue_id, next_offset) VALUES (?, 0)",
            (row["queue_id"],),
        )
        message_ids.append(message_id)
        queue_names.append(row["queue_name"])
    if not rows:
        raise LookupError(f"no bindings for {EXCHANGE_NAME}/{routing_key}")
    conn.commit()
    return Published(message_ids=message_ids, queues=queue_names)
