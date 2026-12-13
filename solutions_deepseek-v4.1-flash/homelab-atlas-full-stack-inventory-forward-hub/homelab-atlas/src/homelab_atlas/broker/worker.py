"""A dependable single-queue worker with lease renewal."""

from __future__ import annotations

import threading
import time

from ..core.time import now_iso
from ..log import get_logger
from ..store import db
from ..store.migrations import ensure_jobs
from ..settings import Settings
from . import claim, topology
from .command_log import runtime_event

LEASE_SECONDS = 30


class LeaseKeeper:
    def __init__(self, settings: Settings, token: str):
        self.settings = settings
        self.token = token
        self.stop = threading.Event()
        self.lost = False
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> "LeaseKeeper":
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self.stop.wait(LEASE_SECONDS / 2):
            try:
                conn = db.connect_jobs(self.settings.jobs_db)
                try:
                    claim.renew(conn, self.token, LEASE_SECONDS)
                finally:
                    conn.close()
            except Exception:  # noqa: BLE001 - lease loss is handled by ack/requeue
                self.lost = True
                return

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop.set()
        self._thread.join(timeout=2)


class Worker:
    """Claims one message at a time, runs a handler, acks or rejects."""

    def __init__(self, settings: Settings, queue_name: str, handler, seat_name: str):
        self.settings = settings
        self.queue_name = queue_name
        self.handler = handler
        self.seat_name = seat_name
        self.log = get_logger(f"seat.{seat_name}")
        self.stopping = False

    def run_once(self) -> bool:
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            claimed = claim.claim(conn, self.queue_name, lease_seconds=LEASE_SECONDS)
        finally:
            conn.close()
        if claimed is None:
            return False
        token = claimed["claimToken"]
        message = claimed["message"]
        with LeaseKeeper(self.settings, token):
            try:
                self.handler(message)
            except Exception as exc:  # noqa: BLE001 - a bad message must not kill the seat
                self.log.error("handler failed on %s: %s", self.queue_name, type(exc).__name__)
                conn = db.connect_jobs(self.settings.jobs_db)
                try:
                    outcome = claim.reject(conn, token, reason=type(exc).__name__)
                    runtime_event(conn, self.seat_name, "message.rejected", {
                        "queue": self.queue_name, "outcome": outcome,
                        "messageId": message.get("id"),
                    })
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    conn.close()
                return True
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            claim.ack(conn, token)
            runtime_event(conn, self.seat_name, "message.acked", {
                "queue": self.queue_name, "messageId": message.get("id"),
            })
        finally:
            conn.close()
        return True

    def run_forever(self, should_stop) -> None:
        ensure_jobs(self.settings)
        conn = db.connect_jobs(self.settings.jobs_db)
        try:
            topology.ensure_topology(conn)
        finally:
            conn.close()
        self.log.info("seat %s listening on %s", self.seat_name, self.queue_name)
        while not should_stop():
            try:
                if not self.run_once():
                    time.sleep(0.25)
            except Exception as exc:  # noqa: BLE001 - keep the seat alive
                self.log.error("worker loop error: %s", type(exc).__name__)
                time.sleep(1.0)
        self.log.info("seat %s stopped", self.seat_name)
