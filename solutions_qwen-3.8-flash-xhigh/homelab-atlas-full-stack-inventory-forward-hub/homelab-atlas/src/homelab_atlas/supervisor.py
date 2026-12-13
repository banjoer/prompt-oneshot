"""Supervisor: one lock, an API child, and two named worker seats."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

from homelab_atlas.broker.topology import ensure_topology
from homelab_atlas.core.time import iso_now
from homelab_atlas.log import get_logger
from homelab_atlas.settings import Settings
from homelab_atlas.store.db import connect_jobs, connect_app_ro
from homelab_atlas.store.lock import LibraryLock, LockBusy
from homelab_atlas.store.migrations import apply_migrations, is_migrated
from homelab_atlas.store.paths import ensure_root

log = get_logger("supervisor")

SEATS = ("atlas-ingest", "atlas-apply")


class StartupProblem(RuntimeError):
    pass


@dataclass
class Child:
    name: str
    args: list[str]
    backoff_step: int = 0
    restarts: int = 0
    next_start: float = 0.0
    process: subprocess.Popen | None = None
    stopping: bool = False
    extra: dict = field(default_factory=dict)


def _record(jobs_conn, seat: str, event: str, detail: str | None = None) -> None:
    jobs_conn.execute(
        "INSERT INTO runtime_events(seat, event, at, detail) VALUES(?, ?, ?, ?)",
        (seat, event, iso_now(), detail),
    )


def _set_state(jobs_conn, seat: str, state: str, pid: int | None, detail: str | None = None,
               restarts: int | None = None) -> None:
    now = iso_now()
    row = jobs_conn.execute("SELECT seat FROM seat_state WHERE seat = ?", (seat,)).fetchone()
    if row is None:
        jobs_conn.execute(
            "INSERT INTO seat_state(seat, state, pid, since, restarts, detail, heartbeat_at)"
            " VALUES(?, ?, ?, ?, ?, ?, ?)",
            (seat, state, pid, now, restarts or 0, detail, now if state == "running" else None),
        )
    else:
        jobs_conn.execute(
            "UPDATE seat_state SET state = ?, pid = ?, since = ?, restarts = COALESCE(?, restarts),"
            " detail = ?, heartbeat_at = CASE WHEN ? = 'running' THEN ? ELSE heartbeat_at END"
            " WHERE seat = ?",
            (state, pid, now, restarts, detail, state, now, seat),
        )


class Supervisor:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.lock = LibraryLock(settings.lock_path)
        self.stop_event = threading.Event()
        self.children: dict[str, Child] = {}
        self._signalled = False

    def _preflight(self) -> None:
        if not self.settings.app_db.exists():
            raise StartupProblem(
                "library_offline: app.db is missing. Run `homelab-atlas migrate` (or `make demo`) first."
            )
        try:
            conn = connect_app_ro(self.settings.app_db)
            try:
                migrated = is_migrated(conn, "app")
            finally:
                conn.close()
        except Exception as exc:
            raise StartupProblem(
                f"library_offline: app.db cannot be read ({exc}). Run `homelab-atlas migrate`."
            ) from exc
        if not migrated:
            raise StartupProblem(
                "library_offline: app.db has no schema. Run `homelab-atlas migrate` (or `make demo`)."
            )
        jobs = connect_jobs(self.settings.jobs_db)
        try:
            apply_migrations(jobs, "jobs")
            ensure_topology(jobs)
            for seat in ("api",) + SEATS:
                _set_state(jobs, seat, "stopped", None, "supervisor starting", 0)
        finally:
            jobs.close()

    def _spawn(self, child: Child, jobs_conn) -> None:
        env = dict(os.environ)
        argv = [sys.executable, "-m", "homelab_atlas", *child.args]
        try:
            child.process = subprocess.Popen(
                argv,
                env=env,
                stdout=None,
                stderr=None,
                start_new_session=False,
            )
        except OSError as exc:
            _record(jobs_conn, child.name, "spawn_failed", str(exc))
            child.next_start = time.monotonic() + 5
            return
        child.restarts = 0 if child.backoff_step == 0 else child.restarts
        _record(jobs_conn, child.name, "started", f"pid {child.process.pid}")
        if child.name in SEATS:
            _set_state(jobs_conn, child.name, "running", child.process.pid, "started", child.restarts)
        else:
            _set_state(jobs_conn, child.name, "running", child.process.pid, "started", child.restarts)
        log.info("started %s (pid %s)", child.name, child.process.pid)

    def _children(self) -> list[Child]:
        s = self.settings
        return [
            Child("api", ["_api", "--library-root", str(s.library_root), "--host", s.host,
                          "--port", str(s.port), "--web-dist", str(s.web_dist)]),
            Child(SEATS[0], ["_seat", "ingest", "--library-root", str(s.library_root)]),
            Child(SEATS[1], ["_seat", "apply", "--library-root", str(s.library_root)]),
        ]

    def run(self) -> int:
        ensure_root(self.settings)
        try:
            self.lock.acquire()
        except LockBusy as exc:
            print(
                "homelab-atlas: another supervisor already owns this library root.\n"
                f"  {exc}\n"
                "  Stop the other `make serve` / `homelab-atlas serve` before starting a second one.",
                file=sys.stderr,
            )
            return 3
        try:
            self._preflight()
        except StartupProblem as exc:
            self.lock.release()
            print(f"homelab-atlas: {exc}", file=sys.stderr)
            return 4

        jobs_conn = connect_jobs(self.settings.jobs_db)
        try:
            self.children = {child.name: child for child in self._children()}
            for child in self.children.values():
                self._spawn(child, jobs_conn)

            def _stop(signum, frame):
                self.stop_event.set()

            signal.signal(signal.SIGTERM, _stop)
            signal.signal(signal.SIGINT, _stop)
            print(
                f"Homelab Atlas listening on http://{self.settings.host}:{self.settings.port}"
                f"  (library {self.settings.library_root})",
                flush=True,
            )

            while not self.stop_event.is_set():
                now = time.monotonic()
                for child in self.children.values():
                    proc = child.process
                    if proc is not None:
                        code = proc.poll()
                        if code is not None:
                            child.process = None
                            if self.stop_event.is_set():
                                continue
                            child.restarts += 1
                            delay = min(30.0, float(2 ** min(child.backoff_step, 5)))
                            child.backoff_step += 1
                            child.next_start = now + delay
                            _record(jobs_conn, child.name, "crashed", f"exit {code}")
                            _set_state(
                                jobs_conn,
                                child.name,
                                "restarting",
                                None,
                                f"exited with {code}; retry in {int(delay)}s",
                                child.restarts,
                            )
                            log.warning("%s exited with %s; restarting in %ss", child.name, code, int(delay))
                    if child.process is None and now >= child.next_start and not self.stop_event.is_set():
                        self._spawn(child, jobs_conn)
                self.stop_event.wait(0.5)
        finally:
            self._shutdown(jobs_conn)
            jobs_conn.close()
            self.lock.release()
        return 0

    def _shutdown(self, jobs_conn) -> None:
        log.info("graceful shutdown requested")
        for child in self.children.values():
            if child.process is not None and child.process.poll() is None:
                _record(jobs_conn, child.name, "stopping")
                if child.name in SEATS:
                    _set_state(jobs_conn, child.name, "stopping", child.process.pid, "graceful shutdown")
                try:
                    child.process.terminate()
                except OSError:
                    pass
        deadline = time.monotonic() + 10.0
        for child in self.children.values():
            proc = child.process
            if proc is None:
                continue
            remaining = max(0.1, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    pass
        for child in self.children.values():
            if child.name in SEATS:
                _set_state(jobs_conn, child.name, "stopped", None, "supervisor shutdown")
            else:
                _set_state(jobs_conn, child.name, "stopped", None, "supervisor shutdown")
            _record(jobs_conn, child.name, "stopped")
        _record(jobs_conn, "supervisor", "stopped", "graceful")
        log.info("shutdown complete")


def run_supervisor(settings: Settings) -> int:
    return Supervisor(settings).run()
