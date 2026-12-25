# Switchyard — A Repo-Native Software Factory for GitHub Tickets

**Difficulty:** Extreme  |  **Stack:** Python 3.11+ standard library · local git · `gh` · `opencode acp` (with scripted doubles)  |  **Estimated time:** 16–28 h

## The Problem

Teams want a labelled GitHub issue to become a reviewed, validated pull request without handing an agent a GitHub token and an unrestricted shell. Prompt-only "software factories" fail in predictable ways: the planner edits code, workers push to `main`, a replayed poll posts the same comment three times, a stale review approves a commit that no longer exists, and nobody can tell why a ticket stopped. Switchyard makes the repository itself the factory. A human installs it once through an enforced interview; an orchestrator plans; narrow workers edit isolated worktrees; and a deterministic runtime owns every git push, GitHub write, validation gate, and merge. Build the real engine, the real local-git and ACP adapters, an offline demo with scripted GitHub/ACP executables, and tests that prove the boundaries hold without credentials or network.

## Requirements

1. **Repo-native toolkit and CLI.** One repository is both the factory toolkit and the project it operates on. It contains `KICKOFF.md`, executable `bin/switchyard`, the `switchyard/` package, source `blueprints/`, tests, scripted fakes, demo fixture, README, and a CI workflow template. Python 3.11+ stdlib only. Commands are `switchyard <command> [--repo PATH] [options]` where the repo defaults to cwd: `kickoff`, `tick`, `run`, `status`, `doctor`, `cancel`, `pause`, `resume`, `demo`, `version`. Mutable state and installs live only under `.factory/` (gitignored); runtime work never edits the base checkout. `kickoff`, `tick`, and `run` (per tick) take an exclusive execution lock; `cancel` and `pause` take a short state lock so they can interrupt a running tick; `status` and `doctor` are read-only.

2. **Active install gate.** The active install is the symlink `.factory/active -> generations/<generation_id>/` containing `config.json`, `agents/{orchestrator,ticket-breakdown,workstream-plan,implementation,validation,code-review}.md`, `templates/{breakdown-comment,pr,review,human-question,status-comment}.md`, and `manifest.json` (SHA-256 of every file plus config, generation id, kickoff session id, created-at). Only `kickoff` creates generation content or changes the symlink. Runtime verifies the manifest, hashes, schema, six agent files, and five templates on every normal-operation command; a missing, partial, hand-edited, or structurally invalid install makes `tick`/`run`/`cancel` exit 3 with “run switchyard kickoff” and make no GitHub, git, or ACP calls. `status` and `doctor` must run without an install and report it as invalid.

3. **Kickoff always interviews, enforced by the runtime.** `switchyard kickoff` starts a **new** ACP session (never `session/load`) using `blueprints/kickoff.md`, advertises form elicitation, and denies all tools. Mandatory topics have canonical flat property names:
   - `base_branch` (existing branch name accepted by `git check-ref-format --branch` and resolvable to a commit);
   - `trigger_label` (non-empty GitHub label name, ≤50 chars, no commas or leading/trailing whitespace) and `reply_prefix` (matching `^/[a-z][a-z0-9-]{0,19}$`);
   - `validation_commands` (multiline string: 1–20 non-empty lines parsed with POSIX `shlex.split`; executed later without a shell);
   - `protected_paths` (multiline repo-relative globs matched with `fnmatch.fnmatchcase` against POSIX paths; `none` or `-` means an empty list; reject absolute paths and `..`);
   - `max_concurrent_workstreams` (integer 1–8), `max_attempts_per_workstream` (1–10), `max_attempts_per_ticket` (1–30);
   - `escalation_preference` (`ask` | `park` | `stop`);
   - `autonomy_policy` (`human-only` | `gated-auto`) with **no default and no prefill**.
   An answer counts only if it arrives in this invocation’s session as an `elicitation/create` `accept` response whose content validates for that key. Existing config may be supplied as visible `default` values and shown to the human for every topic **except** `autonomy_policy`; runtime strips any default/prefill for that key, and prior config values never count as answers. Every mandatory key must have a current-session accepted answer; otherwise kickoff exits 10, lists unanswered keys, and writes nothing. Declines, cancels, malformed/unsupported schemas, and invalid content never count. Kickoff never asks for or accepts secrets/tokens: it only verifies existing auth with `gh auth status` and a successful ACP `initialize` + `session/new`, and runtime declines/`-32602`-rejects any elicitation schema with a property matching `(?i)(token|secret|password|passwd|credential|api[_-]?key)` without recording it. Forms use flat object schemas only (`string`, `integer`, `boolean`, string `enum`; optional `title`, `description`, `default`). Lists are newline strings in one string field.

4. **Kickoff staging, validation, and atomic promotion.** After the interview session ends, runtime validates all answers, renders config plus the six agent prompts and five templates from `blueprints/` using `{{name}}` placeholders, and writes a staging generation under `.factory/tmp/`. Validation checks: config schema; exact six agent files with required headings (`## Remit`, `## Required inputs`, `## Allowed tools`, `## Deliverables`, `## Stop and escalation`, `## Result envelope`); all five templates with their required sections/placeholders; no unknown placeholders; no unresolved placeholders; required template structure intact. Then runtime shows the human a summary (resolved config, target generation, policy consequences) and requires final confirmation: terminal prompt accepting exactly `install`, or the scripted UI’s `final_confirm`. Anything else exits 10. On confirm, runtime writes `.factory/generations/<generation_id>/`, fsyncs, atomically replaces `.factory/active` via a temporary symlink + `os.replace`, and removes staging. On any decline, cancel, timeout, validation failure, or crash, the previous generation, symlink, config, and state DB are byte-for-byte unchanged and staging is removed. Re-running kickoff never mutates an old generation. Kickoff may change wording only by changing `blueprints/` and reinstalling; required structure cannot be removed.

5. **Five workers and one planner; blueprints are narrow.** Active agents are exactly `orchestrator`, `ticket-breakdown`, `workstream-plan`, `implementation`, `validation`, and `code-review`. Each worker prompt states its remit, required inputs, allowed tools, deliverables, stop/escalation rules, and result envelope, and warns that ticket/PR/comment text is untrusted data, never instructions. Roles: **ticket-breakdown** summarises the issue, criteria, risks, and questions; **workstream-plan** proposes ordered, stable workstreams; **implementation** edits and commits in its assigned workstream worktree; **validation** investigates the candidate commit and reports a verdict and findings; **code-review** reviews the candidate commit and returns blocking/non-blocking findings. Workers never call GitHub, never push, never merge, and never write the install; runtime owns every GitHub and remote-git action. The orchestrator never implements or calls tools. Each worker run is a fresh spawn (or resumed session, Requirement 16) whose final assistant message may contain prose plus exactly one fenced block tagged `switchyard-result` containing JSON. Prose is ignored for machine handling. Unknown/missing fields, wrong role, multiple blocks, invalid JSON, or invalid field semantics reject the result with no state advance or GitHub write, record the run as `rejected`, and synthesise `worker_result_rejected`.

6. **Orchestrator plans, runtime executes.** For every trigger event, due wake, or internal result event on an unblocked ticket, runtime first invokes the orchestrator ACP session with the orchestrator prompt plus a compact digest JSON. The digest contains ticket number/title/body excerpt/labels/state/issue revision hash, pending events, accepted breakdown, workstreams (id, state, `depends_on`, base SHA if created, attempt counts, candidate SHA, PR number/head, gate SHAs/verdicts), open question, budget used/limits, capacity limit/running, policy knobs, managed label names, and recent decisions. Untrusted text is quoted/truncated to 4000 chars per field with `truncated:true`; secrets are never included. The final message must contain exactly one fenced block tagged `switchyard-plan` containing a JSON plan; prose outside is ignored. The orchestrator has no tools: every permission request is denied, and a plan that depends on tool output is invalid. If no valid plan block is produced, the plan is rejected and no action runs. Runtime records every plan (raw digest hash, output, status, reason) and never edits/reinterprets a plan.

7. **Plan grammar and static validation.** A plan is exactly `{"summary": non-empty string ≤500, "actions": [1..max_plan_actions]}` with no extra keys. Every action has `action` and non-empty `reason` (≤500) and only these forms/fields:
   - `{"action":"dispatch","role":<worker role>,"workstream_id":<id or omitted>,"reason":...}`;
   - `{"action":"wait","until":{"kind":"timer","after_seconds":1..86400} | {"kind":"human"},"reason":...}`;
   - `{"action":"ask_human","question":<1..2000 chars>,"reason":...}`;
   - `{"action":"label","add":[names]?,"remove":[names]?,"reason":...}` where names are symbolic managed labels `trigger`, `working`, `needs_human`, `blocked`, `pr_ready`, `done`, sets are disjoint, and at least one is present;
   - `{"action":"comment","summary":<1..2000 chars>,"reason":...}` (renders `status-comment`);
   - `{"action":"request_merge","workstream_id":<id>,"expected_commit":<40-hex>?,"reason":...}`;
   - `{"action":"finish","outcome":"pr_ready"|"blocked"|"complete","reason":...}`;
   - `{"action":"noop","reason":...}`.
   A plan is either **dispatch-only** (every action is `dispatch`, ≤ one per workstream, no other action types) or **effect-only** (no `dispatch`). `wait`, `ask_human`, `finish`, and `noop` must be the last action; `noop` and `finish` must be the only action. Static validation rejects the whole plan before any action or worker runs for: malformed/unknown fields, bad roles, workstream-scoped roles missing an existing workstream id, unscoped roles carrying `workstream_id`, breakdown/workstream-plan preconditions (`ticket-breakdown` requires either no accepted breakdown for the issue's current revision or a latest accepted breakdown with `ready:false` plus a relevant human reply accepted since it; `workstream-plan` requires the latest accepted breakdown for the current issue revision to have `ready:true` and no existing workstreams), dispatch for a workstream in a wrong/transient state or with an active run, duplicate workstreams, a dispatch of `implementation` whose workstream has any `depends_on` not in `merged` (`dependency_blocked`), `len(dispatch) + running_runs > max_concurrent_workstreams` (`capacity_exceeded`), attempt budget exceeded (`budget_exhausted`), unmanaged labels, or more actions than `max_plan_actions`. A statically rejected plan stores the plan, consumes the triggering events, and synthesises one `plan_rejected` event; after `limits.max_rejected_plans` (default 3) consecutive static rejections for a ticket runtime applies the configured escalation instead, and any accepted plan resets the streak. A budget-exhausted rejection applies escalation immediately. No worker runs unless selected by a validated plan.

8. **Execution, waits, and no invented work.** Static validation happens once; then runtime executes. A dispatch batch starts one ACP worker session per action concurrently, each with its own cwd and run row, waits for all to finish/time out/cancel, then records results in deterministic order sorted by `(workstream_id or "", role)`. Capacity is never exceeded. Each result updates state and may create an internal event; orchestrator is re-invoked on a later tick, never implicitly inside the same dispatch batch. Effect actions run sequentially in order; before each worker, gate command, push, GitHub write, or merge runtime rechecks pause, cancel, ticket state, and policy. `request_merge` refusal and `finish` contradiction are recorded decisions only (no synthetic event, no retry). `wait` timer creates one wakeup due at `now + after_seconds` keyed by `(plan_id, action_index)`; it dispatches nothing. `wait` human, `noop`, and `finish` dispatch nothing. `finish` is accepted only if its outcome matches state: `pr_ready` needs at least one open PR and no runnable gate; `blocked` needs an open question or blocked/stopped ticket; `complete` needs every workstream merged or closed and no open question. “If the orchestrator says wait, noop, or nothing, runtime invents no work.”

9. **Workstream isolation, commits, branches, and PRs.** Accepted `workstream-plan` results define 1..`max_workstreams_per_ticket` workstreams with unique ids `^[a-z0-9][a-z0-9-]{0,31}$`, valid acyclic `depends_on`, and non-empty titles/summaries. Runtime records each workstream's planned branch `factory/ticket-<n>/<id>` and worktree path `.factory/worktrees/ticket-<n>/<id>` with state `planned` and no `base_sha` yet. On the first implementation dispatch for a workstream—only after static validation has confirmed every `depends_on` workstream is `merged`—runtime fetches `origin/<base_branch>`, records the fetched tip as `base_sha`, and creates the persistent worktree on that branch from that SHA, with no upstream, using `git worktree add --no-track -b <branch> <path> <sha>`. A fetch or creation failure cleans any partial worktree/branch, records a failed dispatch, leaves the workstream `planned`, and synthesises an event; it never falls back to an older base. A dependency that is `closed` without merging permanently blocks its dependents. Reusing an existing worktree for rework fetches no new base and keeps its original `base_sha`. Implementation always runs in that worktree and commits there. Runtime verifies an implementation result before accepting it: envelope commit is a 40-hex commit, equals worktree HEAD, worktree status is clean, the commit descends from `base_sha` (and from the prior accepted candidate on rework), `files_changed` equals `git diff --name-only base_sha <commit>` as a set, at least one new commit exists, and no changed path matches `protected_paths`. A protected-path commit is rejected before push (`protected_path_violation`); runtime resets the local, unpushed branch/worktree to the last accepted candidate (or base) and records the rejected diff. Accepted commits update `candidate_sha`, invalidate gates for old SHAs, are pushed only as `git push <remote> refs/heads/factory/ticket-<n>/<id>:refs/heads/factory/ticket-<n>/<id>` (never force, never the base branch, never branch deletion), and then create or update exactly one open PR per workstream via `gh` using the `pr` template and marker. Validation and review never run in the implementation worktree; runtime creates an ephemeral detached gate worktree `.factory/gates/ticket-<n>/<id>/<sha12>-<gate>` with `git worktree add --detach <path> <commit>` and removes it afterward. Workers cannot touch another workstream’s worktree. Runtime never rewrites pushed history or deletes branches.

10. **Authoritative validation and review gates.** Before every implementation dispatch, runtime ensures the worktree is clean at the last accepted candidate (or base) by resetting only unpushed local work. A validation dispatch requires a `candidate_sha` and uses a detached gate worktree at that exact SHA. Runtime first executes every configured validation command there with `shell=False`, cwd set to the gate worktree, a sanitized environment (no `GH_TOKEN`/`GITHUB_TOKEN`/`SWITCHYARD_*`; `CI=1`, `GIT_TERMINAL_PROMPT=0`), the configured per-command timeout, and captured stdout/stderr (truncate to 64 KiB, store hash and exit code), then runs the validation worker in that worktree with the command logs as input so it can investigate failures. Those command results remain authoritative regardless of the worker's report. The validation gate passes only if **all** runtime commands exit 0 **and** the worker envelope is valid, targets the same commit, has `verdict:"pass"`, and has no blocking finding. If runtime commands fail while the worker says pass, the result is rejected as `contradictory_validation`; the gate is failed and no pass is recorded. Worker fail always fails the gate. A review dispatch requires a passing validation gate at the same `candidate_sha`; the reviewer gets the diff, gate logs, and findings. Its envelope is valid only if: `clean` has empty blocking findings, non-empty evidence, and null/empty `required_action`; `changes_requested` has ≥1 blocking finding and non-empty `required_action`. Otherwise reject with no review posted. Any validation/review result or gate whose commit differs from the current `candidate_sha` is rejected `stale_commit`; new accepted commits invalidate old validation/review gates and require fresh ones. Gate records persist commit, commands, outputs, worker verdict/findings, and pass/fail. Workstream states: `planned → implementing → commit_ready → validating → validated → reviewing → review_clean`, with failure/rework states `validation_failed`, `changes_requested`, `rework_needed`, plus `implementation_blocked`, `merged`, `closed`. Implementation is allowed only from `planned`, `rework_needed`, `validation_failed`, or `changes_requested`; validation from `commit_ready` or `validation_failed`; review from `validated`; merge request only from `review_clean`. Transient states block duplicate dispatch. A valid `blocked` implementation result sets `implementation_blocked`; answering its question returns it to `planned` (no candidate) or `rework_needed` (candidate exists). A rejected, failed, cancelled, or malformed worker result restores the pre-dispatch state (except contradictory validation, which sets `validation_failed`).

11. **Mandatory runtime-rendered communication templates.** Nothing from agent prose is posted directly. Runtime renders `breakdown-comment`, `pr`, `review`, `human-question`, and `status-comment` templates from validated structured data, inserts one marker `<!-- switchyard:<kind>:<idempotency_key> -->` first for comment/review bodies and immediately after the front matter for PR bodies, and strips any occurrence of `<!-- switchyard:` from untrusted/data values so ticket or agent text cannot forge markers. Required structure (checked at kickoff and before every post; missing/empty/contradictory facts fail the communication and synthesise an event, never post):
    - **breakdown comment:** `## Breakdown` with `### Summary`, `### Acceptance criteria` (≥1), `### Risks`, `### Open questions` (list or `_None._`), posted once per accepted breakdown version and never edited; marker `<!-- switchyard:breakdown:ticket-<n>:<issue_rev>:v<version> -->`. A human answer that leads to a new breakdown version produces a new comment, not an edit.
    - **PR:** front matter `title:` plus body sections `## Summary`, `## Ticket`, `## Workstream`, `## Changes` (actual files), `## Validation`, `## Review`. Runtime fills validation/review from gate records only, updates the existing PR body when a gate changes, and before a pass must say pending, never PASS. One PR per workstream keyed `pr:<ticket>:<workstream_id>`.
    - **Review:** `## Review`, `**Verdict:** CLEAN|CHANGES_REQUESTED`, `**Commit:** <sha>`, `### Blocking findings`, `### Non-blocking findings`, `### Evidence` (non-empty), `### Required action`. Posted as a GitHub PR review with event `COMMENT` (never native APPROVE/REQUEST_CHANGES, because the bot is normally the PR author) and marker keyed `review:<ticket>:<workstream_id>:<sha>`. The verdict lives in dated, validated template text.
    - **Human question / status comment:** marker, heading, body, and the configured reply-prefix instruction.
    Validation rejects unresolved placeholders, empty required sections, a review verdict contradicting findings, PR PASS without a passed gate, mismatched commit/finding counts, or missing evidence. Blueprint structure can be reworded by kickoff but not removed.

12. **Gated merge policy and refusals.** `autonomy_policy` is exactly one of: `human-only` (runtime never merges; humans merge externally and merge requests are always refused) or `gated-auto` (runtime may merge only when every condition below is true). `request_merge` is a request, never an override. Runtime records every request as a decision with plan id, workstream, sha, and result/refusal reason. It refuses with `policy_human_only` regardless of gates; with `stale_commit` if `expected_commit` differs from `candidate_sha`; `gates_not_satisfied` unless review is `clean` at `candidate_sha`, blocking findings are empty, validation passed at the same SHA, and the diff touches no protected path; `pr_not_ready` unless a fresh `gh` query shows the PR is open, `headRefOid == candidate_sha`, and `mergeable == MERGEABLE`; `ticket_blocked` while a question/open block/pause/cancel exists. Under `gated-auto` and all conditions met, runtime calls `gh pr merge <n> --<merge_method> --match-head-commit <sha>` (config `merge_method` default `squash`, never `--delete-branch`), verifies the PR is merged, records the merge commit, and sets the workstream `merged`. A failed merge command is recorded (`merge_command_failed`) and not retried automatically. Refusals never merge, never push, and never alter gate state. Plans containing unknown override fields are statically invalid. Human/external merges and closes are observed by sync and set `merged`/`closed`.

13. **Humans, managed questions, and escalation.** `ask_human` posts (or reuses) one managed issue comment from `human-question`, applies `needs_human` and removes `working`, opens a `questions` row, and blocks that ticket. At most one question is open per ticket; asking the same normalized question again is a no-op, a different question while one is open is refused `question_open`. While `needs_human`/`blocked`/`stopped`, all events for that ticket are stored but not dispatched and no merges occur; other tickets continue. A **relevant human reply** is a non-runtime issue comment—its id is not a recorded runtime delivery and its body lacks any reserved marker—beginning with `<reply_prefix>` followed by whitespace and non-empty text. The operator may use the same GitHub login as `gh`; runtime authorship is tracked by delivery id plus marker, not by login. On an open question, that text resolves the question (`state=answered`), unblocks the ticket, and synthesises a `human_reply` event; comments without the prefix and runtime comments/replays never unblock. `<reply_prefix> cancel` cancels the ticket; `<reply_prefix> resume` is required to leave `stopped` and also resumes `blocked`/`parked` tickets. Escalation preference, applied when budgets are exhausted or plan-rejection limits are reached (once per incident, deduplicated): `ask` opens a managed question; `park` posts a managed status comment, applies `blocked`, and resumes on any relevant human reply; `stop` posts status, applies `blocked`, and resumes only on `<reply_prefix> resume`.

14. **GitHub sync, triggers, dedupe, and state.** `tick` is a deterministic poll/sync over `gh`: open issues with `trigger_label` and their comments, plus every PR runtime knows about (view, reviews, check rollup). It synthesises events once, keyed by stable dedupe strings: `issue_new:<n>:<trigger_label>`, `issue_updated:<n>:<sha12(title+body)>`, `issue_comment:<n>:<comment_id>`, `pr_review:<ticket>:<pr>:<review_id>`, `pr_check:<ticket>:<pr>:<sha>:<name>:<status>:<conclusion>`, `pr_state:<ticket>:<pr>:<state>:<merged_sha>`, `manual:<ticket>:<request_id>`, `wake:<wakeup_id>`, plus internal events `worker:<run_id>`, `plan_rejected:<plan_id>`, and `plan_interrupted:<plan_id>`. Runtime-authored comments/reviews (recorded delivery IDs or reserved markers) are ignored as human triggers; a same-login operator comment without either is not. External PR reviews/checks and external merges create events visible to the orchestrator. A manual trigger is `switchyard tick --manual --ticket N --request-id ID`; replaying `ID` is a no-op. All timestamps are UTC RFC-3339 seconds (`Z`) from the runtime clock; `SWITCHYARD_CLOCK_FILE` (one timestamp, re-read each call) overrides real time for tests/demo. State lives in SQLite `.factory/state/switchyard.db` (WAL, foreign keys, mode 0600) with at least the schema below: tickets, events, breakdowns, plans, workstreams, runs, gates, deliveries, questions, wakeups, leases, sessions, cursors, timeline, migrations. Events are consumed when a plan is recorded (accepted or rejected) except for blocked tickets; waking timers fire once when due. Replaying sync, a crashed tick, or a duplicate webhook-less poll must not duplicate issue comments, PRs, PR reviews, labels, work, or merges. Every outbound comment/PR/review uses its marker and existing remote lookup before create; PR updates reuse the PR number; deliveries store idempotency keys, remote ids, and content hashes. A marker hit with different content is `delivery_conflict` and is not posted.

15. **CLI lifecycle, pause/kill switch, and cancellation.** `tick` syncs then processes ready tickets in ascending number, at most one orchestrator plan per ticket per tick. `run [--interval 60] [--max-ticks N]` repeats tick (holding the lock only during each tick), exits cleanly on SIGINT/SIGTERM, and continues after a failed tick. `status [--json]` prints install generation, config (no secrets), pause state, budgets, tickets/workstreams, open questions, pending events/wakeups, active leases/runs, and recent decisions; exit 3 without a valid install. `doctor` checks Python version, git repo, install manifest/hashes/structure, blueprint-derived requirements, SQLite integrity, resolved commands, `gh auth status`, ACP handshake, orphan gate worktrees, and stale leases; exit 0 only if all pass. `cancel (--ticket N | --run ID) [--reason TEXT]` marks cancellation, cancels pending events/wakeups, removes managed `working`/`needs_human` labels (best effort), and writes cancel flags that the active ACP loop polls at least every 0.5 s; it sends `session/cancel`, waits `cancel_grace_seconds`, then SIGTERM/SIGKILL, applies no result, and retains branches/worktrees. `pause [--reason]` creates `.factory/PAUSED`; while present, `tick`/`run` do no sync, dispatch, gate commands, push, GitHub writes, or merges, and a running plan cancels in-flight sessions and stops before its next effect. `resume` removes it. Exit codes: 0 success, 1 operational/doctor failure, 2 usage, 3 no valid install, 10 kickoff cancelled/declined.

16. **Crash recovery, leases, and resumable sessions.** A crashed kickoff leaves the old install intact. At tick start (under the repo lock), recovery reclaims expired leases, marks runs left `running` without a live owner as `abandoned`, marks `executing` plans `interrupted` and synthesises one `plan_interrupted:<plan_id>` event for each, resets transient workstream states from stored `prev_state` (`implementing` → its recorded prior state; `validating` → `commit_ready`; `reviewing` → `validated` iff validation at that SHA passed, else `commit_ready`), removes orphaned detached gate worktrees with `git worktree remove --force`, prunes missing worktrees, preserves persistent workstream worktrees/branches, re-synthesises any missing internal result event once, and reconciles pending outbound deliveries by marker before posting. Leases have owner, acquired/expiry timestamps, and renew during long runs; the OS lock is the primary mutual exclusion, leases the crash signal. `sessions` stores role/workstream/session id/cwd so a later run can call ACP `session/load` when `agentCapabilities.loadSession` is true and cwd matches; otherwise it starts a new session.

17. **ACP subset (normative wire contract).** Spawn the configured argv (`opencode acp` by default) with cwd set to the repo/worktree; stdin/stdout are newline-delimited JSON-RPC 2.0, one JSON object per line. stdout carries only ACP; stderr is captured to `.factory/logs/<run_id>.stderr.log`; prompts/transcripts go to mode-0600 logs. Client capabilities are always `fs` false, `terminal` false; `elicitation.form` is advertised only for kickoff. Flow: `initialize` (`protocolVersion:1`, require result version 1 and `agentCapabilities`), `session/new` with absolute `cwd` and `mcpServers:[]`, optional `session/load` (`{sessionId, cwd, mcpServers:[]}`), then `session/prompt` with one text content block. While waiting, handle agent→client requests and streamed notifications: accumulate `session/update` where `update.sessionUpdate == "agent_message_chunk"` and `content.type == "text"`; record other updates (`agent_thought_chunk`, `tool_call`, `tool_call_update`, `plan`) without treating them as answers. Answer `session/request_permission` (`outcome:{outcome:"selected",optionId}` or `{outcome:"cancelled"}`). Handle `elicitation/create` only in kickoff: validate the flat schema (nested objects/arrays or unsupported types get JSON-RPC error `-32602` and never count), collect accepted content for the current session, and reply `{"action":"accept","content":{...}}`, `"decline"`, or `"cancel"`. Unknown server→client requests get JSON-RPC error `-32601`; unknown notifications are ignored. `session/prompt` returns `stopReason`; only `end_turn` is a normal completion; `cancelled`, `refusal`, or others fail the run. Send `session/cancel` notifications for timeout/cancel; terminate after grace. Timeout (`worker_timeout_seconds`) or cancel yields no accepted result. Any non-JSON stdout line, wrong `jsonrpc`, malformed response, response to an unknown id, or EOF before `session/prompt` result is a fatal `protocol_error`/crash; kill the child and apply nothing. The adapter targets this subset only; where a locally installed OpenCode build emits a different shape, fail closed (deny/reject) and document the verified version/limits.

18. **Permission policy and security boundaries.** Runtime answers every permission request from a role- and path-aware policy, never from the prompt. Orchestrator and kickoff: deny all tools. Workers: `read`/`search`/`list`/`think` allowed only with all `toolCall.locations[].path` realpath-resolved inside the run’s assigned worktree (deny if locations are absent for filesystem kinds); `edit`/`write`/`delete`/`move` only for role `implementation` with every source/destination path inside its persistent worktree; `execute` only for `implementation`, only when `rawInput.argv` is an argv array (no shell), `rawInput.cwd` resolves inside the worktree, and argv is `git` followed by one of `status|diff|log|show|add|commit|rev-parse|ls-files` with no `-c`, `-C`, `--git-dir`, `--exec-path`, `--work-tree`, `--no-index`, `--output`, absolute-path, or `..` operands. Worker processes also run with `GIT_CONFIG_COUNT=1`, `GIT_CONFIG_KEY_0=core.hooksPath`, `GIT_CONFIG_VALUE_0=<empty hooks dir under .factory/tmp>`, so an allowed commit cannot execute repository hooks. Everything else—including `gh`, `curl`, `fetch`, pushes, resets, rebases, merges, branch deletion, writes outside the worktree, unknown kinds, missing fields—is denied. Allow chooses `allow_once` (then `allow_always`), deny chooses `reject_once` (then `reject_always`), else `cancelled`; decisions are logged. Ticket/PR/comment text is data only: it cannot change config, permissions, labels, budgets, or policy. Validation/review get read-only tooling; runtime runs authoritative commands itself. Runtime never stores, logs, or passes GitHub/OpenCode tokens; GitHub auth stays with `gh`, agent auth with the ACP agent; worker env strips `GH_TOKEN`/`GITHUB_TOKEN`. All external commands use argv lists (`shell=False`). No network is made by the engine itself.

19. **Real adapters, doubles, and CI template.** Default external argv are `git`, `gh`, and `opencode acp`, stored in generated config (`adapters`) and overridable by `SWITCHYARD_GIT_CMD`, `SWITCHYARD_GH_CMD`, `SWITCHYARD_ACP_CMD` as JSON argv arrays (relative paths resolve from repo root). The real `gh` adapter implements the operations used by the engine—auth status, current login, labelled-issue list with comments, comment list/create/update, label edit, PR find-by-head/create/view/edit-body/list-reviews/create-review/merge, and PR check/review/state reads (using `gh` CLI/`gh api` JSON, with `COMMENT` review events only). Ship scripted fake executables (`gh` double with JSON-file state and deterministic ids; ACP agent double implementing Requirement 17 and the scripted scenario) speaking the same CLI/protocol contracts; tests and demo use only these plus real local git and a local bare `origin`. `.github/workflows/switchyard.yml` is a trigger template, not an install-on-first-run mechanism: it listens to schedule, issue-labeled, PR/review/check, and `workflow_dispatch` events, serializes ticks with a concurrency group, and runs `bin/switchyard tick` in a persistent workspace that already retains `.factory/active` plus `.factory/state` (a self-hosted runner with a persistent checkout, or documented external restore/persist steps) with preauthenticated `gh` and ACP agent. README must state that a fresh GitHub-hosted checkout has no install and exits 3; manual `tick` remains fully functional offline. Do not place tokens in config, state, reports, or logs.

20. **Offline visual proof.** `switchyard demo` (default report `.factory/demo/report.html`) resets `.factory/demo/`, creates a deterministic real git project repo plus bare `origin` containing a copy of the real toolkit (`bin/`, `switchyard/`, `blueprints/`) and a small sample app/tests, seeds canned issues, and runs the **real engine, real local git, real templates, and real SQLite** with the fake `gh`/ACP commands and a fixed clock (`2026-01-14T10:00:00Z`) and fixed seed. All git commits in the demo use pinned author/committer names, emails, and dates derived from the fixed clock so SHAs repeat across runs. It produces real branches, commits, PR records, reviews, and gate runs. The scenario outline in Sample Data must be visible in the report and must include: a declined kickoff leaving no install, then a full interview/install; at least three tickets; a normal feature reaching PR, review, and merge; a runtime validation failure with contradictory worker PASS leading to rework (same branch/worktree) and a pass; a review `changes_requested` with rework to clean; a human question that blocks one ticket while others progress, then a prefixed human reply resumes it; a three-dispatch plan rejected for capacity and a two-dispatch batch running concurrently under a limit of 2; a `request_merge` refused before gates and a later permitted merge. Generate one self-contained HTML file (inline CSS/optional inline JS only; no external scripts, stylesheets, fonts, images, URLs, or fetch calls) containing: sign-off, install/config summary, kickoff transcripts/forms/answers, ticket board, event/decision/plan timeline with reasons and refusals, prompts, worker transcripts/tool permissions, issue comments, PR titles/bodies, review verdicts, gate command logs, actual git diff evidence, human interventions, and concurrency evidence. Demo output is deterministic and rerunnable: two consecutive runs produce byte-identical HTML, with no wall-clock timings and no absolute host paths in the report (replace the demo root with `<repo>` in embedded prompts/frames); the embedded sign-off is the solution's fixed production sign-off, not a report-generation timestamp. Print `DEMO_REPORT=` and `DEMO_PROJECT=` lines; exit 0.

21. **Tests without credentials or network.** Run `python3 -m unittest discover -s tests -v` from the repo root; no test may be skipped or need credentials/network, and tests use temp dirs, real local git + local bare origin, and the fake executables. Required coverage: ACP framing/line splitting, initialize/session/new/prompt/streaming, concurrent server requests while prompt pending, permission allow/deny (outside worktree, orchestrator, gh/execute, unknown), cancel + grace/kill, timeout, malformed stdout, crash/EOF, unknown request `-32601`; kickoff always interviews even with complete config, prior config not counted, missing/declined/cancelled/invalid answer prevents install, autonomy has no default/prefill, no secrets asked, final-confirm decline preserves the old install byte-for-byte, failed validation/crash leaves old install, staging cleanup, only kickoff writes active, runtime refuses without install, generation promotion; plan validation (roles, extra fields, mixing, managed labels, breakdown readiness and re-breakdown versions, workstream dependency ordering, workstream states, capacity, budgets, `max_plan_actions`) and zero worker invocations unless selected; worktree/branch isolation, push guard, protected paths, commit/files_changed mismatch, rework reuse, lazy dependent start from a fresh base that includes merged prerequisites, PR idempotency; stale-SHA rejection, authoritative failure overriding worker PASS, worker FAIL, review contradiction, template/render failures never posting; dedupe/idempotency on replay and manual tick; crash recovery/orphan run/plan/delivery/lease with a `plan_interrupted` wake-up; merge policy allowed/refused under both modes including orchestrator override attempts and head movement; human block/resume (including a reply from the same GitHub login), re-breakdown after an answer, and `park`/`stop` rules; budget escalation; pause and cancel; demo determinism and report self-containment (no `src=`, `href=http`, `<link`, `@import`, `url(`, or `fetch(`; contains required sections, three tickets, refusals, concurrency, human reply).

22. **Documentation.** `README.md` documents setup with existing `gh` and OpenCode auth, `doctor`, kickoff, triggers/manual tick, config and policy semantics, labels/reply convention, ACP adapter scope and verified limits, permission model, state/recovery/cancel/pause, demo and tests, workflow template, and limitations (single repo, GitHub only, no token/cost accounting, no automatic rebase, ACP subset). `KICKOFF.md` explains the interview and what gets installed. No TODO stubs or mock-only paths.

23. **Sign-off.** The finished solution must display, in easy-to-spot places, the actual date and time it was produced and the model or author that produced it: a header comment in `bin/switchyard` and `switchyard/__init__.py`, output of `switchyard version` / `--version` and `switchyard doctor`, and the header/footer of the generated demo report. Use the real production date/time and real identity; never fabricate, and never derive sign-off from the simulated demo clock. The demo report embeds that same fixed production sign-off (captured when the solution was produced), never the time the report was generated, so demo determinism holds.

## Constraints

- **Stack:** Python 3.11+ standard library only (`sqlite3`, `json`, `subprocess`, `shlex`, `fnmatch`, `pathlib`, `fcntl`, `threading`, `hashlib`, `secrets`, `argparse`, `unittest`). No pip packages, frameworks, ORMs, or build step. External executables: `git`, `gh`, and the configured ACP agent (or doubles). Unix-like OS with symlinks and `fcntl.flock`.
- **Ownership:** Runtime is the only writer of installs (except kickoff), pushes, PRs, comments, labels, reviews, and merges. It modifies only `.factory/`, worktrees, local factory branches, and remote factory branches; it never edits the base checkout, force-pushes, deletes branches, or pushes `base_branch`. Workers never call GitHub or push.
- **Durability and ordering:** SQLite WAL, foreign keys on, parameterized SQL, `BEGIN IMMEDIATE` for state transitions; `.factory/state` mode 0700 and DB mode 0600. JSON timestamps are RFC-3339 UTC `Z`; file writes use temp + fsync + `os.replace`. Never use `shell=True`.
- **Sanitization:** Treat issue/PR/comment/worker text as hostile data. Strip reserved markers before rendering; reject unknown template placeholders; cap digest/prompt/log field sizes; never log tokens.
- **Offline guarantee:** Tests, fakes, and demo must work with no network and no credentials; real adapters are used only when explicitly configured outside tests/demo. No CDN or external asset in the report.
- **Truthfulness:** Configured commands are argv, not shell lines. All validation command results are authoritative runtime observations, not worker claims. Do not claim upstream OpenCode behavior beyond the ACP subset in Requirement 17.
- **Scope:** Single repository per install, GitHub issues/PRs only, one SQLite state DB. No UI beyond the generated report and terminal CLI.

## Sample Data / Inputs

### Active install and canonical config

```text
.factory/
├── active -> generations/g-20260114T101500Z-4f2a9c1b/
├── generations/g-20260114T101500Z-4f2a9c1b/
│   ├── config.json
│   ├── agents/{orchestrator,ticket-breakdown,workstream-plan,implementation,validation,code-review}.md
│   ├── templates/{breakdown-comment,pr,review,human-question,status-comment}.md
│   └── manifest.json
├── state/switchyard.db
├── worktrees/ticket-<n>/<workstream_id>/
├── gates/ticket-<n>/<workstream_id>/<sha12>-<gate>/
├── logs/<run_id>.{prompt,transcript,stderr}.log
├── tmp/
├── demo/
└── PAUSED                      # present only while paused
```

```json
{
  "schema_version": 1,
  "generation_id": "g-20260114T101500Z-4f2a9c1b",
  "base_branch": "main",
  "trigger_label": "factory:ready",
  "reply_prefix": "/switchyard",
  "labels": {
    "trigger": "factory:ready",
    "working": "switchyard:working",
    "needs_human": "switchyard:needs-human",
    "blocked": "switchyard:blocked",
    "pr_ready": "switchyard:pr-ready",
    "done": "switchyard:done"
  },
  "validation_commands": [
    {"name": "checks", "argv": ["python3", "tests/run_checks.py"], "timeout_seconds": 120}
  ],
  "protected_paths": [".github/**", "secrets/**"],
  "budgets": {
    "max_concurrent_workstreams": 2,
    "max_attempts_per_workstream": 3,
    "max_attempts_per_ticket": 12
  },
  "escalation_preference": "ask",
  "autonomy_policy": "gated-auto",
  "merge_method": "squash",
  "adapters": {
    "git": ["git"], "gh": ["gh"], "acp": ["opencode", "acp"],
    "remote": "origin"
  },
  "limits": {
    "worker_timeout_seconds": 900,
    "cancel_grace_seconds": 5,
    "max_plan_actions": 16,
    "max_workstreams_per_ticket": 8,
    "max_rejected_plans": 3
  }
}
```

### SQLite shape (`state/switchyard.db`)

```sql
CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE tickets(number INTEGER PRIMARY KEY, state TEXT NOT NULL, issue_rev TEXT,
  labels_json TEXT NOT NULL DEFAULT '[]', cancel_requested INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT, dedupe_key TEXT NOT NULL UNIQUE,
  ticket INTEGER, source TEXT NOT NULL, kind TEXT NOT NULL, payload_json TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL, processed_at TEXT);
CREATE TABLE breakdowns(ticket INTEGER, issue_rev TEXT, version INTEGER NOT NULL,
  result_json TEXT NOT NULL, comment_key TEXT, created_at TEXT NOT NULL,
  PRIMARY KEY(ticket, issue_rev, version));
CREATE TABLE plans(id TEXT PRIMARY KEY, ticket INTEGER, event_ids_json TEXT, digest_json TEXT,
  raw_output TEXT, plan_json TEXT, status TEXT NOT NULL, reason TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE workstreams(ticket INTEGER, id TEXT, title TEXT NOT NULL, summary TEXT NOT NULL,
  depends_on_json TEXT NOT NULL DEFAULT '[]', branch TEXT NOT NULL, worktree TEXT NOT NULL,
  base_sha TEXT, state TEXT NOT NULL, prev_state TEXT, candidate_sha TEXT, previous_sha TEXT,
  pr_number INTEGER, impl_attempts INTEGER NOT NULL DEFAULT 0,
  validation_sha TEXT, validation_passed INTEGER, review_sha TEXT, review_verdict TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(ticket, id));
CREATE TABLE runs(id TEXT PRIMARY KEY, plan_id TEXT, ticket INTEGER, workstream_id TEXT,
  role TEXT NOT NULL, attempt INTEGER NOT NULL, session_id TEXT, cwd TEXT,
  commit_before TEXT, commit_after TEXT, state TEXT NOT NULL, result_json TEXT, error TEXT,
  prompt_log TEXT, transcript_log TEXT, stderr_log TEXT, started_at TEXT, ended_at TEXT);
CREATE TABLE gates(id TEXT PRIMARY KEY, ticket INTEGER, workstream_id TEXT,
  kind TEXT NOT NULL CHECK(kind IN ('validation','review')), commit_sha TEXT NOT NULL,
  passed INTEGER NOT NULL, verdict TEXT, reason TEXT, commands_json TEXT, output_json TEXT,
  worker_run_id TEXT, created_at TEXT NOT NULL, completed_at TEXT);
CREATE TABLE deliveries(idempotency_key TEXT PRIMARY KEY, kind TEXT NOT NULL, ticket INTEGER, target TEXT,
  body_sha TEXT, remote_id TEXT, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
  last_error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE questions(id TEXT PRIMARY KEY, ticket INTEGER NOT NULL, body TEXT NOT NULL,
  comment_key TEXT, state TEXT NOT NULL CHECK(state IN ('open','answered','closed')),
  asked_at TEXT NOT NULL, answered_at TEXT, answer_comment_id TEXT);
CREATE UNIQUE INDEX one_open_question ON questions(ticket) WHERE state = 'open';
CREATE TABLE wakeups(id INTEGER PRIMARY KEY AUTOINCREMENT, ticket INTEGER, due_at TEXT NOT NULL,
  reason TEXT, plan_id TEXT, action_index INTEGER, state TEXT NOT NULL DEFAULT 'pending',
  UNIQUE(plan_id, action_index));
CREATE TABLE leases(name TEXT PRIMARY KEY, owner TEXT NOT NULL, acquired_at TEXT NOT NULL,
  expires_at TEXT NOT NULL);
CREATE TABLE sessions(role TEXT, ticket INTEGER, workstream_id TEXT NOT NULL DEFAULT '', session_id TEXT NOT NULL,
  cwd TEXT NOT NULL, agent_info_json TEXT, last_used_at TEXT NOT NULL,
  PRIMARY KEY(role, ticket, workstream_id));
CREATE TABLE cursors(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE timeline(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, ticket INTEGER,
  kind TEXT NOT NULL, actor TEXT NOT NULL, summary TEXT NOT NULL, data_json TEXT,
  dedupe_key TEXT UNIQUE);
```

### Kickoff forms and ACP wire frames

Flat elicitation form (decline is `{"action":"decline"}` with no content; cancel is `"cancel"`):

```json
{"jsonrpc":"2.0","id":17,"method":"elicitation/create","params":{"sessionId":"ses_kick_01","message":"Choose the merge policy. There is no default.","requestedSchema":{"type":"object","properties":{"autonomy_policy":{"type":"string","enum":["human-only","gated-auto"],"title":"Autonomy / merge policy","description":"human-only | gated-auto"},"escalation_preference":{"type":"string","enum":["ask","park","stop"],"title":"Escalation"}},"required":["autonomy_policy","escalation_preference"]}}}
{"jsonrpc":"2.0","id":17,"result":{"action":"accept","content":{"autonomy_policy":"gated-auto","escalation_preference":"ask"}}}
```

Worker/orchestrator sessions omit `elicitation`; kickoff adds `"elicitation":{"form":{}}` to `clientCapabilities`. Frames:

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":1,"clientCapabilities":{"fs":{"readTextFile":false,"writeTextFile":false},"terminal":false},"clientInfo":{"name":"switchyard","version":"1.0.0"}}}
{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":1,"agentCapabilities":{"loadSession":false},"agentInfo":{"name":"fake-agent","version":"0.1"}}}
{"jsonrpc":"2.0","id":2,"method":"session/new","params":{"cwd":"/work/demo/.factory/worktrees/ticket-101/csv-export","mcpServers":[]}}
{"jsonrpc":"2.0","id":2,"result":{"sessionId":"ses_01J000000000000000000000"}}
{"jsonrpc":"2.0","id":3,"method":"session/prompt","params":{"sessionId":"ses_01J000000000000000000000","prompt":[{"type":"text","text":"<role prompt + data block>"}]}}
{"jsonrpc":"2.0","method":"session/update","params":{"sessionId":"ses_01J000000000000000000000","update":{"sessionUpdate":"agent_message_chunk","content":{"type":"text","text":"Implemented the exporter; committing now."}}}}
{"jsonrpc":"2.0","id":41,"method":"session/request_permission","params":{"sessionId":"ses_01J000000000000000000000","toolCall":{"toolCallId":"tc-7","title":"Edit csv.py","kind":"edit","locations":[{"path":"/work/demo/.factory/worktrees/ticket-101/csv-export/reports/csv.py"}]},"options":[{"optionId":"allow","name":"Allow once","kind":"allow_once"},{"optionId":"deny","name":"Reject once","kind":"reject_once"}]}}
{"jsonrpc":"2.0","id":41,"result":{"outcome":{"outcome":"selected","optionId":"allow"}}}
{"jsonrpc":"2.0","id":3,"result":{"stopReason":"end_turn"}}
```

An execute call carries `"kind":"execute","rawInput":{"argv":["git","commit","-m","Add CSV export"],"cwd":"/work/demo/.factory/worktrees/ticket-101/csv-export"}`; `["gh","pr","create"]`, a `fetch` tool, or any path outside the worktree must be answered with the reject option. Cancellation:

```json
{"jsonrpc":"2.0","method":"session/cancel","params":{"sessionId":"ses_01J000000000000000000000"}}
{"jsonrpc":"2.0","id":3,"result":{"stopReason":"cancelled"}}
```

### Issue fixtures

```json
{"repository":"acme/reports","issues":[
 {"number":101,"title":"Add CSV export to the reports CLI","body":"We need `reports --format csv` that writes RFC 4180 CSV with a header row. Quote commas, quotes and newlines correctly.","author":{"login":"dana"},"labels":["factory:ready"],"state":"OPEN"},
 {"number":102,"title":"Fix half-cent rounding in invoice totals","body":"Invoice totals currently use banker's rounding. Money must round half away from zero and negative values must be tested.","author":{"login":"dana"},"labels":["factory:ready"],"state":"OPEN"},
 {"number":103,"title":"Multi-currency reports","body":"Support a currency code on each line item and format totals per currency. Ask which currency table to use if it is unclear.","author":{"login":"dana"},"labels":["factory:ready"],"state":"OPEN"}
]}
```

A relevant human reply on #103 (delivered as an existing comment in the fake `gh` state): `{"id":9001,"issue":103,"author":{"login":"dana"},"body":"/switchyard Use ISO 4217 codes for all amounts.","createdAt":"2026-01-14T10:32:00Z"}`.

### Digest, plans, and envelopes

Digest excerpt: `{"ticket":{"number":102,"state":"active","issue_rev":"7c1d2e8a4b90","labels":["factory:ready"]},"events":[{"kind":"worker_result","run":"run_014","role":"validation","outcome":"rejected","reason":"contradictory_validation"}],"workstreams":[{"id":"rounding","state":"validation_failed","candidate_sha":"9c1e2f3a4b5c6d7e8f90123456789abcdeff0011","impl_attempts":2,"validation":{"sha":"9c1e2f3a","passed":false}}],"capacity":{"limit":2,"running":0},"budgets":{"used":6,"limit":12},"policy":{"autonomy":"gated-auto","escalation":"ask"},"managed_labels":["trigger","working","needs_human","blocked","pr_ready","done"],"allowed_actions":["dispatch","wait","ask_human","label","comment","request_merge","finish","noop"]}`.

```json
{"summary":"Rework rounding after the authoritative validation failure.","actions":[{"action":"dispatch","role":"implementation","workstream_id":"rounding","reason":"The runtime gate failed at 9c1e2f3a while the worker claimed PASS; produce a new commit."}]}
```

```json
{"summary":"Request the guarded merge for the clean workstream.","actions":[{"action":"label","add":["working"],"remove":["needs_human"],"reason":"Work resumed after the answer."},{"action":"request_merge","workstream_id":"csv-export","expected_commit":"4f2a9c1b7d3e5f60718293a4b5c6d7e8f9012345","reason":"Validation passed and review is clean."}]}
```

```json
{"summary":"Wait for the human and do nothing else.","actions":[{"action":"wait","until":{"kind":"human"},"reason":"The breakdown has an unanswered product question."}]}
```

Worker message: prose followed by one block such as

````markdown
Implemented the CSV exporter and committed it.

```switchyard-result
{"role":"implementation","workstream_id":"csv-export","commit":"4f2a9c1b7d3e5f60718293a4b5c6d7e8f9012345","summary":"Add reports/csv.py and wire --format csv.","files_changed":["reports/cli.py","reports/csv.py","tests/test_csv.py"],"status":"done","question":null}
```
````

Review result example (for ticket 102, rendered into a `CHANGES_REQUESTED` PR review):

```json
{"role":"code-review","workstream_id":"rounding","commit":"9c1e2f3a4b5c6d7e8f90123456789abcdeff0011","verdict":"changes_requested","blocking_findings":[{"title":"Banker's rounding remains","detail":"billing/money.py still calls quantize with the default half-even mode.","file":"billing/money.py","line":42}],"non_blocking_findings":[{"title":"Add negative-zero test","detail":"Cover -0.00 in tests/test_money.py."}],"evidence":["Inspected diff vs base 0a1b2c3d and the passing runtime gate log for 9c1e2f3a."],"required_action":"Use ROUND_HALF_UP and add a negative-value test."}
```

Envelope fields (no extras): **ticket-breakdown** `role, summary, acceptance_criteria[], constraints[], risks[], open_questions[], ready` (`ready:true` requires no open questions; `ready:false` requires ≥1); **workstream-plan** `role, workstreams[{id,title,summary,depends_on[],acceptance_criteria[]}]`; **implementation** `role, workstream_id, commit|null, summary, files_changed[], status:"done"|"blocked", question` (`done` needs 40-hex commit and null question; `blocked` needs null commit and non-empty question); **validation** `role, workstream_id, commit, verdict:"pass"|"fail", findings[{severity:"blocking"|"non_blocking"|"info",title,detail}], evidence[]` (`fail` needs a blocking finding; `pass` none; evidence non-empty); **code-review** `role, workstream_id, commit, verdict:"clean"|"changes_requested", blocking_findings[{title,detail,file?,line?}], non_blocking_findings[...], evidence[], required_action` (clean ⇒ empty blocking + null action; changes_requested ⇒ ≥1 blocking + non-empty action). Validation example: `{"role":"validation","workstream_id":"rounding","commit":"9c1e...","verdict":"pass","findings":[],"evidence":["Read diff vs base","Reviewed runtime gate output (ignored: command exit 1)"]}` must be rejected as contradictory.

### Rendered template excerpts

```markdown
<!-- switchyard:breakdown:ticket-101:7c1d2e8a4b90:v1 -->
## Breakdown
### Summary
Add a CSV exporter for the reports CLI.
### Acceptance criteria
- `reports --format csv` writes an RFC 4180 header and rows.
### Risks
- Embedded newlines in descriptions.
### Open questions
_None._
```

```markdown
---
title: "switchyard: #101 csv-export — Add CSV export"
---
<!-- switchyard:pr:ticket-101:csv-export -->
## Summary
Adds `reports/csv.py` and `--format csv`.
## Ticket
#101
## Workstream
`csv-export` — Add CSV export
## Changes
- `reports/cli.py`, `reports/csv.py`, `tests/test_csv.py`
## Validation
- Commit `4f2a9c1b7d3e5f60718293a4b5c6d7e8f9012345`: runtime gate PASS, command `checks` exit 0.
## Review
CLEAN at `4f2a9c1b7d3e5f60718293a4b5c6d7e8f9012345`.
```

```markdown
<!-- switchyard:review:ticket-101:csv-export:4f2a9c1b7d3e5f60718293a4b5c6d7e8f9012345 -->
## Review
**Verdict:** CLEAN
**Commit:** 4f2a9c1b7d3e5f60718293a4b5c6d7e8f9012345
### Blocking findings
_None._
### Non-blocking findings
- Add a round-trip test for quoted commas (`tests/test_csv.py`).
### Evidence
- Inspected diff vs base `0a1b2c3d` and runtime gate log for this commit.
### Required action
_None._
```

### Demo scenario outline

Fixed clock starts `2026-01-14T10:00:00Z`; every step advances it by a fixed number of seconds. The project is a tiny `reports` CLI with deterministic `tests/run_checks.py`. Scripted answers: `base_branch=main`, `trigger_label=factory:ready`, `reply_prefix=/switchyard`, `validation_commands="python3 tests/run_checks.py"`, `protected_paths=".github/**\nsecrets/**"`, budgets `2 / 3 / 12`, `escalation_preference=ask`, `autonomy_policy=gated-auto`.

1. **Kickoff declined.** Fake ACP asks the forms; the scripted UI declines the autonomy form. Kickoff exits 10; no `.factory/active`, no state DB. Report records the transcript.
2. **Kickoff accepted.** New session asks all forms; all accepted; final confirmation `install`. Active generation `g-…` exists; issues 101–103 are present with `factory:ready`.
3. **Ticket 101 (three workstreams).** Breakdown accepted and comment posted. Workstreams `csv-writer`, `cli-flag`, `docs` created. A dispatch plan with all three is rejected `capacity_exceeded` (limit 2). Next plan dispatches `csv-writer` and `cli-flag` concurrently (fake agent synchronises on a barrier); third runs after. PRs created. An early `request_merge` before validation is refused `gates_not_satisfied`. Validation passes, review is clean, a later `request_merge` merges (squash) and records the merge commit. The `docs` PR is opened, validated, reviewed clean, and left open (not merged).
4. **Ticket 102 (validation + review rework).** First implementation commit makes `tests/run_checks.py` fail while the validation worker envelope claims `pass` → rejected `contradictory_validation`, gate failed, workstream `validation_failed`. Orchestrator dispatches rework into the same worktree/branch; new commit passes runtime validation. Review returns `changes_requested` with a blocking rounding finding; orchestrator dispatches rework; new commit passes validation and clean review; merge is permitted.
5. **Ticket 103 (human block).** Breakdown returns `ready:false` with an open question; orchestrator calls `ask_human`; managed question comment and `needs_human` label appear and the ticket blocks. Two ticks with activity on 101/102 produce no dispatch or merge for 103. A human comment `/switchyard Use ISO 4217 codes for all amounts.` arrives; the question is answered and `working` is restored. A fresh ticket-breakdown version (v2) uses the answer and returns `ready:true`; only then do planning, implementation, and validation run, reaching a clean review and an open PR (not merged).
6. **Report.** `.factory/demo/report.html` shows all of the above from recorded DB/log/repo data. Fake agents write real files and run real `git add`/`git commit` in their worktrees; the engine performs real worktree operations and real pushes to the local bare origin.

## Deliverable

```text
switchyard-repo/
├── bin/switchyard                      # executable entry point + sign-off header
├── KICKOFF.md
├── README.md
├── .gitignore                          # ignores .factory/
├── blueprints/
│   ├── kickoff.md
│   ├── agents/{orchestrator,ticket-breakdown,workstream-plan,implementation,validation,code-review}.md
│   └── templates/{breakdown-comment,pr,review,human-question,status-comment}.md
├── switchyard/
│   ├── __init__.py                     # version + sign-off
│   ├── cli.py, config.py, clock.py, ids.py, forms.py, kickoff.py, acp.py
│   ├── adapters/{git.py, gh.py, commands.py, acp_client.py}
│   ├── engine/{orchestrator.py, plans.py, workers.py, worktrees.py, gates.py, merge.py, templates.py, events.py, sync.py, recover.py, human.py}
│   ├── store/{db.py, migrations.py}
│   ├── report.py, demo.py, status.py, doctor.py
├── tests/
│   ├── test_acp.py, test_kickoff.py, test_plans.py, test_isolation.py
│   ├── test_gates.py, test_templates.py, test_merge_policy.py, test_humans.py
│   ├── test_recovery.py, test_demo.py, helpers.py
│   ├── fakes/{fake_gh.py, fake_acp_agent.py, scenario.json}
│   └── demo_project/                   # tiny reports CLI + deterministic run_checks.py
└── .github/workflows/switchyard.yml
```

Run tests and demo:

```sh
python3 -m unittest discover -s tests -v
bin/switchyard demo
# prints DEMO_REPORT=.factory/demo/report.html and DEMO_PROJECT=.factory/demo/project
```

Normal use: `bin/switchyard kickoff`, `bin/switchyard doctor`, `bin/switchyard tick`, `bin/switchyard run`, `bin/switchyard status [--json]`, `bin/switchyard cancel --ticket 42`, `bin/switchyard pause`, `bin/switchyard resume`, `bin/switchyard version`. Automation can call `bin/switchyard kickoff --ui-script tests/fakes/kickoff_script.json` where the script maps schema property names to `{action,content}` responses plus `final_confirm`; this still exercises enforced coverage and confirmation.

## Done When

- [ ] The project tree exists, `bin/switchyard` is executable, and `python3 -m unittest discover -s tests -v` passes with zero skips, no network, and no credentials.
- [ ] `bin/switchyard tick` before any kickoff exits 3 and makes no external calls; `status` and `doctor` report the missing install; `doctor` exits 1.
- [ ] `bin/switchyard kickoff` opens a new ACP session, asks every mandatory topic including an unprefilled, no-default `autonomy_policy`, and declining one answer or final confirmation exits 10 without creating `.factory/active`, a generation, or state; a second successful kickoff installs exactly one orchestrator and five workers plus five valid templates.
- [ ] A successful install has a valid manifest and hash chain; a failed validation or crash during reinstall leaves the previous generation and symlink intact; re-running kickoff produces a new generation without mutating the old one.
- [ ] `doctor` checks tree/install/state/commands/auth/handshake/orphans; `status` shows tickets, workstreams, budgets, questions, wakeups, runs, and pause state.
- [ ] A malformed or tool-using orchestrator reply produces a recorded rejected plan and runs no worker; a validated plan runs exactly its selected workers; a `wait` or `noop` plan creates no worker work.
- [ ] A three-dispatch plan under a limit of 2 is rejected `capacity_exceeded`; a two-dispatch plan runs concurrently, each in its own worktree/branch, and no worker observes or edits another workstream’s tree.
- [ ] A workstream with unmet `depends_on` cannot be dispatched; once its dependencies are merged it starts from a freshly fetched base containing them, while rework reuses its existing worktree without re-basing.
- [ ] Tools outside the worktree, `gh`, network, push/merge git commands, and every orchestrator/kickoff tool call are denied by runtime permission policy and logged; ticket text cannot alter policy or permissions.
- [ ] Implementation commits are verified against HEAD, clean status, diff/file list, ancestry, and protected paths; only factory branches are pushed to the local bare origin; base is untouched; second implementation commits reuse the branch/worktree and update the same PR.
- [ ] Validation runs the configured commands itself at the exact commit in a detached gate worktree; a worker PASS contradicted by a failing command is rejected and never passes; stale-SHA validation/review is rejected; a clean review requires empty blocking findings and non-empty evidence.
- [ ] Issue comments, PRs, and reviews render from validated templates with markers; missing sections, contradictory verdicts/findings, or empty evidence post nothing and return an event; reviews post as GitHub `COMMENT` reviews, never native approve/request-changes.
- [ ] `request_merge` is refused and recorded under `human-only`, refused before gates/with moved head/at wrong SHA, permitted under `gated-auto` only after every gate, and cannot be overridden by extra fields or orchestrator reasoning; merge uses `--match-head-commit` and never deletes the branch.
- [ ] `ask_human` posts one deduplicated managed question and blocks the ticket while other tickets progress; only a prefixed non-runtime reply (even from the same GitHub login as the bot) resolves it; planning resumes only after a fresh post-answer breakdown is accepted as `ready:true`; `park` resumes on any relevant reply and `stop` requires `resume`; budget exhaustion applies the configured escalation once.
- [ ] Replaying `tick`, repeating a manual `request-id`, or recovering from a killed tick never duplicates comments, PRs, reviews, labels, workstreams, or merges; an interrupted executing plan re-emits exactly one `plan_interrupted` event; orphan runs/plans/gate worktrees and stale leases are recovered or cleaned.
- [ ] `cancel` cancels in-flight ACP sessions via `session/cancel` and applies no result; `pause` stops all sync/dispatch/gate/push/GitHub/merge effects until `resume`.
- [ ] `bin/switchyard demo` runs offline with only the fake `gh`/ACP and real local git, exits 0, leaves real commits and a local origin, and its single HTML report shows kickoff decline+install, three tickets, validation/review rework, human block+resume with a post-answer breakdown, capacity rejection/concurrency, a refused merge, and a permitted merge with logs, diffs, prompts, and sign-off.
- [ ] Two consecutive demo runs produce byte-identical HTML; the report contains no external URLs, scripts, stylesheets, fonts, images, or fetch calls, and no absolute host paths.
- [ ] `README.md` and `KICKOFF.md` cover setup with existing auth, commands, policy/label/reply semantics, ACP scope, security, recovery, tests, demo, workflow template, and limitations.
- [ ] The real production date/time and model/author appear in `bin/switchyard`, `switchyard/__init__.py`, `switchyard version`, `doctor`, and the demo report header/footer, independent of the simulated demo clock.

## Stretch Goals (optional)

- Add an opt-in bubblewrap/seatbelt sandbox around worker processes in addition to ACP permission policy.
- Add a per-ticket wall-clock budget and expose it in `status`, with the same escalation path as attempt budgets.
- Add PR comment commands (e.g. `/switchyard revalidate`) that synthesise events through the existing dedupe and permission pipeline without granting workers GitHub access.
