"""Seat runtime: named long-lived worker with capped exponential restart backoff."""

from __future__ import annotations

import threading
import time
from typing import Any

from ..core.time import iso_now
from ..log import get
from ..settings import Settings
from ..store.db import connect_write

log = get("workers.seat")


class Seat(threading.Thread):
    name: str = "seat"

    def __init__(self, settings: Settings):
        super().__init__(daemon=True, name=self.name)
        self.settings = settings
        self.stop_event = threading.Event()
        self.state = "starting"
        self.restarts = 0
        self.last_error: str | None = None
        self.started_at = iso_now()
        self.last_heartbeat = iso_now()
        self._last_runtime_event = 0.0

    def run(self) -> None:
        backoff = 1.0
        self._record("started")
        while not self.stop_event.is_set():
            try:
                self.state = "ready"
                self.last_error = None
                self._loop()
                break
            except Exception as exc:  # infrastructure failure — restart with backoff
                log.exception("%s crashed", self.name)
                self.state = "restarting"
                self.restarts += 1
                self.last_error = f"{exc.__class__.__name__}: {exc}"
                self._record("crashed", self.last_error)
                if self.stop_event.wait(backoff):
                    break
                backoff = min(backoff * 2, 30.0)
            else:  # pragma: no cover
                break
        self.state = "stopped"
        self._record("stopped")

    def _loop(self) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def heartbeat(self) -> None:
        self.last_heartbeat = iso_now()
        now = time.monotonic()
        if now - self._last_runtime_event >= 10:
            self._last_runtime_event = now
            self._record("heartbeat")

    def _record(self, event: str, detail: str | None = None) -> None:
        try:
            conn = connect_write(self.settings.jobs_db)
            try:
                conn.execute(
                    "INSERT INTO runtime_events(seat, event, at, detail) VALUES (?,?,?,?)",
                    (self.name, event, iso_now(), detail),
                )
            finally:
                conn.close()
        except Exception:
            pass

    def snapshot(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "state": self.state,
            "restarts": self.restarts,
            "lastError": self.last_error,
            "startedAt": self.started_at,
            "lastHeartbeatAt": self.last_heartbeat,
            "alive": self.is_alive(),
        }

    def stop(self) -> None:
        self.stop_event.set()
