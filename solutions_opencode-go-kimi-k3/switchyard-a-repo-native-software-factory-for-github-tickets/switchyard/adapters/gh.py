"""GitHub adapter implemented through the ``gh`` CLI (argv only)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .commands import ProcResult, run_process, strip_secrets_env


class GhError(RuntimeError):
    pass


class GhAdapter:
    def __init__(self, argv: list[str], repo: Path, env: dict | None = None):
        self.argv = list(argv)
        self.repo = Path(repo)
        self.base_env = strip_secrets_env(env)
        self.base_env.setdefault("GH_PROMPT_DISABLED", "1")
        self._repo_name: str | None = None

    def run(self, args: list[str], *, input_text: str | None = None, timeout: float = 120, check: bool = True) -> ProcResult:
        res = run_process(self.argv + args, self.repo, env=self.base_env, timeout=timeout, input_text=input_text)
        if check and not res.ok:
            raise GhError(
                f"gh {' '.join(args)} failed (rc={res.returncode}, timeout={res.timed_out}): {res.stderr_text.strip()}"
            )
        return res

    def run_json(self, args: list[str], *, input_obj: Any = None, timeout: float = 120) -> Any:
        input_text = json.dumps(input_obj, sort_keys=True) if input_obj is not None else None
        res = self.run(args, input_text=input_text, timeout=timeout)
        text = res.stdout_text.strip()
        if not text:
            return None
        try:
            return json.loads(text)
        except ValueError as exc:
            raise GhError(f"gh returned non-JSON for {' '.join(args)}: {exc}") from exc

    def auth_status(self) -> bool:
        return self.run(["auth", "status"], check=False, timeout=30).ok

    def current_login(self) -> str:
        data = self.run_json(["api", "user"])
        if isinstance(data, dict) and isinstance(data.get("login"), str):
            return data["login"]
        raise GhError("gh api user returned no login")

    def repo_name(self) -> str:
        if self._repo_name is None:
            data = self.run_json(["repo", "view", "--json", "nameWithOwner"])
            if not isinstance(data, dict) or not isinstance(data.get("nameWithOwner"), str):
                raise GhError("gh repo view returned no nameWithOwner")
            self._repo_name = data["nameWithOwner"]
        return self._repo_name

    @staticmethod
    def _normalize_labels(labels: Any) -> list[str]:
        out = []
        if isinstance(labels, list):
            for item in labels:
                if isinstance(item, str):
                    out.append(item)
                elif isinstance(item, dict) and isinstance(item.get("name"), str):
                    out.append(item["name"])
        return out

    def list_open_issues(self, label: str) -> list[dict[str, Any]]:
        data = self.run_json(
            [
                "issue",
                "list",
                "--state",
                "open",
                "--label",
                label,
                "--limit",
                "100",
                "--json",
                "number,title,body,labels,state,author,updatedAt,comments",
            ]
        )
        if not isinstance(data, list):
            raise GhError("gh issue list did not return a list")
        out = []
        for item in data:
            if not isinstance(item, dict):
                continue
            item = dict(item)
            item["labels"] = self._normalize_labels(item.get("labels"))
            comments = item.get("comments")
            if not isinstance(comments, list):
                item["comments"] = []
            out.append(item)
        return out

    def view_issue(self, number: int) -> dict[str, Any]:
        data = self.run_json(
            [
                "issue",
                "view",
                str(number),
                "--json",
                "number,title,body,labels,state,author,updatedAt,comments",
            ]
        )
        if not isinstance(data, dict):
            raise GhError("gh issue view did not return an object")
        data = dict(data)
        data["labels"] = self._normalize_labels(data.get("labels"))
        if not isinstance(data.get("comments"), list):
            data["comments"] = []
        return data

    def issue_comments(self, number: int) -> list[dict[str, Any]]:
        data = self.run_json(["issue", "view", str(number), "--json", "comments"])
        if not isinstance(data, dict) or not isinstance(data.get("comments"), list):
            return []
        return data["comments"]

    def create_issue_comment(self, number: int, body: str) -> dict[str, Any]:
        repo = self.repo_name()
        data = self.run_json(
            ["api", "-X", "POST", f"repos/{repo}/issues/{number}/comments", "--input", "-"],
            input_obj={"body": body},
        )
        if not isinstance(data, dict):
            raise GhError("comment create returned no object")
        return data

    def update_issue_comment(self, comment_id: str | int, body: str) -> dict[str, Any]:
        repo = self.repo_name()
        data = self.run_json(
            ["api", "-X", "PATCH", f"repos/{repo}/issues/comments/{comment_id}", "--input", "-"],
            input_obj={"body": body},
        )
        if not isinstance(data, dict):
            raise GhError("comment update returned no object")
        return data

    def edit_labels(self, number: int, add: list[str], remove: list[str]) -> None:
        repo = self.repo_name()
        if add:
            self.run_json(
                ["api", "-X", "POST", f"repos/{repo}/issues/{number}/labels", "--input", "-"],
                input_obj={"labels": add},
            )
        for label in remove:
            self.run_json(
                ["api", "-X", "DELETE", f"repos/{repo}/issues/{number}/labels/{quote(label, safe='')}"]
            )

    def _pr_fields(self) -> str:
        return (
            "number,url,state,merged,mergeCommit,headRefName,headRefOid,baseRefName,"
            "mergeable,title,body,reviews,statusCheckRollup,closed"
        )

    def list_prs(self, head: str | None = None, state: str = "open") -> list[dict[str, Any]]:
        args = ["pr", "list", "--state", state, "--limit", "100", "--json", self._pr_fields()]
        if head:
            args += ["--head", head]
        data = self.run_json(args)
        if not isinstance(data, list):
            raise GhError("gh pr list did not return a list")
        return [d for d in data if isinstance(d, dict)]

    def find_pr_by_head(self, head: str) -> dict[str, Any] | None:
        for pr in self.list_prs(head=head, state="open"):
            if pr.get("headRefName") == head:
                return pr
        return None

    def create_pr(self, base: str, head: str, title: str, body: str) -> dict[str, Any]:
        res = self.run(
            ["pr", "create", "--base", base, "--head", head, "--title", title, "--body-file", "-"],
            input_text=body,
        )
        url = ""
        for line in res.stdout_text.splitlines():
            line = line.strip()
            if "/pull/" in line:
                url = line
        number = None
        if "/pull/" in url:
            tail = url.rsplit("/pull/", 1)[1].split("/")[0].split("?")[0]
            if tail.isdigit():
                number = int(tail)
        if number is None:
            pr = self.find_pr_by_head(head)
            if pr and isinstance(pr.get("number"), int):
                number = pr["number"]
        if number is None:
            raise GhError("gh pr create did not return a pull request number")
        return self.view_pr(number)

    def view_pr(self, number: int) -> dict[str, Any]:
        data = self.run_json(["pr", "view", str(number), "--json", self._pr_fields()])
        if not isinstance(data, dict):
            raise GhError("gh pr view did not return an object")
        return data

    def edit_pr_body(self, number: int, body: str) -> dict[str, Any]:
        self.run(["pr", "edit", str(number), "--body-file", "-"], input_text=body)
        return self.view_pr(number)

    def list_reviews(self, number: int) -> list[dict[str, Any]]:
        repo = self.repo_name()
        data = self.run_json(["api", f"repos/{repo}/pulls/{number}/reviews"])
        if not isinstance(data, list):
            return []
        return [d for d in data if isinstance(d, dict)]

    def create_review(self, number: int, commit_sha: str, body: str) -> dict[str, Any]:
        repo = self.repo_name()
        data = self.run_json(
            ["api", "-X", "POST", f"repos/{repo}/pulls/{number}/reviews", "--input", "-"],
            input_obj={"body": body, "event": "COMMENT", "commit_id": commit_sha},
        )
        if not isinstance(data, dict):
            raise GhError("review create returned no object")
        return data

    def merge_pr(self, number: int, method: str, sha: str) -> ProcResult:
        if method not in ("squash", "merge", "rebase"):
            raise GhError(f"invalid merge method {method}")
        return self.run(
            ["pr", "merge", str(number), f"--{method}", "--match-head-commit", sha],
            check=False,
            timeout=120,
        )
