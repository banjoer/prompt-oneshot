"""Offline test fixtures: real git, local bare origin, scripted gh/ACP doubles."""
from __future__ import annotations

from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
FIXED_CLOCK = "2026-01-14T10:00:00Z"
DEFAULT_ANSWERS = {
    "base_branch": "main",
    "trigger_label": "factory:ready",
    "reply_prefix": "/switchyard",
    "validation_commands": "python3 tests/run_checks.py",
    "protected_paths": ".github/**\nsecrets/**",
    "max_concurrent_workstreams": 2,
    "max_attempts_per_workstream": 3,
    "max_attempts_per_ticket": 12,
    "escalation_preference": "ask",
    "autonomy_policy": "gated-auto",
}


def run(argv: list[str], cwd: Path, *, env: dict[str, str] | None = None, input_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        input=input_text,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        shell=False,
    )


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def default_gh_state(issues: list[dict] | None = None) -> dict:
    if issues is None:
        issues = [{
            "number": 1,
            "title": "Add a small feature",
            "body": "Implement the requested feature and validate it.",
            "author": {"login": "dana"},
            "labels": ["factory:ready"],
            "state": "OPEN",
        }]
    return {
        "repository": "acme/reports",
        "login": "dana",
        "bot_login": "switchyard-bot",
        "auth_ok": True,
        "issues": {str(issue["number"]): dict(issue) for issue in issues},
        "comments": {},
        "pulls": {},
        "reviews": {},
        "next_comment_id": 1000,
        "next_pr": 501,
        "next_review": 7001,
        "calls": [],
        "merge_commits": {},
        "branch_heads": {},
    }


@dataclass
class Fixture:
    root: Path
    repo: Path
    origin: Path
    env: dict[str, str]
    gh_state: Path
    acp_state: Path
    clock: Path
    scenario_path: Path
    answers: dict

    def read_gh(self) -> dict:
        return json.loads(self.gh_state.read_text(encoding="utf-8"))

    def write_gh(self, state: dict) -> None:
        write_json(self.gh_state, state)

    def runtime(self):
        from switchyard.engine.context import make_runtime
        return make_runtime(self.repo, self.env)

    def set_clock(self, value: str) -> None:
        self.clock.write_text(value + "\n", encoding="utf-8")

    def git(self, *args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
        cp = run(["git", *args], cwd or self.repo, env=self.env)
        if check and cp.returncode:
            raise AssertionError(f"git {args} failed: {cp.stderr}")
        return cp


def make_fixture(
    test: unittest.TestCase,
    *,
    install: bool = True,
    issues: list[dict] | None = None,
    answers: dict | None = None,
    scenario: dict | None = None,
    with_app: bool = True,
) -> Fixture:
    tmp = tempfile.TemporaryDirectory(prefix="switchyard-test-")
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    repo = root / "repo"
    origin = root / "origin.git"
    repo.mkdir()
    # Use the real blueprints and application fixture; tests exercise real installs.
    shutil.copytree(ROOT / "blueprints", repo / "blueprints")
    if with_app:
        shutil.copytree(ROOT / "tests" / "demo_project", repo, dirs_exist_ok=True)
    else:
        (repo / "tests").mkdir()
        (repo / "tests" / "run_checks.py").write_text("print('checks ok')\n", encoding="utf-8")
        (repo / "README.md").write_text("# fixture\n", encoding="utf-8")
    (repo / ".gitignore").write_text(".factory/\n__pycache__/\n*.pyc\n", encoding="utf-8")
    env = dict(os.environ)
    env.update({
        "GIT_AUTHOR_NAME": "Switchyard Tests",
        "GIT_AUTHOR_EMAIL": "tests@example.invalid",
        "GIT_COMMITTER_NAME": "Switchyard Tests",
        "GIT_COMMITTER_EMAIL": "tests@example.invalid",
        "GIT_AUTHOR_DATE": FIXED_CLOCK,
        "GIT_COMMITTER_DATE": FIXED_CLOCK,
        "GIT_TERMINAL_PROMPT": "0",
    })
    cp = run(["git", "init", "-b", "main"], repo, env=env)
    test.assertEqual(cp.returncode, 0, cp.stderr)
    run(["git", "config", "user.name", "Switchyard Tests"], repo, env=env)
    run(["git", "config", "user.email", "tests@example.invalid"], repo, env=env)
    run(["git", "add", "--", "."], repo, env=env)
    cp = run(["git", "commit", "-m", "Initial fixture"], repo, env=env)
    test.assertEqual(cp.returncode, 0, cp.stderr)
    cp = run(["git", "init", "--bare", str(origin)], root, env=env)
    test.assertEqual(cp.returncode, 0, cp.stderr)
    run(["git", "remote", "add", "origin", str(origin)], repo, env=env)
    cp = run(["git", "push", "-u", "origin", "main"], repo, env=env)
    test.assertEqual(cp.returncode, 0, cp.stderr)

    clock = root / "clock.txt"
    clock.write_text(FIXED_CLOCK + "\n", encoding="utf-8")
    gh_state = root / "gh.json"
    write_json(gh_state, default_gh_state(issues))
    acp_state = root / "acp-state"
    scenario_path = root / "scenario.json"
    write_json(scenario_path, scenario or {})
    env.update({
        "SWITCHYARD_CLOCK_FILE": str(clock),
        "SWITCHYARD_GH_CMD": json.dumps(["python3", str(ROOT / "tests" / "fakes" / "fake_gh.py")]),
        "SWITCHYARD_ACP_CMD": json.dumps(["python3", str(ROOT / "tests" / "fakes" / "fake_acp_agent.py")]),
        "SWITCHYARD_GIT_CMD": json.dumps(["git"]),
        "FAKE_GH_STATE": str(gh_state),
        "FAKE_ACP_STATE_DIR": str(acp_state),
        "FAKE_ACP_SCENARIO": str(scenario_path),
        "FAKE_ACP_TRANSCRIPT_FILE": str(root / "kickoff-transcript.jsonl"),
        "FAKE_ACP_EVIDENCE_DIR": str(root / "concurrency"),
    })
    selected_answers = dict(DEFAULT_ANSWERS)
    if answers:
        selected_answers.update(answers)
    fixture = Fixture(root, repo, origin, env, gh_state, acp_state, clock, scenario_path, selected_answers)
    if install:
        install_fixture(test, fixture)
    return fixture


def install_fixture(test: unittest.TestCase, fixture: Fixture, *, final_confirm: str = "install") -> int:
    from switchyard.kickoff import run_kickoff
    script = dict(fixture.answers)
    script["final_confirm"] = final_confirm
    path = fixture.root / f"kickoff-{len(list(fixture.root.glob('kickoff-*.json')))}.json"
    write_json(path, script)
    output = io.StringIO()
    rc = run_kickoff(fixture.repo, ui_script=path, env=fixture.env, out=output, err=output)
    test.assertEqual(rc, 0, output.getvalue())
    return rc


def add_ticket(rt, number: int = 1, *, state: str = "active", issue_rev: str = "rev-1") -> None:
    now = rt.now()
    with rt.db.tx() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO tickets(number,state,issue_rev,labels_json,cancel_requested,created_at,updated_at) VALUES(?,?,?,?,0,?,?)",
            (number, state, issue_rev, json.dumps([rt.trigger_label]), now, now),
        )
        rt.db.put_issue(number, {
            "number": number,
            "title": f"Ticket {number}",
            "body": "Untrusted ticket body",
            "labels": [rt.trigger_label],
            "state": "OPEN",
        }, conn)


def add_breakdown(rt, number: int = 1, *, ready: bool = True, version: int = 1, issue_rev: str = "rev-1", created_at: str | None = None) -> None:
    result = {
        "role": "ticket-breakdown",
        "summary": "Breakdown summary",
        "acceptance_criteria": ["Implement the change"],
        "constraints": [],
        "risks": [],
        "open_questions": [] if ready else ["Which approach?"],
        "ready": ready,
    }
    with rt.db.tx() as conn:
        conn.execute(
            "INSERT INTO breakdowns(ticket,issue_rev,version,result_json,comment_key,created_at) VALUES(?,?,?,?,?,?)",
            (number, issue_rev, version, json.dumps(result), f"breakdown:ticket-{number}:{issue_rev}:v{version}", created_at or rt.now()),
        )
        rt.db.set_meta(f"breakdown_count:{number}", version, conn)


def add_workstream(
    rt,
    number: int = 1,
    wsid: str = "main",
    *,
    state: str = "planned",
    depends_on: list[str] | None = None,
    base_sha: str | None = None,
    candidate_sha: str | None = None,
    impl_attempts: int = 0,
    pr_number: int | None = None,
) -> None:
    now = rt.now()
    with rt.db.tx() as conn:
        conn.execute(
            "INSERT INTO workstreams(ticket,id,title,summary,depends_on_json,branch,worktree,base_sha,state,candidate_sha,pr_number,impl_attempts,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                number, wsid, wsid, f"Implement {wsid}", json.dumps(depends_on or []),
                f"factory/ticket-{number}/{wsid}", f".factory/worktrees/ticket-{number}/{wsid}",
                base_sha, state, candidate_sha, pr_number, impl_attempts, now, now,
            ),
        )


def noop_plan() -> dict:
    return {"summary": "No work is needed.", "actions": [{"action": "noop", "reason": "Nothing is ready."}]}


def dispatch_plan(role: str = "ticket-breakdown", wsid: str | None = None, *, actions: list[dict] | None = None) -> dict:
    if actions is None:
        action = {"action": "dispatch", "role": role, "reason": "Selected by the test."}
        if wsid is not None:
            action["workstream_id"] = wsid
        actions = [action]
    return {"summary": "Dispatch selected work.", "actions": actions}
