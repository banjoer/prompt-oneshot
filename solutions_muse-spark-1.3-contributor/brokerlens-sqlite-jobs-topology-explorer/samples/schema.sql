PRAGMA user_version = 3;

CREATE TABLE exchanges (
    exchange_id INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE queues (
    queue_id             INTEGER PRIMARY KEY,
    name                 TEXT NOT NULL UNIQUE,
    lease_duration_ms    INTEGER NOT NULL DEFAULT 60000 CHECK (lease_duration_ms > 0),
    max_attempts         INTEGER NOT NULL DEFAULT 5 CHECK (max_attempts > 0),
    dead_letter_queue_id INTEGER REFERENCES queues(queue_id) ON DELETE RESTRICT,
    created_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    CHECK (dead_letter_queue_id IS NULL OR dead_letter_queue_id <> queue_id),
    CHECK (name NOT LIKE '%.dlq' OR dead_letter_queue_id IS NULL)
) STRICT;

CREATE TABLE bindings (
    binding_id  INTEGER PRIMARY KEY,
    exchange_id INTEGER NOT NULL REFERENCES exchanges(exchange_id) ON DELETE RESTRICT,
    queue_id    INTEGER NOT NULL REFERENCES queues(queue_id) ON DELETE RESTRICT,
    pattern     TEXT NOT NULL,
    UNIQUE (exchange_id, queue_id, pattern)
) STRICT;

CREATE TABLE workers (
    worker_id        INTEGER PRIMARY KEY,
    name             TEXT NOT NULL,
    pipeline         TEXT NOT NULL,
    queue_id         INTEGER NOT NULL REFERENCES queues(queue_id) ON DELETE RESTRICT,
    desired_replicas INTEGER NOT NULL DEFAULT 1 CHECK (desired_replicas >= 0),
    enabled          INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    config           TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(config)),
    revision         INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (name, pipeline, queue_id)
) STRICT;

CREATE TABLE worker_publish_hints (
    worker_id   INTEGER NOT NULL REFERENCES workers(worker_id) ON DELETE CASCADE,
    exchange_id INTEGER NOT NULL REFERENCES exchanges(exchange_id) ON DELETE RESTRICT,
    routing_key TEXT NOT NULL,
    PRIMARY KEY (worker_id, exchange_id, routing_key)
) STRICT;

CREATE TABLE messages (
    message_id   INTEGER PRIMARY KEY,
    exchange_id  INTEGER NOT NULL REFERENCES exchanges(exchange_id) ON DELETE RESTRICT,
    routing_key  TEXT NOT NULL,
    body         BLOB NOT NULL,
    headers      TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(headers)),
    content_type TEXT,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE leases (
    queue_id          INTEGER NOT NULL REFERENCES queues(queue_id) ON DELETE RESTRICT,
    message_id        INTEGER NOT NULL REFERENCES messages(message_id) ON DELETE RESTRICT,
    attempt_count     INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    lease_until       TEXT,
    claim_token       INTEGER NOT NULL DEFAULT 0 CHECK (claim_token >= 0),
    consumer_id       TEXT,
    acked_at          TEXT,
    dead_lettered_at  TEXT,
    origin_queue_id   INTEGER REFERENCES queues(queue_id) ON DELETE RESTRICT,
    created_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    updated_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (queue_id, message_id),
    CHECK (acked_at IS NULL OR dead_lettered_at IS NULL)
) STRICT;

CREATE TABLE queue_offsets (
    queue_id        INTEGER PRIMARY KEY REFERENCES queues(queue_id) ON DELETE RESTRICT,
    last_message_id INTEGER NOT NULL DEFAULT 0 CHECK (last_message_id >= 0),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
) STRICT;

CREATE TABLE command_log (
    command_id      TEXT PRIMARY KEY CHECK (length(command_id) = 26),
    idempotency_key TEXT UNIQUE,
    endpoint        TEXT NOT NULL,
    request_sha256  TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('accepted', 'applied', 'failed')),
    response_json   TEXT,
    created_at      TEXT NOT NULL,
    completed_at    TEXT
) STRICT;
