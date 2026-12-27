"""UTC runtime clock with an optional deterministic override file."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os

FMT = "%Y-%m-%dT%H:%M:%SZ"


class Clock:
    """Returns UTC RFC-3339 second timestamps.

    ``SWITCHYARD_CLOCK_FILE`` contains one RFC-3339 timestamp (or an integer
    epoch) and is re-read on every call so an external test/demo driver can
    advance simulated time between ticks.
    """

    def __init__(self, env: dict | None = None):
        self.env = os.environ if env is None else env

    def now_dt(self) -> datetime:
        path = self.env.get("SWITCHYARD_CLOCK_FILE")
        if path:
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    raw = fh.read().strip()
            except OSError:
                raw = ""
            if raw:
                if raw.isdigit():
                    return datetime.fromtimestamp(int(raw), tz=timezone.utc)
                try:
                    return parse_ts(raw)
                except ValueError:
                    pass
        return datetime.now(timezone.utc).replace(microsecond=0)

    def now(self) -> str:
        return format_ts(self.now_dt())

    def after(self, seconds: int) -> str:
        return format_ts(self.now_dt() + timedelta(seconds=int(seconds)))


def parse_ts(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0)


def format_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime(FMT)


def now_str(env: dict | None = None) -> str:
    return Clock(env).now()


def after_str(seconds: int, env: dict | None = None) -> str:
    return Clock(env).after(seconds)
