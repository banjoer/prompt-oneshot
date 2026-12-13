PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE exchanges (
  id TEXT PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  kind TEXT NOT NULL DEFAULT 'direct',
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
CREATE INDEX idx_bindings_lookup ON bindings(exchange_id, routing_key);

-- One materialized message per bound queue (queue_id is the delivery target).
CREATE TABLE messages (
  id TEXT PRIMARY KEY,
  exchange_id TEXT NOT NULL REFERENCES exchanges(id) ON DELETE CASCADE,
  queue_id TEXT NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
  routing_key TEXT NOT NULL,
  payload TEXT NOT NULL,
  headers TEXT NOT NULL DEFAULT '{}',
  published_at TEXT NOT NULL,
  available_at TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'ready'
    CHECK (state IN ('ready','leased','acked','dead')),
  queue_offset INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_messages_queue ON messages(queue_id, state, available_at, published_at);
CREATE INDEX idx_messages_state ON messages(state);

CREATE TABLE leases (
  id TEXT PRIMARY KEY,
  message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  queue_id TEXT NOT NULL REFERENCES queues(id) ON DELETE CASCADE,
  claim_token TEXT NOT NULL,
  leased_until TEXT NOT NULL,
  acked_at TEXT,
  requeued_at TEXT,
  dead_lettered_at TEXT,
  attempts INTEGER NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX idx_leases_message ON leases(message_id);
CREATE INDEX idx_leases_token ON leases(claim_token);

CREATE TABLE queue_offsets (
  queue_id TEXT PRIMARY KEY REFERENCES queues(id) ON DELETE CASCADE,
  next_offset INTEGER NOT NULL
);

CREATE TABLE commands (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  endpoint TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK (status IN ('queued','running','applied','failed')),
  request_json TEXT NOT NULL,
  result_json TEXT,
  problem_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX idx_commands_status ON commands(status, created_at);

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
  seat TEXT,
  event TEXT NOT NULL,
  at TEXT NOT NULL,
  detail TEXT
);
CREATE INDEX idx_runtime_events_at ON runtime_events(at);

-- Supervisor-published seat health, read by the API status endpoint.
CREATE TABLE seats (
  name TEXT PRIMARY KEY,
  pid INTEGER,
  status TEXT NOT NULL,
  restarts INTEGER NOT NULL DEFAULT 0,
  started_at TEXT,
  updated_at TEXT NOT NULL,
  detail TEXT
);
