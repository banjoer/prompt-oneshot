"""`doctor` diagnostics for the local library and runtime seats."""

from __future__ import annotations

import os
import socket
import sqlite3
from dataclasses import dataclass

from .core.time import iso_now, parse_iso
from .settings import Settings
from .store.db import connect_write
from .store.lock import is_locked
from .store.migrations import app_migrated, jobs_migrated


@dataclass
class Check:
    name: str
    status: str  # ok | warn | fail
    detail: str


def _check_library(settings: Settings) -> Check:
    root = settings.library_root
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".doctor-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        return Check("library root", "fail", f"{root} is not writable ({exc.strerror})")
    return Check("library root", "ok", str(root))


def _check_migrations(settings: Settings) -> list[Check]:
    checks = []
    checks.append(
        Check(
            "migrations (app.db)",
            "ok" if app_migrated(settings) else "fail",
            "schema present" if app_migrated(settings) else "run `homelab-atlas migrate`",
        )
    )
    checks.append(
        Check(
            "migrations (jobs.db)",
            "ok" if jobs_migrated(settings) else "fail",
            "schema present" if jobs_migrated(settings) else "run `homelab-atlas migrate`",
        )
    )
    return checks


def _check_integrity(settings: Settings) -> list[Check]:
    checks = []
    for label, path in (("app.db", settings.app_db), ("jobs.db", settings.jobs_db)):
        if not path.exists():
            checks.append(Check(f"sqlite integrity ({label})", "fail", "file is missing"))
            continue
        try:
            conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                row = conn.execute("PRAGMA integrity_check").fetchone()
            finally:
                conn.close()
            status = "ok" if row and row[0] == "ok" else "fail"
            checks.append(Check(f"sqlite integrity ({label})", status, str(row[0] if row else "unknown")))
        except sqlite3.Error as exc:
            checks.append(Check(f"sqlite integrity ({label})", "fail", str(exc)))
    if settings.app_db.exists():
        mode = oct(os.stat(settings.app_db).st_mode & 0o777)
        checks.append(
            Check(
                "app.db mode",
                "ok" if mode == "0o600" else "warn",
                f"{mode} (expected 0o600)",
            )
        )
    return checks


def _check_port(settings: Settings) -> Check:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((settings.host, settings.port))
        return Check("port availability", "ok", f"{settings.host}:{settings.port} is free")
    except OSError as exc:
        return Check(
            "port availability",
            "fail",
            f"{settings.host}:{settings.port} is in use ({exc.strerror})",
        )
    finally:
        sock.close()


def _check_spa(settings: Settings) -> Check:
    index = settings.web_dist / "index.html"
    if index.exists():
        return Check("SPA build", "ok", str(settings.web_dist))
    return Check("SPA build", "fail", f"missing {index}; run `make web-build`")


def _check_seats(settings: Settings) -> list[Check]:
    checks: list[Check] = []
    running = is_locked(settings.lock_path)
    try:
        conn = connect_write(settings.jobs_db)
    except Exception as exc:
        return [Check("seat health", "warn", f"jobs.db unavailable ({exc})")]
    try:
        rows = conn.execute(
            "SELECT * FROM runtime_events WHERE id IN "
            "(SELECT MAX(id) FROM runtime_events GROUP BY seat)"
        ).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        conn.close()
    if not rows:
        checks.append(Check("seat health", "warn", "no seat runtime events yet"))
        return checks
    now = parse_iso(iso_now())
    for row in rows:
        age = (now - parse_iso(row["at"])).total_seconds()
        healthy = row["event"] in ("heartbeat", "started") and age < 60
        if healthy:
            checks.append(Check(f"seat {row['seat']}", "ok", f"heartbeat {int(age)}s ago"))
        elif running:
            checks.append(
                Check(f"seat {row['seat']}", "fail", f"last event {row['event']} {int(age)}s ago")
            )
        else:
            checks.append(
                Check(f"seat {row['seat']}", "warn", f"supervisor not running (last {row['event']})")
            )
    return checks


def run(settings: Settings) -> tuple[list[Check], bool]:
    checks: list[Check] = [_check_library(settings)]
    checks.extend(_check_migrations(settings))
    checks.extend(_check_integrity(settings))
    checks.append(_check_port(settings))
    checks.append(_check_spa(settings))
    checks.extend(_check_seats(settings))
    ok = all(item.status != "fail" for item in checks)
    return checks, ok
