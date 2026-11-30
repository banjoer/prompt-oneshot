# BrokerLens — SQLite Jobs Topology Explorer & Flow Simulator

**Built 2026-11-30 22:25 CET by DeepSeek V4.1 Flash (opencode-go).**

A single-file, read-only workbench for schema-v3 SQLite job topologies. Open
`index.html` through a local HTTP server; it validates the database, renders the
exchange / queue / worker / binding / DLQ graph, and simulates seeded traffic
entirely in JavaScript.

## Run

```sh
python3 -m http.server 8000
# open http://localhost:8000/index.html
```

Only two runtime requests leave the page: the pinned sql.js 1.17.0 script and
its WebAssembly file from jsDelivr. No build step, backend, service worker, or
framework is used.

## Fixtures

The `samples/` folder contains the schema, seed SQL, and builders from the task:

```sh
python3 samples/make_fixtures.py   # jobs.db, variant.db
python3 samples/make_stress.py     # stress.db (~320 nodes, 800 edges)
```

Load them through the file picker or by dropping one onto the page. The app
never opens them automatically and never writes to them.

## Read-only boundary

All database access is confined to one helper that accepts `SELECT` /
`WITH … SELECT` and a whitelist of read-only PRAGMAs. No `INSERT`, `UPDATE`,
`DELETE`, DDL, `VACUUM`, `ATTACH`, state-changing PRAGMA, or sql.js export call
exists. Simulation state, metrics, and events live in JavaScript; the raw
database bytes are never offered as a download.

## Included behaviour

- Schema-v3 validation with STRICT-table and required-column inspection.
- SHA-256 fingerprinting, metadata, and safe failure that preserves the current
  database and session.
- Layered and force/clustered graph layouts, animated transitions, pan, wheel
  zoom, pinch, Space/middle-button pan, fit, reset, and node dragging.
- Seeded topic-routing simulation for steady, flaky, poison, lease-storm,
  overload, and rebuild-loop scenarios with all/random/mixed hint policies.
- Hop clipping at 6, a global 200 publish/s cap, DLQ terminal sinks, lease
  expiry with stale-completion rejection, and bounded event history.
- Inspector, search/filter highlighting, topology warnings and cycle detection,
  exports (topology JSON, metrics CSV, events CSV, standalone SVG), and versioned
  local persistence.
- Responsive layout at 1440×900 and 390×844, keyboard navigation, dialog focus
  management, and reduced-motion support.

## Sign-off

`index.html` header comment, footer, and About panel all carry the build time and
the model/author above.
