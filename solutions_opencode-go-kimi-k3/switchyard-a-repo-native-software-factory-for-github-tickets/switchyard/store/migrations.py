"""SQLite schema migrations for Switchyard state."""
from __future__ import annotations

import sqlite3

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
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
""",
    ),
]


def apply_migrations(conn: sqlite3.Connection, now: str) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    have = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    for version, script in MIGRATIONS:
        if version in have:
            continue
        conn.executescript(script)
        conn.execute("INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)", (version, now))
    conn.commit()
