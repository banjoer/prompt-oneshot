# BrokerLens — SQLite Jobs Topology Explorer & Flow Simulator

**Difficulty:** Extreme  |  **Stack:** HTML/CSS/JS (single-file browser SPA, sql.js)  |  **Estimated time:** 12–18 hours

## The Problem

A local photo pipeline keeps its job topology in a SQLite `jobs.db`: exchanges, queues, bindings, workers, and the routing keys each worker publishes. The database is topology-only — no messages, leases, or offsets — so the only way to understand routing, fan-out, retries, and dead-letter behaviour is to read rows by hand or run the real broker. Operators need a read-only workbench that opens the database, draws the whole graph, and simulates realistic traffic in the browser without ever writing to the file. Build that workbench: a standalone SPA that behaves like an honest miniature broker, not a static diagram.

## Requirements

1. **Single-file SPA and runtime.** Deliver one `index.html` containing all HTML, CSS, and application JavaScript. It must run when served with `python3 -m http.server 8000` and opened at `http://localhost:8000/index.html`. No build step, bundler, backend, API, service worker, or framework is allowed. The only permitted runtime downloads are pinned CDN libraries: **sql.js 1.17.0 is required** (`https://cdn.jsdelivr.net/npm/sql.js@1.17.0/dist/sql-wasm.js`, with `locateFile` pointing at `https://cdn.jsdelivr.net/npm/sql.js@1.17.0/dist/` for `sql-wasm.wasm`); **d3 7.9.2 is optional** (`https://cdn.jsdelivr.net/npm/d3@7.9.2/dist/d3.min.js`) if you want help with force layout, zoom, or dragging. No other CDN asset, font, image, stylesheet, or network request is permitted; include an inline data-URI favicon so the page makes no extra asset request. If the CDN is unavailable, show an actionable error and a Retry action instead of failing silently.

2. **Load and replace databases.** Provide a file picker and a drag-and-drop target accepting one `.db`, `.sqlite`, or `.sqlite3` file at a time. Read the file as an `ArrayBuffer`, verify the `SQLite format 3\0` header, compute a SHA-256 fingerprint with Web Crypto, and display the filename, byte size, short fingerprint, schema version, and table counts. Only one database may be loaded; loading another requires confirmation when a simulation is active. A failed load must preserve the current database and session. Provide an explicit empty state and a way to close the current database.

3. **Strict v3 schema validation.** Reject anything that is not a readable SQLite database with `PRAGMA user_version = 3`. Verify the required tables and columns exist: `exchanges`, `queues`, `bindings`, `workers`, `worker_publish_hints`, `messages`, `leases`, `queue_offsets`, and `command_log`. Every required table must be declared `STRICT` (use `PRAGMA table_list` or equivalent DDL inspection). Missing tables, missing columns, a non-3 version, corrupt pages, or an encrypted file must produce a specific, readable error naming the problem. Tolerate extra tables, views, triggers, and indexes. The `messages`, `leases`, `queue_offsets`, and `command_log` tables are expected to be empty; if they contain rows, show a warning that pre-existing work is ignored, but still load the topology. Do **not** query the `queue_candidates` or `queue_candidates_fifo` views — they depend on an application-defined `topic_match()` SQL function that will not exist in the browser.

4. **Read-only database boundary.** All database access must go through one small query helper that accepts only `SELECT` queries (including `WITH ... SELECT`) and read-only PRAGMAs such as `user_version`, `table_list`, `table_info`, `foreign_key_list`, and `database_list`. The application must never execute `INSERT`, `UPDATE`, `DELETE`, `REPLACE`, `CREATE`, `DROP`, `ALTER`, `VACUUM`, `ATTACH`, or any PRAGMA that changes state. The simulation model, metrics, and event history live entirely in JavaScript. Show a persistent “Read-only · database is never modified” badge, and never offer an export of the raw database bytes.

5. **Topology model.** Parse `exchanges`, `queues`, `bindings`, `workers`, and `worker_publish_hints` into a normalized graph. Preserve every binding pattern even when several patterns connect the same exchange and queue. Key workers by `worker_id`, not by name: the same name may appear on several queues and must not be merged. Resolve each queue’s DLQ exactly like the database trigger: use `dead_letter_queue_id` when set; otherwise use `<queue name>.dlq` when that queue exists; never dead-letter to itself; a queue whose name ends in `.dlq` has no outgoing DLQ. Detect queues with no active worker, disabled workers, workers with zero desired replicas, unroutable publish hints whose routing key matches no binding on their exchange, and routing cycles through exchanges, queues, workers, and hints. All of these must be visible in the UI, not just in the console.

6. **Graph view.** Render one graph containing exchanges, queues, workers, and DLQ sinks. Use distinct node shapes/icons and labels for each kind. Draw binding edges from exchange to queue, assignment edges from queue to worker, DLQ edges from queue to its resolved sink, and an optional publish-hint overlay from worker to exchange. Group multiple bindings between the same exchange and queue into one edge whose label shows the pattern count and whose inspector lists every pattern. Give DLQ sinks a visually distinct terminal treatment. Show live badges for queue backlog, in-flight count, dead-letter count, worker busy/active replicas, and exchange publish count. A legend must explain every shape, line style, badge, and animation using text as well as colour. The graph must show the reference topology and the isolated/unbound queues in the variant fixture clearly.

7. **Layout and navigation.** Provide a **Layered** layout (exchanges in one column, queues clustered by namespace, workers adjacent to their queues, DLQs in a separate sink cluster) and a **Force** layout with an optional cluster mode grouping queues by top-level namespace and workers by pipeline. Animate transitions between layouts; do not lose selection. Support wheel zoom centred on the pointer, background drag panning, Space-drag and middle-button panning, a Fit command that frames every node, a Reset view command, and node dragging. Labels must adapt or hide at low zoom without making nodes unclickable. With 300 nodes and 800 edges, initial layout should settle in under 2 seconds and pan/zoom should remain usable at roughly 30 fps. Respect `prefers-reduced-motion` for transitions and flow animation.

8. **Inspector and search.** Selecting a node or edge opens a details panel with full configuration and live metrics. Exchanges show id, name, creation time, binding patterns, hint count, and publish/routed/unroutable totals. Queues show id, name, creation time, lease duration, max attempts, explicit or convention DLQ resolution, DLQ status, incoming bindings, assigned workers and total capacity, and depth/scheduled/in-flight/acked/failed/retried/dead-lettered/dropped/throughput/oldest-age metrics. Workers show id, name, pipeline, queue, desired replicas, enabled state, pretty-printed config JSON (show the raw string if it cannot be parsed), revision, timestamps, hints grouped by exchange, claims, completions, failures, and utilisation. Binding edges show the pattern, endpoints, match count, and last matched routing key; DLQ edges show source, target, and whether the rule was explicit or conventional. Provide copy buttons for ids, names, patterns, and config. Include text search and kind/state filters that highlight matches in the graph and provide a keyboard-friendly results list.

9. **Routing engine.** Implement AMQP-style topic matching in JavaScript, case-sensitively, on dot-separated routing keys: `*` matches exactly one word and `#` matches zero or more words, including in the middle and multiple occurrences (for example, `a.#.b.*`). A publish routes to every binding whose pattern matches, but only once per distinct destination queue even if several patterns on the same exchange match that queue. One routing key may fan out to several queues; each queue receives an independent delivery with its own attempts and lease. Messages are synthesised automatically — there is no manual publish control. Ingress chooses an exchange that has at least one binding, then chooses a routing key from that exchange’s worker publish hints when available or synthesises a key from one of its binding patterns by replacing `*` with one token and `#` with one or two tokens. Use a seeded pseudo-random generator so the same database, scenario, and seed produce the same sequence of simulated events regardless of the speed multiplier.

10. **Worker and queue simulation.** A worker’s active capacity is `desired_replicas` when `enabled = 1`, otherwise zero; multiple worker rows assigned to the same queue add their capacities. Claiming a delivery increments `attempt_count`, records a fresh claim token, and sets a lease until now + `lease_duration_ms`. Processing succeeds or fails according to the selected scenario. On success, acknowledge the delivery and publish the processing worker’s downstream hints according to the selected hint policy. On failure, or when a claim’s lease expires, if `attempt_count >= max_attempts`, transfer the delivery to the resolved DLQ, or count it as dropped when no DLQ exists; otherwise return it to the queue after a short deterministic backoff (for example, `min(5000, 250 × attempt_count)` ms). A completion from a lease that has already expired must be ignored via its claim token, not counted as an ack. Queues with no active worker accumulate backlog with an explicit warning. A DLQ is a terminal sink: even if a worker row references a DLQ, deliveries transferred there are never processed, retried, or republished. Do not let the UI freeze while the simulation runs.

11. **Scenarios and controls.** Provide at least these preset scenarios, with a visible description of the active parameters: **steady** (2 msg/s, all successes, 250–450 ms processing); **flaky** (2 msg/s, 75% success per attempt, 250–700 ms processing); **poison** (2 msg/s, one in ten messages fails every attempt, 200–400 ms processing); **lease-storm** (3 msg/s, every third claim processes at 1.5× that queue’s lease duration, others at 200 ms); **overload** (10 msg/s, 95% success, 800–1400 ms processing); and **rebuild-loop** (1 msg/s, all successes, 250 ms, intended to expose the hint feedback loops). Provide Start/Pause, Reset, speed multipliers from 0.5× to 8×, a seed field with a Randomize action, and a hint policy selector: **all** (publish every hint of the successful worker), **random** (publish exactly one uniformly chosen hint), and **mixed** (50% all, 50% one, using the seeded PRNG). Changing the scenario or seed while running requires confirmation and resets the run. One simulated second at 1× equals one real second; the simulated clock is shown in the UI and event log. Advance the simulation in fixed simulated ticks so the speed multiplier changes only wall-clock pacing, never the order or outcome of simulated events.

12. **Loop and overload protection.** Every message carries a hop count. Ingress starts at zero; a worker-published message inherits parent hop + 1. If a publish would exceed six hops, do not route it and emit a `hop_clipped` event. Enforce a global cap of 200 newly published messages per simulated second; excess ingress or hint publishes are skipped and counted as `throttled`. Both counters must be visible in the global metrics and event log. The reference database deliberately contains feedback loops (`ingest` publishes back to `ingest.#`; `maint.bulk` publishes `ingest.*`), so a run must remain bounded and the UI must stay responsive even when “all hints” is selected.

13. **Live metrics with defined meanings.** Show a global strip with simulated time, published, deliveries routed, acked, failed attempts, retries, dead-lettered, dropped, unroutable, hop-clipped, throttled, total backlog, in-flight, throughput over the last 10 simulated seconds, and event count. Show per-exchange, per-queue, per-worker, and per-binding counters as described in the inspector. Define every metric in an in-app legend or help panel: queue depth is ready plus scheduled retries; backlog excludes in-flight; fan-out counts separate deliveries per queue; a failed attempt is not a dead letter; a dropped delivery is a final failure with no DLQ; the global `unroutable` counter counts publishes that matched zero queues, while the topology warning separately lists hints that can never route. Keep counters internally consistent and update the visible values at most about four times per second so animation and interaction stay smooth.

14. **Event log.** Keep a capped ring buffer of 2,000 events; report how many older events were discarded. Each event has a simulated timestamp, type, message id when applicable, exchange/queue/worker ids and names, routing key, attempt number, and a short detail string. Cover at least database load, simulation start/reset, ingress, publish, routed, unroutable, claim, ack, failure, retry scheduled, lease expired, dead-lettered, dropped, hop clipped, throttled, and error. Provide text and type filters, a pause-auto-scroll toggle, a message-id trace filter, and CSV export. The log must never grow without bound.

15. **Flow animation.** Animate message movement along the graph edges: exchange → queue when routed, queue → worker when claimed, queue → DLQ when dead-lettered, and a success pulse when acked. Queue nodes should reflect backlog/heat through numbers and shape/badge changes, not colour alone. DLQ sinks pulse when they receive a delivery. With reduced motion enabled, replace animation with immediate badge/counter updates. Animations must be driven by the same events as the metrics, not invented independently.

16. **Local persistence.** Use a versioned `localStorage` key to autosave the selected scenario, seed, speed, hint policy, layout mode, filters, node positions, panel widths, and the current database fingerprint. After a reload, restore global settings and, once the same fingerprint is loaded again, restore that database’s layout and selection. The raw database cannot be restored automatically by the browser, so show a clear “re-select your database” state. Corrupt or unsupported saved state must be discarded safely with a notice, not crash the app. Provide a Reset view command that clears positions and filters without touching the loaded database.

17. **Exports.** Provide client-side downloads for: a normalized topology JSON containing schema version, database fingerprint, load time, counts, exchanges, queues, bindings, workers, hints, DLQ resolutions, detected warnings/cycles, and the active scenario settings; a metrics CSV with one row per exchange, queue, worker, and binding including all live counters; an event CSV; and a standalone SVG of the current graph with a legend, title, database fingerprint, and timestamp, containing no external images, fonts, or stylesheets. Sanitize download filenames from the database basename and include a timestamp. Never export the raw database or any simulated message bodies as if they were real persisted work.

18. **Responsive, accessible, and resilient UI.** The app must be genuinely usable at 1440×900 and at 390×844 with no horizontal page overflow: use drawers, sheets, or stacked panels on narrow screens while keeping the graph visible and pannable. All non-graph controls must be keyboard accessible with visible focus; graph nodes must be reachable through the search/results list and selectable with Enter or Space. Dialogs must trap focus, close on Escape, and restore focus. Status must never rely on colour alone. Provide loading, empty, error, and “simulation paused” states. Render all database-derived strings with text nodes rather than injecting HTML; parse config JSON without `eval`; never fetch or open URLs found in the database. There must be no dead buttons, placeholder views, TODOs, or console errors.

19. **Performance budget.** With the supplied stress fixture (roughly 300 nodes and 800 edges), the graph must remain interactive: initial layout under 2 seconds, pan/zoom around 30 fps, simulation at 8× without freezing the page, and event/metrics memory bounded by the declared caps. Use `requestAnimationFrame`, batched DOM/SVG updates, and avoid per-frame work proportional to the full event history.

20. **Sign-off:** the finished solution must display, somewhere easy to spot, the actual date and time it was produced and the model/author that produced it — for example `Built 2026-11-30 18:45 by <model-name>` in a visible footer or About panel, plus a matching header comment at the top of `index.html`. Do not fabricate values.

## Constraints

- One file only: `index.html`. All application CSS and JavaScript inline. The only external runtime URLs are the pinned sql.js CDN script/WASM pair and, optionally, pinned d3 7.9.2. No backend, API, database server, build tool, package manager, or bundler.
- Read-only SQL: no statement that mutates the database file or an in-memory copy; no schema creation; no `PRAGMA` writes. The simulation is JavaScript state, not SQLite rows.
- Strict schema v3 only. Support different topologies, duplicate worker names, disabled workers, zero replicas, missing workers, missing DLQs, extra tables/views/triggers, and empty topologies. Do not hardcode the reference names or counts.
- The browser cannot write the user’s file, but that is not enough: the application must also never attempt a write. Do not use `sql.js` export functions to save the database.
- Simulated time is separate from wall-clock time. All randomness must be seeded so a run is reproducible; layout jitter may use a separate non-semantic PRNG.
- No authentication, telemetry, analytics, cloud storage, external APIs, or network requests after the pinned libraries load.
- Must work in current Chrome, Firefox, Edge, and Safari when served from localhost; no browser-specific build step.
- Do not stop at a static graph or a mock simulation. Every control must work, and the acceptance checklist must be observable by running the app.

## Sample Data / Inputs

The SPA deliverable is only `index.html`. The files below are test fixtures, not part of the app. Save them in a `samples/` folder, run the builder, and load the resulting databases through the UI.

The reference fixture reproduces the source topology: **7 exchanges, 22 queues (11 `.dlq` sinks), 17 bindings, 11 workers, 51 publish hints**, with empty work tables. The variant fixture is intentionally different: 4 exchanges, 9 queues, 7 bindings, 6 worker rows (including a disabled worker, a zero-replica worker, and two workers serving the same queue), an isolated queue, a convention-resolved DLQ, an unroutable hint, and extra table/view objects. The stress fixture creates about 320 nodes and 800 edges.

### `samples/schema.sql`

```sql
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
```

### `samples/seed_reference.sql`

```sql
INSERT INTO exchanges (exchange_id, name, created_at) VALUES
  (1, 'admin', '2026-11-30T18:21:21.159Z'),
  (2, 'derive', '2026-11-30T18:21:21.159Z'),
  (3, 'enrich', '2026-11-30T18:21:21.159Z'),
  (4, 'index', '2026-11-30T18:21:21.159Z'),
  (5, 'ingest', '2026-11-30T18:21:21.159Z'),
  (6, 'maint', '2026-11-30T18:21:21.159Z'),
  (7, 'rebuild', '2026-11-30T18:21:21.159Z');

INSERT INTO queues (queue_id, name, lease_duration_ms, max_attempts, dead_letter_queue_id, created_at) VALUES
  (1, 'io.ingest.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (2, 'derive.thumb.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (3, 'derive.media.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (4, 'derive.index.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (5, 'enrich.faces.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (6, 'enrich.vectors.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (7, 'index.apply.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (8, 'rebuild.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (9, 'maint.bulk.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (10, 'maint.mandatory.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (11, 'quarantine.dlq', 60000, 1, NULL, '2026-11-30T18:21:21.160Z'),
  (12, 'io.ingest', 300000, 12, 1, '2026-11-30T18:21:21.160Z'),
  (13, 'derive.thumb', 120000, 6, 2, '2026-11-30T18:21:21.160Z'),
  (14, 'derive.media', 600000, 4, 3, '2026-11-30T18:21:21.160Z'),
  (15, 'derive.index', 120000, 4, 4, '2026-11-30T18:21:21.160Z'),
  (16, 'enrich.faces', 300000, 3, 5, '2026-11-30T18:21:21.160Z'),
  (17, 'enrich.vectors', 180000, 3, 6, '2026-11-30T18:21:21.160Z'),
  (18, 'index.apply', 120000, 6, 7, '2026-11-30T18:21:21.160Z'),
  (19, 'rebuild', 600000, 1, 8, '2026-11-30T18:21:21.160Z'),
  (20, 'maint.bulk', 600000, 3, 9, '2026-11-30T18:21:21.160Z'),
  (21, 'maint.mandatory', 1800000, 5, 10, '2026-11-30T18:21:21.160Z'),
  (22, 'quarantine', 60000, 3, 11, '2026-11-30T18:21:21.160Z');

INSERT INTO bindings (binding_id, exchange_id, queue_id, pattern) VALUES
  (1, 5, 12, 'ingest.#'),
  (2, 1, 12, 'admin.verify.#'),
  (3, 1, 12, 'admin.trash.#'),
  (4, 2, 13, 'derive.thumb.#'),
  (5, 2, 13, 'derive.live.#'),
  (6, 2, 14, 'derive.poster.#'),
  (7, 2, 14, 'derive.proxy.#'),
  (8, 2, 14, 'derive.ocr.#'),
  (9, 2, 15, 'derive.geocode.#'),
  (10, 3, 16, 'enrich.face.#'),
  (11, 3, 16, 'enrich.cluster.#'),
  (12, 3, 17, 'enrich.vector.#'),
  (13, 4, 18, 'index.#'),
  (14, 7, 19, 'rebuild.#'),
  (15, 6, 20, 'maint.bulk.#'),
  (16, 6, 21, 'maint.critical.#'),
  (17, 1, 22, 'admin.quarantine.#');

INSERT INTO workers (worker_id, name, pipeline, queue_id, desired_replicas, enabled, config, revision, created_at, updated_at) VALUES
  (1, 'ingest', 'ingest', 12, 1, 1, '{"role":"pipeline","device":"none","queue_class":"io","reads":["ingest.copy_threads"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (2, 'derive', 'derive', 13, 1, 1, '{"role":"pipeline","device":"cpu","queue_class":"derive","reads":["derive.cpu_threads","derive.thumb_sizes"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (3, 'derive', 'derive', 14, 1, 1, '{"role":"pipeline","device":"cpu","queue_class":"derive","reads":["derive.cpu_threads","derive.ffmpeg_cap"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (4, 'derive', 'derive', 15, 1, 1, '{"role":"pipeline","device":"cpu","queue_class":"derive","reads":["geocoder.gazetteer_path"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (5, 'infer-face', 'infer-face', 16, 1, 1, '{"role":"inference","device":"cuda","queue_class":"enrich","reads":[]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (6, 'infer-embed', 'infer-embed', 17, 1, 1, '{"role":"inference","device":"cuda","queue_class":"enrich","reads":[]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (7, 'reconcile', 'reconcile', 18, 1, 1, '{"role":"pipeline","device":"none","queue_class":"index","reads":["index.batch_size"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (8, 'reconcile', 'reconcile', 22, 1, 1, '{"role":"pipeline","device":"none","queue_class":"admin","reads":["quarantine.retention_days"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (9, 'reconcile', 'reconcile', 19, 1, 1, '{"role":"pipeline","device":"none","queue_class":"rebuild","reads":["rebuild.lock_timeout_seconds"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (10, 'maintenance', 'maintenance', 21, 1, 1, '{"role":"pipeline","device":"none","queue_class":"maint","reads":["journal.segment_bytes","backup.root"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z'),
  (11, 'maintenance', 'maintenance', 20, 1, 1, '{"role":"pipeline","device":"none","queue_class":"maint","reads":["maintenance.gc_grace_days","backup.root"]}', 1, '2026-11-30T18:21:21.164Z', '2026-11-30T18:21:21.164Z');

INSERT INTO worker_publish_hints (worker_id, exchange_id, routing_key) VALUES
  (1, 1, 'admin.quarantine.item'),
  (1, 1, 'admin.verify.chunk'),
  (1, 1, 'admin.verify.classify'),
  (1, 1, 'admin.verify.finalize'),
  (1, 1, 'admin.verify.record'),
  (1, 5, 'ingest.dedupe'),
  (1, 5, 'ingest.extract'),
  (1, 5, 'ingest.hash'),
  (1, 5, 'ingest.promote'),
  (1, 5, 'ingest.report'),
  (1, 5, 'ingest.resolve_capture'),
  (1, 5, 'ingest.stage'),
  (1, 5, 'ingest.verify_copy'),
  (1, 5, 'ingest.version_match'),
  (2, 2, 'derive.ocr'),
  (2, 2, 'derive.proxy'),
  (2, 2, 'derive.thumb.1440'),
  (2, 2, 'derive.thumb.720'),
  (5, 3, 'enrich.cluster.assign'),
  (5, 3, 'enrich.cluster.run'),
  (5, 3, 'enrich.face.embed'),
  (7, 1, 'admin.trash.move'),
  (7, 1, 'admin.trash.repair'),
  (7, 1, 'admin.trash.restore'),
  (7, 1, 'admin.verify.plan'),
  (7, 2, 'derive.geocode'),
  (7, 2, 'derive.live.pair'),
  (7, 2, 'derive.poster'),
  (7, 2, 'derive.proxy'),
  (7, 2, 'derive.thumb.240'),
  (7, 3, 'enrich.cluster.snapshot'),
  (7, 3, 'enrich.face.detect'),
  (7, 3, 'enrich.vector.image'),
  (7, 4, 'index.apply'),
  (7, 4, 'index.claim'),
  (7, 4, 'index.load'),
  (7, 4, 'index.recover'),
  (7, 4, 'index.rollup'),
  (7, 5, 'ingest.scan'),
  (7, 6, 'maint.bulk.trash_expiry'),
  (7, 7, 'rebuild.specs'),
  (9, 7, 'rebuild.enumerate'),
  (9, 7, 'rebuild.reenqueue'),
  (9, 7, 'rebuild.reuse'),
  (9, 7, 'rebuild.upsert'),
  (11, 5, 'ingest.dedupe'),
  (11, 5, 'ingest.hash'),
  (11, 5, 'ingest.promote'),
  (11, 5, 'ingest.stage'),
  (11, 5, 'ingest.verify_copy'),
  (11, 6, 'maint.bulk.cache_gc');
```

### `samples/seed_variant.sql`

```sql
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
```

### `samples/make_fixtures.py`

```python
#!/usr/bin/env python3
"""Build the reference and variant fixtures. Standard library only."""
import pathlib
import sqlite3

HERE = pathlib.Path(__file__).resolve().parent
SCHEMA = (HERE / "schema.sql").read_text()

for db_name, seed_name in (
    ("jobs.db", "seed_reference.sql"),
    ("variant.db", "seed_variant.sql"),
):
    path = HERE / db_name
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executescript((HERE / seed_name).read_text())
    con.commit()
    con.close()
    print(f"wrote {path}")
```

### `samples/make_stress.py`

```python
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
```

## Deliverable

- One file: `index.html`.
- Run: `python3 -m http.server 8000`, then open `http://localhost:8000/index.html`.
- For testing only: save the fixture files above under `samples/`, then run `python3 samples/make_fixtures.py` and optionally `python3 samples/make_stress.py`. Load the resulting `.db` files through the app’s file picker. The app must not read them automatically, create them, or modify them.

## Done When

- [ ] `index.html` opens over `python3 -m http.server` with no console errors and no build step; the only network requests are the pinned sql.js script/WASM (and optional pinned d3).
- [ ] Loading `jobs.db` shows 7 exchanges, 22 queues (11 `.dlq` sinks), 17 bindings, 11 workers, and 51 publish hints; all nodes and edges are visible and selectable.
- [ ] Loading `variant.db` shows the different topology, the isolated `orphan.queue`, the disabled `mailer`, the zero-replica `auditor`, two workers on `orders.new`, the convention-resolved `notify.email` → `notify.email.dlq` edge, and the unroutable `billing.unknown` hint; extra table/view objects do not break loading.
- [ ] A corrupt file, a non-v3 database, a non-STRICT table, and a database missing a required column each produce a specific error and leave the previously loaded database intact.
- [ ] The read-only badge is visible, and code inspection confirms all SQL is SELECT/read-PRAGMA only; no sql.js export/write call exists.
- [ ] Topic matching handles `*`, `#`, multiple `#`, empty matches, and fan-out; two bindings from the same exchange to the same queue yield one delivery, not two.
- [ ] In `steady`, messages arrive, workers claim and ack them, publish hints fire, throughput and per-queue/worker metrics move, and the event log shows the same lifecycle.
- [ ] In `flaky` and `poison`, failed attempts, retry-scheduled events, and dead-letter transfers appear; a poison delivery reaches its DLQ only after `max_attempts`; the DLQ never processes or republishes it.
- [ ] In `lease-storm`, lease-expired events occur, stale completions do not ack, and the affected deliveries retry or dead-letter according to `max_attempts`.
- [ ] In `overload`, backlog grows visibly, the UI stays responsive, and throttling/clipping counters appear instead of runaway message growth.
- [ ] In `rebuild-loop` with the “all hints” policy, the `io.ingest`/`maint.bulk` feedback loops are visible and bounded by the hop cap; `hop_clipped` is greater than zero.
- [ ] Switching hint policy between all/random/mixed changes downstream publish counts, and the same seed/scenario/database reproduces the same sequence after Reset.
- [ ] The inspector shows full configuration (including pretty JSON config), live metrics, hints, DLQ resolution, and edge patterns; search/filter highlights and selects correctly.
- [ ] Layered and force/clustered layouts both work, transitions preserve selection, pan/zoom/fit/node-drag work, and the stress fixture remains interactive within the stated budget.
- [ ] Topology JSON, metrics CSV, event CSV, and standalone SVG exports download with safe names and open/parse correctly; the SVG renders without external assets.
- [ ] Reloading restores settings and, after re-selecting the same database, layout/selection; a corrupted localStorage value is discarded safely.
- [ ] The app is usable at 1440×900 and 390×844 with no horizontal page overflow; keyboard focus, Escape-to-close, search-result selection, and reduced-motion behaviour work.
- [ ] The visible sign-off and source header show the actual production date/time and model/author, and no UI control is a placeholder.

## Stretch Goals (optional)

- Add a routing probe: type a routing key, highlight every matching binding edge, and list the destination queues and their DLQs.
- Add a message trace timeline that follows one message across fan-out, retries, lease expiry, and dead-lettering.
- Add simulation-only what-if controls (disable a worker, change replicas, pause a queue) that never modify the database and show before/after metrics.
- Add a PNG snapshot of the graph alongside the SVG export.
- Add side-by-side comparison of two saved runs with the same database fingerprint.
