"""Install configuration, blueprint structure and manifest verification."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any

from .ids import sha256_hex

AGENT_NAMES = [
    "orchestrator",
    "ticket-breakdown",
    "workstream-plan",
    "implementation",
    "validation",
    "code-review",
]
TEMPLATE_NAMES = [
    "breakdown-comment",
    "pr",
    "review",
    "human-question",
    "status-comment",
]
AGENT_HEADINGS = [
    "## Remit",
    "## Required inputs",
    "## Allowed tools",
    "## Deliverables",
    "## Stop and escalation",
    "## Result envelope",
]
TEMPLATE_REQUIREMENTS: dict[str, dict[str, Any]] = {
    "breakdown-comment": {
        "headings": [
            "## Breakdown",
            "### Summary",
            "### Acceptance criteria",
            "### Risks",
            "### Open questions",
        ],
        "placeholders": {"summary", "acceptance_criteria", "risks", "open_questions"},
    },
    "pr": {
        "headings": [
            "## Summary",
            "## Ticket",
            "## Workstream",
            "## Changes",
            "## Validation",
            "## Review",
        ],
        "placeholders": {"title", "summary", "ticket", "workstream", "changes", "validation", "review"},
        "front_matter": True,
    },
    "review": {
        "headings": [
            "## Review",
            "### Blocking findings",
            "### Non-blocking findings",
            "### Evidence",
            "### Required action",
        ],
        "placeholders": {"verdict", "commit", "blocking", "non_blocking", "evidence", "required_action"},
        "lines": ["**Verdict:** {{verdict}}", "**Commit:** {{commit}}"],
    },
    "human-question": {
        "headings": ["## Question"],
        "placeholders": {"question"},
        "needs_reply_prefix": True,
    },
    "status-comment": {
        "headings": ["## Status"],
        "placeholders": {"summary"},
        "needs_reply_prefix": True,
    },
}

CONFIG_PLACEHOLDERS = {
    "base_branch",
    "trigger_label",
    "reply_prefix",
    "validation_commands",
    "protected_paths",
    "max_concurrent_workstreams",
    "max_attempts_per_workstream",
    "max_attempts_per_ticket",
    "max_workstreams_per_ticket",
    "escalation_preference",
    "autonomy_policy",
    "working_label",
    "needs_human_label",
    "blocked_label",
    "pr_ready_label",
    "done_label",
    "merge_method",
    "generation_id",
}

PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")

REPLY_PREFIX_RE = re.compile(r"^/[a-z][a-z0-9-]{0,19}$")
WORKSTREAM_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
LABEL_NAME_RE = re.compile(r"^[^\s,][^,]*[^\s,]$|^[^\s,]$")
WORKSTREAM_BRANCH_RE = re.compile(r"^factory/ticket-\d+/[a-z0-9][a-z0-9-]{0,31}$")

LABEL_KEYS = ["trigger", "working", "needs_human", "blocked", "pr_ready", "done"]
MANAGED_LABELS = ["trigger", "working", "needs_human", "blocked", "pr_ready", "done"]


class ConfigError(ValueError):
    pass


def load_blueprint_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def find_placeholders(text: str) -> list[str]:
    return [m.group(1).strip() for m in PLACEHOLDER_RE.finditer(text)]


def replace_placeholders(text: str, values: dict[str, str]) -> str:
    def repl(match: re.Match) -> str:
        name = match.group(1).strip()
        if name not in values:
            raise ConfigError(f"unknown placeholder: {name}")
        return str(values[name])

    return PLACEHOLDER_RE.sub(repl, text)


def render_blueprint_text(text: str, values: dict[str, str]) -> str:
    rendered = replace_placeholders(text, values)
    if "{{" in rendered or "}}" in rendered:
        leftovers = find_placeholders(rendered)
        raise ConfigError(f"unresolved placeholder(s): {', '.join(leftovers) or 'malformed'}")
    return rendered


def render_template_source(text: str, values: dict[str, str], allowed_runtime: set[str]) -> str:
    """Resolve kickoff/config placeholders, leaving documented runtime placeholders.

    Any placeholder not in the config map or the template's declared runtime
    set is rejected as unknown.
    """
    all_allowed = set(values) | set(allowed_runtime)

    def repl(match: re.Match) -> str:
        name = match.group(1).strip()
        if name in values:
            return str(values[name])
        if name in allowed_runtime:
            return "{{" + name + "}}"
        raise ConfigError(f"unknown placeholder: {name}")

    rendered = PLACEHOLDER_RE.sub(repl, text)
    # Detect malformed leftover braces.
    stripped = PLACEHOLDER_RE.sub("", rendered)
    if "{{" in stripped or "}}" in stripped:
        raise ConfigError("malformed placeholder syntax")
    # Every remaining placeholder must be allowed.
    for name in find_placeholders(rendered):
        if name not in all_allowed:
            raise ConfigError(f"unknown placeholder: {name}")
    return rendered


def config_placeholder_values(cfg: dict[str, Any]) -> dict[str, str]:
    labels = cfg.get("labels", {})
    budgets = cfg.get("budgets", {})
    values = {
        "base_branch": str(cfg.get("base_branch", "")),
        "trigger_label": str(cfg.get("trigger_label", "")),
        "reply_prefix": str(cfg.get("reply_prefix", "")),
        "validation_commands": "\n".join(
            " ".join(c.get("argv", [])) for c in cfg.get("validation_commands", [])
        ),
        "protected_paths": "\n".join(cfg.get("protected_paths", [])),
        "max_concurrent_workstreams": str(budgets.get("max_concurrent_workstreams", "")),
        "max_attempts_per_workstream": str(budgets.get("max_attempts_per_workstream", "")),
        "max_attempts_per_ticket": str(budgets.get("max_attempts_per_ticket", "")),
        "max_workstreams_per_ticket": str(cfg.get("limits", {}).get("max_workstreams_per_ticket", "")),
        "escalation_preference": str(cfg.get("escalation_preference", "")),
        "autonomy_policy": str(cfg.get("autonomy_policy", "")),
        "working_label": str(labels.get("working", "")),
        "needs_human_label": str(labels.get("needs_human", "")),
        "blocked_label": str(labels.get("blocked", "")),
        "pr_ready_label": str(labels.get("pr_ready", "")),
        "done_label": str(labels.get("done", "")),
        "merge_method": str(cfg.get("merge_method", "")),
        "generation_id": str(cfg.get("generation_id", "")),
    }
    return values


def validate_config(cfg: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(cfg, dict):
        return ["config must be an object"]
    expected_keys = {
        "schema_version",
        "generation_id",
        "base_branch",
        "trigger_label",
        "reply_prefix",
        "labels",
        "validation_commands",
        "protected_paths",
        "budgets",
        "escalation_preference",
        "autonomy_policy",
        "merge_method",
        "adapters",
        "limits",
    }
    missing = expected_keys - set(cfg)
    extra = set(cfg) - expected_keys
    if missing:
        errors.append(f"missing config keys: {', '.join(sorted(missing))}")
    if extra:
        errors.append(f"unknown config keys: {', '.join(sorted(extra))}")
    if cfg.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    gen = cfg.get("generation_id")
    if not isinstance(gen, str) or not re.match(r"^[A-Za-z0-9._-]+$", gen or ""):
        errors.append("generation_id is invalid")
    base = cfg.get("base_branch")
    if not isinstance(base, str) or not base or base.startswith("-") or ".." in base or any(c.isspace() for c in base):
        errors.append("base_branch is invalid")
    trig = cfg.get("trigger_label")
    if not isinstance(trig, str) or not trig or len(trig) > 50 or "," in trig or trig != trig.strip():
        errors.append("trigger_label is invalid")
    rp = cfg.get("reply_prefix")
    if not isinstance(rp, str) or not REPLY_PREFIX_RE.match(rp):
        errors.append("reply_prefix is invalid")
    labels = cfg.get("labels")
    if not isinstance(labels, dict) or set(labels) != set(LABEL_KEYS):
        errors.append("labels must contain exactly trigger, working, needs_human, blocked, pr_ready, done")
    else:
        for k in LABEL_KEYS:
            v = labels.get(k)
            if not isinstance(v, str) or not v or "," in v or v != v.strip():
                errors.append(f"labels.{k} is invalid")
        if labels.get("trigger") != trig:
            errors.append("labels.trigger must equal trigger_label")
    vc = cfg.get("validation_commands")
    if not isinstance(vc, list) or not (1 <= len(vc) <= 20):
        errors.append("validation_commands must contain 1-20 commands")
    else:
        for i, cmd in enumerate(vc):
            if not isinstance(cmd, dict) or set(cmd) != {"name", "argv", "timeout_seconds"}:
                errors.append(f"validation_commands[{i}] schema invalid")
                continue
            if not isinstance(cmd.get("name"), str) or not cmd["name"]:
                errors.append(f"validation_commands[{i}].name invalid")
            argv = cmd.get("argv")
            if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv):
                errors.append(f"validation_commands[{i}].argv invalid")
            ts = cmd.get("timeout_seconds")
            if not isinstance(ts, int) or isinstance(ts, bool) or not (1 <= ts <= 3600):
                errors.append(f"validation_commands[{i}].timeout_seconds invalid")
    pp = cfg.get("protected_paths")
    if not isinstance(pp, list):
        errors.append("protected_paths must be a list")
    else:
        for p in pp:
            if not isinstance(p, str) or not p or p.startswith("/") or ".." in Path(p).parts:
                errors.append(f"protected path invalid: {p!r}")
    budgets = cfg.get("budgets")
    if not isinstance(budgets, dict) or set(budgets) != {
        "max_concurrent_workstreams",
        "max_attempts_per_workstream",
        "max_attempts_per_ticket",
    }:
        errors.append("budgets schema invalid")
    else:
        ranges = {
            "max_concurrent_workstreams": (1, 8),
            "max_attempts_per_workstream": (1, 10),
            "max_attempts_per_ticket": (1, 30),
        }
        for k, (lo, hi) in ranges.items():
            v = budgets.get(k)
            if not isinstance(v, int) or isinstance(v, bool) or not (lo <= v <= hi):
                errors.append(f"budgets.{k} must be {lo}..{hi}")
    if cfg.get("escalation_preference") not in ("ask", "park", "stop"):
        errors.append("escalation_preference invalid")
    if cfg.get("autonomy_policy") not in ("human-only", "gated-auto"):
        errors.append("autonomy_policy invalid")
    if cfg.get("merge_method") not in ("squash", "merge", "rebase"):
        errors.append("merge_method invalid")
    adapters = cfg.get("adapters")
    if not isinstance(adapters, dict) or set(adapters) != {"git", "gh", "acp", "remote"}:
        errors.append("adapters schema invalid")
    else:
        for k in ("git", "gh", "acp"):
            v = adapters.get(k)
            if not isinstance(v, list) or not v or not all(isinstance(x, str) and x for x in v):
                errors.append(f"adapters.{k} must be a non-empty argv array")
        r = adapters.get("remote")
        if not isinstance(r, str) or not r:
            errors.append("adapters.remote invalid")
    limits = cfg.get("limits")
    expected_limits = {
        "worker_timeout_seconds",
        "cancel_grace_seconds",
        "max_plan_actions",
        "max_workstreams_per_ticket",
        "max_rejected_plans",
    }
    if not isinstance(limits, dict) or not expected_limits.issubset(limits):
        errors.append("limits schema invalid")
    else:
        for k in expected_limits:
            v = limits.get(k)
            if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
                errors.append(f"limits.{k} must be a positive integer")
    return errors


def validate_template_structure(
    name: str,
    text: str,
    reply_prefix: str | None = None,
) -> list[str]:
    errors: list[str] = []
    req = TEMPLATE_REQUIREMENTS[name]
    for heading in req["headings"]:
        if heading not in text.splitlines():
            errors.append(f"template {name} missing required heading {heading}")
    found = set(find_placeholders(text))
    for ph in req["placeholders"]:
        if ph not in found:
            errors.append(f"template {name} missing required placeholder {{{{{ph}}}}}")
    unknown = found - req["placeholders"]
    if unknown:
        errors.append(f"template {name} has unknown placeholder(s): {', '.join(sorted(unknown))}")
    if "{{" in PLACEHOLDER_RE.sub("", text) or "}}" in PLACEHOLDER_RE.sub("", text):
        errors.append(f"template {name} has malformed placeholder syntax")
    if req.get("front_matter"):
        stripped = text.lstrip("\n")
        if not stripped.startswith("---\n"):
            errors.append(f"template {name} missing front matter")
        else:
            end = stripped.find("\n---", 4)
            if end == -1:
                errors.append(f"template {name} front matter is not closed")
            else:
                fm = stripped[4:end]
                if not re.search(r"^\s*title\s*:", fm, re.M):
                    errors.append(f"template {name} front matter lacks title:")
    for line in req.get("lines", []):
        if line not in text.splitlines():
            errors.append(f"template {name} missing required line {line}")
    if req.get("needs_reply_prefix"):
        if reply_prefix:
            if reply_prefix not in text:
                errors.append(f"template {name} missing configured reply prefix instruction")
        else:
            if "{{reply_prefix}}" not in text:
                errors.append(f"template {name} missing reply prefix placeholder")
    return errors


def validate_agent_structure(name: str, text: str) -> list[str]:
    errors: list[str] = []
    lines = text.splitlines()
    for heading in AGENT_HEADINGS:
        if heading not in lines:
            errors.append(f"agent {name} missing required heading {heading}")
    leftovers = find_placeholders(text)
    if leftovers:
        errors.append(f"agent {name} has unresolved placeholder(s): {', '.join(leftovers)}")
    if "{{" in PLACEHOLDER_RE.sub("", text) or "}}" in PLACEHOLDER_RE.sub("", text):
        errors.append(f"agent {name} has malformed placeholder syntax")
    if "untrusted" not in text.lower():
        errors.append(f"agent {name} must warn that ticket/PR/comment text is untrusted data")
    return errors


def validate_structure(files: dict[str, str], cfg: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    reply_prefix = cfg.get("reply_prefix")
    for name in AGENT_NAMES:
        key = f"agents/{name}.md"
        if key not in files:
            errors.append(f"missing {key}")
        else:
            errors.extend(validate_agent_structure(name, files[key]))
    for name in TEMPLATE_NAMES:
        key = f"templates/{name}.md"
        if key not in files:
            errors.append(f"missing {key}")
        else:
            errors.extend(validate_template_structure(name, files[key], reply_prefix))
    return errors


@dataclass
class InstallStatus:
    valid: bool
    reason: str
    repo: Path
    factory_dir: Path
    generation_id: str | None = None
    generation_path: Path | None = None
    config: dict[str, Any] | None = None
    manifest: dict[str, Any] | None = None

    @property
    def active_path(self) -> Path:
        return self.factory_dir / "active"


def expected_manifest_files(cfg: dict[str, Any]) -> list[str]:
    files = ["config.json"]
    files += [f"agents/{n}.md" for n in AGENT_NAMES]
    files += [f"templates/{n}.md" for n in TEMPLATE_NAMES]
    return sorted(files)


def invalid(repo: Path, reason: str) -> InstallStatus:
    return InstallStatus(False, reason, repo, repo / ".factory")


def verify_install(repo: Path) -> InstallStatus:
    repo = Path(repo)
    factory = repo / ".factory"
    active = factory / "active"
    if not active.exists() and not active.is_symlink():
        return invalid(repo, "no active install")
    if not active.is_symlink():
        return invalid(repo, ".factory/active is not a symlink")
    try:
        target = active.resolve(strict=True)
    except OSError as exc:
        return invalid(repo, f"active symlink broken: {exc}")
    gen_root = (factory / "generations").resolve()
    try:
        target.relative_to(gen_root)
    except ValueError:
        return invalid(repo, "active symlink escapes generations directory")
    if target.parent != gen_root:
        return invalid(repo, "active does not point directly at a generation")
    if not target.is_dir():
        return invalid(repo, "generation directory missing")
    manifest_path = target / "manifest.json"
    if not manifest_path.is_file():
        return invalid(repo, "manifest.json missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return invalid(repo, f"manifest unreadable: {exc}")
    if not isinstance(manifest, dict):
        return invalid(repo, "manifest is not an object")
    gen_id = manifest.get("generation_id")
    if not isinstance(gen_id, str) or gen_id != target.name:
        return invalid(repo, "manifest generation_id does not match directory")
    for key in ("schema_version", "kickoff_session_id", "created_at", "files"):
        if key not in manifest:
            return invalid(repo, f"manifest missing {key}")
    if manifest.get("schema_version") != 1:
        return invalid(repo, "manifest schema_version invalid")
    if not isinstance(manifest.get("kickoff_session_id"), str) or not manifest["kickoff_session_id"]:
        return invalid(repo, "manifest kickoff_session_id invalid")
    if not isinstance(manifest.get("created_at"), str) or not manifest["created_at"]:
        return invalid(repo, "manifest created_at invalid")
    files_meta = manifest.get("files")
    if not isinstance(files_meta, dict):
        return invalid(repo, "manifest files invalid")
    cfg_path = target / "config.json"
    if not cfg_path.is_file():
        return invalid(repo, "config.json missing")
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return invalid(repo, f"config unreadable: {exc}")
    cfg_errors = validate_config(cfg)
    if cfg_errors:
        return invalid(repo, "config schema invalid: " + "; ".join(cfg_errors))
    if cfg.get("generation_id") != gen_id:
        return invalid(repo, "config generation_id does not match manifest")
    expected = expected_manifest_files(cfg)
    if set(files_meta) != set(expected):
        return invalid(repo, "manifest file list does not match required generation files")
    actual_files: dict[str, str] = {}
    for rel in expected:
        path = target / rel
        if not path.is_file():
            return invalid(repo, f"generation file missing: {rel}")
        try:
            raw = path.read_bytes()
        except OSError as exc:
            return invalid(repo, f"generation file unreadable: {rel}: {exc}")
        digest = sha256_hex(raw)
        if files_meta.get(rel) != digest:
            return invalid(repo, f"hash mismatch for {rel}")
        try:
            actual_files[rel] = raw.decode("utf-8")
        except UnicodeDecodeError:
            return invalid(repo, f"generation file is not UTF-8: {rel}")
    # Reject unmanifested files (hand-edited / partial installs).
    present = set()
    for dirpath, dirnames, filenames in os.walk(target):
        for fn in filenames:
            p = Path(dirpath) / fn
            rel = p.relative_to(target).as_posix()
            if rel != "manifest.json":
                present.add(rel)
    if present != set(expected):
        return invalid(repo, "generation contains unexpected or missing files")
    structure_errors = validate_structure(actual_files, cfg)
    if structure_errors:
        return invalid(repo, "structure invalid: " + "; ".join(structure_errors))
    return InstallStatus(
        True,
        "ok",
        repo,
        factory,
        gen_id,
        target,
        cfg,
        manifest,
    )
