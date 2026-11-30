# BrokerLens — SQLite Jobs Topology Explorer & Flow Simulator

**Built 2026-11-30 22:27 CET by DeepSeek V4.1 Flash 1017 (OpenCode).**

A single-file, read-only browser workbench for a schema-v3 SQLite jobs topology.
Open the database, see the exchanges, queues, bindings, workers, publish hints and
dead-letter sinks as an interactive graph, then simulate traffic in JavaScript.

## Run

```bash
cd brokerlens-sqlite-jobs-topology-explorer
python3 -m http.server 8000
```

Open <http://localhost:8000/index.html>. No build step, backend, API, framework or
package manager is used.

The only runtime downloads are the pinned sql.js 1.17.0 script/WASM pair from
`cdn.jsdelivr.net`. If that CDN is unreachable, the graph shows an actionable error
with a Retry action.

## Read-only boundary

- Every database access goes through one helper that accepts only `SELECT` /
  `WITH … SELECT` statements and a small allowlist of read-only PRAGMAs
  (`user_version`, `table_list`, `table_info`, `foreign_key_list`,
  `database_list`, `index_list`, `quick_check`, and equivalents).
- All SQL inside the app is `SELECT` or a read-only PRAGMA.
- The database is held in memory by sql.js. There is no export of raw database
  bytes, no mutating statement, and no network request carrying database content.
- Simulated messages, leases, metrics, events and layout live only in JavaScript.

## Samples / fixtures

The `samples/` folder contains the challenge fixtures and builders:

```bash
python3 samples/make_fixtures.py   # writes jobs.db and variant.db
python3 samples/make_stress.py     # writes stress.db (~320 nodes, 800 edges)
```

Load the resulting `.db` files through the Open database picker. They are test
fixtures, not part of the application. The app never reads, creates or modifies
them on its own.

- `jobs.db` — reference topology: 7 exchanges, 22 queues (11 `.dlq`), 17 bindings,
  11 workers, 51 publish hints, empty work tables.
- `variant.db` — different topology with extra table/view objects, a disabled
  worker, a zero-replica worker, two workers on one queue, a convention-resolved
  DLQ, an isolated queue and an unroutable hint.
- `stress.db` — 320 graph nodes and 800 edges for layout/performance checks.

## Notes

- Strict schema v3 is enforced. Missing tables/columns, non-STRICT tables, a
  non-3 `user_version`, corrupt pages, an encrypted/bad header and empty
  topologies all produce explicit states/errors.
- Work tables (`messages`, `leases`, `queue_offsets`, `command_log`) are checked
  for rows but never queried beyond `COUNT(*)`; pre-existing rows are reported
  and ignored.
- The application-defined `queue_candidates` views are never queried.
- The sign-off is also visible in the app footer and the About panel.
