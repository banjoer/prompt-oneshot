"""Broker topology: one direct exchange, six durable queues."""

from __future__ import annotations

import sqlite3

from homelab_atlas.core.ids import ulid
from homelab_atlas.core.time import iso_now

EXCHANGE_NAME = "atlas"
EXCHANGE_ID = "ex-atlas"

ROUTING_SCAN = "ingest.scan"
ROUTING_AGENT = "ingest.agent"
ROUTING_APPLY = "ingest.apply"
ROUTING_VERIFY = "forward.verify"
ROUTING_COMMAND = "command.apply"
ROUTING_DEAD = "dead"

QUEUE_SCAN = "atlas.ingest.scan"
QUEUE_AGENT = "atlas.ingest.agent"
QUEUE_APPLY = "atlas.ingest.apply"
QUEUE_VERIFY = "atlas.forward.verify"
QUEUE_COMMAND = "atlas.command.apply"
QUEUE_DLQ = "atlas.dlq"

QUEUE_MAX_ATTEMPTS = {
    QUEUE_SCAN: 5,
    QUEUE_AGENT: 5,
    QUEUE_APPLY: 8,
    QUEUE_VERIFY: 5,
    QUEUE_COMMAND: 8,
    QUEUE_DLQ: 1,
}

BINDINGS = [
    (ROUTING_SCAN, QUEUE_SCAN),
    (ROUTING_AGENT, QUEUE_AGENT),
    (ROUTING_APPLY, QUEUE_APPLY),
    (ROUTING_VERIFY, QUEUE_VERIFY),
    (ROUTING_COMMAND, QUEUE_COMMAND),
    (ROUTING_DEAD, QUEUE_DLQ),
]


def ensure_topology(conn: sqlite3.Connection) -> None:
    now = iso_now()
    conn.execute(
        "INSERT OR IGNORE INTO exchanges(id, name, kind, created_at) VALUES (?, ?, 'direct', ?)",
        (EXCHANGE_ID, EXCHANGE_NAME, now),
    )
    queue_ids: dict[str, str] = {}
    for name, attempts in QUEUE_MAX_ATTEMPTS.items():
        existing = conn.execute("SELECT id FROM queues WHERE name = ?", (name,)).fetchone()
        if existing:
            queue_ids[name] = existing["id"]
            conn.execute(
                "UPDATE queues SET max_attempts = ? WHERE id = ?", (attempts, existing["id"])
            )
        else:
            queue_id = ulid()
            queue_ids[name] = queue_id
            conn.execute(
                "INSERT INTO queues(id, name, max_attempts, created_at) VALUES (?, ?, ?, ?)",
                (queue_id, name, attempts, now),
            )
        conn.execute(
            "INSERT OR IGNORE INTO queue_offsets(queue_id, next_offset) VALUES (?, 0)",
            (queue_ids[name],),
        )
    for routing_key, queue_name in BINDINGS:
        exists = conn.execute(
            "SELECT 1 FROM bindings WHERE exchange_id = ? AND queue_id = ? AND routing_key = ?",
            (EXCHANGE_ID, queue_ids[queue_name], routing_key),
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO bindings(id, exchange_id, queue_id, routing_key, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (ulid(), EXCHANGE_ID, queue_ids[queue_name], routing_key, now),
            )
    conn.commit()


def queue_ids(conn: sqlite3.Connection) -> dict[str, str]:
    return {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM queues")}
