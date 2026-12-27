#!/usr/bin/env python3
"""Deterministic fake `gh` CLI backed by one JSON state file.

Used only by tests/demo. Implements the operations the real GhAdapter uses,
with deterministic ids and a local JSON state store (no network).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_common import FileLock, load_json_locked, next_counter, save_json_locked, sha256_hex, read_clock


def default_state() -> dict:
    return {
        "repository": "acme/reports",
        "login": "dana",
        "bot_login": "switchyard-bot",
        "auth_ok": True,
        "issues": {},
        "comments": {},
        "pulls": {},
        "reviews": {},
        "next_comment_id": 1000,
        "next_pr": 501,
        "next_review": 7001,
        "calls": [],
        "merge_commits": {},
    }


def state_path() -> Path:
    p = os.environ.get("FAKE_GH_STATE")
    if p:
        return Path(p)
    return Path.cwd() / ".factory" / "tmp" / "fake-gh-state.json"


def load_state() -> dict:
    p = state_path()
    lock = Path(str(p) + ".lock")
    with FileLock(lock):
        if not p.exists():
            st = default_state()
            save_json_locked(p, st)
            return st
        with open(p, "r", encoding="utf-8") as fh:
            st = json.load(fh)
    base = default_state()
    for k, v in base.items():
        st.setdefault(k, v)
    return st


def save_state(st: dict) -> None:
    save_json_locked(state_path(), st)


def out_json(obj) -> None:
    sys.stdout.write(json.dumps(obj, sort_keys=True) + "\n")


def resolve_head(st: dict, branch: str) -> str | None:
    heads = st.get("branch_heads", {})
    if branch in heads:
        return heads[branch]
    try:
        cp = subprocess.run(
            ["git", "rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}"],
            cwd=os.getcwd(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            shell=False,
        )
        if cp.returncode == 0:
            return cp.stdout.strip()
    except Exception:
        pass
    return None


def issue_comments_for(st: dict, number: int) -> list[dict]:
    comments = []
    for cid, c in st.get("comments", {}).items():
        try:
            if int(c.get("issue", -1)) == int(number):
                comments.append(dict(c))
        except (TypeError, ValueError):
            continue
    comments.sort(key=lambda c: int(c.get("id", 0)))
    return comments


def public_issue(st: dict, issue: dict, include_comments: bool = True) -> dict:
    number = int(issue["number"])
    obj = {
        "number": number,
        "title": issue.get("title", ""),
        "body": issue.get("body", ""),
        "author": issue.get("author", {"login": "dana"}),
        "labels": list(issue.get("labels", [])),
        "state": issue.get("state", "OPEN"),
        "updatedAt": issue.get("updatedAt", "2026-01-14T10:00:00Z"),
    }
    if include_comments:
        obj["comments"] = issue_comments_for(st, number)
    return obj


def public_pr(st: dict, pr: dict) -> dict:
    num = int(pr["number"])
    reviews = st.get("reviews", {}).get(str(num), [])
    obj = {
        "number": num,
        "url": pr.get("url", f"https://github.com/{st.get('repository', 'acme/reports')}/pull/{num}"),
        "state": pr.get("state", "OPEN"),
        "merged": bool(pr.get("merged", False)),
        "closed": bool(pr.get("closed", pr.get("state", "OPEN") != "OPEN")),
        "mergeCommit": pr.get("mergeCommit"),
        "headRefName": pr.get("headRefName", ""),
        "headRefOid": pr.get("headRefOid", ""),
        "baseRefName": pr.get("baseRefName", "main"),
        "mergeable": pr.get("mergeable", "MERGEABLE"),
        "title": pr.get("title", ""),
        "body": pr.get("body", ""),
        "reviews": reviews,
        "statusCheckRollup": pr.get("statusCheckRollup", []),
    }
    return obj


def find_flag(args: list[str], name: str) -> str | None:
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


def main(argv: list[str]) -> int:
    st = load_state()
    clk = read_clock()
    st.setdefault("calls", []).append({"argv": argv, "at": clk})
    try:
        rc = dispatch(st, argv, clk)
    finally:
        save_state(st)
    return rc


def dispatch(st: dict, argv: list[str], clk: str) -> int:
    if not argv:
        print("fake gh: usage", file=sys.stderr)
        return 2
    if argv[:2] == ["auth", "status"]:
        if st.get("auth_ok", True):
            print("github.com\n  ✓ Logged in to github.com account dana (fake)", file=sys.stderr)
            return 0
        print("You are not logged into any GitHub hosts.", file=sys.stderr)
        return 1
    if argv[0] == "repo" and len(argv) >= 3 and argv[1] == "view":
        out_json({"nameWithOwner": st.get("repository", "acme/reports")})
        return 0
    if argv[0] == "api":
        return api(st, argv, clk)
    if argv[0] == "issue":
        return issue_cmd(st, argv)
    if argv[0] == "pr":
        return pr_cmd(st, argv, clk)
    print(f"fake gh: unsupported command {argv}", file=sys.stderr)
    return 2


def api(st: dict, argv: list[str], clk: str) -> int:
    method = "GET"
    path = None
    input_stdin = False
    i = 1
    while i < len(argv):
        a = argv[i]
        if a in ("-X", "--method") and i + 1 < len(argv):
            method = argv[i + 1].upper()
            i += 2
        elif a in ("--input", "-f", "--raw-field"):
            if a == "--input":
                input_stdin = argv[i + 1] == "-"
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            path = a
            i += 1
    body = None
    if input_stdin or (not sys.stdin.isatty() and method in ("POST", "PATCH", "PUT")):
        raw = sys.stdin.read()
        if raw.strip():
            try:
                body = json.loads(raw)
            except ValueError:
                print("fake gh: invalid JSON input", file=sys.stderr)
                return 1
    if path == "user":
        out_json({"login": st.get("login", "dana")})
        return 0
    segs = [unquote(s) for s in (path or "").split("/") if s]
    # repos/{owner}/{repo}/...
    if len(segs) >= 4 and segs[0] == "repos":
        rest = segs[3:]
    else:
        rest = segs
    # PATCH repos/{repo}/issues/comments/{comment_id}
    if len(rest) >= 4 and rest[0] == "issues" and rest[1] == "comments" and method == "PATCH":
        cid = rest[2]
        comment = st["comments"].get(str(cid))
        if comment is None:
            print("fake gh: comment not found", file=sys.stderr)
            return 1
        comment["body"] = (body or {}).get("body", comment.get("body", ""))
        out_json(comment)
        return 0
    if rest[:2] == ["issues", rest[1] if len(rest) > 1 else ""] and len(rest) >= 3:
        try:
            num = int(rest[1])
        except ValueError:
            num = -1
        issue = st["issues"].get(str(num))
        if issue is None:
            print("fake gh: issue not found", file=sys.stderr)
            return 1
        if rest[2] == "comments" and len(rest) == 3 and method == "POST":
            cid = int(st.get("next_comment_id", 1000))
            st["next_comment_id"] = cid + 1
            comment = {
                "id": cid,
                "issue": num,
                "author": {"login": st.get("bot_login", "switchyard-bot")},
                "body": (body or {}).get("body", ""),
                "createdAt": clk,
            }
            st["comments"][str(cid)] = comment
            out_json(comment)
            return 0
        if rest[3:4] == ["comments"] and len(rest) >= 5:
            cid = rest[4]
            comment = st["comments"].get(str(cid))
            if comment is None:
                print("fake gh: comment not found", file=sys.stderr)
                return 1
            if method == "PATCH":
                comment["body"] = (body or {}).get("body", comment.get("body", ""))
                out_json(comment)
                return 0
        if rest[2] == "labels":
            labels = list(issue.get("labels", []))
            if len(rest) == 3 and method in ("POST", "PUT"):
                for lbl in (body or {}).get("labels", []) or []:
                    if lbl not in labels:
                        labels.append(lbl)
                issue["labels"] = labels
                out_json(labels)
                return 0
            if len(rest) >= 4 and method == "DELETE":
                label = rest[3]
                labels = [l for l in labels if l != label]
                issue["labels"] = labels
                out_json(labels)
                return 0
    if rest[:2] == ["issues", str(rest[1]) if len(rest) > 1 else ""] and len(rest) >= 4 and rest[2] == "comments" and method == "PATCH":
        cid = rest[3]
        comment = st["comments"].get(str(cid))
        if comment is None:
            print("fake gh: comment not found", file=sys.stderr)
            return 1
        comment["body"] = (body or {}).get("body", comment.get("body", ""))
        out_json(comment)
        return 0
    if len(rest) >= 3 and rest[0] == "pulls":
        num = int(rest[1])
        pr = st["pulls"].get(str(num))
        if pr is None:
            print("fake gh: pr not found", file=sys.stderr)
            return 1
        if rest[2] == "reviews":
            if method == "GET":
                out_json(st.get("reviews", {}).get(str(num), []))
                return 0
            if method == "POST":
                data = body or {}
                event = data.get("event", "COMMENT")
                if event != "COMMENT":
                    print("fake gh: only COMMENT review events are allowed", file=sys.stderr)
                    return 1
                rid = int(st.get("next_review", 7001))
                st["next_review"] = rid + 1
                review = {
                    "id": rid,
                    "body": data.get("body", ""),
                    "state": "COMMENTED",
                    "event": "COMMENT",
                    "commit_id": data.get("commit_id"),
                    "user": {"login": st.get("bot_login", "switchyard-bot")},
                    "submitted_at": clk,
                }
                st.setdefault("reviews", {}).setdefault(str(num), []).append(review)
                out_json(review)
                return 0
    print(f"fake gh: unsupported api call {method} {path}", file=sys.stderr)
    return 2


def issue_cmd(st: dict, argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "list":
        state_filter = find_flag(argv, "--state") or "open"
        label = find_flag(argv, "--label")
        issues = []
        for num, issue in st.get("issues", {}).items():
            stt = issue.get("state", "OPEN")
            if state_filter != "all":
                want = state_filter.upper()
                if stt.upper() != want:
                    continue
            if label and label not in issue.get("labels", []):
                continue
            issues.append(public_issue(st, issue))
        issues.sort(key=lambda i: int(i["number"]))
        out_json(issues)
        return 0
    if len(argv) >= 3 and argv[1] == "view":
        num = int(argv[2])
        issue = st.get("issues", {}).get(str(num))
        if issue is None:
            print("fake gh: issue not found", file=sys.stderr)
            return 1
        out_json(public_issue(st, issue))
        return 0
    print(f"fake gh: unsupported issue command {argv}", file=sys.stderr)
    return 2


def pr_cmd(st: dict, argv: list[str], clk: str) -> int:
    if len(argv) >= 2 and argv[1] == "list":
        state_filter = (find_flag(argv, "--state") or "open").lower()
        head = find_flag(argv, "--head")
        out = []
        for key, pr in sorted(st.get("pulls", {}).items(), key=lambda kv: int(kv[0])):
            pstate = pr.get("state", "OPEN").lower()
            if state_filter != "all" and pstate != state_filter:
                continue
            if head and pr.get("headRefName") != head:
                continue
            out.append(public_pr(st, pr))
        out_json(out)
        return 0
    if len(argv) >= 3 and argv[1] == "create":
        base = find_flag(argv, "--base") or "main"
        head = find_flag(argv, "--head") or ""
        title = find_flag(argv, "--title") or ""
        body = sys.stdin.read()
        # Reuse an existing OPEN PR for the same head (idempotent double).
        for key, pr in sorted(st.get("pulls", {}).items(), key=lambda kv: int(kv[0])):
            if pr.get("headRefName") == head and pr.get("state", "OPEN") == "OPEN":
                pr["body"] = body
                pr["title"] = title
                print(pr.get("url", f"https://github.com/{st.get('repository', 'acme/reports')}/pull/{pr['number']}"))
                return 0
        num = int(st.get("next_pr", 501))
        st["next_pr"] = num + 1
        head_sha = resolve_head(st, head) or st.get("branch_heads", {}).get(head, "")
        url = f"https://github.com/{st.get('repository', 'acme/reports')}/pull/{num}"
        pr = {
            "number": num,
            "url": url,
            "state": "OPEN",
            "merged": False,
            "closed": False,
            "mergeCommit": None,
            "headRefName": head,
            "headRefOid": head_sha,
            "baseRefName": base,
            "mergeable": st.get("mergeable_default", "MERGEABLE"),
            "title": title,
            "body": body,
            "createdAt": clk,
        }
        st.setdefault("pulls", {})[str(num)] = pr
        st.setdefault("reviews", {})[str(num)] = []
        print(url)
        return 0
    if len(argv) >= 3 and argv[1] == "view":
        num = int(argv[2])
        pr = st.get("pulls", {}).get(str(num))
        if pr is None:
            print("fake gh: pr not found", file=sys.stderr)
            return 1
        out_json(public_pr(st, pr))
        return 0
    if len(argv) >= 3 and argv[1] == "edit":
        num = int(argv[2])
        pr = st.get("pulls", {}).get(str(num))
        if pr is None:
            print("fake gh: pr not found", file=sys.stderr)
            return 1
        body = sys.stdin.read()
        pr["body"] = body
        title = find_flag(argv, "--title")
        if title is not None:
            pr["title"] = title
        # A push followed by a PR body update refreshes the head like GitHub would.
        if pr.get("state") == "OPEN":
            new_head = resolve_head(st, pr.get("headRefName", ""))
            if new_head:
                pr["headRefOid"] = new_head
        return 0
    if len(argv) >= 3 and argv[1] == "merge":
        num = int(argv[2])
        pr = st.get("pulls", {}).get(str(num))
        if pr is None:
            print("fake gh: pr not found", file=sys.stderr)
            return 1
        if "--delete-branch" in argv:
            print("fake gh: --delete-branch is not allowed by the factory contract", file=sys.stderr)
            return 1
        if pr.get("state") != "OPEN" or pr.get("merged"):
            print("fake gh: PR is not open", file=sys.stderr)
            return 1
        sha = find_flag(argv, "--match-head-commit")
        if sha and pr.get("headRefOid") != sha:
            print("fake gh: head branch was modified", file=sys.stderr)
            return 1
        if pr.get("mergeable") != "MERGEABLE":
            print("fake gh: PR is not mergeable", file=sys.stderr)
            return 1
        method = "squash"
        for m in ("squash", "merge", "rebase"):
            if f"--{m}" in argv:
                method = m
        merge_sha = sha256_hex(f"merge:{st.get('repository')}:{num}:{method}:{sha or ''}:{clk}")[:40]
        pr["state"] = "MERGED"
        pr["merged"] = True
        pr["closed"] = True
        pr["mergeCommit"] = {"oid": merge_sha}
        pr["mergeMethod"] = method
        st.setdefault("merge_commits", {})[str(num)] = merge_sha
        print(f"Merged pull request #{num} ({method})")
        return 0
    print(f"fake gh: unsupported pr command {argv}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:
        print(f"fake gh internal error: {exc}", file=sys.stderr)
        sys.exit(99)
