-- Durable broker schema (jobs.db). Disposable while the service is stopped.
CREATE TABLE IF NOT EXISTS exchanges (
  id TEXT PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  kind TEXT NOT NULL DEFAULT 'direct',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queues (
  id TEXT PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  max_attempts INTEGER NOT NULL DEFAULT 5,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bindings (
  id TEXT PRIMARY KEY,
  exchange_id TEXT NOT NULL REFERENCES exchanges(id) ON DELETE CASCADE,
  queue_id TEXT NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
  routing_key TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bindings_exchange ON bindings(exchange_id, routing_key);

CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY,
  exchange_id TEXT NOT NULL,
  routing_key TEXT NOT NULL,
  payload TEXT NOT NULL,
  headers TEXT,
  published_at TEXT NOT NULL,
  available_at TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'ready'
);
CREATE INDEX IF NOT EXISTS idx_messages_state ON messages(state, available_at);

CREATE TABLE IF NOT EXISTS leases (
  id TEXT PRIMARY KEY,
  message_id TEXT NOT NULL,
  queue_id TEXT NOT NULL,
  claim_token TEXT NOT NULL,
  leased_until TEXT NOT NULL,
  acked_at TEXT,
  requeued_at TEXT,
  dead_lettered_at TEXT,
  attempts INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_leases_message ON leases(message_id);
CREATE INDEX IF NOT EXISTS idx_leases_until ON leases(leased_until);

CREATE TABLE IF NOT EXISTS queue_offsets (
  queue_id TEXT PRIMARY KEY,
  next_offset INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS commands (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  endpoint TEXT NOT NULL,
  status TEXT NOT NULL,
  request_json TEXT,
  result_json TEXT,
  problem_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_commands_status ON commands(status, created_at);

CREATE TABLE IF NOT EXISTS command_log (
  id TEXT PRIMARY KEY,
  endpoint TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  response_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(endpoint, idempotency_key)
);

CREATE TABLE IF NOT EXISTS runtime_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  seat TEXT NOT NULL,
  event TEXT NOT NULL,
  at TEXT NOT NULL,
  detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_runtime_events_seat ON runtime_events(seat, at);
