"""Local git adapter (argv lists only, shell=False)."""
from __future__ import annotations

import os
from pathlib import Path
import re
from typing import Any

from .commands import ProcResult, run_process, strip_secrets_env


class GitError(RuntimeError):
    pass


class GitAdapter:
    def __init__(self, argv: list[str], repo: Path):
        self.argv = list(argv)
        self.repo = Path(repo)

    def run_raw(
        self,
        args: list[str],
        cwd: Path | str | None = None,
        *,
        timeout: float | None = 300,
        check: bool = True,
        env: dict | None = None,
    ) -> ProcResult:
        full = self.argv + list(args)
        env = strip_secrets_env(env)
        env.setdefault("GIT_TERMINAL_PROMPT", "0")
        res = run_process(full, cwd or self.repo, env=env, timeout=timeout)
        if check and not res.ok:
            raise GitError(
                f"git {' '.join(args)} failed (rc={res.returncode}, timeout={res.timed_out}): {res.stderr_text.strip()}"
            )
        return res

    def is_repo(self) -> bool:
        res = self.run_raw(["rev-parse", "--is-inside-work-tree"], check=False, timeout=30)
        return res.ok and res.stdout_text.strip() == "true"

    def check_branch_format(self, name: str) -> bool:
        res = self.run_raw(["check-ref-format", "--branch", name], check=False, timeout=30)
        return res.ok

    def resolve_commit(self, ref: str) -> str | None:
        res = self.run_raw(["rev-parse", "--verify", f"{ref}^{{commit}}"], check=False, timeout=30)
        if not res.ok:
            return None
        return res.stdout_text.strip()

    def current_branch(self) -> str | None:
        res = self.run_raw(["symbolic-ref", "--short", "HEAD"], check=False, timeout=30)
        return res.stdout_text.strip() if res.ok else None

    def branch_exists(self, branch: str, cwd: Path | None = None) -> bool:
        res = self.run_raw(
            ["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=cwd, check=False, timeout=30
        )
        return res.ok

    def fetch(self, remote: str, branch: str, cwd: Path | None = None) -> str:
        self.run_raw(["fetch", remote, branch], cwd=cwd or self.repo, timeout=300)
        tip = self.run_raw(["rev-parse", "FETCH_HEAD"], cwd=cwd or self.repo, timeout=30).stdout_text.strip()
        if not tip or len(tip) != 40:
            raise GitError("fetch did not resolve a base commit")
        return tip

    def worktree_add_branch(self, branch: str, path: Path, sha: str, cwd: Path | None = None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run_raw(
            ["worktree", "add", "--no-track", "-b", branch, str(path), sha],
            cwd=cwd or self.repo,
            timeout=300,
        )

    def worktree_add_existing_branch(self, branch: str, path: Path, cwd: Path | None = None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run_raw(
            ["worktree", "add", str(path), branch],
            cwd=cwd or self.repo,
            timeout=300,
        )

    def rev_parse_head(self, cwd: Path) -> str:
        return self.run_raw(["rev-parse", "HEAD"], cwd=cwd, timeout=30).stdout_text.strip()

    def worktree_add_detached(self, path: Path, sha: str, cwd: Path | None = None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run_raw(
            ["worktree", "add", "--detach", str(path), sha],
            cwd=cwd or self.repo,
            timeout=300,
        )

    def worktree_remove(self, path: Path, force: bool = True, cwd: Path | None = None) -> bool:
        args = ["worktree", "remove"]
        if force:
            args.append("--force")
        args.append(str(path))
        res = self.run_raw(args, cwd=cwd or self.repo, check=False, timeout=120)
        return res.ok

    def worktree_prune(self, cwd: Path | None = None) -> None:
        self.run_raw(["worktree", "prune"], cwd=cwd or self.repo, check=False, timeout=120)

    def list_worktrees(self, cwd: Path | None = None) -> list[dict[str, Any]]:
        res = self.run_raw(["worktree", "list", "--porcelain"], cwd=cwd or self.repo, check=False, timeout=60)
        if not res.ok:
            return []
        out: list[dict[str, Any]] = []
        cur: dict[str, Any] = {}
        for line in res.stdout_text.splitlines():
            if not line.strip():
                if cur:
                    out.append(cur)
                    cur = {}
                continue
            if line.startswith("worktree "):
                cur["path"] = line[len("worktree ") :]
            elif line.startswith("HEAD "):
                cur["head"] = line[len("HEAD ") :]
            elif line.startswith("branch "):
                cur["branch"] = line[len("branch ") :]
            elif line.startswith("detached"):
                cur["detached"] = True
            elif line.startswith("bare"):
                cur["bare"] = True
            elif line.startswith("prunable"):
                cur["prunable"] = True
        if cur:
            out.append(cur)
        return out

    def delete_branch_force(self, branch: str) -> None:
        """Only used to clean up a partially created branch on failed first setup."""
        self.run_raw(["branch", "-D", branch], check=False, timeout=60)

    def status_porcelain(self, cwd: Path) -> str:
        return self.run_raw(["status", "--porcelain"], cwd=cwd, timeout=60).stdout_text

    def diff_name_only(self, base: str, commit: str, cwd: Path) -> list[str]:
        out = self.run_raw(["diff", "--name-only", base, commit], cwd=cwd, timeout=120).stdout_text
        return [line for line in out.splitlines() if line.strip()]

    def diff_text(self, base: str, commit: str, cwd: Path, limit: int = 200000) -> str:
        out = self.run_raw(["diff", base, commit], cwd=cwd, timeout=120).stdout_text
        if len(out) > limit:
            return out[:limit] + "\n... diff truncated ...\n"
        return out

    def is_ancestor(self, ancestor: str, descendant: str, cwd: Path) -> bool:
        res = self.run_raw(["merge-base", "--is-ancestor", ancestor, descendant], cwd=cwd, check=False, timeout=60)
        return res.ok

    def commit_count(self, base: str, commit: str, cwd: Path) -> int:
        out = self.run_raw(["rev-list", "--count", f"{base}..{commit}"], cwd=cwd, timeout=60).stdout_text.strip()
        try:
            return int(out)
        except ValueError:
            return 0

    def commit_exists(self, sha: str, cwd: Path) -> bool:
        res = self.run_raw(["cat-file", "-e", f"{sha}^{{commit}}"], cwd=cwd, check=False, timeout=30)
        return res.ok

    def reset_hard(self, cwd: Path, sha: str) -> None:
        self.run_raw(["reset", "--hard", sha], cwd=cwd, timeout=120)

    def clean_untracked(self, cwd: Path) -> None:
        self.run_raw(["clean", "-fd"], cwd=cwd, timeout=120)

    def push_branch(self, remote: str, branch: str, cwd: Path | None = None) -> ProcResult:
        if not re.fullmatch(r"factory/ticket-\d+/[a-z0-9][a-z0-9-]{0,31}", branch):
            raise GitError(f"refusing to push non-factory branch {branch!r}")
        ref = f"refs/heads/{branch}"
        return self.run_raw(
            ["push", remote, f"{ref}:{ref}"],
            cwd=cwd or self.repo,
            timeout=300,
        )

    def show_commit_summary(self, sha: str, cwd: Path | None = None) -> str:
        return self.run_raw(["show", "--stat", "--oneline", sha], cwd=cwd or self.repo, timeout=60).stdout_text

    def commit_exists_in_any(self, sha: str) -> bool:
        return self.resolve_commit(sha) is not None
