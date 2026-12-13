"""homelab-atlas CLI: migrate | seed | serve | doctor (+ reset)."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace

from . import __version__
from .broker.topology import ensure_topology
from .doctor import run as run_doctor
from .log import configure
from .seed import seed as run_seed
from .settings import Settings
from .store.db import connect_write
from .store.lock import is_locked
from .store.migrations import migrate_all
from .store.paths import resolve
from .supervisor import Supervisor, SupervisorError


def _common_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--library-root", default=argparse.SUPPRESS, help="runtime data directory")
    parser.add_argument("--host", default=argparse.SUPPRESS, help="bind host (127.0.0.1)")
    parser.add_argument("--port", type=int, default=argparse.SUPPRESS, help="bind port (8742)")
    parser.add_argument("--web-dist", default=argparse.SUPPRESS, help="path to the built SPA")
    parser.add_argument("--verbose", action="store_true", default=argparse.SUPPRESS)
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common_parser()
    parser = argparse.ArgumentParser(
        prog="homelab-atlas",
        description="Local-first homelab inventory, presence and SSH forward hub.",
        parents=[common],
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", parents=[common], help="apply app.db and jobs.db migrations")
    sub.add_parser("seed", parents=[common], help="seed demo data only when empty")
    sub.add_parser("serve", parents=[common], help="start API and worker seats")
    sub.add_parser("doctor", parents=[common], help="check library, migrations, port, SPA, seats")
    sub.add_parser("reset", parents=[common], help="delete runtime data (must be stopped)")
    return parser


def _settings(args: argparse.Namespace) -> Settings:
    return Settings.load(
        library_root=getattr(args, "library_root", None),
        host=getattr(args, "host", None),
        port=getattr(args, "port", None),
        web_dist=getattr(args, "web_dist", None),
    )


def _cmd_migrate(settings: Settings) -> int:
    paths = resolve(settings).ensure()
    done = migrate_all(settings)
    conn = connect_write(settings.jobs_db)
    try:
        ensure_topology(conn)
    finally:
        conn.close()
    print(f"library root: {paths.root}")
    for kind, versions in done.items():
        applied = ", ".join(versions) if versions else "already up to date"
        print(f"{kind}.db: {applied}")
    return 0


def _cmd_seed(settings: Settings) -> int:
    result = run_seed(settings)
    if result.get("seeded"):
        print(
            "seeded {devices} devices, {services} services, {forwards} forwards, "
            "{listeners} listeners".format(**result)
        )
    else:
        print(f"database already has {result.get('devices')} devices; seed skipped")
    return 0


def _cmd_serve(settings: Settings) -> int:
    missing = []
    if not settings.admin_password:
        missing.append("HUB_ADMIN_PASSWORD")
    if not settings.session_secret:
        missing.append("HUB_SESSION_SECRET")
    if missing:
        print(
            "homelab-atlas: cannot start: missing required environment variable(s): "
            + ", ".join(missing),
            file=sys.stderr,
        )
        print(
            "Set them, e.g. HUB_ADMIN_PASSWORD=... HUB_SESSION_SECRET=... make serve",
            file=sys.stderr,
        )
        return 2
    if settings.host not in ("127.0.0.1", "localhost") and not settings.allow_non_loopback:
        print(
            "homelab-atlas: refusing to bind a non-loopback address. "
            "Use 127.0.0.1 and an SSH tunnel (containers may set HUB_ALLOW_NON_LOOPBACK=1).",
            file=sys.stderr,
        )
        return 2
    if settings.host == "localhost":
        settings = replace(settings, host="127.0.0.1")
    if not (settings.web_dist / "index.html").exists():
        print(
            f"homelab-atlas: warning: SPA build missing at {settings.web_dist}; run `make web-build`",
            file=sys.stderr,
        )
    supervisor = Supervisor(settings)
    try:
        supervisor.start()
    except SupervisorError as exc:
        print(f"homelab-atlas: {exc}", file=sys.stderr)
        return 1
    print(f"Homelab Atlas {__version__}")
    print(f"URL: http://127.0.0.1:{settings.port}")
    print(f"Library: {settings.library_root}")
    import signal

    def _shutdown(signum, frame):  # noqa: ANN001
        supervisor.stop()

    try:
        signal.signal(signal.SIGTERM, _shutdown)
        signal.signal(signal.SIGINT, _shutdown)
    except ValueError:
        pass
    try:
        supervisor.run_forever()
    except KeyboardInterrupt:
        supervisor.stop()
    return 0


def _cmd_doctor(settings: Settings) -> int:
    checks, ok = run_doctor(settings)
    width = max(len(item.name) for item in checks)
    for item in checks:
        marker = {"ok": "ok", "warn": "warn", "fail": "FAIL"}[item.status]
        print(f"{item.name.ljust(width)}  {marker:<4}  {item.detail}")
    print("doctor: " + ("all required checks passed" if ok else "problems found"))
    return 0 if ok else 1


def _cmd_reset(settings: Settings) -> int:
    if is_locked(settings.lock_path):
        print(
            "homelab-atlas: a supervisor is running against this library root; stop it first.",
            file=sys.stderr,
        )
        return 1
    removed = []
    for path in (
        settings.app_db,
        settings.jobs_db,
        settings.app_db.with_name(settings.app_db.name + "-wal"),
        settings.app_db.with_name(settings.app_db.name + "-shm"),
        settings.jobs_db.with_name(settings.jobs_db.name + "-wal"),
        settings.jobs_db.with_name(settings.jobs_db.name + "-shm"),
        settings.lock_path,
    ):
        if path.exists():
            try:
                path.unlink()
                removed.append(path.name)
            except OSError as exc:
                print(f"could not remove {path}: {exc}", file=sys.stderr)
    print("reset: " + (", ".join(removed) if removed else "nothing to remove"))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure(getattr(args, "verbose", False))
    settings = _settings(args)
    command = args.command
    try:
        if command == "migrate":
            return _cmd_migrate(settings)
        if command == "seed":
            return _cmd_seed(settings)
        if command == "serve":
            return _cmd_serve(settings)
        if command == "doctor":
            return _cmd_doctor(settings)
        if command == "reset":
            return _cmd_reset(settings)
    except Exception as exc:  # keep CLI failures readable and secret-free
        print(f"homelab-atlas: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    parser.error(f"unknown command {command}")
    return 2
