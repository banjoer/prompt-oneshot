"""UTC time helpers. Every stored time is ISO-8601 UTC and ends in Z."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(value: datetime) -> str:
    value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


def iso_now(offset_seconds: int = 0) -> str:
    return to_iso(utc_now() + timedelta(seconds=offset_seconds))


def parse_iso(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def seconds_ago(seconds: float, offset_seconds: int = 0) -> str:
    return to_iso(utc_now() + timedelta(seconds=offset_seconds - seconds))


def age_seconds(iso_value: str | None, offset_seconds: int = 0) -> float | None:
    if not iso_value:
        return None
    try:
        return (utc_now() + timedelta(seconds=offset_seconds) - parse_iso(iso_value)).total_seconds()
    except (ValueError, TypeError):
        return None


def add_seconds(iso_value: str, seconds: float) -> str:
    return to_iso(parse_iso(iso_value) + timedelta(seconds=seconds))


def human_age(seconds: float | None) -> str:
    if seconds is None:
        return "never"
    seconds = max(0.0, seconds)
    if seconds < 60:
        return f"{int(seconds)}s ago"
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h ago"
    return f"{int(seconds // 86400)}d ago"
