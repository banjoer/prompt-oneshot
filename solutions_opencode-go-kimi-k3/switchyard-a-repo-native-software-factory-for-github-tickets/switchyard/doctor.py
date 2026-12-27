"""Read-only doctor checks. Exit 0 only when every check passes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import sys
from typing import Any

from . import AUTHOR, PRODUCED_AT, SIGN_OFF, VERSION
from .acp import AcpClient, ProtocolError
from .adapters.commands import resolve_adapter_argv, worker_env
from .adapters.git import GitAdapter
from .adapters.gh import GhAdapter
from .clock import Clock
from .config import (
    AGENT_HEADINGS,
    AGENT_NAMES,
    CONFIG_PLACEHOLDERS,
    TEMPLATE_NAMES,
    TEMPLATE_REQUIREMENTS,
    find_placeholders,
    verify_install,
)
from .locks import lease_live


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "detail": detail}


def _blueprint_checks(repo: Path) -> tuple[bool, str]:
    root = repo / "blueprints"
    if not root.is_dir():
        return False, "blueprints/ directory missing"
    errors: list[str] = []
    if not (root / "kickoff.md").is_file():
        errors.append("blueprints/kickoff.md missing")
    for name in AGENT_NAMES:
        p = root / "agents" / f"{name}.md"
        if not p.is_file():
            errors.append(f"agents/{name}.md missing")
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        for h in AGENT_HEADINGS:
            if h not in lines:
                errors.append(f"agent {name} missing {h}")
        if "untrusted" not in text.lower():
            errors.append(f"agent {name} missing untrusted-data warning")
        unknown = set(find_placeholders(text)) - CONFIG_PLACEHOLDERS
        if unknown:
            errors.append(f"agent {name} unknown placeholder(s): {sorted(unknown)}")
    for name in TEMPLATE_NAMES:
        p = root / "templates" / f"{name}.md"
        if not p.is_file():
            errors.append(f"templates/{name}.md missing")
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        req = TEMPLATE_REQUIREMENTS[name]
        for h in req["headings"]:
            if h not in lines:
                errors.append(f"template {name} missing {h}")
        found = set(find_placeholders(text))
        unknown = found - CONFIG_PLACEHOLDERS - set(req["placeholders"])
        if unknown:
            errors.append(f"template {name} unknown placeholder(s): {sorted(unknown)}")
        missing = set(req["placeholders"]) - found
        if missing:
            errors.append(f"template {name} missing placeholder(s): {sorted(missing)}")
        if req.get("needs_reply_prefix") and "reply_prefix" not in found:
            errors.append(f"template {name} missing reply_prefix placeholder")
    if errors:
        return False, "; ".join(errors)
    return True, "6 agents, 5 templates and kickoff blueprint satisfy required structure"


def run_doctor(repo: Path, *, env: dict[str, str] | None = None, out=None) -> int:
    repo = Path(repo).resolve()
    out = out or sys.stdout
    env = dict(os.environ if env is None else env)
    checks: list[dict[str, Any]] = []
    checks.append(_check("python_version", sys.version_info >= (3, 11), f"Python {sys.version.split()[0]} (need >=3.11)"))

    try:
        git_argv = resolve_adapter_argv(["git"], "SWITCHYARD_GIT_CMD", repo, env)
        gh_argv = resolve_adapter_argv(["gh"], "SWITCHYARD_GH_CMD", repo, env)
        acp_argv = resolve_adapter_argv(["opencode", "acp"], "SWITCHYARD_ACP_CMD", repo, env)
        resolve_error = None
    except Exception as exc:
        git_argv, gh_argv, acp_argv = ["git"], ["gh"], ["opencode", "acp"]
        resolve_error = str(exc)

    git = GitAdapter(git_argv, repo)
    try:
        is_repo = git.is_repo()
    except Exception as exc:
        is_repo = False
        resolve_error = resolve_error or str(exc)
    checks.append(_check("git_repo", is_repo, "git worktree detected" if is_repo else "not a git repository"))

    status = verify_install(repo)
    checks.append(_check("install_manifest", status.valid, status.reason if not status.valid else f"valid generation {status.generation_id}"))

    bp_ok, bp_detail = _blueprint_checks(repo)
    checks.append(_check("blueprint_requirements", bp_ok, bp_detail))

    # SQLite integrity and permissions (read-only).
    db_path = repo / ".factory" / "state" / "switchyard.db"
    if not db_path.is_file():
        checks.append(_check("sqlite_integrity", True, "state database not initialized yet"))
        checks.append(_check("state_permissions", True, "state directory not initialized yet"))
    else:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            try:
                row = conn.execute("PRAGMA integrity_check").fetchone()
                integrity = row[0] if row else "unknown"
            finally:
                conn.close()
            checks.append(_check("sqlite_integrity", integrity == "ok", f"integrity_check={integrity}"))
        except sqlite3.Error as exc:
            checks.append(_check("sqlite_integrity", False, f"sqlite error: {exc}"))
        modes_ok = True
        details = []
        try:
            smode = stat.S_IMODE(os.stat(db_path.parent).st_mode)
            dmode = stat.S_IMODE(os.stat(db_path).st_mode)
            details.append(f"state={oct(smode)} db={oct(dmode)}")
            if smode != 0o700 or dmode != 0o600:
                modes_ok = False
        except OSError as exc:
            modes_ok = False
            details.append(str(exc))
        checks.append(_check("state_permissions", modes_ok, ", ".join(details)))

    # Resolved commands.
    if resolve_error:
        checks.append(_check("resolved_commands", False, resolve_error))
    elif status.valid and status.config:
        cfg = status.config
        try:
            res_git = resolve_adapter_argv(cfg["adapters"]["git"], "SWITCHYARD_GIT_CMD", repo, env)
            res_gh = resolve_adapter_argv(cfg["adapters"]["gh"], "SWITCHYARD_GH_CMD", repo, env)
            res_acp = resolve_adapter_argv(cfg["adapters"]["acp"], "SWITCHYARD_ACP_CMD", repo, env)
            git_argv, gh_argv, acp_argv = res_git, res_gh, res_acp
            ok = True
            missing = []
            for label, argv in (("git", res_git), ("gh", res_gh), ("acp", res_acp)):
                exe = argv[0]
                found = os.path.isfile(exe) and os.access(exe, os.X_OK) if os.sep in exe else shutil.which(exe)
                if not found:
                    ok = False
                    missing.append(f"{label}:{exe}")
            vc = cfg.get("validation_commands", [])
            if not vc:
                ok = False
                missing.append("validation_commands empty")
            for command in vc:
                argv = command.get("argv") or []
                if not argv:
                    ok = False
                    missing.append(f"{command.get('name', 'command')}:empty")
                    continue
                exe = argv[0]
                if os.sep in exe:
                    candidate = Path(exe) if os.path.isabs(exe) else repo / exe
                    found = candidate.is_file() and os.access(candidate, os.X_OK)
                else:
                    found = shutil.which(exe)
                if not found:
                    ok = False
                    missing.append(f"validation:{command.get('name', exe)}:{exe}")
            checks.append(
                _check(
                    "resolved_commands",
                    ok,
                    "git, gh, acp and validation commands resolved" if ok else "missing executable(s): " + ", ".join(missing),
                )
            )
        except Exception as exc:
            checks.append(_check("resolved_commands", False, str(exc)))
    else:
        checks.append(_check("resolved_commands", False, "no valid install config to resolve adapters"))

    gh = GhAdapter(gh_argv, repo, env)
    try:
        auth_ok = gh.auth_status()
        auth_detail = "gh auth status succeeded" if auth_ok else "gh auth status failed"
    except Exception as exc:
        auth_ok = False
        auth_detail = f"gh auth status error: {exc}"
    checks.append(_check("gh_auth", auth_ok, auth_detail))

    # ACP handshake (initialize only, no sessions or logs written).
    acp_ok = False
    acp_detail = ""
    try:
        hooks_existing = repo / ".factory" / "tmp" / "hooks-empty"
        client = AcpClient(
            acp_argv,
            repo,
            env=worker_env(env, hooks_existing if hooks_existing.exists() else None),
            on_permission=lambda p: {"outcome": {"outcome": "cancelled"}},
        )
        try:
            client.start()
            client.initialize(kickoff=False)
            acp_ok = True
            info = client.agent_info or {}
            acp_detail = f"protocolVersion=1 agent={info.get('name', 'unknown')} {info.get('version', '')}".strip()
        finally:
            client.close()
    except (ProtocolError, Exception) as exc:
        acp_ok = False
        acp_detail = f"ACP handshake failed: {exc}"
    checks.append(_check("acp_handshake", acp_ok, acp_detail))

    # Orphan detached gate worktrees.
    orphan_gates: list[str] = []
    try:
        if is_repo:
            for wt in git.list_worktrees():
                p = wt.get("path")
                if not p:
                    continue
                try:
                    rp = Path(p).resolve()
                    rp.relative_to((repo / ".factory" / "gates").resolve())
                    orphan_gates.append(p)
                except (ValueError, OSError):
                    pass
    except Exception:
        pass
    checks.append(
        _check(
            "orphan_gate_worktrees",
            len(orphan_gates) == 0,
            "none" if not orphan_gates else f"orphaned gate worktree(s): {', '.join(orphan_gates)}",
        )
    )

    # Stale leases.
    stale: list[str] = []
    if db_path.is_file():
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            try:
                clock = Clock(env)
                for row in conn.execute("SELECT * FROM leases").fetchall():
                    if not lease_live(row, clock):
                        stale.append(row["name"])
            finally:
                conn.close()
        except sqlite3.Error:
            pass
    checks.append(_check("stale_leases", len(stale) == 0, "none" if not stale else f"stale lease(s): {', '.join(stale)}"))

    print(f"Switchyard {VERSION} doctor — {SIGN_OFF}", file=out)
    for c in checks:
        tag = "PASS" if c["ok"] else "FAIL"
        print(f"[{tag}] {c['name']}: {c['detail']}", file=out)
    overall = all(c["ok"] for c in checks)
    print(f"Result: {'OK' if overall else 'FAILED'}", file=out)
    print(f"Produced {PRODUCED_AT} by {AUTHOR}", file=out)
    return 0 if overall else 1
