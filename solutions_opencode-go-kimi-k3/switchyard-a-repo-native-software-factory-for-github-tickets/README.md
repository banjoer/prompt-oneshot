# Switchyard

**Produced 2026-12-25T10:23:09Z by Kimi K3 (opencode-go).**

Switchyard turns a labelled GitHub issue into isolated implementation work, authoritative validation, a dated review, and—only when policy and gates permit—a pull-request merge. The repository is both the toolkit and the target project. Agents plan and work; the deterministic Python runtime owns installation, git worktrees, pushes, validation commands, GitHub writes, reviews, and merges.

The implementation uses **Python 3.11+ standard library only**, local `git`, the `gh` CLI, and an ACP agent (`opencode acp` by default). It has no package installer, web service, framework, or build step.

## Safety model at a glance

- Mutable state, generations, logs, locks, and worktrees live under **`.factory/`**, which is gitignored. Normal runtime work does not edit the base checkout.
- `.factory/active` is a symlink to an immutable generation. Every normal operation checks the manifest, SHA-256 hashes, config schema, six role prompts, and five communication templates before making external calls.
- Only `kickoff` creates generation content or promotes `active`. Promotion uses a staging directory, fsync, and atomic symlink replacement. A declined or failed reinstall leaves the previous install alone.
- The orchestrator has no tools. Workers cannot call GitHub, push, merge, edit another workstream, or write the install. Ticket, comment, PR, and agent text is untrusted data.
- Runtime executes configured validation commands itself with `shell=False` in a detached worktree at the exact candidate SHA. A worker PASS cannot override a failing command.
- Runtime-rendered templates carry idempotency markers. Agent prose is never posted as an issue comment, PR body, or review.
- No GitHub or OpenCode token is requested, stored, printed, or placed in generated config. Authentication remains with the already-authenticated `gh` and ACP processes.

## Prerequisites and setup

1. Use a Unix-like OS with symlinks and `fcntl.flock`, Python 3.11 or newer, and git.
2. Authenticate the existing tools outside Switchyard:

   ```sh
   gh auth status
   opencode acp   # must support the ACP subset documented below
   ```

   Do not paste a token into a kickoff answer, config file, issue, or log. Kickoff rejects form properties whose names look like tokens, passwords, credentials, secrets, or API keys.
3. Put `bin/switchyard`, `switchyard/`, and `blueprints/` in the target git repository. Ensure `origin/<base_branch>` exists and is fetchable.
4. Check the machine and start the enforced interview:

   ```sh
   bin/switchyard doctor
   bin/switchyard kickoff
   bin/switchyard doctor
   ```

   `doctor` before installation is expected to fail. `kickoff` verifies `gh auth status` and the ACP handshake, then starts a **new** ACP session. Existing config supplies visible defaults where allowed, but never counts as a current answer. Autonomy is never prefilled.
5. Type exactly `install` at the final confirmation to promote the staged generation.

For an offline/scripted installation, `--ui-script` maps canonical form properties to answers and includes `final_confirm`:

```sh
bin/switchyard kickoff --ui-script tests/fakes/kickoff_script.json
```

A missing, declined, cancelled, or invalid mandatory answer exits 10. A final confirmation other than exactly `install` also exits 10. See [KICKOFF.md](KICKOFF.md).

## Commands

The repository defaults to the current directory; every command accepts `--repo PATH`.

```text
bin/switchyard kickoff [--ui-script FILE]
bin/switchyard tick [--manual --ticket N --request-id ID]
bin/switchyard run [--interval 60] [--max-ticks N]
bin/switchyard status [--json]
bin/switchyard doctor
bin/switchyard cancel (--ticket N | --run ID) [--reason TEXT]
bin/switchyard pause [--reason TEXT]
bin/switchyard resume
bin/switchyard demo
bin/switchyard version
```

`kickoff`, `tick`, and each tick in `run` use the exclusive execution lock. `cancel` and `pause` use the state lock so they can interrupt an active tick. `status` and `doctor` are read-only. `run` releases the execution lock between ticks, handles SIGINT/SIGTERM, and continues after operational tick failures.

Exit codes are `0` success, `1` operational/doctor failure, `2` usage, `3` no valid install, and `10` kickoff incomplete/declined. `status` and `doctor` can report an invalid install without one; `tick`, `run`, `cancel`, `pause`, and `resume` fail closed with exit 3.

## Triggering and polling

An **open** issue with the configured trigger label enters the factory. A tick:

1. recovers interrupted plans/runs and stale leases;
2. polls labelled issues and their comments plus every known PR, its reviews, check rollup, and state;
3. inserts stable dedupe-keyed events;
4. fires due wakeups once;
5. processes ready tickets in ascending issue-number order, with at most one orchestrator plan per ticket per tick.

For a repository-local/manual invocation without GitHub automation:

```sh
bin/switchyard tick --manual --ticket 42 --request-id local-change-2026-01-14
```

Replaying the request ID is a no-op. Manual `tick` works entirely offline when fake adapters are configured. Replaying polls cannot duplicate comments, reviews, PRs, labels, workstreams, or merges. Every outbound delivery is looked up by marker before creation; a marker with different content is a `delivery_conflict`, not an overwrite.

## Configuration and policy

Kickoff writes canonical JSON similar to:

```json
{
  "schema_version": 1,
  "base_branch": "main",
  "trigger_label": "factory:ready",
  "reply_prefix": "/switchyard",
  "autonomy_policy": "gated-auto",
  "escalation_preference": "ask",
  "merge_method": "squash"
}
```

The generated config also contains the managed label mapping, protected-path globs, validation argv commands and timeouts, attempt/concurrency budgets, adapter argv arrays, and runtime limits. It never contains credentials.

### Validation commands and protected paths

Enter 1–20 non-empty command lines. Each line is parsed with POSIX `shlex.split` and later executed as an argv array, **never as a shell command**. For example:

```text
python3 tests/run_checks.py
python3 -m unittest discover -s tests -v
```

Protected paths are repository-relative `fnmatch.fnmatchcase` globs, one per line. `none` or `-` means no protected paths. Absolute paths and `..` are rejected. A commit touching a protected path is rejected before push and the unpushed worktree is reset to its last accepted candidate or original base.

### Autonomy

- `human-only`: runtime never merges. Humans merge externally; every `request_merge` is recorded and refused with `policy_human_only`.
- `gated-auto`: runtime may merge only when the workstream is `review_clean`, validation passed and review is clean at the **current candidate SHA**, blocking findings are empty, no protected path changed, no question/block/pause/cancel exists, and a fresh PR read says `OPEN`, `MERGEABLE`, and `headRefOid == candidate_sha`.

A merge uses `gh pr merge N --squash|merge|rebase --match-head-commit SHA`, verifies the merged state, and never deletes a branch. Moved heads, stale expected commits, unsatisfied gates, and orchestrator override fields are refused. `request_merge` is a request, not a privilege escalation.

### Labels and human replies

Symbolic managed labels are `trigger`, `working`, `needs_human`, `blocked`, `pr_ready`, and `done`. Their actual names are recorded in config; the trigger name equals `trigger_label`.

A relevant reply is a non-runtime issue comment beginning with the configured prefix, whitespace, and non-empty text:

```text
/switchyard Use ISO 4217 codes for all amounts.
```

Runtime authorship is determined by delivery ID and reserved marker, **not GitHub login**, so the operator may use the same login as `gh`. Unprefixed comments, runtime comments, and replays do not unblock work. `/switchyard cancel` cancels. `/switchyard resume` is mandatory for a stopped ticket and also resumes blocked/parked work.

Escalation preference controls budget/rejection-limit incidents:

- `ask`: open one managed question and block on it;
- `park`: post managed status, block, and resume on any relevant reply;
- `stop`: post managed status, block, and require `/switchyard resume`.

## Workstreams, gates, and review

A workstream gets one persistent branch and worktree:

```text
factory/ticket-<n>/<workstream-id>
.factory/worktrees/ticket-<n>/<workstream-id>/
```

The first implementation dispatch fetches the current `origin/<base_branch>` tip, records it as `base_sha`, and creates the branch there. Dependencies must be merged first. Rework reuses the same worktree and original base; runtime never automatically rebases or rewrites pushed history. Only explicit `refs/heads/factory/...:refs/heads/factory/...` non-force pushes are allowed.

Implementation results are checked against worktree HEAD, clean status, ancestry, new commits, the actual base-to-candidate file set, and protected paths. Validation and review run in separate ephemeral detached gate worktrees. Review postings always use GitHub’s `COMMENT` event, never native APPROVE/REQUEST_CHANGES; their validated body contains the dated commit, verdict, findings, and evidence.

The workstream state machine is:

```text
planned → implementing → commit_ready → validating → validated → reviewing → review_clean
```

with `validation_failed`, `changes_requested`, `rework_needed`, `implementation_blocked`, `merged`, and `closed` for failure/rework/external outcomes. Transient states prevent duplicate dispatch. New candidates invalidate old-SHA gates.

## Pause, cancellation, state, and recovery

- `pause` creates `.factory/PAUSED`. While present, tick/run performs no sync, dispatch, gate command, push, GitHub write, or merge. Active ACP loops observe pause and stop before the next effect.
- `cancel --ticket N` cancels pending events/wakeups and best-effort removes working labels. `cancel --run ID` writes a run cancel flag. The ACP loop polls at least every 0.5 seconds, sends `session/cancel`, waits the configured grace period, then terminates/kills if needed. Cancelled results are not applied. Branches and persistent worktrees remain for inspection.
- State is SQLite at `.factory/state/switchyard.db`, with WAL, foreign keys, `BEGIN IMMEDIATE` transitions, a 0700 state directory, and 0600 DB/log files. It records tickets, events, breakdowns, plans, workstreams, runs, gates, deliveries, questions, wakeups, leases, sessions, cursors, migrations, and timeline decisions.
- Tick-start recovery abandons ownerless runs, interrupts executing plans with exactly one `plan_interrupted` event, restores transient states, removes orphan gate worktrees, preserves persistent work, reconciles pending deliveries by marker, and re-synthesizes missing internal results once.
- ACP session IDs/cwds are recorded. A later run uses `session/load` only when the agent advertises `loadSession` and cwd matches; otherwise it starts a new session.

`status --json` includes install/config, pause state, budgets, tickets/workstreams, questions, pending events/wakeups, leases/runs, and recent decisions. `doctor` checks Python, git, blueprints, manifest/hashes, SQLite integrity and modes, commands, `gh auth status`, ACP initialize, orphan gates, and stale leases.

## ACP adapter scope and verified limits

The adapter speaks **only the normative newline-delimited JSON-RPC 2.0 subset** used by this project:

- `initialize` protocol version 1, with fs/terminal capabilities false; form elicitation advertised only for kickoff;
- `session/new`, optional `session/load`, and one text block in `session/prompt`;
- streamed `session/update` chunks and `stopReason: end_turn` completion;
- concurrent `session/request_permission`, kickoff `elicitation/create`, `session/cancel`, and JSON-RPC errors for unsupported requests.

Stdout must contain ACP frames only. Malformed output, unknown response IDs, EOF before a prompt result, unsupported protocol versions/shapes, timeouts, refusals, and cancellations fail closed. The included scripted agent is the compatibility reference used by tests and demo. **No claim is made about other OpenCode versions or ACP extensions.** A locally installed build that emits a different shape is rejected rather than adapted speculatively; run `doctor` to verify its handshake.

Permission decisions are runtime policy, never prompt policy. Read/search/list locations must realpath inside the assigned worktree. Only implementation can edit/write/delete/move there. Its execute permission is restricted to argv-form `git status|diff|log|show|add|commit|rev-parse|ls-files` with safe cwd/operands. `gh`, network tools, shell strings, pushes, resets, rebases, merges, branch deletion, dangerous git flags, and outside paths are denied. Git hooks are redirected to an empty `.factory/tmp` hooks directory for workers.

## Adapter overrides and offline fakes

Defaults are `git`, `gh`, and `opencode acp`. Override each with a JSON argv array; relative paths resolve from the repository root:

```sh
export SWITCHYARD_GIT_CMD='["git"]'
export SWITCHYARD_GH_CMD='["python3", "tests/fakes/fake_gh.py"]'
export SWITCHYARD_ACP_CMD='["python3", "tests/fakes/fake_acp_agent.py"]'
```

The fakes use JSON state and deterministic IDs. `SWITCHYARD_CLOCK_FILE` may name a file containing one RFC-3339 UTC timestamp; it is re-read on every clock call. The engine itself makes no network connections.

## Offline demo

```sh
bin/switchyard demo
# DEMO_REPORT=.factory/demo/report.html
# DEMO_PROJECT=.factory/demo/project
```

The command resets only `.factory/demo/`, builds a deterministic real project and bare `origin`, performs a declined kickoff and then a full interview/install, and drives three tickets through the real engine. Evidence includes capacity rejection and two-worker concurrency, PR/review/merge activity, authoritative contradictory validation and rework, review changes and rework, a human block/resume and post-answer breakdown, merge refusal and permitted merge, prompts/transcripts, permissions, comments, gate logs, and actual diffs.

The report is one self-contained HTML file with inline CSS, no external resources, and no host absolute paths. Its fixed production sign-off is independent of the simulated `2026-01-14T10:00:00Z` clock. Consecutive runs produce byte-identical HTML.

## Tests

From the toolkit repository root:

```sh
python3 -m unittest discover -s tests -v
```

The suite has no skips, credentials, or network requirement. It uses temporary directories, real local git plus local bare origins, and the scripted `gh`/ACP doubles. It covers ACP framing/failures/permissions/cancellation, enforced kickoff and atomic installs, plan grammar and state preconditions, worktree isolation and protected paths, authoritative gates, templates/idempotency, merge policy, human escalation, recovery, pause/cancel, and demo determinism/report containment.

## CI workflow template

`.github/workflows/switchyard.yml` listens to schedule, issue-labelled, PR/review/check, and manual dispatch events, serializes ticks with a concurrency group, and runs `bin/switchyard tick`. It is **not an install-on-first-run mechanism**.

Use a self-hosted runner with a persistent checkout that already retains `.factory/active` and `.factory/state`, with `gh` and the ACP agent preauthenticated. Alternatively, add an external, access-controlled restore/persist mechanism for those paths before/after each run; do not put their contents or tokens in logs/artifacts.

**A fresh GitHub-hosted checkout has no active install, so `tick` exits 3.** This is intentional. Manual/offline tick remains available with explicitly configured fakes. Do not weaken the active-install gate in CI.

## Limitations

- One repository and one SQLite DB per install; GitHub issues/PRs only.
- No token accounting, model-cost accounting, or automatic rebase.
- ACP support is limited to the documented subset; other agents/extensions are not implied.
- Worker permissions are policy checks at the ACP boundary, not a general OS sandbox. No bubblewrap/seatbelt confinement is enabled.
- One managed open question per ticket; blocked tickets retain events while other tickets continue.
- Runtime never deletes branches, force-pushes, or pushes the configured base branch.
