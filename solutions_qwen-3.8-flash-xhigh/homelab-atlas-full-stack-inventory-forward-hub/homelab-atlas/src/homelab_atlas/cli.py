"""Command line: migrate | seed | serve | doctor (+ reset and internal entries)."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

from homelab_atlas import __version__
from homelab_atlas.broker.topology import ensure_topology
from homelab_atlas.log import configure, get_logger
from homelab_atlas.settings import load_settings
from homelab_atlas.store.db import connect_app_rw, connect_jobs
from homelab_atlas.store.lock import LibraryLock, LockBusy
from homelab_atlas.store.migrations import apply_migrations, is_migrated
from homelab_atlas.store.paths import ensure_root, harden_db_file
from homelab_atlas.store.seed import seed as run_seed

log = get_logger("cli")

TABLES = ("app.db", "jobs.db")


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--library-root", default=None, help="library root (default ~/.homelab-atlas)")
    common.add_argument("--host", default=None, help="bind host (default 127.0.0.1)")
    common.add_argument("--port", type=int, default=None, help="bind port (default 8742)")
    common.add_argument("--web-dist", default=None, help="SPA build directory (default src/web/dist)")

    parser = argparse.ArgumentParser(
        prog="homelab-atlas",
        description="Homelab Atlas — local-first inventory, presence and SSH forward hub",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("migrate", "seed", "serve", "doctor", "reset"):
        sub.add_parser(name, parents=[common], help=name)
    api = sub.add_parser("_api", parents=[common])
    seat = sub.add_parser("_seat", parents=[common])
    seat.add_argument("seat", choices=["ingest", "apply"])
    return parser


def _settings(args):
    return load_settings(
        library_root=args.library_root,
        host=args.host,
        port=args.port,
        web_dist=args.web_dist,
        project_root=Path.cwd(),
    )


def cmd_migrate(settings) -> int:
    ensure_root(settings)
    app = connect_app_rw(settings.app_db)
    try:
        applied = apply_migrations(app, "app")
        harden_db_file(settings.app_db)
    finally:
        app.close()
    jobs = connect_jobs(settings.jobs_db)
    try:
        applied_jobs = apply_migrations(jobs, "jobs")
        ensure_topology(jobs)
    finally:
        jobs.close()
    print(f"library: {settings.library_root}")
    print(f"app.db migrations applied: {', '.join(applied) if applied else 'already current'}")
    print(f"jobs.db migrations applied: {', '.join(applied_jobs) if applied_jobs else 'already current'}")
    return 0


def cmd_seed(settings) -> int:
    ensure_root(settings)
    app = connect_app_rw(settings.app_db)
    try:
        apply_migrations(app, "app")
        inserted = run_seed(app, vps_host=settings.vps_host, ssh_user=settings.ssh_user)
        harden_db_file(settings.app_db)
    finally:
        app.close()
    if inserted:
        print("seeded 120 devices, 7 forwards, 4 listeners, 3 collectors")
        print("demo logins: admin / atlas-demo")
        print("ingest tokens: home-demo-token (collector home), agent-demo-token (dev-macbook)")
    else:
        print("database already contains devices; seed skipped (idempotent)")
    return 0


def cmd_serve(settings) -> int:
    if not settings.admin_password:
        print(
            "homelab-atlas: HUB_ADMIN_PASSWORD is required to serve.\n"
            "  Export HUB_ADMIN_PASSWORD (and HUB_SESSION_SECRET) or run `make demo`.",
            file=sys.stderr,
        )
        return 2
    if not settings.session_secret:
        print(
            "homelab-atlas: HUB_SESSION_SECRET is required to serve.\n"
            "  Export a long random secret or run `make demo`.",
            file=sys.stderr,
        )
        return 2
    from homelab_atlas.supervisor import run_supervisor

    return run_supervisor(settings)


def cmd_doctor(settings) -> int:
    from homelab_atlas.doctor import run_doctor

    return run_doctor(settings)


def cmd_reset(settings) -> int:
    ensure_root(settings)
    lock = LibraryLock(settings.lock_path)
    try:
        lock.acquire()
    except LockBusy:
        print(
            "homelab-atlas: stop the running server before resetting (library lock is held).",
            file=sys.stderr,
        )
        return 3
    try:
        removed = []
        for name in TABLES:
            path = settings.library_root / name
            for suffix in ("", "-wal", "-shm"):
                candidate = Path(str(path) + suffix)
                if candidate.exists():
                    candidate.unlink()
                    removed.append(candidate.name)
    finally:
        lock.release()
    print(f"removed: {', '.join(removed) if removed else 'nothing'} from {settings.library_root}")
    return 0


def main(argv: list[str] | None = None) -> int:
    configure(os.environ.get("HUB_LOG_LEVEL", "INFO"))
    args = _parser().parse_args(argv)
    settings = _settings(args)

    if args.command == "migrate":
        return cmd_migrate(settings)
    if args.command == "seed":
        return cmd_seed(settings)
    if args.command == "serve":
        return cmd_serve(settings)
    if args.command == "doctor":
        return cmd_doctor(settings)
    if args.command == "reset":
        return cmd_reset(settings)
    if args.command == "_api":
        from homelab_atlas.api.server import run_api

        run_api(settings)
        return 0
    if args.command == "_seat":
        from homelab_atlas.workers.seat import run_seat

        run_seat(settings, args.seat)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
