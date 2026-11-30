#!/usr/bin/env python3
"""Build a ~320-node stress fixture. Standard library only."""
import pathlib
import sqlite3

HERE = pathlib.Path(__file__).resolve().parent
N = 80
NOW = "2026-11-30T18:30:00.000Z"
path = HERE / "stress.db"
path.unlink(missing_ok=True)
con = sqlite3.connect(path)
con.executescript((HERE / "schema.sql").read_text())

con.executemany(
    "INSERT INTO exchanges (exchange_id, name, created_at) VALUES (?, ?, ?)",
    [(i + 1, f"x{i:02d}", NOW) for i in range(N)],
)
con.executemany(
    "INSERT INTO queues (queue_id, name, lease_duration_ms, max_attempts, dead_letter_queue_id, created_at) VALUES (?, ?, ?, ?, ?, ?)",
    [(i + 1, f"q{i:02d}", 60000 + (i % 5) * 30000, 2 + (i % 4), N + i + 1, NOW) for i in range(N)]
    + [(N + i + 1, f"q{i:02d}.dlq", 60000, 1, None, NOW) for i in range(N)],
)
con.executemany(
    "INSERT INTO bindings (binding_id, exchange_id, queue_id, pattern) VALUES (?, ?, ?, ?)",
    [(i + 1, i + 1, i + 1, f"q{i:02d}.#") for i in range(N)]
    + [(N + i + 1, i + 1, ((i + 1) % N) + 1, f"q{i:02d}.broadcast.#") for i in range(N)],
)
con.executemany(
    "INSERT INTO workers (worker_id, name, pipeline, queue_id, desired_replicas, enabled, config, revision, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
    [(i + 1, f"w{i:02d}", f"p{i % 10:02d}", i + 1, i % 4, 0 if i % 17 == 0 else 1, "{}", 1, NOW, NOW) for i in range(N)],
)
hints = []
for i in range(N):
    for j in range(6):
        target = (i + j + 1) % N
        hints.append((i + 1, target + 1, f"q{target:02d}.out{j}"))
con.executemany(
    "INSERT INTO worker_publish_hints (worker_id, exchange_id, routing_key) VALUES (?, ?, ?)",
    hints,
)
con.commit()
con.close()
print(f"wrote {HERE / 'stress.db'}: {N} exchanges, {2 * N} queues, {2 * N} bindings, {N} workers, {len(hints)} hints")
