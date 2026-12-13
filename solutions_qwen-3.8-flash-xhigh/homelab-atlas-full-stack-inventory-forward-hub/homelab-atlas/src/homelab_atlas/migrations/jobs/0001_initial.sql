PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL
);

CREATE TABLE exchanges (
  id TEXT PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  kind TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE queues (
  id TEXT PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  max_attempts INTEGER NOT NULL DEFAULT 5,
  created_at TEXT NOT NULL
);

CREATE TABLE bindings (
  id TEXT PRIMARY KEY,
  exchange_id TEXT NOT NULL REFERENCES exchanges(id) ON DELETE CASCADE,
  queue_id TEXT NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
  routing_key TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE messages (
  id TEXT PRIMARY KEY,
  exchange_id TEXT,
  queue_id TEXT,
  routing_key TEXT NOT NULL,
  payload TEXT NOT NULL,
  headers TEXT,
  published_at TEXT NOT NULL,
  available_at TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'ready',
  offset INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_messages_queue_state ON messages(queue_id, state, offset);

CREATE TABLE leases (
  id TEXT PRIMARY KEY,
  message_id TEXT NOT NULL,
  queue_id TEXT NOT NULL,
  claim_token TEXT NOT NULL,
  leased_until TEXT NOT NULL,
  acked_at TEXT,
  requeued_at TEXT,
  dead_lettered_at TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX idx_leases_message ON leases(message_id);
CREATE INDEX idx_leases_token ON leases(claim_token);

CREATE TABLE queue_offsets (
  queue_id TEXT PRIMARY KEY,
  next_offset INTEGER NOT NULL
);

CREATE TABLE commands (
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
CREATE INDEX idx_commands_status ON commands(status);

CREATE TABLE command_log (
  id TEXT PRIMARY KEY,
  endpoint TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  response_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(endpoint, idempotency_key)
);

CREATE TABLE runtime_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  seat TEXT NOT NULL,
  event TEXT NOT NULL,
  at TEXT NOT NULL,
  detail TEXT
);

CREATE TABLE seat_state (
  seat TEXT PRIMARY KEY,
  state TEXT NOT NULL,
  pid INTEGER,
  since TEXT NOT NULL,
  restarts INTEGER NOT NULL DEFAULT 0,
  detail TEXT,
  heartbeat_at TEXT
);
