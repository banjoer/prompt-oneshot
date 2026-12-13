"""Supervisor: acquires the library lock and keeps the API + two seats alive."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .broker.command_log import runtime_event
from .core.time import now_iso
from .log import get_logger
from .settings import Settings
from .store import db
from .store.lock import LibraryLock, LockBusy
from .store.migrations import ensure_jobs
from .store.paths import ensure_root

SEATS = ["api", "atlas-ingest", "atlas-apply"]
MAX_BACKOFF = 30.0


class ChildSeat:
    def __init__(self, name: str, args: list[str], env: dict[str, str]):
        self.name = name
        self.args = args
        self.env = env
        self.process: subprocess.Popen | None = None
        self.restarts = 0
        self.backoff = 1.0
        self.next_start = 0.0
        self.started_monotonic = 0.0
        self.started_at: str | None = None

    def spawn(self) -> None:
        self.process = subprocess.Popen(
            self.args, env=self.env, stdin=subprocess.DEVNULL,
            stdout=None, stderr=None,
        )
        self.started_monotonic = time.monotonic()
        self.started_at = now_iso()
        self.next_start = 0.0

    def poll(self) -> int | None:
        return self.process.poll() if self.process else None

    def stop(self, timeout: float = 5.0) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        try:
            self.process.terminate()
            self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass


def _python_package_root() -> str:
    return str(Path(__file__).resolve().parents[2])


def _build_env(settings: Settings) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = _python_package_root() + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    env["HUB_LIBRARY_ROOT"] = str(settings.library_root)
    env["HUB_HOST"] = settings.host
    env["HUB_PORT"] = str(settings.port)
    env["HUB_WEB_DIST"] = str(settings.web_dist)
    env["HUB_VPS_HOST"] = settings.vps_host
    env["HUB_SSH_USER"] = settings.ssh_user
    if settings.allow_any_bind:
        env["HUB_ALLOW_ANY_BIND"] = "1"
    if settings.admin_password:
        env["HUB_ADMIN_PASSWORD"] = settings.admin_password
    if settings.session_secret:
        env["HUB_SESSION_SECRET"] = settings.session_secret
    return env


def _seat_row(settings: Settings, name: str, *, status: str, pid: int | None,
              restarts: int, started_at: str | None, detail: str | None = None) -> None:
    try:
        conn = db.connect_jobs(settings.jobs_db)
        try:
            conn.execute(
                "INSERT INTO seats (name, pid, status, restarts, started_at, updated_at, detail) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET "
                "pid = excluded.pid, status = excluded.status, restarts = excluded.restarts, "
                "started_at = excluded.started_at, updated_at = excluded.updated_at, "
                "detail = excluded.detail",
                (name, pid, status, restarts, started_at, now_iso(), detail),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - status reporting must never kill the supervisor
        pass


def _runtime(settings: Settings, seat: str, event: str, detail: dict | None = None) -> None:
    try:
        conn = db.connect_jobs(settings.jobs_db)
        try:
            runtime_event(conn, seat, event, detail)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass


def _wait_for_health(settings: Settings, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    url = f"{settings.url}/api/v1/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as response:
                if response.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.25)
    return False


def run_supervisor(settings: Settings) -> int:
    log = get_logger("supervisor")
    lock = LibraryLock(settings.lock_file)
    try:
        lock.acquire()
    except LockBusy as exc:
        print(f"homelab-atlas: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"homelab-atlas: cannot acquire {settings.lock_file}: {exc}", file=sys.stderr)
        return 1

    try:
        ensure_root(settings)
        ensure_jobs(settings)
        env = _build_env(settings)
        common = ["--library-root", str(settings.library_root)]
        seat_args = {
            "api": [
                sys.executable, "-m", "homelab_atlas", "serve-api",
                *common, "--host", settings.host, "--port", str(settings.port),
                "--web-dist", str(settings.web_dist),
            ],
            "atlas-ingest": [
                sys.executable, "-m", "homelab_atlas", "seat",
                "--name", "atlas-ingest", *common,
            ],
            "atlas-apply": [
                sys.executable, "-m", "homelab_atlas", "seat",
                "--name", "atlas-apply", *common,
            ],
        }
        children = {name: ChildSeat(name, seat_args[name], env) for name in SEATS}
        for name in SEATS:
            _seat_row(settings, name, status="starting", pid=None,
                      restarts=0, started_at=None)
        for name in SEATS:
            children[name].spawn()
            _seat_row(settings, name, status="running", pid=children[name].process.pid,
                      restarts=0, started_at=children[name].started_at)
            _runtime(settings, name, "seat.started", {"pid": children[name].process.pid})

        print(f"homelab-atlas → {settings.url}")
        healthy = _wait_for_health(settings, timeout=15.0)
        if healthy:
            print("API healthy. Seats: api, atlas-ingest, atlas-apply.")
        else:
            print("API is still starting (see logs above).")

        stopping = {"flag": False}

        def _signal_handler(signum, _frame):
            stopping["flag"] = True

        signal.signal(signal.SIGINT, _signal_handler)
        signal.signal(signal.SIGTERM, _signal_handler)

        last_heartbeat = 0.0
        while not stopping["flag"]:
            now = time.monotonic()
            for name in SEATS:
                child = children[name]
                code = child.poll()
                if code is None:
                    continue
                if child.next_start == 0.0:
                    ran = now - child.started_monotonic
                    child.restarts += 1
                    if ran > 30:
                        child.backoff = 1.0
                    wait = child.backoff
                    child.backoff = min(child.backoff * 2, MAX_BACKOFF)
                    child.next_start = now + wait
                    log.warning("seat %s exited (%s); restart %d in %.0fs",
                                name, code, child.restarts, wait)
                    _seat_row(settings, name, status="restarting", pid=None,
                              restarts=child.restarts, started_at=child.started_at,
                              detail=f"exit {code}; backoff {wait:.0f}s")
                    _runtime(settings, name, "seat.exited", {
                        "code": code, "restarts": child.restarts, "backoffSeconds": wait,
                    })
                elif now >= child.next_start:
                    child.spawn()
                    _seat_row(settings, name, status="running",
                              pid=child.process.pid, restarts=child.restarts,
                              started_at=child.started_at)
                    _runtime(settings, name, "seat.started", {
                        "pid": child.process.pid, "restarts": child.restarts,
                    })
            if now - last_heartbeat > 5:
                last_heartbeat = now
                for name in SEATS:
                    child = children[name]
                    _seat_row(settings, name,
                              status="running" if child.poll() is None else "restarting",
                              pid=child.process.pid if child.poll() is None else None,
                              restarts=child.restarts, started_at=child.started_at)
            time.sleep(0.5)

        log.info("shutdown requested; stopping seats")
        for name in SEATS:
            children[name].stop()
            _seat_row(settings, name, status="stopped",
                      pid=None, restarts=children[name].restarts,
                      started_at=children[name].started_at)
            _runtime(settings, name, "seat.stopped", None)
        return 0
    finally:
        lock.release()
        print("homelab-atlas stopped.")
