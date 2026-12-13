"""atlas-ingest seat: consumes scan/agent observations and publishes apply work."""

from __future__ import annotations

import time

from ..broker.topology import QUEUE_AGENT, QUEUE_SCAN
from ..broker.worker import process_one
from ..pipeline.agent import ingest_agent
from ..pipeline.scan import ingest_scan
from ..settings import Settings
from .seat import Seat

BATCH = 8


class IngestSeat(Seat):
    name = "atlas-ingest"

    def _loop(self) -> None:
        while not self.stop_event.is_set():
            did_work = False
            for queue, handler in ((QUEUE_SCAN, ingest_scan), (QUEUE_AGENT, ingest_agent)):
                for _ in range(BATCH):
                    if self.stop_event.is_set():
                        return
                    if not process_one(
                        self.settings.jobs_db,
                        queue,
                        lambda payload, claim, handler=handler: handler(self.settings, payload, claim),
                    ):
                        break
                    did_work = True
            self.heartbeat()
            if not did_work:
                self.stop_event.wait(0.25)


def build(settings: Settings) -> IngestSeat:
    return IngestSeat(settings)
