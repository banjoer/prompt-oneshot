"""UTC ISO-8601 helpers and the demo clock."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def now_iso() -> str:
    return iso(utc_now())


def parse_iso(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def iso_after(seconds: float, base: datetime | None = None) -> str:
    return iso((base or utc_now()) + timedelta(seconds=seconds))


def demo_offset(conn: sqlite3.Connection | None) -> int:
    if conn is None:
        return 0
    try:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = 'demo_clock_offset_s'"
        ).fetchone()
        return int(row[0]) if row else 0
    except (sqlite3.Error, ValueError):
        return 0


def demo_now(conn: sqlite3.Connection | None) -> datetime:
    return utc_now() + timedelta(seconds=demo_offset(conn))


def demo_now_iso(conn: sqlite3.Connection | None) -> str:
    return iso(demo_now(conn))


def age_seconds(conn: sqlite3.Connection | None, value: str) -> float:
    return (demo_now(conn) - parse_iso(value)).total_seconds()
