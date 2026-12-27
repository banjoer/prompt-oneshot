"""Kickoff elicitation schemas, canonical topic validation and answer parsing."""
from __future__ import annotations

from pathlib import Path
import re
import shlex
import subprocess
from typing import Any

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

SECRET_RE = re.compile(r"(?i)(token|secret|password|passwd|credential|api[_-]?key)")
REPLY_PREFIX_RE = re.compile(r"^/[a-z][a-z0-9-]{0,19}$")

SCHEMA_TOP_KEYS = {"type", "properties", "required", "title", "description"}
SCHEMA_PROP_KEYS = {"type", "title", "description", "default", "enum"}
SUPPORTED_TYPES = {"string", "integer", "boolean"}

TOPIC_TITLES = {
    "base_branch": "Base branch",
    "trigger_label": "Trigger label",
    "reply_prefix": "Reply prefix",
    "validation_commands": "Validation commands (one per line)",
    "protected_paths": "Protected paths (one glob per line; none or - for empty)",
    "max_concurrent_workstreams": "Max concurrent workstreams (1-8)",
    "max_attempts_per_workstream": "Max attempts per workstream (1-10)",
    "max_attempts_per_ticket": "Max attempts per ticket (1-30)",
    "escalation_preference": "Escalation preference (ask | park | stop)",
    "autonomy_policy": "Autonomy / merge policy (human-only | gated-auto)",
}

TOPIC_DESCRIPTIONS = {
    "base_branch": "Existing branch that factory PRs target.",
    "trigger_label": "Label that opts an open issue into the factory.",
    "reply_prefix": "Issue comment prefix for human replies, e.g. /switchyard",
    "validation_commands": "Commands executed without a shell in a detached gate worktree.",
    "protected_paths": "Repository-relative globs workers must not change.",
    "max_concurrent_workstreams": "Maximum workers dispatched in one batch.",
    "max_attempts_per_workstream": "Maximum implementation attempts per workstream.",
    "max_attempts_per_ticket": "Maximum worker runs per ticket.",
    "escalation_preference": "ask opens a question; park blocks until any reply; stop requires resume.",
    "autonomy_policy": "human-only never merges; gated-auto merges only after every gate.",
}


def schema_property_error(name: str, prop: Any) -> str | None:
    if not isinstance(prop, dict):
        return f"property {name} schema must be an object"
    extra = set(prop) - SCHEMA_PROP_KEYS
    if extra:
        return f"property {name} has unsupported keyword(s): {', '.join(sorted(extra))}"
    typ = prop.get("type")
    if typ not in SUPPORTED_TYPES:
        return f"property {name} type must be string, integer or boolean"
    for key in ("title", "description"):
        if key in prop and not isinstance(prop[key], str):
            return f"property {name} {key} must be a string"
    if typ == "string" and "enum" in prop:
        enum = prop["enum"]
        if not isinstance(enum, list) or not enum or not all(isinstance(x, str) for x in enum):
            return f"property {name} enum must be a non-empty list of strings"
    elif "enum" in prop:
        return f"property {name} enum is only supported for strings"
    if "default" in prop:
        d = prop["default"]
        if typ == "integer":
            ok = isinstance(d, int) and not isinstance(d, bool)
        elif typ == "boolean":
            ok = isinstance(d, bool)
        else:
            ok = isinstance(d, str)
        if not ok:
            return f"property {name} default does not match type {typ}"
        if "enum" in prop and d not in prop["enum"]:
            return f"property {name} default must be in enum"
    return None


def validate_elicitation_schema(schema: Any) -> tuple[bool, str | None]:
    """Validate the flat form schema subset from Requirement 17."""
    if not isinstance(schema, dict):
        return False, "requestedSchema must be an object"
    if schema.get("type") != "object":
        return False, "requestedSchema.type must be object"
    extra_top = set(schema) - SCHEMA_TOP_KEYS
    if extra_top:
        return False, f"unsupported schema keyword(s): {', '.join(sorted(extra_top))}"
    props = schema.get("properties")
    if not isinstance(props, dict) or not props:
        return False, "requestedSchema.properties must be a non-empty object"
    for pname, prop in props.items():
        if not isinstance(pname, str) or not pname:
            return False, "property names must be non-empty strings"
        err = schema_property_error(pname, prop)
        if err:
            return False, err
    required = schema.get("required", [])
    if not isinstance(required, list) or not all(isinstance(r, str) for r in required):
        return False, "requestedSchema.required must be a list of strings"
    if set(required) - set(props):
        return False, "requestedSchema.required contains unknown properties"
    return True, None


def has_secret_property(schema: Any) -> str | None:
    if not isinstance(schema, dict):
        return None
    props = schema.get("properties")
    if isinstance(props, dict):
        for pname in props:
            if isinstance(pname, str) and SECRET_RE.search(pname):
                return pname
    return None


def sanitized_form_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Copy a schema, stripping default/prefill for autonomy_policy."""
    import copy

    out = copy.deepcopy(schema)
    props = out.get("properties")
    if isinstance(props, dict) and "autonomy_policy" in props:
        prop = props["autonomy_policy"]
        if isinstance(prop, dict):
            prop.pop("default", None)
            prop.pop("prefill", None)
            prop.pop("value", None)
    return out


def validate_schema_value(prop: dict[str, Any], value: Any) -> bool:
    typ = prop.get("type")
    if typ == "string":
        if not isinstance(value, str):
            return False
    elif typ == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            return False
    elif typ == "boolean":
        if not isinstance(value, bool):
            return False
    else:
        return False
    if "enum" in prop and value not in prop["enum"]:
        return False
    return True


def _check_branch(repo: Path | None, value: str) -> tuple[bool, str | None]:
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        return False, "base_branch must be a branch name"
    if repo is not None:
        cp = subprocess.run(
            ["git", "check-ref-format", "--branch", value],
            cwd=str(repo),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
        if cp.returncode != 0:
            return False, "base_branch is not accepted by git check-ref-format --branch"
        cp2 = subprocess.run(
            ["git", "rev-parse", "--verify", f"{value}^{{commit}}"],
            cwd=str(repo),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            shell=False,
        )
        if cp2.returncode != 0:
            return False, "base_branch does not resolve to a commit"
    return True, None


def validate_answer(key: str, value: Any, repo: Path | None = None) -> tuple[bool, str | None, Any]:
    """Validate one canonical mandatory answer.

    Returns (ok, error, normalized_value).
    """
    if key == "base_branch":
        ok, err = _check_branch(repo, value)
        return ok, err, value
    if key == "trigger_label":
        if (
            not isinstance(value, str)
            or not value
            or len(value) > 50
            or "," in value
            or value != value.strip()
            or any(c in value for c in "\r\n")
        ):
            return False, "trigger_label must be 1-50 chars with no commas or outer whitespace", None
        return True, None, value
    if key == "reply_prefix":
        if not isinstance(value, str) or not REPLY_PREFIX_RE.match(value):
            return False, "reply_prefix must match ^/[a-z][a-z0-9-]{0,19}$", None
        return True, None, value
    if key == "validation_commands":
        if not isinstance(value, str):
            return False, "validation_commands must be a multiline string", None
        lines = [ln for ln in value.splitlines() if ln.strip()]
        if not (1 <= len(lines) <= 20):
            return False, "validation_commands must have 1-20 non-empty lines", None
        parsed = []
        for line in lines:
            try:
                argv = shlex.split(line, posix=True)
            except ValueError as exc:
                return False, f"validation command cannot be parsed: {exc}", None
            if not argv:
                return False, "validation command is empty", None
            parsed.append(argv)
        return True, None, parsed
    if key == "protected_paths":
        if not isinstance(value, str):
            return False, "protected_paths must be a multiline string", None
        lines = [ln.strip() for ln in value.splitlines() if ln.strip()]
        if len(lines) == 1 and lines[0] in ("none", "-"):
            return True, None, []
        if not lines:
            return True, None, []
        out = []
        for pat in lines:
            if pat.startswith("/") or pat.startswith("\\"):
                return False, f"protected path must be repo-relative: {pat}", None
            parts = pat.split("/")
            if ".." in parts:
                return False, f"protected path must not contain '..': {pat}", None
            out.append(pat)
        return True, None, out
    if key == "max_concurrent_workstreams":
        if not isinstance(value, int) or isinstance(value, bool) or not (1 <= value <= 8):
            return False, "max_concurrent_workstreams must be integer 1..8", None
        return True, None, value
    if key == "max_attempts_per_workstream":
        if not isinstance(value, int) or isinstance(value, bool) or not (1 <= value <= 10):
            return False, "max_attempts_per_workstream must be integer 1..10", None
        return True, None, value
    if key == "max_attempts_per_ticket":
        if not isinstance(value, int) or isinstance(value, bool) or not (1 <= value <= 30):
            return False, "max_attempts_per_ticket must be integer 1..30", None
        return True, None, value
    if key == "escalation_preference":
        if value not in ("ask", "park", "stop"):
            return False, "escalation_preference must be ask, park or stop", None
        return True, None, value
    if key == "autonomy_policy":
        if value not in ("human-only", "gated-auto"):
            return False, "autonomy_policy must be human-only or gated-auto", None
        return True, None, value
    return False, f"unknown topic {key}", None


def build_config(generation_id: str, answers: dict[str, Any], protected_paths: list[str], command_argv: list[list[str]]) -> dict[str, Any]:
    trigger = answers["trigger_label"]
    return {
        "schema_version": 1,
        "generation_id": generation_id,
        "base_branch": answers["base_branch"],
        "trigger_label": trigger,
        "reply_prefix": answers["reply_prefix"],
        "labels": {
            "trigger": trigger,
            "working": "switchyard:working",
            "needs_human": "switchyard:needs-human",
            "blocked": "switchyard:blocked",
            "pr_ready": "switchyard:pr-ready",
            "done": "switchyard:done",
        },
        "validation_commands": [
            {"name": f"command-{i + 1}", "argv": argv, "timeout_seconds": 120}
            for i, argv in enumerate(command_argv)
        ],
        "protected_paths": protected_paths,
        "budgets": {
            "max_concurrent_workstreams": answers["max_concurrent_workstreams"],
            "max_attempts_per_workstream": answers["max_attempts_per_workstream"],
            "max_attempts_per_ticket": answers["max_attempts_per_ticket"],
        },
        "escalation_preference": answers["escalation_preference"],
        "autonomy_policy": answers["autonomy_policy"],
        "merge_method": "squash",
        "adapters": {
            "git": ["git"],
            "gh": ["gh"],
            "acp": ["opencode", "acp"],
            "remote": "origin",
        },
        "limits": {
            "worker_timeout_seconds": 900,
            "cancel_grace_seconds": 5,
            "max_plan_actions": 16,
            "max_workstreams_per_ticket": 8,
            "max_rejected_plans": 3,
        },
    }


def default_schema_for_topics(keys: list[str], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a flat form schema (used by tests and the fake kickoff agent)."""
    props: dict[str, Any] = {}
    for key in keys:
        if key in ("max_concurrent_workstreams", "max_attempts_per_workstream", "max_attempts_per_ticket"):
            props[key] = {"type": "integer", "title": TOPIC_TITLES[key], "description": TOPIC_DESCRIPTIONS[key]}
        elif key == "escalation_preference":
            props[key] = {
                "type": "string",
                "enum": ["ask", "park", "stop"],
                "title": TOPIC_TITLES[key],
                "description": TOPIC_DESCRIPTIONS[key],
            }
        elif key == "autonomy_policy":
            props[key] = {
                "type": "string",
                "enum": ["human-only", "gated-auto"],
                "title": TOPIC_TITLES[key],
                "description": TOPIC_DESCRIPTIONS[key],
            }
        else:
            props[key] = {"type": "string", "title": TOPIC_TITLES[key], "description": TOPIC_DESCRIPTIONS[key]}
        # Supply visible defaults from existing config for every topic except autonomy.
        if existing and key != "autonomy_policy" and key in existing:
            val = existing[key]
            if key == "validation_commands":
                val = "\n".join(" ".join(c.get("argv", [])) for c in val)
            elif key == "protected_paths":
                val = "\n".join(val) if val else ""
            prop = props[key]
            if prop["type"] == "integer":
                if isinstance(val, int):
                    prop["default"] = val
            elif isinstance(val, str):
                if "enum" in prop and val not in prop["enum"]:
                    pass
                else:
                    prop["default"] = val
    return {"type": "object", "properties": props, "required": list(keys)}
