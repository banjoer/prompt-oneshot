"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import sys

from homelab_atlas import __version__
from homelab_atlas.doctor import run_doctor
from homelab_atlas.log import error, info
from homelab_atlas.settings import load_settings
from homelab_atlas.store.db import LibraryOffline, connect_app
from homelab_atlas.store.migrations import migrate_all
from homelab_atlas.store.paths import paths_for


def _add_common(parser: argparse.ArgumentParser, *, suppress: bool = False) -> None:
    default = argparse.SUPPRESS if suppress else None
    parser.add_argument("--library-root", dest="library_root", default=default)
    parser.add_argument("--host", dest="host", default=default)
    parser.add_argument("--port", dest="port", type=int, default=default)
    parser.add_argument("--web-dist", dest="web_dist", default=default)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="homelab-atlas",
        description="Local-first homelab inventory, presence and SSH forward hub.",
    )
    parser.add_argument("--version", action="version", version=f"homelab-atlas {__version__}")
    _add_common(parser)
    sub = parser.add_subparsers(dest="command", required=True)

    migrate = sub.add_parser("migrate", help="apply app.db and jobs.db migrations")
    _add_common(migrate, suppress=True)

    seed = sub.add_parser("seed", help="seed demo data when the library is empty")
    _add_common(seed, suppress=True)

    serve = sub.add_parser("serve", help="start the API and worker seats")
    _add_common(serve, suppress=True)

    doctor = sub.add_parser("doctor", help="check the local environment")
    _add_common(doctor, suppress=True)

    reset = sub.add_parser("reset", help="delete runtime data (offline only)")
    _add_common(reset, suppress=True)
    return parser


def _settings_from(args: argparse.Namespace):
    settings = load_settings(
        library_root=args.library_root,
        host=args.host,
        port=args.port,
        web_dist=args.web_dist,
    )
    return settings, paths_for(settings.library_root)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    settings, paths = _settings_from(args)

    if args.command == "migrate":
        try:
            applied = migrate_all(paths)
        except LibraryOffline as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(f"library: {paths.root}")
        print(f"app migrations applied: {applied['app'] or 'none'}")
        print(f"jobs migrations applied: {applied['jobs'] or 'none'}")
        return 0

    if args.command == "seed":
        try:
            migrate_all(paths)
            from homelab_atlas.seed import seed_if_empty

            conn = connect_app(paths.app_db, readonly=False)
            try:
                result = seed_if_empty(conn)
            finally:
                conn.close()
        except LibraryOffline as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if result is None:
            print("database is not empty — seed skipped (idempotent)")
        else:
            print(f"seeded: {result}")
        print(f"library: {paths.root}")
        return 0

    if args.command == "serve":
        missing = []
        if not settings.admin_password:
            missing.append("HUB_ADMIN_PASSWORD")
        if not settings.session_secret:
            missing.append("HUB_SESSION_SECRET")
        if missing:
            print(
                "error: refusing to start; required setting(s) missing: "
                + ", ".join(missing)
                + "\nSet them in the environment or in .env (see .env.example).",
                file=sys.stderr,
            )
            return 2
        from homelab_atlas.store.lock import LockHeld
        from homelab_atlas.supervisor import PortBusy, serve

        try:
            return serve(settings, paths)
        except LockHeld as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 3
        except PortBusy as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 4
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    if args.command == "doctor":
        ok, checks = run_doctor(settings, paths)
        for check in checks:
            mark = "ok  " if check["ok"] else "FAIL"
            print(f"[{mark}] {check['name']}: {check['detail']}")
        print("doctor: all checks passed" if ok else "doctor: problems found")
        return 0 if ok else 1

    if args.command == "reset":
        from homelab_atlas.store.lock import LibraryLock, LockHeld

        lock = LibraryLock(paths.lock_file)
        try:
            lock.acquire()
        except LockHeld as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 3
        removed = []
        try:
            for suffix in ("", "-wal", "-shm"):
                for base in ("app.db", "jobs.db"):
                    target = paths.root / f"{base}{suffix}"
                    if target.exists():
                        target.unlink()
                        removed.append(target.name)
            for name in (".lock",):
                target = paths.root / name
                if target.exists():
                    target.unlink()
            print(f"removed {len(removed)} file(s) from {paths.root}")
            info("reset complete", library=str(paths.root))
            return 0
        finally:
            lock.release()

    print("error: unknown command", file=sys.stderr)
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
