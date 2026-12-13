"""atlas-ingest entry point (re-exported for the documented module tree)."""

from homelab_atlas.workers.seat import IngestSeat, run_seat

__all__ = ["IngestSeat", "run_seat"]
