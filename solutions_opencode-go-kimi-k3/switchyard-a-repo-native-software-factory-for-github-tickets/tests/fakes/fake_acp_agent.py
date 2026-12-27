#!/usr/bin/env python3
"""Scripted ACP agent double for Switchyard tests and the offline demo.

Speaks the normative newline-delimited JSON-RPC subset: initialize,
session/new, optional session/load, session/prompt, streamed session/update
agent_message_chunk notifications, session/request_permission server requests,
kickoff elicitation/create forms and session/cancel notifications.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_common import (
    FileLock,
    append_jsonl_locked,
    next_counter,
    read_clock,
    sha256_hex,
)

MANDATORY_KEYS = [
    "base_branch",
    "trigger_label",
    "reply_prefix",
    "validation_commands",
    "protected_paths",
    "max_concurrent_workstreams",
    "max_attempts_per_workstream",
    "max_attempts_per_ticket",
    "escalation_preference",
    "autonomy_policy",
]

TITLES = {
    "base_branch": "Base branch",
    "trigger_label": "Trigger label",
    "reply_prefix": "Reply prefix",
    "validation_commands": "Validation commands (one per line)",
    "protected_paths": "Protected paths (one per line; none or - for empty)",
    "max_concurrent_workstreams": "Max concurrent workstreams (1-8)",
    "max_attempts_per_workstream": "Max attempts per workstream (1-10)",
    "max_attempts_per_ticket": "Max attempts per ticket (1-30)",
    "escalation_preference": "Escalation preference (ask | park | stop)",
    "autonomy_policy": "Autonomy / merge policy (human-only | gated-auto)",
}

DESCRIPTIONS = {
    "base_branch": "Existing branch that factory PRs target.",
    "trigger_label": "Label that opts an open issue into the factory.",
    "reply_prefix": "Issue comment prefix for human replies, e.g. /switchyard",
    "validation_commands": "Commands run without a shell in a detached gate worktree.",
    "protected_paths": "Repository-relative globs workers must not change.",
    "max_concurrent_workstreams": "Maximum workers dispatched in one batch.",
    "max_attempts_per_workstream": "Maximum implementation attempts per workstream.",
    "max_attempts_per_ticket": "Maximum worker runs per ticket.",
    "escalation_preference": "ask opens a question; park blocks until any reply; stop requires resume.",
    "autonomy_policy": "human-only never merges; gated-auto merges only after every gate.",
}


def ensure_state_dir() -> Path:
    p = Path(os.environ.get("FAKE_ACP_STATE_DIR") or (Path.cwd() / ".factory" / "tmp" / "fake-acp-state"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def transcript_path() -> Path:
    p = os.environ.get("FAKE_ACP_TRANSCRIPT_FILE")
    if p:
        return Path(p)
    return ensure_state_dir() / "kickoff-transcript.jsonl"


def evidence_dir() -> Path:
    p = os.environ.get("FAKE_ACP_EVIDENCE_DIR")
    if p:
        return Path(p)
    return ensure_state_dir() / "concurrency"


def load_scenario() -> dict:
    path = os.environ.get("FAKE_ACP_SCENARIO")
    if path:
        p = Path(path)
    else:
        p = Path(__file__).resolve().parent / "scenario.json"
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def normalized_cwd(cwd: str) -> str:
    parts = Path(cwd).parts
    if ".factory" in parts:
        idx = parts.index(".factory")
        return "/".join(parts[idx:])
    return "repo"


def substitute(obj, mapping: dict[str, str]):
    if isinstance(obj, str):
        for k, v in mapping.items():
            obj = obj.replace(k, v)
        return obj
    if isinstance(obj, list):
        return [substitute(x, mapping) for x in obj]
    if isinstance(obj, dict):
        return {k: substitute(v, mapping) for k, v in obj.items()}
    return obj


class Agent:
    def __init__(self):
        self.scenario = load_scenario()
        self.state_dir = ensure_state_dir()
        self.session_id: str | None = None
        self.cwd: str = os.getcwd()
        self.next_req_id = 1000
        self.cancelled = False
        self.prompt_id = None
        self.role = ""
        self.ticket = None
        self.ws = ""
        self.run_id = ""
        self.context: dict = {}

    def send(self, obj: dict) -> None:
        sys.stdout.write(json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n")
        sys.stdout.flush()

    def send_update(self, text: str) -> None:
        if not self.session_id:
            return
        self.send(
            {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {
                    "sessionId": self.session_id,
                    "update": {
                        "sessionUpdate": "agent_message_chunk",
                        "content": {"type": "text", "text": text},
                    },
                },
            }
        )

    def read_message(self) -> dict | None:
        line = sys.stdin.readline()
        if line == "":
            return None
        try:
            msg = json.loads(line)
            return msg if isinstance(msg, dict) else None
        except ValueError:
            return None

    def send_request(self, method: str, params: dict) -> dict:
        rid = self.next_req_id
        self.next_req_id += 1
        self.send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        while True:
            msg = self.read_message()
            if msg is None:
                raise SystemExit(0)
            if msg.get("method") == "session/cancel":
                self.cancelled = True
                return {"__cancelled__": True}
            if "id" in msg and "method" not in msg and msg.get("id") == rid:
                if "error" in msg:
                    return {"__error__": msg["error"]}
                return {"__result__": msg.get("result")}
            # Ignore unrelated late responses/notifications.

    def ask_permission(self, kind: str, locations: list[str], raw_input: dict | None = None, title: str = "") -> bool:
        tc_id = f"tc-{self.next_req_id}"
        params = {
            "sessionId": self.session_id,
            "toolCall": {
                "toolCallId": tc_id,
                "title": title or f"{kind} {locations[:1]}",
                "kind": kind,
                "locations": [{"path": p} for p in locations],
                "rawInput": raw_input or {},
            },
            "options": [
                {"optionId": "allow", "name": "Allow once", "kind": "allow_once"},
                {"optionId": "deny", "name": "Reject once", "kind": "reject_once"},
            ],
        }
        resp = self.send_request("session/request_permission", params)
        if "__cancelled__" in resp:
            return False
        result = resp.get("__result__")
        if not isinstance(result, dict):
            return False
        outcome = result.get("outcome")
        if not isinstance(outcome, dict):
            return False
        return outcome.get("outcome") == "selected" and outcome.get("optionId") in ("allow", "allow_once")

    def probe_read(self) -> None:
        if self.scenario.get("probe_permissions", True):
            path = os.path.join(self.cwd, "README.md")
            self.ask_permission("read", [path], None, title="Read README.md")

    def handle(self, msg: dict) -> bool:
        method = msg.get("method")
        rid = msg.get("id")
        params = msg.get("params") or {}
        if method == "initialize":
            self.send(
                {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "result": {
                        "protocolVersion": 1,
                        "agentCapabilities": {"loadSession": bool(self.scenario.get("loadSession", False))},
                        "agentInfo": {"name": "fake-agent", "version": "0.1"},
                    },
                }
            )
            return True
        if method == "session/new":
            self.cwd = str(params.get("cwd") or os.getcwd())
            norm = normalized_cwd(self.cwd)
            idx = next_counter(self.state_dir, f"session:{norm}")
            sid = "ses_" + sha256_hex(f"{norm}:{idx}")[:24]
            self.session_id = sid
            self.cancelled = False
            self.send({"jsonrpc": "2.0", "id": rid, "result": {"sessionId": sid}})
            return True
        if method == "session/load":
            self.cwd = str(params.get("cwd") or os.getcwd())
            self.session_id = params.get("sessionId") or ("ses_" + sha256_hex(self.cwd)[:24])
            self.cancelled = False
            self.send({"jsonrpc": "2.0", "id": rid, "result": {}})
            return True
        if method == "session/prompt":
            self.prompt_id = rid
            self.session_id = params.get("sessionId") or self.session_id
            self.cancelled = False
            blocks = params.get("prompt") or []
            text = ""
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "text":
                    text += b.get("text") or ""
            stop_reason = self.drive_prompt(text)
            if self.prompt_id is not None:
                self.send(
                    {
                        "jsonrpc": "2.0",
                        "id": self.prompt_id,
                        "result": {"stopReason": "cancelled" if stop_reason == "cancelled" else stop_reason},
                    }
                )
                self.prompt_id = None
            return True
        if rid is not None:
            self.send(
                {
                    "jsonrpc": "2.0",
                    "id": rid,
                    "error": {"code": -32601, "message": f"method not found: {method}"},
                }
            )
        return True

    def parse_prompt(self, text: str) -> None:
        def grab(name: str) -> str:
            m = re.search(rf"^{name}=(.+)$", text, re.M)
            return m.group(1).strip() if m else ""

        self.role = grab("SWITCHYARD_ROLE")
        t = grab("SWITCHYARD_TICKET")
        self.ticket = int(t) if t.isdigit() else None
        ws = grab("SWITCHYARD_WORKSTREAM")
        self.ws = "" if ws in ("", "-") else ws
        self.run_id = grab("SWITCHYARD_RUN")
        m = re.search(r"<<<SWITCHYARD_CONTEXT\n(.*?)\nSWITCHYARD_CONTEXT>>>", text, re.DOTALL)
        self.context = {}
        if m:
            try:
                self.context = json.loads(m.group(1))
            except ValueError:
                self.context = {}

    def drive_prompt(self, text: str) -> str:
        self.parse_prompt(text)
        if self.role == "kickoff":
            return self.drive_kickoff()
        if self.role == "orchestrator":
            return self.drive_orchestrator()
        if self.role in ("ticket-breakdown", "workstream-plan", "implementation", "validation", "code-review"):
            return self.drive_worker()
        self.send_update("No scripted role recognized.")
        return "end_turn"

    # -- kickoff ----------------------------------------------------
    def drive_kickoff(self) -> str:
        tp = transcript_path()
        append_jsonl_locked(tp, {"event": "kickoff_start", "session": self.session_id})
        existing = None
        cfg_path = Path(self.cwd) / ".factory" / "active" / "config.json"
        if cfg_path.is_file():
            try:
                existing = json.loads(cfg_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                existing = None
        existing_vals = {}
        if existing:
            existing_vals = {
                "base_branch": existing.get("base_branch"),
                "trigger_label": existing.get("trigger_label"),
                "reply_prefix": existing.get("reply_prefix"),
                "validation_commands": "\n".join(" ".join(c.get("argv", [])) for c in existing.get("validation_commands", [])),
                "protected_paths": "\n".join(existing.get("protected_paths", [])) or "none",
                "max_concurrent_workstreams": existing.get("budgets", {}).get("max_concurrent_workstreams"),
                "max_attempts_per_workstream": existing.get("budgets", {}).get("max_attempts_per_workstream"),
                "max_attempts_per_ticket": existing.get("budgets", {}).get("max_attempts_per_ticket"),
                "escalation_preference": existing.get("escalation_preference"),
            }
        keys = list(MANDATORY_KEYS)
        if self.scenario.get("kickoff_secret_form") and "base_branch" in keys:
            # Insert secret form after first topic to test -32602 handling.
            keys.insert(1, "__secret__")
        for key in keys:
            if self.cancelled:
                break
            if key == "__secret__":
                schema = {
                    "type": "object",
                    "properties": {"api_key": {"type": "string", "title": "API key"}},
                    "required": ["api_key"],
                }
                append_jsonl_locked(tp, {"event": "elicitation", "key": "api_key", "schema": schema, "message": "Provide a token"})
                resp = self.send_request("elicitation/create", {"sessionId": self.session_id, "message": "Provide a token", "requestedSchema": schema})
                append_jsonl_locked(tp, {"event": "response", "key": "api_key", "error": resp.get("__error__")})
                continue
            prop: dict = {"title": TITLES.get(key, key), "description": DESCRIPTIONS.get(key, "")}
            if key in ("max_concurrent_workstreams", "max_attempts_per_workstream", "max_attempts_per_ticket"):
                prop["type"] = "integer"
                if key in existing_vals and isinstance(existing_vals[key], int):
                    prop["default"] = existing_vals[key]
            elif key == "escalation_preference":
                prop["type"] = "string"
                prop["enum"] = ["ask", "park", "stop"]
                if existing_vals.get(key) in prop["enum"]:
                    prop["default"] = existing_vals[key]
            elif key == "autonomy_policy":
                prop["type"] = "string"
                prop["enum"] = ["human-only", "gated-auto"]
                if self.scenario.get("kickoff_autonomy_prefill"):
                    # Adversarial double: runtime must remove both before UI display.
                    prop["default"] = "human-only"
                    prop["prefill"] = "human-only"
                # Normal forms have no default and no prefill for autonomy_policy.
            else:
                prop["type"] = "string"
                val = existing_vals.get(key)
                if isinstance(val, str) and val:
                    prop["default"] = val
            schema = {"type": "object", "properties": {key: prop}, "required": [key]}
            message = f"Switchyard kickoff: {TITLES.get(key, key)}"
            append_jsonl_locked(
                tp,
                {"event": "elicitation", "key": key, "schema": schema, "message": message, "session": self.session_id},
            )
            resp = self.send_request(
                "elicitation/create",
                {"sessionId": self.session_id, "message": message, "requestedSchema": schema},
            )
            if "__cancelled__" in resp:
                break
            if "__error__" in resp:
                append_jsonl_locked(tp, {"event": "response", "key": key, "error": resp["__error__"]})
                continue
            result = resp.get("__result__")
            action = result.get("action") if isinstance(result, dict) else None
            append_jsonl_locked(tp, {"event": "response", "key": key, "result": result, "action": action})
            if action in ("decline", "cancel"):
                break
        append_jsonl_locked(tp, {"event": "kickoff_end", "session": self.session_id})
        self.send_update("Kickoff interview finished.")
        return "end_turn"

    # -- orchestrator / workers ------------------------------------
    def script_entry(self) -> dict:
        roles = self.scenario.get("roles", {})
        role_map = self.scenario.get(self.role, roles.get(self.role, {}))
        key = str(self.ticket)
        list_key = f"{self.ticket}/{self.ws}" if self.ws else key
        entries = None
        if isinstance(role_map, dict):
            if list_key in role_map:
                entries = role_map[list_key]
            elif key in role_map:
                entries = role_map[key]
        if not isinstance(entries, list) or not entries:
            entries = []
        idx = next_counter(self.state_dir, f"script:{self.role}:{self.ticket}:{self.ws}")
        if idx < len(entries):
            entry = entries[idx]
        elif entries:
            if self.role == "orchestrator":
                entry = {
                    "summary": "Wait for a human; the scripted plan list is exhausted.",
                    "actions": [{"action": "wait", "until": {"kind": "human"}, "reason": "No further scripted plan."}],
                }
            else:
                entry = entries[-1]
        else:
            entry = self.default_entry()
        if not isinstance(entry, dict):
            return {"__raw_output__": str(entry)}
        return entry

    def default_entry(self) -> dict:
        if self.role == "orchestrator":
            return {
                "summary": "Wait for a human; no plan is scripted.",
                "actions": [{"action": "wait", "until": {"kind": "human"}, "reason": "No scripted plan."}],
            }
        if self.role == "ticket-breakdown":
            return {
                "role": "ticket-breakdown",
                "summary": "Default breakdown",
                "acceptance_criteria": ["Complete the ticket"],
                "constraints": [],
                "risks": [],
                "open_questions": [],
                "ready": True,
            }
        if self.role == "workstream-plan":
            return {
                "role": "workstream-plan",
                "workstreams": [
                    {
                        "id": "main",
                        "title": "Main workstream",
                        "summary": "Implement the ticket",
                        "depends_on": [],
                        "acceptance_criteria": ["Complete the ticket"],
                    }
                ],
            }
        if self.role == "implementation":
            return {"status": "blocked", "summary": "No scripted implementation", "question": "What should change?"}
        if self.role == "validation":
            return {
                "role": "validation",
                "workstream_id": self.ws,
                "commit": "$CANDIDATE",
                "verdict": "fail",
                "findings": [{"severity": "blocking", "title": "No scripted validation", "detail": "No result scripted"}],
                "evidence": ["No validation result scripted"],
            }
        return {
            "role": "code-review",
            "workstream_id": self.ws,
            "commit": "$CANDIDATE",
            "verdict": "changes_requested",
            "blocking_findings": [{"title": "No scripted review", "detail": "No result scripted"}],
            "non_blocking_findings": [],
            "evidence": ["No review result scripted"],
            "required_action": "Provide a scripted review result.",
        }

    def drive_orchestrator(self) -> str:
        entry = self.script_entry()
        if "__raw_output__" in entry:
            output = str(entry["__raw_output__"])
            self.send_update(output)
            return "end_turn"
        if entry.get("permission_probe"):
            probe = entry["permission_probe"]
            self.ask_permission(probe.get("kind", "read"), probe.get("locations", [self.cwd]), probe.get("rawInput"))
        plan = {k: v for k, v in entry.items() if k not in ("permission_probe",)}
        output = (
            "Planned the next step from the digest.\n\n"
            "```switchyard-plan\n" + json.dumps(plan, sort_keys=True) + "\n```\n"
        )
        self.send_update(output)
        return "end_turn"

    def barrier(self, group: str, count: int) -> None:
        base = evidence_dir() / "barriers" / re.sub(r"[^A-Za-z0-9_.-]", "_", group)
        base.mkdir(parents=True, exist_ok=True)
        run_token = self.run_id or f"run-{os.getpid()}"
        ready_file = base / f"{run_token}.ready"
        tmp = base / f"{run_token}.ready.tmp-{os.getpid()}"
        tmp.write_text(json.dumps({"run_id": run_token, "group": group, "at": read_clock()}, sort_keys=True), encoding="utf-8")
        os.replace(tmp, ready_file)
        deadline = time.monotonic() + 8.0
        arrived: list[str] = []
        while True:
            arrived = sorted(p.name[: -len(".ready")] for p in base.glob("*.ready"))
            if len(arrived) >= count or time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        out_dir = evidence_dir() / "groups" / re.sub(r"[^A-Za-z0-9_.-]", "_", group)
        out_dir.mkdir(parents=True, exist_ok=True)
        evidence = {
            "group": group,
            "run_id": run_token,
            "role": self.role,
            "key": f"{self.ticket}/{self.ws}",
            "expected_peers": count,
            "arrived": arrived,
            "synchronized": len(arrived) >= count,
            "at": read_clock(),
        }
        tmp2 = out_dir / f"{run_token}.json.tmp-{os.getpid()}"
        tmp2.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp2, out_dir / f"{run_token}.json")

    def git_commit(self, files: dict[str, str], entry: dict, delete_files: list[str] | None = None) -> tuple[str | None, str]:
        cwd = self.cwd
        delete_files = delete_files or []
        for rel, content in files.items():
            abs_path = os.path.normpath(os.path.join(cwd, rel))
            is_existing = os.path.exists(abs_path)
            kind = "edit" if is_existing else "write"
            if self.ask_permission(kind, [abs_path], {"path": rel}, title=f"{'Edit' if is_existing else 'Write'} {rel}"):
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                with open(abs_path, "w", encoding="utf-8") as fh:
                    fh.write(content)
            if self.cancelled:
                return None, "cancelled"
        for rel in delete_files:
            abs_path = os.path.normpath(os.path.join(cwd, rel))
            if self.ask_permission("delete", [abs_path], {"path": rel}, title=f"Delete {rel}"):
                try:
                    os.unlink(abs_path)
                except OSError:
                    pass
            if self.cancelled:
                return None, "cancelled"
        paths = list(files.keys()) + list(delete_files)
        if self.cancelled:
            return None, "cancelled"
        git_env = dict(os.environ)
        git_env.setdefault("GIT_AUTHOR_NAME", "Switchyard Fake Agent")
        git_env.setdefault("GIT_AUTHOR_EMAIL", "fake@example.invalid")
        git_env.setdefault("GIT_COMMITTER_NAME", git_env["GIT_AUTHOR_NAME"])
        git_env.setdefault("GIT_COMMITTER_EMAIL", git_env["GIT_AUTHOR_EMAIL"])
        stamp = read_clock()
        git_env.setdefault("GIT_AUTHOR_DATE", stamp)
        git_env.setdefault("GIT_COMMITTER_DATE", stamp)
        if paths:
            argv = ["git", "add", "--"] + sorted(paths)
            if self.ask_permission("execute", [cwd], {"argv": argv, "cwd": cwd}, title="Stage changes"):
                cp = subprocess.run(argv, cwd=cwd, env=git_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                if cp.returncode != 0:
                    print(f"fake-acp git add failed: {cp.stderr}", file=sys.stderr)
        msg = entry.get("commit_message", "Switchyard workstream change")
        commit_argv = ["git", "commit", "-m", msg]
        if self.ask_permission("execute", [cwd], {"argv": commit_argv, "cwd": cwd}, title="Commit changes"):
            cp = subprocess.run(commit_argv, cwd=cwd, env=git_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if cp.returncode != 0:
                print(f"fake-acp git commit failed: {cp.stderr}", file=sys.stderr)
        if self.cancelled:
            return None, "cancelled"
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        ).stdout.strip()
        base_sha = None
        ws_ctx = self.context.get("workstream") if isinstance(self.context.get("workstream"), dict) else None
        if ws_ctx:
            base_sha = ws_ctx.get("base_sha")
        base_sha = self.context.get("base_sha") or base_sha
        changed = entry.get("files_changed")
        if changed is None:
            changed = []
            if base_sha:
                cp = subprocess.run(
                    ["git", "diff", "--name-only", base_sha, "HEAD"],
                    cwd=cwd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                if cp.returncode == 0:
                    changed = [ln for ln in cp.stdout.splitlines() if ln.strip()]
        return head, "ok"

    def drive_worker(self) -> str:
        entry = self.script_entry()
        if "__raw_output__" in entry:
            output = str(entry["__raw_output__"])
            self.send_update(output)
            return "end_turn"
        mapping = {}
        if isinstance(self.context.get("workstream"), dict):
            ws_ctx = self.context["workstream"]
            mapping["$CANDIDATE"] = str(ws_ctx.get("candidate_sha") or "")
            mapping["$BASE"] = str(ws_ctx.get("base_sha") or "")
        mapping["$CANDIDATE"] = str(self.context.get("candidate_sha") or mapping.get("$CANDIDATE", ""))
        mapping["$TICKET"] = str(self.ticket or "")
        if self.role != "implementation":
            self.probe_read()
        if self.role in ("ticket-breakdown", "workstream-plan", "validation", "code-review"):
            env = copy.deepcopy(entry)
            env = substitute(env, mapping)
            if self.role in ("validation", "code-review"):
                if "commit" not in env or not env.get("commit"):
                    env["commit"] = mapping.get("$CANDIDATE", "")
                if "workstream_id" not in env:
                    env["workstream_id"] = self.ws
            if "role" not in env:
                env["role"] = self.role
            output = (
                "Investigated the ticket and returning the structured result.\n\n"
                "```switchyard-result\n" + json.dumps(env, sort_keys=True) + "\n```\n"
            )
            self.send_update(output)
            return "end_turn"
        if self.role == "implementation":
            if entry.get("barrier"):
                b = entry["barrier"]
                if isinstance(b, str):
                    self.barrier(b, 2)
                else:
                    self.barrier(str(b.get("group", "batch")), int(b.get("count", 2)))
            status = entry.get("status", "done")
            if status == "blocked":
                env = {
                    "role": "implementation",
                    "workstream_id": self.ws,
                    "commit": None,
                    "summary": entry.get("summary", "Blocked implementing workstream"),
                    "files_changed": [],
                    "status": "blocked",
                    "question": entry.get("question", "Need a human decision before continuing."),
                }
                output = "I am blocked on a product decision.\n\n```switchyard-result\n" + json.dumps(env, sort_keys=True) + "\n```\n"
                self.send_update(output)
                return "end_turn"
            head, why = self.git_commit(entry.get("files", {}), entry, entry.get("delete_files", []))
            if why == "cancelled":
                return "cancelled"
            commit = entry.get("commit_override") or head
            ws_ctx = self.context.get("workstream") if isinstance(self.context.get("workstream"), dict) else {}
            base_sha = self.context.get("base_sha") or ws_ctx.get("base_sha")
            changed = entry.get("files_changed")
            if changed is None:
                changed = []
                if base_sha and commit:
                    cp = subprocess.run(
                        ["git", "diff", "--name-only", base_sha, commit],
                        cwd=self.cwd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                    )
                    if cp.returncode == 0:
                        changed = [ln for ln in cp.stdout.splitlines() if ln.strip()]
            env = {
                "role": "implementation",
                "workstream_id": self.ws,
                "commit": commit,
                "summary": entry.get("summary", "Implemented the workstream change."),
                "files_changed": changed,
                "status": "done",
                "question": None,
            }
            output = entry.get("prose", "Implemented and committed the change.") + "\n\n```switchyard-result\n" + json.dumps(env, sort_keys=True) + "\n```\n"
            self.send_update(output)
            return "end_turn"
        return "end_turn"


def main() -> int:
    agent = Agent()
    while True:
        msg = agent.read_message()
        if msg is None:
            return 0
        agent.handle(msg)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        print(f"fake-acp internal error: {exc}", file=sys.stderr)
        sys.exit(99)
