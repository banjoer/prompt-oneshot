"""`homelab-atlas doctor` diagnostics."""

from __future__ import annotations

import socket
from pathlib import Path

from homelab_atlas.settings import Settings
from homelab_atlas.store.db import integrity_ok
from homelab_atlas.store.migrations import applied_versions
from homelab_atlas.store.paths import Paths


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"name": name, "ok": ok, "detail": detail}


def run_doctor(settings: Settings, paths: Paths) -> tuple[bool, list[dict]]:
    checks: list[dict] = []
    root = settings.library_root
    try:
        paths.ensure()
        probe = root / ".doctor-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(_check("library root", True, f"{root} is writable"))
    except OSError as exc:
        checks.append(_check("library root", False, f"{root}: {exc}"))

    versions = applied_versions(paths)
    checks.append(
        _check(
            "migrations",
            "0001_initial" in versions["app"] and "0001_initial" in versions["jobs"],
            f"app={versions['app']} jobs={versions['jobs']}",
        )
    )

    for label, path in (("app.db", paths.app_db), ("jobs.db", paths.jobs_db)):
        ok, detail = integrity_ok(path)
        checks.append(_check(f"sqlite integrity ({label})", ok, detail))

    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((settings.host, settings.port))
        sock.close()
        checks.append(_check("port", True, f"{settings.host}:{settings.port} is available"))
    except OSError as exc:
        listening = _atlas_listening(settings.host, settings.port)
        if listening:
            checks.append(
                _check(
                    "port",
                    True,
                    f"{settings.host}:{settings.port} is already served by Homelab Atlas",
                )
            )
        else:
            checks.append(_check("port", False, f"{settings.host}:{settings.port}: {exc}"))

    index = settings.web_dist / "index.html"
    assets = settings.web_dist / "assets"
    checks.append(
        _check(
            "spa build",
            index.exists(),
            f"{index} present" if index.exists() else f"{index} missing — run make web-build",
        )
    )
    if index.exists():
        checks.append(
            _check(
                "spa assets",
                assets.exists() and any(assets.iterdir()),
                f"{assets} contains bundled assets",
            )
        )

    checks.append(
        _check(
            "settings",
            bool(settings.admin_password) and bool(settings.session_secret),
            "HUB_ADMIN_PASSWORD and HUB_SESSION_SECRET are set"
            if settings.admin_password and settings.session_secret
            else "HUB_ADMIN_PASSWORD and/or HUB_SESSION_SECRET missing",
        )
    )

    seat_ok, seat_detail = _seat_health(paths)
    checks.append(_check("seat health", seat_ok, seat_detail))
    return all(c["ok"] for c in checks), checks


def _atlas_listening(host: str, port: int) -> bool:
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/v1/health", timeout=2) as response:
            body = json.loads(response.read().decode("utf-8"))
        return body.get("status") == "ok" and "version" in body
    except Exception:  # noqa: BLE001
        return False


def _seat_health(paths: Paths) -> tuple[bool, str]:
    if not paths.jobs_db.exists():
        return False, "jobs.db missing"
    import sqlite3

    try:
        conn = sqlite3.connect(f"file:{paths.jobs_db}?mode=ro", uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT seat, MAX(at) AS at FROM runtime_events "
                "WHERE event IN ('heartbeat','started') GROUP BY seat"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, f"cannot read runtime events: {exc}"
    if not rows:
        return False, "no seat heartbeats recorded (start with make serve)"
    from homelab_atlas.core.time import age_seconds, utc_now

    newest = {}
    for row in rows:
        age = age_seconds(row["at"], utc_now())
        newest[row["seat"]] = age
    healthy = {name: age for name, age in newest.items() if age is not None and age < 30}
    detail = ", ".join(f"{name}={age:.0f}s" for name, age in sorted(newest.items()) if age is not None)
    return len(healthy) >= 2, detail
