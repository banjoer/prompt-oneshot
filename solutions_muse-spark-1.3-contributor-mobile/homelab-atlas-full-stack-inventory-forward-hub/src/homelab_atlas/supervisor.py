"""Supervisor: exclusive lock, API listener, and two named worker seats."""

from __future__ import annotations

import os
import socket
import threading
import time

import uvicorn

from homelab_atlas.broker.topology import ensure_topology
from homelab_atlas.log import error, info, warn
from homelab_atlas.settings import Settings
from homelab_atlas.store.db import connect_jobs
from homelab_atlas.store.lock import LibraryLock
from homelab_atlas.store.migrations import migrate_jobs
from homelab_atlas.store.paths import Paths
from homelab_atlas.workers.apply import ApplySeat
from homelab_atlas.workers.ingest import IngestSeat
from homelab_atlas.workers.seat import Seat, SeatRegistry


class PortBusy(RuntimeError):
    pass


def _port_available(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


class Supervisor:
    def __init__(self, settings: Settings, paths: Paths):
        self.settings = settings
        self.paths = paths
        self.stop = threading.Event()
        self.registry = SeatRegistry()
        self.lock = LibraryLock(paths.lock_file)
        self.seats: list[Seat] = []
        self.heartbeat_thread: threading.Thread | None = None

    def _heartbeat(self) -> None:
        conn = connect_jobs(self.paths.jobs_db)
        try:
            while not self.stop.wait(5):
                at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                for seat in self.registry.snapshot():
                    conn.execute(
                        "INSERT INTO runtime_events(seat, event, at, detail) VALUES (?, 'heartbeat', ?, ?)",
                        (seat["name"], at, seat["state"]),
                    )
                conn.commit()
        except Exception as exc:  # noqa: BLE001
            error("heartbeat loop stopped", error=str(exc))
        finally:
            conn.close()

    def _record(self, seat: str, event: str, detail: str = "") -> None:
        try:
            conn = connect_jobs(self.paths.jobs_db)
            try:
                at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                conn.execute(
                    "INSERT INTO runtime_events(seat, event, at, detail) VALUES (?, ?, ?, ?)",
                    (seat, event, at, detail),
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:  # noqa: BLE001
            pass

    def serve(self) -> int:
        from homelab_atlas.api.app import create_app

        container_bind = os.environ.get("HUB_ALLOW_CONTAINER_BIND") == "1"
        if self.settings.host not in {"127.0.0.1", "localhost", "::1"} and not (
            container_bind and self.settings.host == "0.0.0.0"
        ):
            raise RuntimeError(
                "refusing to bind a public interface; Homelab Atlas only listens on loopback "
                "(use --host 127.0.0.1). Containers may set HUB_ALLOW_CONTAINER_BIND=1 with "
                "HUB_HOST=0.0.0.0 while publishing only 127.0.0.1 on the host."
            )
        if not self.paths.app_db.exists():
            raise RuntimeError(
                f"app.db is missing at {self.paths.app_db}; run `homelab-atlas migrate` and `seed` first"
            )
        self.lock.acquire()
        try:
            migrate_jobs(self.paths)
            jobs = connect_jobs(self.paths.jobs_db)
            try:
                ensure_topology(jobs)
            finally:
                jobs.close()
            if not _port_available(self.settings.host, self.settings.port):
                raise PortBusy(
                    f"{self.settings.host}:{self.settings.port} is already in use by another process"
                )

            ingest = IngestSeat(self.paths, self.stop)
            apply = ApplySeat(self.paths, self.stop)
            self.seats = [
                Seat("atlas-ingest", ingest.run, self.registry, self.stop),
                Seat("atlas-apply", apply.run, self.registry, self.stop),
            ]
            for seat in self.seats:
                seat.start()
                self._record(seat.name, "started")
            self.heartbeat_thread = threading.Thread(
                target=self._heartbeat, name="atlas-heartbeat", daemon=True
            )
            self.heartbeat_thread.start()

            app = create_app(self.settings, self.paths, self.registry)
            config = uvicorn.Config(
                app,
                host=self.settings.host,
                port=self.settings.port,
                log_level="warning",
                access_log=False,
                timeout_graceful_shutdown=5,
            )
            server = uvicorn.Server(config)
            info(
                "supervisor ready",
                url=f"http://{self.settings.host}:{self.settings.port}",
                library=str(self.paths.root),
            )
            try:
                server.run()
            except KeyboardInterrupt:
                pass
            return 0
        finally:
            self.stop.set()
            for seat in self.seats:
                self._record(seat.name, "stopped")
                seat.join(timeout=4.0)
            if self.heartbeat_thread and self.heartbeat_thread.is_alive():
                self.heartbeat_thread.join(timeout=2.0)
            self.lock.release()
            warn("supervisor stopped")


def serve(settings: Settings, paths: Paths) -> int:
    return Supervisor(settings, paths).serve()
