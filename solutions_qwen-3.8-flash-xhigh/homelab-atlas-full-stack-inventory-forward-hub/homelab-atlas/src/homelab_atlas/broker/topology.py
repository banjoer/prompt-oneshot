"""Durable broker topology for jobs.db."""

from __future__ import annotations

import sqlite3

from homelab_atlas.core.ids import new_ulid
from homelab_atlas.core.time import iso_now
from homelab_atlas.store.db import transaction

EXCHANGE_NAME = "atlas"
EXCHANGE_KIND = "topic"

# routing key -> queue name
ROUTES = {
    "ingest.scan": "atlas.ingest.scan",
    "ingest.agent": "atlas.ingest.agent",
    "ingest.apply": "atlas.ingest.apply",
    "forward.verify": "atlas.forward.verify",
    "command.apply": "atlas.command.apply",
    "dlq": "atlas.dlq",
}
REQUIRED_QUEUES = list(ROUTES.values())
DEFAULT_MAX_ATTEMPTS = 5


def ensure_topology(conn: sqlite3.Connection) -> None:
    with transaction(conn):
        exchange = conn.execute(
            "SELECT id FROM exchanges WHERE name = ?", (EXCHANGE_NAME,)
        ).fetchone()
        if exchange is None:
            exchange_id = new_ulid()
            conn.execute(
                "INSERT INTO exchanges(id, name, kind, created_at) VALUES(?, ?, ?, ?)",
                (exchange_id, EXCHANGE_NAME, EXCHANGE_KIND, iso_now()),
            )
        else:
            exchange_id = exchange["id"]

        for routing_key, queue_name in ROUTES.items():
            queue = conn.execute("SELECT id FROM queues WHERE name = ?", (queue_name,)).fetchone()
            if queue is None:
                queue_id = new_ulid()
                conn.execute(
                    "INSERT INTO queues(id, name, max_attempts, created_at) VALUES(?, ?, ?, ?)",
                    (queue_id, queue_name, DEFAULT_MAX_ATTEMPTS, iso_now()),
                )
            else:
                queue_id = queue["id"]
            binding = conn.execute(
                "SELECT id FROM bindings WHERE exchange_id = ? AND queue_id = ? AND routing_key = ?",
                (exchange_id, queue_id, routing_key),
            ).fetchone()
            if binding is None:
                conn.execute(
                    "INSERT INTO bindings(id, exchange_id, queue_id, routing_key, created_at)"
                    " VALUES(?, ?, ?, ?, ?)",
                    (new_ulid(), exchange_id, queue_id, routing_key, iso_now()),
                )
            conn.execute(
                "INSERT OR IGNORE INTO queue_offsets(queue_id, next_offset) VALUES(?, 0)",
                (queue_id,),
            )


def queue_ids(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute("SELECT name, id FROM queues").fetchall()
    return {row["name"]: row["id"] for row in rows}


def exchange_id(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT id FROM exchanges WHERE name = ?", (EXCHANGE_NAME,)).fetchone()
    if row is None:
        raise RuntimeError("broker topology is missing")
    return row["id"]


def queue_max_attempts(conn: sqlite3.Connection, queue_id: str) -> int:
    row = conn.execute("SELECT max_attempts FROM queues WHERE id = ?", (queue_id,)).fetchone()
    return int(row["max_attempts"]) if row else DEFAULT_MAX_ATTEMPTS
