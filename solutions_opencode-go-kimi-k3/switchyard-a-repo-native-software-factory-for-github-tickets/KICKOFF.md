# Switchyard kickoff

Kickoff is the only operation that creates an install generation or changes `.factory/active`. It always starts a new ACP session and always interviews the operator—even when a complete active config already exists. Prior values are visible defaults only where permitted; they never count as answers from the current session. `autonomy_policy` has no default and no prefill.

## Before you start

- Run from the target git repository (or pass `--repo PATH`).
- Ensure the intended base branch exists locally and resolves to a commit, and that `origin/<base_branch>` can be fetched.
- Authenticate `gh` and your ACP agent beforehand. `gh auth status` must succeed.
- Verify that `opencode acp` supports Switchyard’s documented ACP subset with `bin/switchyard doctor` after installation.
- Do not provide tokens, passwords, credentials, or API keys. Kickoff rejects secret-looking elicitation properties and never asks for them.

## Mandatory interview topics

Every topic needs an `elicitation/create` **accept** response with valid content in this invocation’s session:

| Property | Accepted value |
|---|---|
| `base_branch` | Existing branch accepted by `git check-ref-format --branch` and resolvable to a commit |
| `trigger_label` | Non-empty GitHub label, at most 50 characters, no commas or leading/trailing whitespace |
| `reply_prefix` | `/` followed by a lowercase letter and up to 19 lowercase letters, digits, or hyphens |
| `validation_commands` | 1–20 non-empty lines; each parsed with POSIX `shlex.split`, later run without a shell |
| `protected_paths` | Repo-relative `fnmatch` globs, one per line; `none` or `-` for none; no absolute paths or `..` |
| `max_concurrent_workstreams` | Integer 1–8 |
| `max_attempts_per_workstream` | Integer 1–10 |
| `max_attempts_per_ticket` | Integer 1–30 |
| `escalation_preference` | `ask`, `park`, or `stop` |
| `autonomy_policy` | `human-only` or `gated-auto`; explicitly chosen every time |

Forms use flat object schemas containing string, integer, boolean, or string-enum properties. Lists are newline-separated strings, not nested arrays/objects. Declines, cancels, malformed schemas, unsupported property types, and invalid content do not count. Missing accepted topics produce exit 10 and a list of unanswered keys.

For unattended offline testing, a UI script maps property names to values (or `{ "action": "decline" }` / `{ "action": "cancel" }`) and supplies `final_confirm`. This changes only the user-interface double; runtime still enforces current-session answers, validation, coverage, and final confirmation.

## What kickoff validates

After the interview session ends, runtime validates all answers again, renders the six role prompts and five communication templates from `blueprints/`, and stages the generation under `.factory/tmp/`.

The install must contain exactly:

```text
config.json
manifest.json
agents/orchestrator.md
agents/ticket-breakdown.md
agents/workstream-plan.md
agents/implementation.md
agents/validation.md
agents/code-review.md
templates/breakdown-comment.md
templates/pr.md
templates/review.md
templates/human-question.md
templates/status-comment.md
```

Each agent retains `## Remit`, `## Required inputs`, `## Allowed tools`, `## Deliverables`, `## Stop and escalation`, and `## Result envelope`, plus an untrusted-data warning. Templates retain their required sections and placeholders. Unknown or unresolved placeholders, missing front matter/headings, invalid config, and structural contradictions fail installation.

To change wording or policy prompt text, edit source `blueprints/` deliberately and rerun kickoff. Hand-editing an active generation invalidates its manifest and causes normal operations to exit 3 with `run switchyard kickoff`.

## Review and confirm

Before promotion, kickoff displays the resolved non-secret config, target generation ID, escalation preference, and merge-policy consequences:

- **human-only** means runtime never merges; external human merges are observed during sync.
- **gated-auto** means runtime can merge only after validation and clean review at the exact current candidate, no protected-path changes or open block, and a fresh mergeable PR read whose head matches.

Type exactly:

```text
install
```

Anything else declines with exit 10. On confirmation, runtime moves the complete staging generation to `.factory/generations/<generation_id>/`, fsyncs it, writes `manifest.json` with the kickoff session ID, creation timestamp, and SHA-256 of every required file, and atomically replaces `.factory/active` using a temporary symlink plus `os.replace`.

On decline, cancel, timeout, validation failure, or crash, staging is removed. The old generation, symlink, config, and state DB remain unchanged. Old generations are never edited.

## After installation

```sh
bin/switchyard doctor
bin/switchyard status
bin/switchyard tick --manual --ticket 42 --request-id first-local-run
```

A fresh checkout with no `.factory/active` is intentionally unusable by `tick` until kickoff completes. This includes GitHub-hosted CI checkouts; see README.md for persistent-runner requirements.
