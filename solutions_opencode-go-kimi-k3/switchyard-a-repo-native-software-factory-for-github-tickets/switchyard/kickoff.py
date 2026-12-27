"""Enforced kickoff interview, staged install validation and atomic promotion."""
from __future__ import annotations

from pathlib import Path
import json
import os
import shutil
import sys
from typing import Any

from . import VERSION
from .acp import AcpClient, ProtocolError
from .adapters.commands import resolve_adapter_argv
from .adapters.gh import GhAdapter
from .clock import Clock
from .config import (
    AGENT_NAMES,
    TEMPLATE_NAMES,
    TEMPLATE_REQUIREMENTS,
    ConfigError,
    config_placeholder_values,
    render_blueprint_text,
    render_template_source,
    replace_placeholders,
    validate_agent_structure,
    validate_config,
    validate_structure,
    validate_template_structure,
    verify_install,
)
from .forms import (
    MANDATORY_KEYS,
    has_secret_property,
    sanitized_form_schema,
    validate_answer,
    validate_elicitation_schema,
    validate_schema_value,
    build_config,
)
from .ids import generation_id as make_generation_id, sha256_hex, token
from .locks import execution_lock


class KickoffFailure(RuntimeError):
    pass


def blueprint_root(repo: Path) -> Path:
    local = Path(repo) / "blueprints"
    if local.is_dir():
        return local
    return Path(__file__).resolve().parent.parent / "blueprints"


def _write_file(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    os.chmod(path, mode)


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


class ScriptedUI:
    def __init__(self, script: dict[str, Any]):
        self.script = script
        self.final_seen = False

    def present_form(self, schema: dict[str, Any], message: str) -> dict[str, Any]:
        props = schema.get("properties", {})
        content: dict[str, Any] = {}
        saw = False
        for key in props:
            if key not in self.script:
                continue
            saw = True
            entry = self.script[key]
            if isinstance(entry, dict):
                action = entry.get("action")
                if action in ("decline", "cancel"):
                    return {"action": action}
                content_raw = entry.get("content")
                if isinstance(content_raw, dict) and key in content_raw:
                    content[key] = content_raw[key]
                elif isinstance(content_raw, dict) and len(content_raw) == 1 and key not in content_raw:
                    # tolerate wrapping a single scalar; still only if scalar
                    val = next(iter(content_raw.values()))
                    if not isinstance(val, dict):
                        content[key] = val
                    else:
                        continue
                else:
                    content[key] = content_raw
            elif entry in ("decline", "cancel"):
                return {"action": entry}
            else:
                content[key] = entry
        if not saw:
            return {"action": "decline"}
        return {"action": "accept", "content": content}

    def confirm(self, summary: str) -> bool:
        val = self.script.get("final_confirm")
        if val == "install":
            return True
        if isinstance(val, dict):
            if val.get("action") == "accept":
                c = val.get("content")
                if c == "install" or (isinstance(c, dict) and c.get("final_confirm") == "install"):
                    return True
        return False


class TerminalUI:
    def __init__(self, viewer=None):
        self.viewer = viewer or sys.stdout

    def present_form(self, schema: dict[str, Any], message: str) -> dict[str, Any]:
        print("\n" + (message or "Switchyard kickoff"), file=self.viewer)
        props = schema.get("properties", {})
        content: dict[str, Any] = {}
        for key, prop in props.items():
            typ = prop.get("type")
            title = prop.get("title", key)
            desc = prop.get("description", "")
            default = prop.get("default")
            enum = prop.get("enum")
            prompt = f"{title} ({key})"
            if desc:
                prompt += f" — {desc}"
            if enum:
                prompt += f" [{ ' | '.join(enum) }]"
            if default is not None:
                prompt += f" [default: {default}]"
            prompt += ": "
            try:
                raw = input(prompt)
            except EOFError:
                return {"action": "cancel"}
            except KeyboardInterrupt:
                return {"action": "cancel"}
            s = raw.strip()
            if s in (":decline", "/decline"):
                return {"action": "decline"}
            if s in (":cancel", "/cancel"):
                return {"action": "cancel"}
            if s == "" and default is not None:
                content[key] = default
                continue
            if typ == "integer":
                try:
                    content[key] = int(s)
                except ValueError:
                    content[key] = s
            elif typ == "boolean":
                content[key] = s.lower() in ("true", "yes", "1", "y")
            elif key == "validation_commands" or key == "protected_paths":
                print(f"Enter {key} lines, end with a single '.' line:")
                lines = []
                while True:
                    try:
                        ln = input()
                    except EOFError:
                        break
                    if ln.strip() == ".":
                        break
                    lines.append(ln)
                content[key] = "\n".join(lines)
            else:
                content[key] = raw
        return {"action": "accept", "content": content}

    def confirm(self, summary: str) -> bool:
        print("\n" + summary, file=self.viewer)
        try:
            answer = input("Type install to confirm: ")
        except (EOFError, KeyboardInterrupt):
            return False
        return answer == "install"


def load_ui_script(path: Path) -> ScriptedUI:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise KickoffFailure(f"cannot read ui script: {exc}") from exc
    except ValueError as exc:
        raise KickoffFailure(f"invalid ui script JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise KickoffFailure("ui script must be an object")
    return ScriptedUI(data)


def _existing_defaults(cfg: dict[str, Any] | None) -> dict[str, Any]:
    if not cfg:
        return {}
    out: dict[str, Any] = {}
    out["base_branch"] = cfg.get("base_branch")
    out["trigger_label"] = cfg.get("trigger_label")
    out["reply_prefix"] = cfg.get("reply_prefix")
    out["validation_commands"] = "\n".join(
        " ".join(c.get("argv", [])) for c in cfg.get("validation_commands", [])
    )
    pp = cfg.get("protected_paths", [])
    out["protected_paths"] = "\n".join(pp) if pp else "none"
    budgets = cfg.get("budgets", {})
    out["max_concurrent_workstreams"] = budgets.get("max_concurrent_workstreams")
    out["max_attempts_per_workstream"] = budgets.get("max_attempts_per_workstream")
    out["max_attempts_per_ticket"] = budgets.get("max_attempts_per_ticket")
    out["escalation_preference"] = cfg.get("escalation_preference")
    # autonomy_policy is intentionally never supplied as a default.
    return out


def _render_generation_files(
    repo: Path, cfg: dict[str, Any], generation_id: str
) -> dict[str, str]:
    root = blueprint_root(repo)
    values = config_placeholder_values(cfg)
    files: dict[str, str] = {}
    for name in AGENT_NAMES:
        src_path = root / "agents" / f"{name}.md"
        if not src_path.is_file():
            raise KickoffFailure(f"blueprint missing agents/{name}.md")
        src = src_path.read_text(encoding="utf-8")
        rendered = render_blueprint_text(src, values)
        files[f"agents/{name}.md"] = rendered
    for name in TEMPLATE_NAMES:
        src_path = root / "templates" / f"{name}.md"
        if not src_path.is_file():
            raise KickoffFailure(f"blueprint missing templates/{name}.md")
        src = src_path.read_text(encoding="utf-8")
        allowed = set(TEMPLATE_REQUIREMENTS[name]["placeholders"])
        rendered = render_template_source(src, values, allowed)
        files[f"templates/{name}.md"] = rendered
    return files


def _validate_generation(cfg: dict[str, Any], files: dict[str, str]) -> list[str]:
    errors = validate_config(cfg)
    errors += validate_structure(files, cfg)
    return errors


def run_kickoff(
    repo: Path,
    *,
    ui_script: str | Path | None = None,
    env: dict[str, str] | None = None,
    out=None,
    err=None,
) -> int:
    repo = Path(repo).resolve()
    out = out or sys.stdout
    err = err or sys.stderr
    env = dict(os.environ if env is None else env)
    try:
        with execution_lock(repo):
            return _run_kickoff_locked(repo, ui_script=ui_script, env=env, out=out, err=err)
    except Exception as exc:
        from .locks import LockBusy

        if isinstance(exc, LockBusy):
            print(f"switchyard: {exc}", file=err)
            return 1
        raise


def _run_kickoff_locked(
    repo: Path,
    *,
    ui_script: str | Path | None,
    env: dict[str, str],
    out,
    err,
) -> int:
    clock = Clock(env)
    existing_status = verify_install(repo)
    existing_cfg = existing_status.config if existing_status.valid else None
    existing_defaults = _existing_defaults(existing_cfg)

    try:
        git_argv = resolve_adapter_argv(["git"], "SWITCHYARD_GIT_CMD", repo, env)
        gh_argv = resolve_adapter_argv(["gh"], "SWITCHYARD_GH_CMD", repo, env)
        acp_argv = resolve_adapter_argv(["opencode", "acp"], "SWITCHYARD_ACP_CMD", repo, env)
    except Exception as exc:
        print(f"switchyard: {exc}", file=err)
        return 1

    # Verify existing gh auth; never ask for tokens.
    from .adapters.git import GitAdapter

    git = GitAdapter(git_argv, repo)
    if not git.is_repo():
        print("switchyard: kickoff requires a git repository", file=err)
        return 1
    gh = GhAdapter(gh_argv, repo, env)
    if not gh.auth_status():
        print("switchyard: gh auth status failed; authenticate gh first (no tokens are stored)", file=err)
        return 1

    if ui_script is not None:
        try:
            ui = load_ui_script(Path(ui_script))
        except KickoffFailure as exc:
            print(f"switchyard: {exc}", file=err)
            return 1
    else:
        ui = TerminalUI(out)

    blueprint_path = blueprint_root(repo) / "kickoff.md"
    if not blueprint_path.is_file():
        print("switchyard: blueprints/kickoff.md missing", file=err)
        return 1
    kickoff_text = blueprint_path.read_text(encoding="utf-8")

    accepted: dict[str, Any] = {}
    accepted_raw: dict[str, Any] = {}
    current_session: dict[str, str] = {"id": None}
    rejections: list[dict[str, Any]] = []

    def on_elicitation(params: dict[str, Any]) -> tuple[str, Any]:
        sid = params.get("sessionId")
        if current_session["id"] is None or sid != current_session["id"]:
            return ("error", (-32602, "elicitation sessionId does not match this session"))
        raw_schema = params.get("requestedSchema")
        # Strip autonomy defaults/prefill before schema validation as well as before
        # displaying the form. A prior value is never allowed to become an answer.
        schema = sanitized_form_schema(raw_schema) if isinstance(raw_schema, dict) else raw_schema
        ok, msg = validate_elicitation_schema(schema)
        if not ok:
            rejections.append({"reason": msg})
            return ("error", (-32602, f"unsupported elicitation schema: {msg}"))
        if has_secret_property(schema):
            # Never record, display or forward secret-bearing schemas.
            rejections.append({"reason": "secret property rejected"})
            return ("error", (-32602, "secret/token properties are not allowed"))
        sanitized = schema
        props = sanitized.get("properties", {})
        for key, prop in props.items():
            if key == "autonomy_policy":
                prop.pop("default", None)
                prop.pop("prefill", None)
                continue
            if key in existing_defaults and "default" not in prop:
                val = existing_defaults.get(key)
                if val is not None:
                    if prop.get("type") == "integer" and isinstance(val, int):
                        prop["default"] = val
                    elif prop.get("type") == "string" and isinstance(val, str):
                        if "enum" not in prop or val in prop.get("enum", []):
                            prop["default"] = val
        message = params.get("message") if isinstance(params.get("message"), str) else "Switchyard kickoff"
        response = ui.present_form(sanitized, message)
        if not isinstance(response, dict):
            return ("result", {"action": "decline"})
        action = response.get("action")
        if action not in ("accept", "decline", "cancel"):
            return ("result", {"action": "decline"})
        result_payload: dict[str, Any] = {"action": action}
        if action == "accept":
            content = response.get("content")
            if not isinstance(content, dict):
                result_payload = {"action": "decline"}
            else:
                clean_content: dict[str, Any] = {}
                for key, val in content.items():
                    if key not in props:
                        continue
                    prop = sanitized["properties"][key]
                    if not validate_schema_value(prop, val):
                        continue
                    ok_answer, _err, normalized = validate_answer(key, val, repo)
                    if not ok_answer:
                        continue
                    accepted[key] = normalized
                    accepted_raw[key] = val
                    clean_content[key] = val
                result_payload["content"] = clean_content
        return ("result", result_payload)

    stderr_log = repo / ".factory" / "logs" / f"kickoff-{clock.now().replace(':', '')}-{token(8)}.stderr.log"
    transcript_log = repo / ".factory" / "logs" / f"kickoff-{clock.now().replace(':', '')}-{token(8)}.transcript.log"
    client = AcpClient(
        acp_argv,
        repo,
        env=env,
        stderr_path=stderr_log,
        transcript_path=transcript_log,
        on_permission=lambda params: {"outcome": {"outcome": "cancelled"}},
        on_elicitation=on_elicitation,
    )
    session_id = None
    outcome = None

    def control_poll() -> str | None:
        if (repo / ".factory" / "PAUSED").exists():
            return "pause"
        return None

    try:
        client.start()
        client.initialize(kickoff=True)
        session_id = client.session_new(repo)
        current_session["id"] = session_id
        prompt_text = f"SWITCHYARD_ROLE=kickoff\n\n{kickoff_text}"
        outcome = client.prompt(
            session_id,
            prompt_text,
            timeout=900.0,
            cancel_grace_seconds=5.0,
            control_poll=control_poll,
        )
    except ProtocolError as exc:
        print(f"switchyard: kickoff ACP error: {exc}", file=err)
        try:
            client.close()
        except Exception:
            pass
        _cleanup_logs(stderr_log, transcript_log)
        return 1
    except Exception as exc:
        print(f"switchyard: kickoff failed: {exc}", file=err)
        try:
            client.close()
        except Exception:
            pass
        _cleanup_logs(stderr_log, transcript_log)
        return 1
    finally:
        try:
            client.close()
        except Exception:
            pass

    # Validate mandatory answers in canonical order.
    missing: list[str] = []
    normalized: dict[str, Any] = {}
    for key in MANDATORY_KEYS:
        if key not in accepted:
            missing.append(key)
            continue
        ok, _msg, norm = validate_answer(key, accepted_raw.get(key, accepted[key]), repo)
        if not ok:
            missing.append(key)
            continue
        normalized[key] = norm

    if outcome is None or getattr(outcome, "protocol_error", False):
        msg = outcome.error if outcome else "no prompt result"
        print(f"switchyard: kickoff ACP protocol error: {msg}", file=err)
        _cleanup_logs(stderr_log, transcript_log)
        return 1
    if outcome.cancelled or outcome.timed_out or outcome.stop_reason in ("cancelled", "refusal") or outcome.stop_reason != "end_turn":
        print(f"switchyard: kickoff cancelled or incomplete (stopReason={outcome.stop_reason})", file=err)
        if missing:
            print("unanswered keys: " + ", ".join(missing), file=err)
        _cleanup_logs(stderr_log, transcript_log)
        return 10
    if missing:
        print("switchyard: kickoff incomplete; run switchyard kickoff again", file=err)
        for key in missing:
            print(f"unanswered: {key}", file=err)
        print("unanswered keys: " + ", ".join(missing), file=err)
        _cleanup_logs(stderr_log, transcript_log)
        return 10

    now = clock.now()
    gen_id = make_generation_id(now)
    cfg = build_config(gen_id, normalized, normalized["protected_paths"], normalized["validation_commands"])
    cfg_errors = validate_config(cfg)
    if cfg_errors:
        print("switchyard: config validation failed: " + "; ".join(cfg_errors), file=err)
        _cleanup_logs(stderr_log, transcript_log)
        return 1
    try:
        files = _render_generation_files(repo, cfg, gen_id)
    except (KickoffFailure, ConfigError) as exc:
        print(f"switchyard: install validation failed: {exc}", file=err)
        _cleanup_logs(stderr_log, transcript_log)
        return 1
    errors = _validate_generation(cfg, files)
    if errors:
        print("switchyard: install validation failed:\n" + "\n".join(f"  - {e}" for e in errors), file=err)
        _cleanup_logs(stderr_log, transcript_log)
        return 1

    staging = repo / ".factory" / "tmp" / f"staging-{gen_id}"
    promoted = False
    keep_logs = False
    try:
        staging.mkdir(parents=True, exist_ok=False)
        os.chmod(staging, 0o700)
        config_text = json.dumps(cfg, indent=2, sort_keys=True) + "\n"
        _write_file(staging / "config.json", config_text)
        for rel, text in files.items():
            _write_file(staging / rel, text)
        manifest = {
            "schema_version": 1,
            "generation_id": gen_id,
            "kickoff_session_id": session_id,
            "created_at": now,
            "files": {
                rel: sha256_hex((staging / rel).read_bytes())
                for rel in sorted(["config.json", *files.keys()])
            },
        }
        _write_file(staging / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        # Verify what was written before asking for confirmation.
        re_files = {"config.json": config_text}
        for rel in files:
            re_files[rel] = (staging / rel).read_text(encoding="utf-8")
        check_errors = validate_config(cfg)
        for name in AGENT_NAMES:
            check_errors += validate_agent_structure(name, re_files[f"agents/{name}.md"])
        for name in TEMPLATE_NAMES:
            check_errors += validate_template_structure(
                name, re_files[f"templates/{name}.md"], cfg["reply_prefix"]
            )
        if check_errors:
            print("switchyard: staged install validation failed:\n" + "\n".join(check_errors), file=err)
            return 1

        policy_note = (
            "autonomy_policy=gated-auto: runtime may merge a PR only after validation and clean review at the exact candidate SHA, with no blocking findings and no protected-path changes; every other merge request is recorded and refused."
            if cfg["autonomy_policy"] == "gated-auto"
            else "autonomy_policy=human-only: runtime never merges; humans merge externally and request_merge is always refused."
        )
        summary = (
            "Switchyard install summary\n"
            f"Target generation: {gen_id}\n"
            f"Resolved config:\n{json.dumps(cfg, indent=2, sort_keys=True)}\n"
            f"Policy consequences: {policy_note}\n"
            f"Escalation preference: {cfg['escalation_preference']}\n"
        )
        print(summary, file=out)
        if not ui.confirm(summary):
            print("switchyard: final confirmation declined; nothing installed", file=err)
            return 10

        factory = repo / ".factory"
        generations = factory / "generations"
        generations.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(generations, 0o700)
        except OSError:
            pass
        dest = generations / gen_id
        if dest.exists():
            print("switchyard: generation collision; nothing installed", file=err)
            return 1
        os.replace(staging, dest)
        _fsync_dir(dest)
        _fsync_dir(generations)
        tmp_link = factory / f"active.tmp-{token(8)}"
        os.symlink(f"generations/{gen_id}", tmp_link)
        if (factory / "active").exists() and not (factory / "active").is_symlink():
            try:
                os.unlink(tmp_link)
            except OSError:
                pass
            shutil.rmtree(dest, ignore_errors=True)
            print("switchyard: .factory/active exists and is not a symlink; promotion refused", file=err)
            return 1
        os.replace(tmp_link, factory / "active")
        promoted = True
        keep_logs = True
        _fsync_dir(factory)
        print(f"switchyard: installed generation {gen_id}", file=out)
        return 0
    except Exception as exc:
        if not promoted:
            try:
                if staging.exists():
                    shutil.rmtree(staging, ignore_errors=True)
            except Exception:
                pass
            dest = repo / ".factory" / "generations" / gen_id
            if dest.exists() and not (repo / ".factory" / "active").is_symlink():
                shutil.rmtree(dest, ignore_errors=True)
        print(f"switchyard: kickoff install failed: {exc}", file=err)
        return 1
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if not keep_logs:
            _cleanup_logs(stderr_log, transcript_log)


def _cleanup_logs(*paths: Path) -> None:
    for p in paths:
        try:
            p.unlink()
        except OSError:
            pass
