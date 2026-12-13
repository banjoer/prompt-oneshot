"""Seat process entry point."""

from __future__ import annotations

import signal
import threading

from ..settings import Settings


def run_seat(settings: Settings, name: str) -> int:
    if name == "atlas-ingest":
        from .ingest import IngestSeat

        seat = IngestSeat(settings)
        stop = seat.stop
    elif name == "atlas-apply":
        from .apply import ApplySeat

        apply_seat = ApplySeat(settings)
        seat = apply_seat
        stop = apply_seat.shutdown
    else:
        print(f"unknown seat: {name}")
        return 2

    def _handle(_signum, _frame):
        stop()

    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)
    seat.run()
    return 0
