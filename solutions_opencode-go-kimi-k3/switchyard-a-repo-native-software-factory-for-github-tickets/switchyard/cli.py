"""Switchyard command-line interface."""
from __future__ import annotations

import os
from pathlib import Path
import signal
import sys
import time
from typing import Any

from . import AUTHOR, PRODUCED_AT, SIGN_OFF, VERSION
from .clock import Clock
from .config import verify_install
from .doctor import run_doctor
from .engine.context import InstallError, make_runtime
from .engine.human import cancel_run, cancel_ticket, pause_factory, resume_factory
from .engine.orchestrator import tick as run_tick
from .kickoff import run_kickoff
from .locks import LockBusy, execution_lock, state_lock
from .status import collect_status, run_status


def _usage(err) -> int:
    print(
        "usage: switchyard <command> [--repo PATH] [options]\n"
        "commands: kickoff, tick, run, status, doctor, cancel, pause, resume, demo, version",
        file=err,
    )
    return 2


def _extract_repo(argv: list[str]) -> tuple[list[str], Path, str | None]:
    repo = Path.cwd()
    out: list[str] = []
    i = 0
    error = None
    while i < len(argv):
        a = argv[i]
        if a == "--repo":
            if i + 1 >= len(argv):
                error = "--repo requires a path"
                i += 1
                continue
            repo = Path(argv[i + 1])
            i += 2
            continue
        if a.startswith("--repo="):
            repo = Path(a.split("=", 1)[1])
            i += 1
            continue
        out.append(a)
        i += 1
    return out, repo, error


def _flag_value(args: list[str], name: str) -> tuple[str | None, bool]:
    """Return (value, error)."""
    for i, a in enumerate(args):
        if a == name:
            if i + 1 >= len(args):
                return None, True
            return args[i + 1], False
        if a.startswith(name + "="):
            return a.split("=", 1)[1], False
    return None, False


def _has_flag(args: list[str], name: str) -> bool:
    return any(a == name or a.startswith(name + "=") for a in args)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ)
    if not argv:
        return _usage(sys.stderr)
    args, repo, repo_err = _extract_repo(argv)
    if repo_err:
        print(f"switchyard: {repo_err}", file=sys.stderr)
        return 2
    repo = repo.resolve()
    if not args:
        return _usage(sys.stderr)
    cmd = args[0]
    rest = args[1:]
    if cmd in ("version", "--version", "-V"):
        print(f"switchyard {VERSION}")
        print(f"Produced {PRODUCED_AT} by {AUTHOR}")
        return 0
    if cmd == "kickoff":
        ui_script = None
        i = 0
        while i < len(rest):
            if rest[i] == "--ui-script":
                if i + 1 >= len(rest):
                    return _usage(sys.stderr)
                ui_script = rest[i + 1]
                i += 2
            elif rest[i].startswith("--ui-script="):
                ui_script = rest[i].split("=", 1)[1]
                i += 1
            else:
                print(f"switchyard: unknown kickoff option {rest[i]!r}", file=sys.stderr)
                return 2
        return run_kickoff(repo, ui_script=ui_script, env=env)
    if cmd == "tick":
        manual = False
        ticket = None
        request_id = None
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--manual":
                manual = True
                i += 1
            elif a == "--ticket":
                if i + 1 >= len(rest) or not rest[i + 1].isdigit():
                    return _usage(sys.stderr)
                ticket = int(rest[i + 1])
                i += 2
            elif a.startswith("--ticket="):
                v = a.split("=", 1)[1]
                if not v.isdigit():
                    return _usage(sys.stderr)
                ticket = int(v)
                i += 1
            elif a == "--request-id":
                if i + 1 >= len(rest):
                    return _usage(sys.stderr)
                request_id = rest[i + 1]
                i += 2
            elif a.startswith("--request-id="):
                request_id = a.split("=", 1)[1]
                i += 1
            else:
                print(f"switchyard: unknown tick option {a!r}", file=sys.stderr)
                return 2
        if manual:
            if ticket is None or not request_id:
                print("switchyard: --manual requires --ticket N and --request-id ID", file=sys.stderr)
                return 2
        elif ticket is not None or request_id is not None:
            print("switchyard: --ticket/--request-id require --manual", file=sys.stderr)
            return 2
        return run_tick(
            repo,
            env=env,
            manual_ticket=ticket if manual else None,
            manual_request_id=request_id if manual else None,
        )
    if cmd == "run":
        interval = 60.0
        max_ticks: int | None = None
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--interval":
                if i + 1 >= len(rest):
                    return _usage(sys.stderr)
                try:
                    interval = float(rest[i + 1])
                except ValueError:
                    return _usage(sys.stderr)
                i += 2
            elif a.startswith("--interval="):
                try:
                    interval = float(a.split("=", 1)[1])
                except ValueError:
                    return _usage(sys.stderr)
                i += 1
            elif a == "--max-ticks":
                if i + 1 >= len(rest) or not rest[i + 1].isdigit():
                    return _usage(sys.stderr)
                max_ticks = int(rest[i + 1])
                i += 2
            elif a.startswith("--max-ticks="):
                v = a.split("=", 1)[1]
                if not v.isdigit():
                    return _usage(sys.stderr)
                max_ticks = int(v)
                i += 1
            else:
                print(f"switchyard: unknown run option {a!r}", file=sys.stderr)
                return 2
        if interval < 0:
            return _usage(sys.stderr)
        return run_loop(repo, env=env, interval=interval, max_ticks=max_ticks)
    if cmd == "status":
        as_json = False
        for a in rest:
            if a == "--json":
                as_json = True
            else:
                print(f"switchyard: unknown status option {a!r}", file=sys.stderr)
                return 2
        return run_status(repo, as_json=as_json, env=env)
    if cmd == "doctor":
        if rest:
            return _usage(sys.stderr)
        return run_doctor(repo, env=env)
    if cmd == "cancel":
        ticket = None
        run_id = None
        reason = ""
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--ticket":
                if i + 1 >= len(rest) or not rest[i + 1].isdigit():
                    return _usage(sys.stderr)
                ticket = int(rest[i + 1])
                i += 2
            elif a == "--run":
                if i + 1 >= len(rest):
                    return _usage(sys.stderr)
                run_id = rest[i + 1]
                i += 2
            elif a == "--reason":
                if i + 1 >= len(rest):
                    return _usage(sys.stderr)
                reason = rest[i + 1]
                i += 2
            elif a.startswith("--reason="):
                reason = a.split("=", 1)[1]
                i += 1
            else:
                print(f"switchyard: unknown cancel option {a!r}", file=sys.stderr)
                return 2
        if (ticket is None) == (run_id is None):
            print("switchyard: cancel requires exactly one of --ticket N or --run ID", file=sys.stderr)
            return 2
        status = verify_install(repo)
        if not status.valid:
            print(f"switchyard: no valid install ({status.reason}); run switchyard kickoff", file=sys.stderr)
            return 3
        try:
            with state_lock(repo):
                rt = make_runtime(repo, env)
                if ticket is not None:
                    row = rt.db.get_ticket(ticket)
                    if row is None:
                        print(f"switchyard: unknown ticket #{ticket}", file=sys.stderr)
                        return 1
                    cancel_ticket(rt, ticket, reason)
                    print(f"switchyard: cancelled ticket #{ticket}")
                else:
                    if not cancel_run(rt, run_id, reason):
                        print(f"switchyard: unknown run {run_id}", file=sys.stderr)
                        return 1
                    print(f"switchyard: requested cancellation of run {run_id}")
            return 0
        except LockBusy as exc:
            print(f"switchyard: {exc}", file=sys.stderr)
            return 1
    if cmd in ("pause", "resume"):
        if cmd == "pause":
            reason = ""
            i = 0
            while i < len(rest):
                if rest[i] == "--reason":
                    if i + 1 >= len(rest):
                        return _usage(sys.stderr)
                    reason = rest[i + 1]
                    i += 2
                elif rest[i].startswith("--reason="):
                    reason = rest[i].split("=", 1)[1]
                    i += 1
                else:
                    print(f"switchyard: unknown pause option {rest[i]!r}", file=sys.stderr)
                    return 2
        else:
            if rest:
                return _usage(sys.stderr)
        status = verify_install(repo)
        if not status.valid:
            print(f"switchyard: no valid install ({status.reason}); run switchyard kickoff", file=sys.stderr)
            return 3
        with state_lock(repo):
            rt = make_runtime(repo, env)
            if cmd == "pause":
                pause_factory(rt, reason)
                print("switchyard: paused")
            else:
                changed = resume_factory(rt, "resume")
                print("switchyard: resumed" if changed else "switchyard: not paused")
        return 0
    if cmd == "demo":
        if rest:
            return _usage(sys.stderr)
        from .demo import run_demo

        return run_demo(repo, env=env)
    return _usage(sys.stderr)


def run_loop(repo: Path, *, env: dict[str, str], interval: float, max_ticks: int | None) -> int:
    stop = {"flag": False}

    def handler(signum, frame):
        stop["flag"] = True

    old_int = signal.getsignal(signal.SIGINT)
    old_term = signal.getsignal(signal.SIGTERM)
    try:
        signal.signal(signal.SIGINT, handler)
        signal.signal(signal.SIGTERM, handler)
    except (ValueError, OSError):
        pass
    ticks = 0
    try:
        while not stop["flag"]:
            if max_ticks is not None and ticks >= max_ticks:
                break
            code = run_tick(repo, env=env)
            ticks += 1
            if code == 3:
                return 3
            if stop["flag"] or (max_ticks is not None and ticks >= max_ticks):
                break
            if interval > 0:
                end = time.monotonic() + interval
                while not stop["flag"] and time.monotonic() < end:
                    time.sleep(min(0.1, max(0.0, end - time.monotonic())))
        return 0
    finally:
        try:
            signal.signal(signal.SIGINT, old_int)
            signal.signal(signal.SIGTERM, old_term)
        except (ValueError, OSError):
            pass


if __name__ == "__main__":
    raise SystemExit(main())
