"""Shared runtime context for a valid Switchyard install."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any

from ..adapters.commands import resolve_adapter_argv
from ..adapters.git import GitAdapter
from ..adapters.gh import GhAdapter
from ..clock import Clock
from ..config import InstallStatus, verify_install
from ..store.db import Database


class InstallError(RuntimeError):
    pass


@dataclass
class Runtime:
    repo: Path
    env: dict[str, str]
    clock: Clock
    install: InstallStatus
    cfg: dict[str, Any]
    db: Database
    git: GitAdapter
    gh: GhAdapter
    acp_argv: list[str]

    @property
    def factory_dir(self) -> Path:
        return self.repo / ".factory"

    @property
    def factory_dir_rel(self) -> str:
        return ".factory"

    @property
    def generation_id(self) -> str:
        return self.install.generation_id or ""

    @property
    def reply_prefix(self) -> str:
        return self.cfg["reply_prefix"]

    @property
    def base_branch(self) -> str:
        return self.cfg["base_branch"]

    @property
    def trigger_label(self) -> str:
        return self.cfg["trigger_label"]

    @property
    def labels(self) -> dict[str, str]:
        return self.cfg["labels"]

    @property
    def budgets(self) -> dict[str, int]:
        return self.cfg["budgets"]

    @property
    def limits(self) -> dict[str, int]:
        return self.cfg["limits"]

    def label(self, symbolic: str) -> str:
        return self.cfg["labels"][symbolic]

    def now(self) -> str:
        return self.clock.now()

    def after(self, seconds: int) -> str:
        return self.clock.after(seconds)

    def log(self, ticket: int | None, kind: str, summary: str, data: Any = None,
            actor: str = "runtime", dedupe_key: str | None = None) -> None:
        self.db.timeline(ticket, kind, actor, summary, data, dedupe_key=dedupe_key, at=self.now())

    def meta_get(self, key: str, default: Any = None) -> Any:
        return self.db.get_meta(key, default)

    def meta_set(self, key: str, value: Any) -> None:
        self.db.set_meta(key, value)

    def read_template(self, name: str) -> str:
        path = self.install.generation_path / "templates" / f"{name}.md"
        return path.read_text(encoding="utf-8")

    def read_agent_prompt(self, role: str) -> str:
        path = self.install.generation_path / "agents" / f"{role}.md"
        return path.read_text(encoding="utf-8")

    def is_paused(self) -> bool:
        return (self.factory_dir / "PAUSED").exists()

    def cancel_file(self, run_id: str) -> Path:
        return self.factory_dir / "cancel" / run_id

    def cancel_flag(self, run_id: str | None = None, ticket: int | None = None) -> str | None:
        if self.is_paused():
            return "pause"
        if run_id and self.cancel_file(run_id).exists():
            return "cancel"
        if ticket is not None:
            with self.db.read() as conn:
                row = conn.execute("SELECT cancel_requested, state FROM tickets WHERE number=?", (ticket,)).fetchone()
            if row and (row["cancel_requested"] or row["state"] == "cancelled"):
                return "cancel"
        return None

    def ticket_blocked(self, ticket: int) -> bool:
        with self.db.read() as conn:
            row = conn.execute("SELECT state FROM tickets WHERE number=?", (ticket,)).fetchone()
            if row is None:
                return True
            return row["state"] in ("needs_human", "blocked", "parked", "stopped", "cancelled", "done")

    def current_issue(self, ticket: int) -> dict[str, Any]:
        with self.db.read() as conn:
            row = conn.execute("SELECT * FROM tickets WHERE number=?", (ticket,)).fetchone()
            issue = self.db.get_issue(ticket, conn)
        out = dict(issue or {})
        if row is not None:
            out.setdefault("number", ticket)
            out["labels"] = json.loads(row["labels_json"] or "[]")
        return out


def make_runtime(repo: Path, env: dict[str, str] | None = None, create_db: bool = True) -> Runtime:
    repo = Path(repo).resolve()
    env = dict(os.environ if env is None else env)
    status = verify_install(repo)
    if not status.valid:
        raise InstallError(status.reason)
    cfg = status.config or {}
    factory = repo / ".factory"
    state_dir = factory / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(state_dir, 0o700)
    except OSError:
        pass
    clock = Clock(env)
    git_argv = resolve_adapter_argv(cfg["adapters"]["git"], "SWITCHYARD_GIT_CMD", repo, env)
    gh_argv = resolve_adapter_argv(cfg["adapters"]["gh"], "SWITCHYARD_GH_CMD", repo, env)
    acp_argv = resolve_adapter_argv(cfg["adapters"]["acp"], "SWITCHYARD_ACP_CMD", repo, env)
    db = Database(repo, clock, create=create_db)
    git = GitAdapter(git_argv, repo)
    gh = GhAdapter(gh_argv, repo, env)
    return Runtime(repo, env, clock, status, cfg, db, git, gh, acp_argv)
