"""Time helpers.

Every computed timestamp is ``utc_now() + demo_clock_offset_s`` and is stored
as an ISO-8601 UTC string ending in ``Z``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def iso_now(offset_seconds: int | float = 0) -> str:
    return iso(utc_now() + timedelta(seconds=offset_seconds))


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def age_seconds(value: str | None, now: datetime) -> float | None:
    dt = parse_iso(value)
    if dt is None:
        return None
    return (now - dt).total_seconds()


def add_seconds(value: str, seconds: float) -> str:
    dt = parse_iso(value)
    if dt is None:
        return iso(utc_now())
    return iso(dt + timedelta(seconds=seconds))
