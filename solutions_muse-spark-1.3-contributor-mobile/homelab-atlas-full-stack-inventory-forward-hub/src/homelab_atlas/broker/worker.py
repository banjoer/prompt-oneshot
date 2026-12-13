"""Worker loop for one seat.

Claims from a set of queues, renews the lease at half its duration on a
separate connection, and acks/requeues based on the handler outcome.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable

from homelab_atlas.broker import claim as claim_mod
from homelab_atlas.broker.claim import Claim
from homelab_atlas.log import error, info, warn

Handler = Callable[[Claim, sqlite3.Connection], None]
IdleHook = Callable[[], None]


class BrokerWorker:
    def __init__(
        self,
        name: str,
        jobs_path: Path,
        queues: list[str],
        handler: Handler,
        stop_event: threading.Event,
        *,
        on_idle: IdleHook | None = None,
        poll_seconds: float = 0.25,
    ):
        self.name = name
        self.jobs_path = Path(jobs_path)
        self.queues = queues
        self.handler = handler
        self.stop_event = stop_event
        self.on_idle = on_idle
        self.poll_seconds = poll_seconds

    def _heartbeat(self, conn: sqlite3.Connection, token: str, seconds: int) -> None:
        interval = max(1.0, seconds / 2.0)
        while not self.stop_event.wait(interval):
            try:
                if not claim_mod.renew(conn, token, seconds):
                    return
            except sqlite3.Error:
                return

    def run(self) -> None:
        conn = sqlite3.connect(
            f"file:{self.jobs_path}?mode=rwc", uri=True, timeout=15.0, check_same_thread=False
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("PRAGMA journal_mode=WAL")
        info("seat online", seat=self.name)
        last_expiry = 0.0
        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                if now - last_expiry > 10:
                    try:
                        released = claim_mod.release_expired(conn)
                        if released:
                            warn("released expired leases", seat=self.name, count=released)
                    except sqlite3.Error as exc:
                        error("lease expiry sweep failed", seat=self.name, error=str(exc))
                    last_expiry = now
                if self.on_idle:
                    try:
                        self.on_idle()
                    except Exception as exc:  # noqa: BLE001
                        error("idle hook failed", seat=self.name, error=str(exc))
                claimed = None
                for queue in self.queues:
                    if self.stop_event.is_set():
                        break
                    try:
                        claimed = claim_mod.claim(conn, queue)
                    except sqlite3.Error as exc:
                        error("claim failed", seat=self.name, queue=queue, error=str(exc))
                        claimed = None
                    if claimed:
                        break
                if claimed is None:
                    self.stop_event.wait(self.poll_seconds)
                    continue
                self._process(conn, claimed)
        finally:
            conn.close()
            info("seat stopped", seat=self.name)

    def _process(self, conn: sqlite3.Connection, job: Claim) -> None:
        hb_conn = sqlite3.connect(
            f"file:{self.jobs_path}?mode=rwc", uri=True, timeout=15.0, check_same_thread=False
        )
        hb_conn.row_factory = sqlite3.Row
        hb_conn.execute("PRAGMA busy_timeout=8000")
        heartbeat = threading.Thread(
            target=self._heartbeat,
            args=(hb_conn, job.claim_token, job.lease_seconds),
            daemon=True,
            name=f"{self.name}-heartbeat",
        )
        heartbeat.start()
        try:
            self.handler(job, conn)
        except Exception as exc:  # noqa: BLE001
            error(
                "handler failed",
                seat=self.name,
                queue=job.queue_name,
                message=job.message_id,
                error=str(exc),
            )
            try:
                claim_mod.requeue(conn, job.claim_token, delay_seconds=2)
            except sqlite3.Error:
                pass
        else:
            try:
                claim_mod.ack(conn, job.claim_token)
            except sqlite3.Error as exc:
                error("ack failed", seat=self.name, error=str(exc))
        finally:
            heartbeat.join(timeout=2.0)
            hb_conn.close()
