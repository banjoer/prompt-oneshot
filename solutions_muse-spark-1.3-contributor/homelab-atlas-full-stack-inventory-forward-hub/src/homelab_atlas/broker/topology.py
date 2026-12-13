"""Broker topology: exchanges, queues, bindings, durable offsets."""

from __future__ import annotations

import sqlite3

from ..core.ids import new_ulid
from ..core.time import iso_now

INGEST_EXCHANGE = "atlas.ingest"
APPLY_EXCHANGE = "atlas.apply"
COMMAND_EXCHANGE = "atlas.commands"
DEAD_EXCHANGE = "atlas.dlx"

QUEUE_SCAN = "atlas.ingest.scan"
QUEUE_AGENT = "atlas.ingest.agent"
QUEUE_APPLY = "atlas.ingest.apply"
QUEUE_VERIFY = "atlas.forward.verify"
QUEUE_COMMAND = "atlas.command.apply"
QUEUE_DLQ = "atlas.dlq"

REQUIRED_QUEUES = [
    (QUEUE_SCAN, 5),
    (QUEUE_AGENT, 5),
    (QUEUE_APPLY, 5),
    (QUEUE_VERIFY, 5),
    (QUEUE_COMMAND, 5),
    (QUEUE_DLQ, 100),
]

REQUIRED_EXCHANGES = [
    (INGEST_EXCHANGE, "direct"),
    (APPLY_EXCHANGE, "direct"),
    (COMMAND_EXCHANGE, "direct"),
    (DEAD_EXCHANGE, "direct"),
]

BINDINGS = [
    (INGEST_EXCHANGE, QUEUE_SCAN, "scan"),
    (INGEST_EXCHANGE, QUEUE_AGENT, "agent"),
    (APPLY_EXCHANGE, QUEUE_APPLY, "apply"),
    (COMMAND_EXCHANGE, QUEUE_COMMAND, "apply"),
    (COMMAND_EXCHANGE, QUEUE_VERIFY, "verify"),
    (DEAD_EXCHANGE, QUEUE_DLQ, "#"),
]


def ensure_topology(conn: sqlite3.Connection) -> None:
    now = iso_now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        for name, kind in REQUIRED_EXCHANGES:
            conn.execute(
                "INSERT INTO exchanges(id, name, kind, created_at) VALUES (?,?,?,?) "
                "ON CONFLICT(name) DO NOTHING",
                (new_ulid(), name, kind, now),
            )
        for name, max_attempts in REQUIRED_QUEUES:
            conn.execute(
                "INSERT INTO queues(id, name, max_attempts, created_at) VALUES (?,?,?,?) "
                "ON CONFLICT(name) DO NOTHING",
                (new_ulid(), name, max_attempts, now),
            )
            queue_id = conn.execute("SELECT id FROM queues WHERE name=?", (name,)).fetchone()["id"]
            conn.execute(
                "INSERT INTO queue_offsets(queue_id, next_offset) VALUES (?, 0) "
                "ON CONFLICT(queue_id) DO NOTHING",
                (queue_id,),
            )
        for exchange_name, queue_name, routing_key in BINDINGS:
            exchange_id = conn.execute(
                "SELECT id FROM exchanges WHERE name=?", (exchange_name,)
            ).fetchone()["id"]
            queue_id = conn.execute("SELECT id FROM queues WHERE name=?", (queue_name,)).fetchone()[
                "id"
            ]
            exists = conn.execute(
                "SELECT 1 FROM bindings WHERE exchange_id=? AND queue_id=? AND routing_key=?",
                (exchange_id, queue_id, routing_key),
            ).fetchone()
            if not exists:
                conn.execute(
                    "INSERT INTO bindings(id, exchange_id, queue_id, routing_key, created_at) "
                    "VALUES (?,?,?,?,?)",
                    (new_ulid(), exchange_id, queue_id, routing_key, now),
                )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
