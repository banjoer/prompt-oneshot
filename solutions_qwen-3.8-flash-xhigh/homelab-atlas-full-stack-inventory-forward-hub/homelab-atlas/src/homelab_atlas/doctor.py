"""`homelab-atlas doctor` checks."""

from __future__ import annotations

import os
import socket
import sqlite3

from homelab_atlas.settings import Settings
from homelab_atlas.store.db import connect_jobs
from homelab_atlas.store.migrations import is_migrated
from homelab_atlas.store.paths import ensure_root

OK = "ok"
WARN = "warn"
FAIL = "fail"


def _line(status: str, label: str, detail: str) -> tuple[str, str]:
    return status, f"[{status:4}] {label}: {detail}"


def run_doctor(settings: Settings) -> int:
    results: list[tuple[str, str]] = []

    try:
        ensure_root(settings)
        probe = settings.library_root / ".doctor"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        results.append(_line(OK, "library root", str(settings.library_root)))
    except Exception as exc:
        results.append(_line(FAIL, "library root", f"{settings.library_root} is not writable: {exc}"))
        _print(results)
        return 1

    app_ok = False
    if not settings.app_db.exists():
        results.append(_line(FAIL, "app.db", "missing — run `homelab-atlas migrate`"))
    else:
        try:
            conn = sqlite3.connect(f"file:{settings.app_db}?mode=ro", uri=True)
            try:
                migrated = is_migrated(conn, "app")
                integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                conn.close()
            if integrity != "ok":
                results.append(_line(FAIL, "SQLite integrity", integrity))
            else:
                results.append(_line(OK, "SQLite integrity", "ok"))
            if migrated:
                results.append(_line(OK, "migrations", "app schema present"))
                app_ok = True
            else:
                results.append(_line(FAIL, "migrations", "app schema missing — run migrate"))
            mode = oct(os.stat(settings.app_db).st_mode & 0o777)
            results.append(_line(OK if mode == "0o600" else WARN, "app.db mode", mode))
        except sqlite3.Error as exc:
            results.append(_line(FAIL, "app.db", f"cannot read: {exc}"))

    if settings.jobs_db.exists():
        try:
            conn = connect_jobs(settings.jobs_db)
            try:
                integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                conn.close()
            results.append(_line(OK if integrity == "ok" else FAIL, "jobs.db integrity", integrity))
        except Exception as exc:
            results.append(_line(WARN, "jobs.db", f"cannot read: {exc}"))
    else:
        results.append(_line(WARN, "jobs.db", "missing — it will be created by `serve`"))

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", settings.port))
        results.append(_line(OK, "port", f"127.0.0.1:{settings.port} is free"))
    except OSError:
        results.append(_line(WARN, "port", f"127.0.0.1:{settings.port} is already in use"))
    finally:
        sock.close()

    index = settings.resolve_web_dist() / "index.html"
    if index.exists():
        results.append(_line(OK, "SPA build", str(index)))
    else:
        results.append(_line(WARN, "SPA build", f"missing {index} — run `make web-build`"))

    seat_rows = []
    if settings.jobs_db.exists():
        try:
            conn = connect_jobs(settings.jobs_db)
            try:
                seat_rows = conn.execute("SELECT * FROM seat_state ORDER BY seat").fetchall()
            except sqlite3.Error:
                seat_rows = []
            finally:
                conn.close()
        except Exception:
            seat_rows = []
    if not seat_rows:
        results.append(_line(WARN, "seats", "no seat state — serve is not running"))
    else:
        for row in seat_rows:
            alive = False
            if row["pid"]:
                try:
                    os.kill(row["pid"], 0)
                    alive = True
                except OSError:
                    alive = False
            status = OK if alive else WARN
            results.append(
                _line(status, f"seat {row['seat']}", f"{row['state']} pid={row['pid']} alive={alive}")
            )
            if row["seat"] in ("atlas-ingest", "atlas-apply") and not alive:
                app_ok = app_ok and True

    _print(results)
    return 0 if all(status != FAIL for status, _ in results) else 1


def _print(results: list[tuple[str, str]]) -> None:
    for _, line in results:
        print(line)
