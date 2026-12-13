"""Process supervisor: exclusive lock, API thread, two named worker seats."""

from __future__ import annotations

import threading
import time
from typing import Any

import uvicorn

from .api.app import create_app
from .broker.topology import ensure_topology
from .log import get
from .settings import Settings
from .store.db import connect_write
from .store.lock import AlreadyRunning, LibraryLock
from .store.migrations import app_migrated, jobs_migrated
from .workers.apply import build as build_apply
from .workers.ingest import build as build_ingest

log = get("supervisor")


class SupervisorError(RuntimeError):
    pass


class Supervisor:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.lock = LibraryLock(settings.lock_path)
        self.seats: list = []
        self.server: uvicorn.Server | None = None
        self.api_thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self._started = False

    def prepare(self) -> None:
        if not jobs_migrated(self.settings):
            # jobs.db is disposable; rebuild it rather than refusing to start.
            from .store.migrations import migrate_jobs

            migrate_jobs(self.settings)
            log.info("jobs.db was missing; migrations recreated it")
        conn = connect_write(self.settings.jobs_db)
        try:
            ensure_topology(conn)
        finally:
            conn.close()
        if not app_migrated(self.settings):
            log.warning(
                "app.db is missing or not migrated; the API will return library_offline "
                "until `homelab-atlas migrate` runs"
            )

    def start(self) -> None:
        try:
            self.lock.acquire()
        except AlreadyRunning as exc:
            raise SupervisorError(str(exc))
        try:
            self.prepare()
            app = create_app(self.settings, self)
            config = uvicorn.Config(
                app,
                host=self.settings.host,
                port=self.settings.port,
                log_level="warning",
                access_log=False,
                lifespan="off",
                server_header=False,
                date_header=False,
            )
            self.server = uvicorn.Server(config)
            self.api_thread = threading.Thread(
                target=self.server.run, name="atlas-api", daemon=True
            )
            self.api_thread.start()
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if self.server.started:
                    break
                if not self.api_thread.is_alive():
                    raise SupervisorError(
                        f"The API could not bind {self.settings.host}:{self.settings.port}. "
                        "Stop the process using that port and retry."
                    )
                time.sleep(0.05)
            if not self.server.started:
                raise SupervisorError("Timed out waiting for the API to start.")
            self.seats = [build_ingest(self.settings), build_apply(self.settings)]
            for seat in self.seats:
                seat.start()
            self._started = True
            log.info("supervisor ready on %s:%s", self.settings.host, self.settings.port)
        except Exception:
            self.stop()
            raise

    def run_forever(self) -> None:
        while not self.stop_event.is_set():
            if self.api_thread is not None and not self.api_thread.is_alive():
                log.error("API thread exited; stopping supervisor")
                break
            time.sleep(0.25)
        self.stop()

    def seat_snapshots(self) -> list[dict[str, Any]]:
        return [seat.snapshot() for seat in self.seats]

    def stop(self) -> None:
        if self.stop_event.is_set():
            return
        self.stop_event.set()
        for seat in self.seats:
            seat.stop()
        for seat in self.seats:
            seat.join(timeout=5)
        if self.server is not None:
            self.server.should_exit = True
        if self.api_thread is not None:
            self.api_thread.join(timeout=10)
        if self._started:
            log.info("supervisor stopped")
        self._started = False
        self.lock.release()
