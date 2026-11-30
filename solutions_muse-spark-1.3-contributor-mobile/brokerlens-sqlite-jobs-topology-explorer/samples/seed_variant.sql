INSERT INTO exchanges (exchange_id, name, created_at) VALUES
  (1, 'orders', '2026-11-30T18:30:00.000Z'),
  (2, 'billing', '2026-11-30T18:30:00.000Z'),
  (3, 'notify', '2026-11-30T18:30:00.000Z'),
  (4, 'audit', '2026-11-30T18:30:00.000Z');

INSERT INTO queues (queue_id, name, lease_duration_ms, max_attempts, dead_letter_queue_id, created_at) VALUES
  (1, 'orders.new', 120000, 3, 2, '2026-11-30T18:30:00.000Z'),
  (2, 'orders.new.dlq', 60000, 1, NULL, '2026-11-30T18:30:00.000Z'),
  (3, 'billing.charge', 60000, 5, 4, '2026-11-30T18:30:00.000Z'),
  (4, 'billing.charge.dlq', 60000, 1, NULL, '2026-11-30T18:30:00.000Z'),
  (5, 'notify.email', 300000, 4, NULL, '2026-11-30T18:30:00.000Z'),
  (6, 'notify.email.dlq', 60000, 1, NULL, '2026-11-30T18:30:00.000Z'),
  (7, 'audit.trail', 60000, 2, 8, '2026-11-30T18:30:00.000Z'),
  (8, 'audit.trail.dlq', 60000, 1, NULL, '2026-11-30T18:30:00.000Z'),
  (9, 'orphan.queue', 60000, 1, NULL, '2026-11-30T18:30:00.000Z');

INSERT INTO bindings (binding_id, exchange_id, queue_id, pattern) VALUES
  (1, 1, 1, 'orders.#'),
  (2, 2, 3, 'billing.charge.#'),
  (3, 2, 3, 'billing.refund.#'),
  (4, 3, 5, 'notify.email.#'),
  (5, 4, 7, '#'),
  (6, 1, 7, 'orders.audit.#'),
  (7, 2, 7, 'billing.audit.#');

INSERT INTO workers (worker_id, name, pipeline, queue_id, desired_replicas, enabled, config, revision, created_at, updated_at) VALUES
  (1, 'order-intake', 'orders', 1, 2, 1, '{"role":"pipeline","device":"none","queue_class":"orders","reads":["orders.batch"]}', 3, '2026-11-30T18:30:00.000Z', '2026-11-30T18:30:00.000Z'),
  (2, 'charge', 'billing', 3, 1, 1, '{"role":"pipeline","device":"none","queue_class":"billing","reads":["billing.retries"]}', 2, '2026-11-30T18:30:00.000Z', '2026-11-30T18:30:00.000Z'),
  (3, 'mailer', 'notify', 5, 3, 0, '{"role":"pipeline","device":"cpu","queue_class":"notify","reads":["smtp.host"]}', 5, '2026-11-30T18:30:00.000Z', '2026-11-30T18:30:00.000Z'),
  (4, 'auditor', 'audit', 7, 0, 1, '{"role":"pipeline","device":"none","queue_class":"audit","reads":[]}', 1, '2026-11-30T18:30:00.000Z', '2026-11-30T18:30:00.000Z'),
  (5, 'order-intake-canary', 'orders', 1, 1, 1, '{"role":"pipeline","device":"none","queue_class":"orders"}', 1, '2026-11-30T18:30:00.000Z', '2026-11-30T18:30:00.000Z'),
  (6, 'mailer-canary', 'notify', 5, 1, 1, '{"role":"pipeline","device":"cpu","queue_class":"notify","reads":["smtp.host"]}', 1, '2026-11-30T18:30:00.000Z', '2026-11-30T18:30:00.000Z');

INSERT INTO worker_publish_hints (worker_id, exchange_id, routing_key) VALUES
  (1, 2, 'billing.charge.created'),
  (1, 3, 'notify.email.receipt'),
  (1, 4, 'orders.audit.created'),
  (2, 3, 'notify.email.receipt'),
  (2, 4, 'billing.audit.charged'),
  (2, 2, 'billing.unknown'),
  (3, 4, 'notify.audit.sent'),
  (4, 4, 'audit.audit.tick'),
  (5, 2, 'billing.charge.created'),
  (5, 4, 'orders.audit.canary'),
  (6, 4, 'notify.audit.canary');

CREATE TABLE extra_notes (
    note_id INTEGER PRIMARY KEY,
    note    TEXT NOT NULL
) STRICT;

INSERT INTO extra_notes (note_id, note) VALUES (1, 'Extra objects must not break the loader.');

CREATE VIEW v_queue_names AS
SELECT queue_id, name FROM queues;
