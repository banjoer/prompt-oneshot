"""Deterministic, offline, end-to-end Switchyard demonstration."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from typing import Iterator

from .clock import format_ts
from .ids import reset_ids
from .kickoff import run_kickoff
from .engine.orchestrator import tick

DEMO_START = "2026-01-14T10:00:00Z"
DEMO_SEED = "switchyard-offline-demo-v1"
EXPECTED_PLAN_COUNTS = {101: 11, 102: 11, 103: 8}


def _copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(
        src,
        dst,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".factory", ".git"),
    )


def _git(project: Path, *args: str, env: dict[str, str], check: bool = True) -> subprocess.CompletedProcess:
    cp = subprocess.run(
        ["git", *args],
        cwd=project,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        shell=False,
    )
    if check and cp.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {cp.stderr.strip()}")
    return cp


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _atomic_clock(path: Path, value: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(value + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _plan_counts(db_path: Path) -> dict[int, int]:
    if not db_path.exists():
        return {}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return {
            int(ticket): int(count)
            for ticket, count in conn.execute("SELECT ticket, COUNT(*) FROM plans GROUP BY ticket")
        }
    finally:
        conn.close()


def _ticket_states(db_path: Path) -> dict[int, str]:
    if not db_path.exists():
        return {}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return {int(n): str(s) for n, s in conn.execute("SELECT number, state FROM tickets")}
    finally:
        conn.close()


def _add_human_reply(gh_state_path: Path, reply: dict) -> None:
    state = json.loads(gh_state_path.read_text(encoding="utf-8"))
    state.setdefault("comments", {})[str(reply["id"])] = dict(reply)
    _write_json(gh_state_path, state)


def _seed_gh_state(path: Path, scenario: dict) -> None:
    issues = {
        str(issue["number"]): dict(issue)
        for issue in scenario["issues"]
    }
    state = {
        "repository": scenario.get("repository", "acme/reports"),
        "login": "dana",
        "bot_login": "switchyard-bot",
        "auth_ok": True,
        "issues": issues,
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
    _write_json(path, state)


def _verify_demo_evidence(project: Path, demo_dir: Path) -> None:
    """Fail closed if the canned plan list completed without the required outcomes."""
    db_path = project / ".factory" / "state" / "switchyard.db"
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        states = {
            (int(row["ticket"]), str(row["id"])): str(row["state"])
            for row in conn.execute("SELECT ticket,id,state FROM workstreams")
        }
        expected = {
            (101, "csv-writer"): "merged",
            (101, "cli-flag"): "merged",
            (101, "docs"): "review_clean",
            (102, "rounding"): "merged",
            (103, "currency"): "review_clean",
        }
        if states != expected:
            raise RuntimeError(f"demo workstream outcomes mismatch: {states}")
        if conn.execute("SELECT 1 FROM plans WHERE ticket=101 AND status='rejected' AND reason='capacity_exceeded'").fetchone() is None:
            raise RuntimeError("demo lacks the three-dispatch capacity_exceeded rejection")
        if conn.execute("SELECT 1 FROM gates WHERE ticket=102 AND kind='validation' AND passed=0 AND reason='contradictory_validation'").fetchone() is None:
            raise RuntimeError("demo lacks contradictory_validation evidence")
        if conn.execute("SELECT 1 FROM gates WHERE ticket=102 AND kind='review' AND verdict='changes_requested'").fetchone() is None:
            raise RuntimeError("demo lacks changes_requested review evidence")
        if conn.execute("SELECT 1 FROM gates WHERE ticket=102 AND kind='review' AND verdict='clean' AND passed=1").fetchone() is None:
            raise RuntimeError("demo lacks clean review after rework")
        if conn.execute("SELECT 1 FROM breakdowns WHERE ticket=103 AND version=2 AND json_extract(result_json,'$.ready')=1").fetchone() is None:
            raise RuntimeError("demo lacks ready breakdown v2 after the human reply")
        decisions = [json.loads(row[0]) for row in conn.execute("SELECT data_json FROM timeline WHERE kind='decision' AND data_json IS NOT NULL")]
        if not any(d.get("decision") == "request_merge" and d.get("reason") == "gates_not_satisfied" for d in decisions):
            raise RuntimeError("demo lacks early merge refusal")
        if not any(d.get("decision") == "request_merge" and d.get("result") == "merged" for d in decisions):
            raise RuntimeError("demo lacks a permitted gated merge")
        question = conn.execute("SELECT state,answer_comment_id FROM questions WHERE ticket=103").fetchone()
        if question is None or question["state"] != "answered" or str(question["answer_comment_id"]) != "9001":
            raise RuntimeError("demo human question was not answered by comment 9001")
    finally:
        conn.close()
    gh = json.loads((demo_dir / "gh-state.json").read_text(encoding="utf-8"))
    if sum(len(items) for items in gh.get("reviews", {}).values()) < 6:
        raise RuntimeError("demo did not post the expected PR reviews")
    groups = list((demo_dir / "concurrency" / "groups").glob("ticket-101-impl-batch/*.json"))
    if len(groups) != 2:
        raise RuntimeError("demo lacks two-worker concurrency evidence")
    evidence = [json.loads(path.read_text(encoding="utf-8")) for path in groups]
    if not all(item.get("synchronized") and len(item.get("arrived", [])) == 2 for item in evidence):
        raise RuntimeError("demo implementation workers did not synchronize concurrently")


def _prepare_project(toolkit: Path, demo_dir: Path, env: dict[str, str]) -> tuple[Path, Path]:
    project = demo_dir / "project"
    origin = demo_dir / "origin.git"
    project.mkdir(parents=True)
    for name in ("bin", "switchyard", "blueprints"):
        _copy_tree(toolkit / name, project / name)
    _copy_tree(toolkit / "tests" / "fakes", project / "tests" / "fakes")
    # The sample application lives at the repository root alongside the toolkit.
    _copy_tree(toolkit / "tests" / "demo_project", project)
    shutil.copy2(toolkit / ".gitignore", project / ".gitignore")
    (project / "KICKOFF.md").write_text(
        "# Demo kickoff\n\nThis deterministic project uses the real toolkit interview and install.\n",
        encoding="utf-8",
    )
    (project / "README.md").write_text(
        "# Switchyard offline demo project\n\nA tiny reports and billing application driven by the real factory engine.\n",
        encoding="utf-8",
    )
    _git(project, "init", "-b", "main", env=env)
    _git(project, "config", "user.name", "Switchyard Demo", env=env)
    _git(project, "config", "user.email", "switchyard-demo@example.invalid", env=env)
    _git(project, "add", "--", ".", env=env)
    _git(project, "commit", "-m", "Seed deterministic reports project", env=env)
    subprocess.run(
        ["git", "init", "--bare", str(origin)],
        cwd=demo_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
        shell=False,
    )
    _git(project, "remote", "add", "origin", str(origin), env=env)
    _git(project, "push", "-u", "origin", "main", env=env)
    return project, origin


@contextmanager
def _environment(env: dict[str, str]) -> Iterator[None]:
    """Make fake-adapter settings visible to ACP children and deterministic ids."""
    old = dict(os.environ)
    try:
        os.environ.clear()
        os.environ.update(env)
        reset_ids()
        yield
    finally:
        os.environ.clear()
        os.environ.update(old)
        reset_ids()


def run_demo(repo: Path, *, env: dict[str, str] | None = None) -> int:
    """Run the complete canned scenario and emit one self-contained report."""
    outer_repo = Path(repo).resolve()
    toolkit = Path(__file__).resolve().parent.parent
    demo_dir = outer_repo / ".factory" / "demo"
    if demo_dir.exists():
        shutil.rmtree(demo_dir)
    demo_dir.mkdir(parents=True)
    report_path = demo_dir / "report.html"
    clock_path = demo_dir / "clock.txt"
    _atomic_clock(clock_path, DEMO_START)

    base_env = dict(os.environ if env is None else env)
    for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
        base_env.pop(key, None)
    base_env.update(
        {
            "SWITCHYARD_CLOCK_FILE": str(clock_path),
            "SWITCHYARD_DETERMINISTIC_SEED": DEMO_SEED,
            "GIT_AUTHOR_NAME": "Switchyard Demo",
            "GIT_AUTHOR_EMAIL": "switchyard-demo@example.invalid",
            "GIT_COMMITTER_NAME": "Switchyard Demo",
            "GIT_COMMITTER_EMAIL": "switchyard-demo@example.invalid",
            "GIT_AUTHOR_DATE": DEMO_START,
            "GIT_COMMITTER_DATE": DEMO_START,
            "GIT_TERMINAL_PROMPT": "0",
        }
    )

    try:
        with _environment(base_env):
            project, origin = _prepare_project(toolkit, demo_dir, base_env)
            scenario_path = project / "tests" / "fakes" / "scenario.json"
            scenario = json.loads(scenario_path.read_text(encoding="utf-8"))
            gh_state = demo_dir / "gh-state.json"
            _seed_gh_state(gh_state, scenario)
            acp_state = demo_dir / "acp-state"
            transcript = demo_dir / "kickoff-transcript.jsonl"
            evidence = demo_dir / "concurrency"
            fake_gh = str(project / "tests" / "fakes" / "fake_gh.py")
            fake_acp = str(project / "tests" / "fakes" / "fake_acp_agent.py")
            base_env.update(
                {
                    "FAKE_GH_STATE": str(gh_state),
                    "FAKE_ACP_SCENARIO": str(scenario_path),
                    "FAKE_ACP_STATE_DIR": str(acp_state),
                    "FAKE_ACP_TRANSCRIPT_FILE": str(transcript),
                    "FAKE_ACP_EVIDENCE_DIR": str(evidence),
                    "SWITCHYARD_GH_CMD": json.dumps(["python3", fake_gh]),
                    "SWITCHYARD_ACP_CMD": json.dumps(["python3", fake_acp]),
                    "SWITCHYARD_GIT_CMD": json.dumps(["git"]),
                }
            )
            os.environ.update(base_env)

            answers = dict(scenario["kickoff_answers"])
            declined = dict(answers)
            declined["autonomy_policy"] = {"action": "decline"}
            declined["final_confirm"] = "install"
            declined_script = demo_dir / "kickoff-declined.json"
            accepted_script = demo_dir / "kickoff-accepted.json"
            _write_json(declined_script, declined)
            accepted = dict(answers)
            accepted["final_confirm"] = "install"
            _write_json(accepted_script, accepted)

            kickoff_output = io.StringIO()
            declined_rc = run_kickoff(
                project,
                ui_script=declined_script,
                env=base_env,
                out=kickoff_output,
                err=kickoff_output,
            )
            if declined_rc != 10 or (project / ".factory" / "active").exists():
                raise RuntimeError("demo declined kickoff did not preserve the uninstalled state")
            accepted_rc = run_kickoff(
                project,
                ui_script=accepted_script,
                env=base_env,
                out=kickoff_output,
                err=kickoff_output,
            )
            if accepted_rc != 0:
                raise RuntimeError(f"demo accepted kickoff failed ({accepted_rc}):\n{kickoff_output.getvalue()}")

            current = datetime(2026, 1, 14, 10, 0, 0, tzinfo=timezone.utc)
            tick_output = io.StringIO()
            human_reply_added = False
            blocked_ticks = 0
            history: list[dict] = []
            db_path = project / ".factory" / "state" / "switchyard.db"
            for tick_number in range(1, 61):
                current += timedelta(seconds=60)
                stamp = format_ts(current)
                _atomic_clock(clock_path, stamp)
                os.environ["GIT_AUTHOR_DATE"] = stamp
                os.environ["GIT_COMMITTER_DATE"] = stamp
                base_env["GIT_AUTHOR_DATE"] = stamp
                base_env["GIT_COMMITTER_DATE"] = stamp
                before = _plan_counts(db_path)
                rc = tick(project, env=base_env, out=tick_output, err=tick_output)
                states = _ticket_states(db_path)
                after = _plan_counts(db_path)
                history.append(
                    {
                        "tick": tick_number,
                        "clock": stamp,
                        "exit_code": rc,
                        "plans_before": before,
                        "plans_after": after,
                        "ticket_states": states,
                        "ticket_103_blocked": states.get(103) in {"needs_human", "parked", "stopped"},
                    }
                )
                if rc != 0:
                    raise RuntimeError(f"demo tick {tick_number} failed ({rc}):\n{tick_output.getvalue()}")
                if states.get(103) == "needs_human" and not human_reply_added:
                    blocked_ticks += 1
                    if blocked_ticks >= 2:
                        _add_human_reply(gh_state, scenario["human_reply"])
                        human_reply_added = True
                if all(after.get(number, 0) >= count for number, count in EXPECTED_PLAN_COUNTS.items()):
                    break
            else:
                raise RuntimeError(f"demo scenario did not finish: plans={_plan_counts(db_path)}")

            if not human_reply_added:
                raise RuntimeError("demo never delivered its human reply")
            _verify_demo_evidence(project, demo_dir)
            _write_json(demo_dir / "run-summary.json", {"ticks": history})
            (demo_dir / "kickoff-output.txt").write_text(kickoff_output.getvalue(), encoding="utf-8")
            (demo_dir / "tick-output.txt").write_text(tick_output.getvalue(), encoding="utf-8")
            from .report import generate_demo_report

            generate_demo_report(
                toolkit=toolkit,
                demo_dir=demo_dir,
                project=project,
                origin=origin,
                output=report_path,
                scenario=scenario,
                env=base_env,
            )
    except Exception as exc:
        print(f"switchyard: demo failed: {exc}", file=sys.stderr)
        return 1

    print(f"DEMO_REPORT={report_path.relative_to(outer_repo)}")
    print(f"DEMO_PROJECT={project.relative_to(outer_repo)}")
    return 0
