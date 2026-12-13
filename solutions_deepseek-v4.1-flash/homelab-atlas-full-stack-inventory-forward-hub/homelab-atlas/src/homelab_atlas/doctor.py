"""`homelab-atlas doctor` diagnostics."""

from __future__ import annotations

import os
import socket
import sqlite3
import tempfile

from .settings import Settings
from .store import db
from .store.migrations import applied_versions
from .store.paths import LibraryOffline

OK = "[ok]  "
WARN = "[warn]"
FAIL = "[fail]"


def _check(ok: bool, label: str, detail: str, *, warn: bool = False) -> bool:
    prefix = OK if ok else (WARN if warn else FAIL)
    print(f"{prefix} {label}: {detail}")
    return ok or warn


def run_doctor(settings: Settings) -> int:
    failures = 0
    root = settings.library_root
    print("Homelab Atlas doctor")
    print(f"  library root: {root}")
    print(f"  listen:       {settings.url}")
    print("")

    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, prefix=".doctor-", delete=True):
            pass
        _check(True, "library root", "exists and is writable")
    except OSError as exc:
        failures += 1
        _check(False, "library root", f"not writable: {exc}")

    app_ok = settings.app_db.exists()
    if not app_ok:
        failures += 1
        _check(False, "app.db", "missing; run `homelab-atlas migrate`")
    else:
        try:
            conn = db.connect_app_read(settings.app_db)
            try:
                versions = sorted(applied_versions(conn))
                tables = {
                    r[0] for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                required = {"devices", "interfaces", "forwards", "audit", "events"}
                missing = required - tables
                if missing:
                    failures += 1
                    _check(False, "migrations", f"missing tables: {sorted(missing)}")
                else:
                    _check(True, "migrations", f"applied {versions or ['none']}")
            finally:
                conn.close()
        except LibraryOffline as exc:
            failures += 1
            _check(False, "app.db", str(exc))

    for label, path in (("app.db", settings.app_db), ("jobs.db", settings.jobs_db)):
        if not path.exists():
            _check(False, label, "missing", warn=(label == "jobs.db"))
            if label == "app.db":
                failures += 1
            continue
        try:
            conn = db.connect_jobs(path) if label == "jobs.db" else db.connect_app_read(path)
            try:
                result = conn.execute("PRAGMA integrity_check").fetchone()
                value = result[0] if result else "unknown"
            finally:
                conn.close()
            if value == "ok":
                _check(True, f"integrity {label}", "ok")
            else:
                failures += 1
                _check(False, f"integrity {label}", value)
        except (sqlite3.DatabaseError, LibraryOffline) as exc:
            failures += 1
            _check(False, f"integrity {label}", str(exc))

    mode = oct(settings.app_db.stat().st_mode & 0o777) if settings.app_db.exists() else "n/a"
    _check(mode in ("0o600", "n/a"), "app.db mode", mode,
           warn=(mode != "0o600" and mode != "n/a"))

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((settings.host, settings.port))
        _check(True, "port", f"{settings.port} is available")
    except OSError as exc:
        _check(False, "port", f"{settings.port} is in use or unavailable ({exc.strerror})",
               warn=exc.errno == 98)
    finally:
        sock.close()

    index = settings.web_dist / "index.html"
    assets = settings.web_dist / "assets"
    if index.is_file() and assets.is_dir():
        _check(True, "SPA build", f"found at {settings.web_dist}")
    else:
        failures += 1
        _check(False, "SPA build", f"missing at {settings.web_dist}; run `make web-build`")

    seats: list[sqlite3.Row] = []
    if settings.jobs_db.exists():
        try:
            conn = db.connect_jobs(settings.jobs_db)
            try:
                seats = conn.execute("SELECT * FROM seats").fetchall()
            finally:
                conn.close()
        except sqlite3.DatabaseError:
            seats = []
    if not seats:
        _check(False, "seat health", "no supervisor state (start `make demo` or `make serve`)",
               warn=True)
    else:
        bad = [s["name"] for s in seats if s["status"] != "running"]
        if bad:
            _check(False, "seat health", f"not running: {', '.join(bad)}", warn=True)
        else:
            _check(True, "seat health", ", ".join(sorted(s["name"] for s in seats)))

    print("")
    if failures:
        print(f"doctor found {failures} problem(s)")
        return 1
    print("doctor: all critical checks passed")
    return 0
