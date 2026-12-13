"""Command line: migrate | seed | serve | doctor."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .doctor import run_doctor
from .settings import Settings, load_settings
from .store.migrations import migrate_app, migrate_jobs
from .store.paths import ensure_root
from .store.seed import seed as run_seed

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _add_common(parser: argparse.ArgumentParser, *, network: bool = True) -> None:
    parser.add_argument("--library-root", default=None)
    parser.add_argument("--admin-password", default=None)
    parser.add_argument("--session-secret", default=None)
    parser.add_argument("--vps-host", default=None)
    parser.add_argument("--ssh-user", default=None)
    if network:
        parser.add_argument("--host", default=None)
        parser.add_argument("--port", type=int, default=None)
        parser.add_argument("--web-dist", default=None)


def _settings(args: argparse.Namespace) -> Settings:
    return load_settings({
        "library_root": getattr(args, "library_root", None),
        "host": getattr(args, "host", None),
        "port": getattr(args, "port", None),
        "web_dist": getattr(args, "web_dist", None),
        "admin_password": getattr(args, "admin_password", None),
        "session_secret": getattr(args, "session_secret", None),
        "vps_host": getattr(args, "vps_host", None),
        "ssh_user": getattr(args, "ssh_user", None),
    })


def _require_network_secrets(settings: Settings, command: str) -> None:
    missing = settings.require_secrets()
    if missing:
        print(
            f"homelab-atlas {command}: refusing to start — missing "
            + " and ".join(missing)
            + ".\nSet them as environment variables (see .env.example) or pass "
            "--admin-password/--session-secret.",
            file=sys.stderr,
        )
        raise SystemExit(3)
    if settings.host not in LOOPBACK and not settings.allow_any_bind:
        print(
            f"homelab-atlas {command}: refusing to bind {settings.host}; "
            "Homelab Atlas only listens on loopback (127.0.0.1). "
            "Set HUB_ALLOW_ANY_BIND=1 only when a container port mapping limits "
            "exposure to 127.0.0.1.",
            file=sys.stderr,
        )
        raise SystemExit(3)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="homelab-atlas", description="Homelab Atlas")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    migrate = sub.add_parser("migrate", help="apply app and jobs migrations")
    _add_common(migrate, network=False)

    seed = sub.add_parser("seed", help="seed demo data when the database is empty")
    _add_common(seed, network=False)

    serve = sub.add_parser("serve", help="run the API and worker seats")
    _add_common(serve)

    doctor = sub.add_parser("doctor", help="check the installation")
    _add_common(doctor)

    seat = sub.add_parser("seat", help="(internal) run one worker seat")
    seat.add_argument("--name", required=True)
    _add_common(seat, network=False)

    api = sub.add_parser("serve-api", help="(internal) run only the API process")
    _add_common(api)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = _settings(args)

    if args.command == "migrate":
        ensure_root(settings)
        app_versions = migrate_app(settings)
        job_versions = migrate_jobs(settings)
        print(f"migrations applied — app: {', '.join(app_versions) or 'up to date'}; "
              f"jobs: {', '.join(job_versions) or 'up to date'}")
        return 0

    if args.command == "seed":
        ensure_root(settings)
        migrate_app(settings)
        migrate_jobs(settings)
        result = run_seed(settings)
        if result["seeded"]:
            print(f"seeded {result['devices']} devices")
        else:
            print("database already seeded — nothing to do")
        return 0

    if args.command == "serve":
        _require_network_secrets(settings, "serve")
        ensure_root(settings)
        migrate_jobs(settings)
        from .supervisor import run_supervisor

        return run_supervisor(settings)

    if args.command == "serve-api":
        _require_network_secrets(settings, "serve-api")
        ensure_root(settings)
        from .api.server import serve

        serve(settings)
        return 0

    if args.command == "seat":
        _require_name(args.name)
        ensure_root(settings)
        from .workers.seat import run_seat

        return run_seat(settings, args.name)

    if args.command == "doctor":
        return run_doctor(settings)

    parser.print_help()
    return 2


def _require_name(name: str) -> None:
    if name not in ("atlas-ingest", "atlas-apply"):
        raise SystemExit(f"unknown seat: {name}")
