"""A named worker seat with crash restart and capped backoff."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from homelab_atlas.log import error, info, warn


@dataclass
class SeatInfo:
    name: str
    state: str = "starting"
    restarts: int = 0
    last_error: str | None = None
    started_at: str | None = None
    last_heartbeat: str | None = None

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "state": self.state,
            "restarts": self.restarts,
            "lastError": self.last_error,
            "startedAt": self.started_at,
        }


class SeatRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seats: dict[str, SeatInfo] = {}

    def register(self, name: str) -> SeatInfo:
        with self._lock:
            info_row = SeatInfo(name=name)
            self._seats[name] = info_row
            return info_row

    def update(self, name: str, **fields) -> None:
        with self._lock:
            seat = self._seats.get(name)
            if seat is None:
                return
            for key, value in fields.items():
                setattr(seat, key, value)

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [seat.as_dict() for seat in self._seats.values()]


class Seat:
    def __init__(self, name: str, target: Callable[[], None], registry: SeatRegistry, stop: threading.Event):
        self.name = name
        self.target = target
        self.registry = registry
        self.stop = stop
        self.thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._info = registry.register(name)

    def start(self) -> None:
        self.thread.start()

    def join(self, timeout: float | None = None) -> None:
        self.thread.join(timeout)

    def _run(self) -> None:
        backoff = 1
        while not self.stop.is_set():
            self.registry.update(self.name, state="running", last_error=None)
            started = time.monotonic()
            try:
                self.target()
                self.registry.update(self.name, state="stopped")
                return
            except Exception as exc:  # noqa: BLE001
                message = f"{type(exc).__name__}: {exc}"
                error("seat crashed", seat=self.name, error=message)
                self.registry.update(self.name, state="crashed", last_error=message)
                if self.stop.is_set():
                    return
                # Restart only when the crash was not an immediate graceful stop.
                if time.monotonic() - started > 30:
                    backoff = 1
                self.registry.update(self.name, restarts=self._info.restarts + 1)
                self.registry.update(self.name, state="backoff")
                warn("restarting seat", seat=self.name, backoff_seconds=backoff)
                if self.stop.wait(backoff):
                    return
                backoff = min(30, backoff * 2)
