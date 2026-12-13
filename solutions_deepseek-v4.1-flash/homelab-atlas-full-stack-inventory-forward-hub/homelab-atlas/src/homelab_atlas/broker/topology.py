"""Broker topology: exchanges, durable queues, bindings, offsets."""

from __future__ import annotations

import sqlite3

from ..core.ids import new_ulid
from ..core.time import now_iso

EXCHANGES = {
    "atlas.ingest": "topic",
    "atlas.commands": "direct",
    "atlas.forwards": "direct",
    "atlas.dlx": "fanout",
}

QUEUES = {
    "atlas.ingest.scan": 5,
    "atlas.ingest.agent": 5,
    "atlas.ingest.apply": 5,
    "atlas.forward.verify": 5,
    "atlas.command.apply": 5,
    "atlas.dlq": 1,
}

BINDINGS = [
    ("atlas.ingest", "atlas.ingest.scan", "scan"),
    ("atlas.ingest", "atlas.ingest.agent", "agent"),
    ("atlas.ingest", "atlas.ingest.apply", "apply"),
    ("atlas.commands", "atlas.command.apply", "apply"),
    ("atlas.forwards", "atlas.forward.verify", "verify"),
    ("atlas.dlx", "atlas.dlq", "dead"),
]


def ensure_topology(conn: sqlite3.Connection) -> None:
    stamp = now_iso()
    for name, kind in EXCHANGES.items():
        conn.execute(
            "INSERT INTO exchanges (id, name, kind, created_at) VALUES (?,?,?,?) "
            "ON CONFLICT(name) DO NOTHING",
            (new_ulid(), name, kind, stamp),
        )
    for name, attempts in QUEUES.items():
        conn.execute(
            "INSERT INTO queues (id, name, max_attempts, created_at) VALUES (?,?,?,?) "
            "ON CONFLICT(name) DO NOTHING",
            (new_ulid(), name, attempts, stamp),
        )
        queue_id = conn.execute("SELECT id FROM queues WHERE name = ?", (name,)).fetchone()[0]
        conn.execute(
            "INSERT INTO queue_offsets (queue_id, next_offset) VALUES (?,0) "
            "ON CONFLICT(queue_id) DO NOTHING",
            (queue_id,),
        )
    for exchange_name, queue_name, routing_key in BINDINGS:
        exchange_id = conn.execute(
            "SELECT id FROM exchanges WHERE name = ?", (exchange_name,)
        ).fetchone()[0]
        queue_id = conn.execute(
            "SELECT id FROM queues WHERE name = ?", (queue_name,)
        ).fetchone()[0]
        exists = conn.execute(
            "SELECT 1 FROM bindings WHERE exchange_id = ? AND queue_id = ? AND routing_key = ?",
            (exchange_id, queue_id, routing_key),
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO bindings (id, exchange_id, queue_id, routing_key, created_at) "
                "VALUES (?,?,?,?,?)",
                (new_ulid(), exchange_id, queue_id, routing_key, stamp),
            )
    conn.commit()


def queue_depths(conn: sqlite3.Connection) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for queue in conn.execute("SELECT name FROM queues ORDER BY name"):
        name = queue["name"]
        counts = {"ready": 0, "leased": 0, "dead": 0, "acked": 0}
        for row in conn.execute(
            "SELECT state, COUNT(*) AS n FROM messages m "
            "JOIN queues q ON q.id = m.queue_id WHERE q.name = ? GROUP BY state",
            (name,),
        ):
            counts[row["state"]] = row["n"]
        result[name] = counts
    return result
