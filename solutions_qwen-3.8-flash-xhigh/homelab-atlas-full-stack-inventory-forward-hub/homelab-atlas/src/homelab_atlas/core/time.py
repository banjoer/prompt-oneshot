"""UTC time helpers. Every stored/computed timestamp is ISO-8601 ending in Z."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_ms() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_now() -> str:
    return iso(utc_now_ms())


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


def add_seconds(value: str, seconds: float) -> str:
    dt = parse_iso(value)
    if dt is None:
        return value
    return iso(dt + timedelta(seconds=seconds))


def hours_ago(hours: float) -> str:
    return iso(utc_now_ms() - timedelta(hours=hours))


def seconds_ago(seconds: float) -> str:
    return iso(utc_now_ms() - timedelta(seconds=seconds))


def seconds_between(a: str, b: str) -> float:
    da, db = parse_iso(a), parse_iso(b)
    if da is None or db is None:
        return 0.0
    return (db - da).total_seconds()


def max_iso(values: list[str]) -> str | None:
    parsed = [v for v in values if v]
    if not parsed:
        return None
    return max(parsed)
