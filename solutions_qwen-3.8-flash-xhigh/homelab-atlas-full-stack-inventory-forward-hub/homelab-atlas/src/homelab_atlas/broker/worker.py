"""Generic durable consumer: claim, renew at half the lease, ack/reject."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

from homelab_atlas.broker.claim import Claim, ack, claim, purge_expired_leases, reject, renew
from homelab_atlas.log import get_logger
from homelab_atlas.store.db import connect_jobs

log = get_logger("broker.worker")


class Consumer:
    def __init__(
        self,
        jobs_path: Path,
        queues: list[str],
        handler: Callable[[Claim], None],
        stop_event: threading.Event,
        *,
        name: str = "consumer",
        lease_seconds: int = 60,
        on_idle: Callable[[], None] | None = None,
        on_dead: Callable[[Claim, str], None] | None = None,
        idle_interval: float = 0.25,
    ):
        self.jobs_path = jobs_path
        self.queues = queues
        self.handler = handler
        self.stop_event = stop_event
        self.name = name
        self.lease_seconds = lease_seconds
        self.on_idle = on_idle
        self.on_dead = on_dead
        self.idle_interval = idle_interval

    def _renew_loop(self, claim_obj: Claim, done: threading.Event) -> None:
        conn = connect_jobs(self.jobs_path)
        try:
            while not done.wait(max(1.0, self.lease_seconds / 2)):
                try:
                    if not renew(conn, claim_obj, self.lease_seconds):
                        return
                except Exception:  # a failed renewal must not kill the worker
                    return
        finally:
            conn.close()

    def run(self) -> None:
        conn = connect_jobs(self.jobs_path)
        try:
            purge_expired_leases(conn)
            while not self.stop_event.is_set():
                worked = False
                for queue_name in self.queues:
                    if self.stop_event.is_set():
                        break
                    claim_obj = claim(conn, queue_name, self.lease_seconds)
                    if claim_obj is None:
                        continue
                    worked = True
                    done = threading.Event()
                    renewer = threading.Thread(
                        target=self._renew_loop,
                        args=(claim_obj, done),
                        daemon=True,
                        name=f"{self.name}-renew",
                    )
                    renewer.start()
                    try:
                        self.handler(claim_obj)
                    except Exception as exc:  # requeue or dead-letter
                        log.warning(
                            "%s failed message %s on %s: %s",
                            self.name,
                            claim_obj.message_id,
                            queue_name,
                            type(exc).__name__,
                        )
                        outcome = reject(conn, claim_obj, reason=str(exc))
                        if outcome == "dead" and self.on_dead is not None:
                            try:
                                self.on_dead(claim_obj, str(exc))
                            except Exception:
                                log.exception("%s on_dead handler failed", self.name)
                    else:
                        ack(conn, claim_obj)
                    finally:
                        done.set()
                        renewer.join(timeout=2.0)
                if self.on_idle is not None:
                    try:
                        self.on_idle()
                    except Exception:
                        log.exception("%s on_idle failed", self.name)
                if not worked:
                    self.stop_event.wait(self.idle_interval)
        finally:
            conn.close()
