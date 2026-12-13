"""atlas-apply seat: single writer of app.db, presence tick, apply/verify/commands."""

from __future__ import annotations

import time

from ..broker import claim as claim_mod
from ..broker.topology import QUEUE_APPLY, QUEUE_COMMAND, QUEUE_VERIFY
from ..broker.worker import process_one
from ..core.presence import recompute
from ..core.time import iso_now
from ..log import get
from ..pipeline.apply import apply_normalized
from ..pipeline.commands import handle_command
from ..pipeline.verify import verify_forward
from ..settings import Settings
from ..store.db import connect_write
from ..store.repository import clock_offset, get_setting
from .seat import Seat

log = get("workers.apply")
PRESENCE_INTERVAL_S = 15.0
MAINTENANCE_INTERVAL_S = 5.0
BATCH = 10


class ApplySeat(Seat):
    name = "atlas-apply"

    def __init__(self, settings: Settings):
        super().__init__(settings)
        self._last_presence = 0.0
        self._last_maintenance = 0.0

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            did_work = False
            for queue, handler in (
                (QUEUE_APPLY, lambda payload, claim: apply_normalized(self.settings, payload, claim)),
                (QUEUE_VERIFY, lambda payload, claim: verify_forward(self.settings, payload, claim)),
                (QUEUE_COMMAND, lambda payload, claim: handle_command(self.settings, payload, claim)),
            ):
                for _ in range(BATCH):
                    if self.stop_event.is_set():
                        return
                    if not process_one(self.settings.jobs_db, queue, handler):
                        break
                    did_work = True

            now = time.monotonic()
            if now - self._last_maintenance >= MAINTENANCE_INTERVAL_S:
                self._last_maintenance = now
                try:
                    conn = connect_write(self.settings.jobs_db)
                    try:
                        claim_mod.release_expired(conn)
                    finally:
                        conn.close()
                except Exception as exc:  # pragma: no cover
                    log.warning("lease maintenance failed: %s", exc.__class__.__name__)
            if now - self._last_presence >= PRESENCE_INTERVAL_S:
                self._last_presence = now
                self.presence_tick()
            self.heartbeat()
            if not did_work:
                self.stop_event.wait(0.25)

    def presence_tick(self) -> None:
        if not self.settings.app_db.exists():
            return
        try:
            conn = connect_write(self.settings.app_db)
            try:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    now = iso_now(clock_offset(conn))
                    raw = get_setting(conn, "online_threshold_s", "300")
                    try:
                        threshold = int(raw or 300)
                    except (TypeError, ValueError):
                        threshold = 300
                    transitions = recompute(conn, now, threshold)
                    conn.execute("COMMIT")
                except Exception:
                    conn.execute("ROLLBACK")
                    raise
            finally:
                conn.close()
        except Exception as exc:
            log.warning("presence tick skipped: %s", exc.__class__.__name__)
            return
        if transitions:
            log.info("presence transitions: %s", len(transitions))


def build(settings: Settings) -> ApplySeat:
    return ApplySeat(settings)
