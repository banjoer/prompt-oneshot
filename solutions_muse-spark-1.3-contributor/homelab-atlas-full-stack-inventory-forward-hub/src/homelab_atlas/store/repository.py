"""Read helpers shared by the API and pipelines."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..core.time import iso_now


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def clock_offset(conn: sqlite3.Connection) -> int:
    raw = get_setting(conn, "demo_clock_offset_s", "0")
    try:
        return int(raw or 0)
    except (TypeError, ValueError):
        return 0


def demo_now(conn: sqlite3.Connection) -> str:
    return iso_now(clock_offset(conn))


def audit(
    conn: sqlite3.Connection,
    now: str,
    actor: str,
    action: str,
    entity: str,
    before: Any | None,
    after: Any | None,
) -> None:
    conn.execute(
        "INSERT INTO audit(at, actor, action, entity, before, after) VALUES (?,?,?,?,?,?)",
        (
            now,
            actor,
            action,
            entity,
            json.dumps(before, separators=(",", ":")) if before is not None else None,
            json.dumps(after, separators=(",", ":")) if after is not None else None,
        ),
    )


def event(
    conn: sqlite3.Connection,
    now: str,
    device_id: str | None,
    event_type: str,
    detail: Any | None = None,
) -> None:
    conn.execute(
        "INSERT INTO events(device_id, event_type, at, detail) VALUES (?,?,?,?)",
        (
            device_id,
            event_type,
            now,
            json.dumps(detail, separators=(",", ":")) if detail is not None else None,
        ),
    )


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}
