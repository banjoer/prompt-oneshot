# Homelab Atlas — Full-Stack Inventory, Presence & SSH Forward Hub

**Difficulty:** Extreme  |  **Stack:** Python + SQLite + React (FastAPI + Vite/TypeScript)  |  **Estimated time:** 20–35 h

## The Problem

You run a small homelab: a public VPS that acts as the hub, a home server that scans the LAN, a NAS, laptops, phones that connect over Termius, and a shelf of Shelly devices. You need one local-first app that answers, at a glance: what do I own, which addresses does it have right now, is it online, and which SSH port forwards make it reachable? Ordinary host dashboards collapse as soon as one phone has both Wi-Fi and cellular interfaces, or when a declared `ssh -R` forward is not actually listening. Build the hub: a FastAPI + SQLite service and a React SPA on one loopback origin, with real identity, presence, forward-lifecycle, audit, and auth logic. Because a challenge cannot own a real LAN or a real sshd, all outside observations arrive through a deterministic lab adapter — but the app must treat those observations exactly as it would treat production ones.

## Requirements

1. **Scaffold, commands, and first run.** Create the project tree in Deliverable. `make setup` installs the Python and SPA dependencies. `make demo` runs migrations, seeds only when the database is empty, builds the SPA, and starts the supervisor; it must be safe to run twice and must print the URL and demo credentials. `make serve` starts without reseeding, `make reset` deletes runtime data, and `make web-build` / `make typecheck` work. `docker compose up --build` must also work.
2. **CLI and settings.** Provide `homelab-atlas migrate|seed|serve|doctor`. Settings are layered: CLI flag, then `HUB_*` environment variable, then default. Support `--library-root` (default `~/.homelab-atlas`), `--host` (default `127.0.0.1`), `--port` (default `8742`), `--web-dist` (default `src/web/dist`), `HUB_ADMIN_PASSWORD`, `HUB_SESSION_SECRET`, `HUB_VPS_HOST` (default `vps.local`), and `HUB_SSH_USER` (default `pedro`). `doctor` checks the library root, migrations, SQLite integrity, port availability, SPA build, and seat health. `serve` must refuse to start with a clear error when `HUB_ADMIN_PASSWORD` or `HUB_SESSION_SECRET` is missing.
3. **Supervisor and worker seats.** `serve` acquires an exclusive `.lock` per library root, starts the API and two named seats (`atlas-ingest`, `atlas-apply`), restarts crashed seats with capped backoff, and exposes seat state in `/api/v1/status`. A second `serve` against the same root exits with a clear problem. Shutdown is graceful.
4. **Single-origin API and SPA.** Mount every API route under `/api/v1` before the SPA. Mount the built SPA last with history fallback: a client route such as `/devices/dev-kamino` returns `index.html`, while a missing `/assets/foo.js` and every unknown `/api/*` path stay real JSON 404s. Bind only `127.0.0.1`; there is no public listener.
5. **Database and migrations.** Implement the schema in Constraints exactly. Use a migration runner with a `schema_migrations` table, WAL mode, foreign keys on, and `app.db` file mode `0600`. `jobs.db` is disposable and may be deleted while stopped. `migrate` and `seed` are idempotent. All timestamps are UTC ISO-8601 strings ending in `Z`.
6. **Single-writer architecture.** The API opens `app.db` read-only. Only the `atlas-apply` seat writes `app.db`. The `atlas-ingest` seat reads `app.db` read-only and publishes normalized work. The API writes commands to `jobs.db`; workers claim leases there. `migrate`, `seed`, and `reset` are the documented offline exceptions. After every UI mutation the client polls the command until it is `applied` or `failed`, then refetches.
7. **Authentication.** Single admin user. Read `HUB_ADMIN_PASSWORD`, derive a scrypt hash at startup with a per-process salt, and compare in constant time. Issue a signed `HttpOnly`, `SameSite=Strict`, `Path=/` session cookie with a 12-hour expiry. Every session-authenticated mutation requires an `X-CSRF-Token` header whose value is returned by `GET /api/v1/auth/me` and by login. Provide `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, and `GET /api/v1/auth/me`. Protect the UI and all non-health API routes; unauthenticated requests get `401` `application/problem+json` with code `unauthenticated`. Allow at most five failed logins per minute per client, then return `429 rate_limited`. Never log passwords, cookies, CSRF tokens, or device tokens.
8. **Ingest tokens.** Seed two plaintext demo tokens: `home-demo-token` for collector `home` and `agent-demo-token` for device `dev-macbook`. Store only SHA-256 hashes in `device_credentials`, compare in constant time, and require `X-Device-Token` on ingest routes. Invalid or missing tokens return `401`. Ingest routes return `202` with a command id.
9. **Broker.** `jobs.db` must be a real durable broker, not a table of pending rows. Implement exchanges, queues, bindings, messages, leases, durable per-queue offsets, and a command log. Publishing routes a message through bindings into one message per queue. Claiming selects the oldest available message inside `BEGIN IMMEDIATE`, inserts a lease with a random fenced `claim_token`, and marks the message leased. Leases renew at half their duration. Support ack, requeue, reject, and renew; messages that exhaust `max_attempts` move one hop to `atlas.dlq`. A replay of the same endpoint + `Idempotency-Key` returns the stored response; the same key with a different body is `409 conflict`. Required queues: `atlas.ingest.scan`, `atlas.ingest.agent`, `atlas.ingest.apply`, `atlas.forward.verify`, `atlas.command.apply`, and `atlas.dlq`. `/api/v1/status` reports ready/leased/dead counts per queue.
10. **Identity resolution.** Normalize MAC addresses to lowercase colon form. Resolve an ingest sighting in this order: exact MAC match; device mapping from the ingest token or declared forward; recent IP + segment match within 24 hours, attached with `confidence = 0.6` and flagged for review; otherwise create an unknown device named after the vendor or the IP. Repeated ingests must not duplicate devices or interfaces. Add new interfaces, update `last_seen`, and upsert services by `(device, name, local_port)`. Shelly payloads set kind `shelly` and record generation, model, and firmware in notes. Newly unclaimed devices appear in the dashboard's Unknown section.
11. **Merge, split, rename, and ignore.** Merge moves all interfaces, services, and forwards from a source device into a target, deletes the source, and records the before/after in audit. Split moves one selected interface into a newly named device. Rename changes the display name; ignore/unignore toggles the ignored flag. All four are asynchronous commands, write audit rows, and are exposed in the device-detail UI. Later sightings of a merged MAC resolve to the surviving device.
12. **Presence engine.** The apply seat recomputes presence every 15 seconds and immediately after any ingest that touches a device. A device is online when its newest interface `last_seen` is at least `now - 300s`; otherwise offline, or unknown when it has no interfaces. Update `devices.state` and write exactly one `events` row per transition (`online` or `offline`). Derive `intermittent` when the only fresh interfaces are `cellular` or `ssh`. Apply the demo clock offset to every computed time. Restart must recompute without duplicating events.
13. **Dashboard.** `/` lists all non-ignored devices in one screen: state dot, name, kind, every IP as a chip, segment, last seen, intermittent/review chips, and forward count. Search matches name, IP, MAC, and notes. Filter by state, segment, and kind. Sort by last seen (default), name, or state. Show summary counts for online, offline, unknown, and active forwards. Render the ~120 seeded assets in under two seconds on a warm local run. Auto-refresh every 15 seconds, pause while a modal is open, and show “Updated Ns ago” plus a manual refresh. On mobile the table becomes a card list.
14. **Device detail.** `/devices/:id` shows a header with name, kind, state, segment, first/last seen, and notes; an interfaces table with type, IP, MAC, segment, source, confidence, and per-interface last seen; a services table; a forwards table with live status; and a chronological event timeline. Provide rename, ignore/unignore, merge, and split actions.
15. **Forward registry.** `/forwards` lists declarations with device, direction, bind address/port, target, protocol, status, owning listener/session, and updated time. Status is one of `active`, `pending`, `unverified`, `down`, `still_listening`, or `conflict`. Show a separate Unknown listeners section for observed loopback ports with no declaration. Detect collisions before save and surface them inline. Allow filtering by device.
16. **Forward dry-run.** `POST /api/v1/forwards/dry-run` performs no write. Validate that `bindAddr` is `127.0.0.1`, `bindPort` is 20000–29999, and target ports are 1–65535. Return `ok`, any collision (declared or observed), the declaration, the current observed listener, a human-readable diff (`+`, `=`, `!` lines), the exact `ssh -R` snippet, and Termius fields. A duplicate bind address/port returns `409 conflict` with a stable code.
17. **Forward create.** `POST /api/v1/forwards` accepts a confirmed declaration and enqueues `atlas.command.apply`; it returns `202` with a command id. The new forward is `pending` until a listener is observed. A collision returns `409`. Never mark a forward active optimistically.
18. **Forward verify and read-back.** `POST /api/v1/forwards/{id}/verify` enqueues `atlas.forward.verify`. A forward is `active` only when a listener is observed at its bind address/port. It is `pending` when never observed and less than 120 seconds old, and `unverified` when it has been observed before but its listener is gone, or when it is older than 120 seconds with no listener. Verification updates `last_verified_at` and writes an event. Failed or absent observations must remain visible; no fake success.
19. **Forward disable and delete.** Disable sets `desired_state = down` and verifies. If the listener is still present, status becomes `still_listening` and the UI tells the user to disconnect the session. Delete removes the declaration only when no listener remains; otherwise it keeps the row disabled and reports `still_listening`. Audit every create, disable, and delete with before/after.
20. **Snippets.** Generate exactly:
    ```text
    ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -R 127.0.0.1:<bindPort>:<targetHost>:<targetPort> <sshUser>@<vpsHost>
    ```
    Show a copy button. Also show Termius fields: host, port 22, and remote forward `<bindPort> → <targetHost>:<targetPort>`.
21. **Collectors.** `/collectors` shows the home collector, the VPS self-collector, and agents, with interval, last seen, status (`healthy`, `stale`, `offline`), and last error. Healthy means within three intervals; stale within five; offline beyond that. The dashboard shows a banner when the home collector is not healthy. Ingest updates collector health.
22. **Audit.** `/audit` lists every merge, split, rename, ignore, forward create/disable/delete, and credential change with time, actor, action, entity, and before/after JSON. Filter by entity and action; paginate. Seed writes one initial `seed` audit row.
23. **Lab mode.** `/lab` and its endpoints make the app demonstrable without a LAN: run the canned home scan, run an agent heartbeat, attach or detach a listener, advance the demo clock by 10 minutes or 1 hour, and reset the clock. The page displays clock offset, queue depths, last command status, and seeded counts. All lab mutations require a session + CSRF token and enqueue commands. Nothing in the lab may bypass identity, presence, or forward read-back logic.
24. **API contract.** Implement the endpoints and wire shapes in Constraints. Use camelCase JSON, `application/problem+json` for every error, opaque cursors for device and audit pagination, and a command-polling endpoint. Validation failures must return `422 field_invalid`, not an unhandled 500.
25. **UI shell and visual language.** Build the React SPA with React Router, TanStack Query, Phosphor icons, CSS Modules, and the design tokens in Constraints. Desktop uses a slim sidebar and topbar; mobile uses a bottom nav. The look is a calm operations console: white surfaces, hairline borders, 12 px radii, status dots, monospace IPs/MACs, and restrained color. No external fonts, images, CDNs, UI kits, or CSS frameworks. Every page needs loading, empty, and error states.
26. **Login page.** `/login` is a centered card with product name, password field, show/hide toggle, submit button, inline problem message, and a “loopback only — reach this through an SSH tunnel” note. After login, redirect to the originally requested route. Logout is available from the shell. The session must survive a refresh.
27. **Forwards page interactions.** The New forward modal is a three-step flow: form, dry-run preview with diff/snippet/Termius/collision, then confirmed create with command polling. Unknown listeners offer a “Create definition” action that opens the modal prefilled with the observed port. Verify, disable, and delete require confirmation. The copy-snippet control must work.
28. **Collectors and audit pages.** Collector cards show status and last error; the home-collector banner is visible on the dashboard. The audit page shows expandable before/after JSON diffs and working filters.
29. **Lab page interactions.** Buttons must show command progress and the resulting state. The listener form accepts port, SSH user, session id, source IP, pid, and attach/detach. After an action, the page refreshes its counts and last-command card without a full reload.
30. **Responsive and accessible.** The app is usable at 390 px wide. Modals are full-screen on mobile and keyboard-dismissable on desktop. Focus is trapped in dialogs, focus rings are visible, inputs have labels, and command status uses an `aria-live` region. Color is never the only state indicator.
31. **Performance.** The seeded 120-device dashboard renders its initial list in under two seconds on a warm local run. List queries use the indexes in the schema. Do not issue one query per device. Auto-refresh must not remount the page or reset scroll position.
32. **Docker.** Provide a multi-stage Dockerfile that builds the SPA and runs the Python service as a non-root user with a healthcheck. `docker-compose.yml` publishes only `127.0.0.1:8742:8742`, mounts `/data`, passes the demo environment, and runs migrate + seed + serve. The container must persist devices, forwards, and audit across recreation.
33. **Persistence and recovery.** Restarting with `make serve` preserves devices, interfaces, services, forwards, listeners, events, and audit, with no duplicate devices. Deleting `jobs.db` while stopped loses only queued commands. A missing or corrupt `app.db` produces a clear `library_offline` problem instead of a crash, and `migrate` can repair an empty root.
34. **Sign-off.** The finished solution must display, in a persistent footer visible on every authenticated page, the date and time the solution was produced and the model or author that produced it. The same sign-off must appear as a header comment in `src/homelab_atlas/__init__.py`. Use the actual production time and your real identity; never invent either.

## Constraints

- **Languages and versions:** Python 3.12, Node.js 24, SQLite via the Python standard library `sqlite3`. Do not use an ORM.
- **Python dependencies (the scaffold is explicitly allowed):** `fastapi`, `pydantic`, `uvicorn`. Nothing else at runtime. Use `hashlib`, `hmac`, `secrets`, `sqlite3`, `json`, `pathlib`, `subprocess` only where this prompt allows it.
- **SPA dependencies (the scaffold is explicitly allowed):** `react`, `react-dom`, `react-router`, `@tanstack/react-query`, `@phosphor-icons/react`; dev dependencies `vite`, `typescript`, `@vitejs/plugin-react`, `@types/react`, `@types/react-dom`. No component library, no CSS framework, no chart library, no icon CDN.
- **Project tree:** the tree in Deliverable is mandatory; feature folders may contain additional files, but the named modules and their responsibilities must exist.
- **Runtime network:** the running app must make no outbound network calls. Setup may download the declared dependencies. Do not use CDNs, remote fonts, telemetry, or third-party APIs. The only HTTP traffic is the browser talking to `127.0.0.1:8742`.
- **No real infrastructure probes:** do not shell out to `ss`, `ip`, `arp-scan`, `ssh`, `ps`, or `systemctl`. The lab adapter is the only source of SSH listeners, sessions, collector scans, and agent inventory.
- **Time:** all computed times use `utc_now() + demo_clock_offset_s`. Store ISO-8601 UTC strings with `Z`. Ignore client-supplied `scannedAt` for presence; server receive time is authoritative.
- **IDs:** new IDs are 26-character ULIDs (Crockford base32, time-sortable), implemented in `core/ids.py` without a library. Seed rows may use readable slug IDs such as `dev-kamino`.
- **SQL safety:** every query is parameterized. No string interpolation of user input. `app.db` is opened with `check_same_thread=False` only where necessary and always closed per request or per worker iteration.
- **Wire format:** JSON responses use camelCase. Request bodies use camelCase. Errors use `application/problem+json` with `{type, title, status, code, detail, instance?}`. Stable codes: `unauthenticated`, `forbidden`, `field_invalid`, `not_found`, `conflict`, `rate_limited`, `library_offline`, `invalid_cursor`, `internal_error`.
- **Pagination:** device and audit lists accept `limit` (default 50, max 200) and an opaque base64url `cursor` carrying a version, kind, scope, and last sort key. A cursor from another query is `422 invalid_cursor`. Device default order is `last_seen DESC, id DESC`; audit default is `at DESC, id DESC`.
- **Tests:** an automated test suite is not required. The Done When checklist is the acceptance bar.

### Fixed application schema (`app.db`)

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE schema_migrations (
  version TEXT PRIMARY KEY,
  applied_at TEXT NOT NULL
);

CREATE TABLE devices (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'unknown'
    CHECK (kind IN ('phone','printer','laptop','server','vps','shelly','iot','other','unknown')),
  notes TEXT NOT NULL DEFAULT '',
  ignored INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'unknown'
    CHECK (state IN ('online','offline','unknown')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE interfaces (
  id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  mac TEXT,
  ip TEXT NOT NULL,
  network_type TEXT NOT NULL
    CHECK (network_type IN ('lan','wifi','cellular','ssh','public','loopback')),
  segment TEXT NOT NULL
    CHECK (segment IN ('home','vps','other')),
  source TEXT NOT NULL
    CHECK (source IN ('arp','icmp','agent','ssh','shelly','self','manual')),
  confidence REAL NOT NULL DEFAULT 1.0,
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  UNIQUE(device_id, ip, network_type)
);
CREATE INDEX idx_interfaces_mac ON interfaces(mac);
CREATE INDEX idx_interfaces_ip ON interfaces(ip);
CREATE INDEX idx_interfaces_last_seen ON interfaces(last_seen);

CREATE TABLE services (
  id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  local_host TEXT NOT NULL DEFAULT '127.0.0.1',
  local_port INTEGER NOT NULL,
  vps_port INTEGER,
  protocol TEXT NOT NULL DEFAULT 'tcp',
  health_path TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(device_id, name, local_port)
);

CREATE TABLE forwards (
  id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  direction TEXT NOT NULL DEFAULT 'remote'
    CHECK (direction IN ('remote','local')),
  bind_addr TEXT NOT NULL DEFAULT '127.0.0.1',
  bind_port INTEGER NOT NULL CHECK (bind_port BETWEEN 20000 AND 29999),
  target_host TEXT NOT NULL DEFAULT '127.0.0.1',
  target_port INTEGER NOT NULL CHECK (target_port BETWEEN 1 AND 65535),
  protocol TEXT NOT NULL DEFAULT 'tcp'
    CHECK (protocol IN ('tcp','http')),
  enabled INTEGER NOT NULL DEFAULT 1,
  desired_state TEXT NOT NULL DEFAULT 'up'
    CHECK (desired_state IN ('up','down')),
  last_verified_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(bind_addr, bind_port)
);
CREATE INDEX idx_forwards_device ON forwards(device_id);

CREATE TABLE ssh_sessions (
  id TEXT PRIMARY KEY,
  ssh_user TEXT NOT NULL,
  source_ip TEXT,
  pid INTEGER,
  started_at TEXT,
  last_seen TEXT NOT NULL,
  raw TEXT
);

CREATE TABLE listeners (
  bind_addr TEXT NOT NULL,
  port INTEGER NOT NULL,
  pid INTEGER,
  ssh_user TEXT,
  session_id TEXT REFERENCES ssh_sessions(id) ON DELETE SET NULL,
  observed_at TEXT NOT NULL,
  PRIMARY KEY(bind_addr, port)
);

CREATE TABLE collectors (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('collector','agent','self')),
  interval_s INTEGER NOT NULL DEFAULT 60,
  last_seen_at TEXT,
  last_error TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE device_credentials (
  id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('ssh_key','ingest_token')),
  identifier TEXT NOT NULL,
  secret_hash TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX idx_credentials_device ON device_credentials(device_id);

CREATE TABLE events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT,
  event_type TEXT NOT NULL,
  at TEXT NOT NULL,
  detail TEXT
);
CREATE INDEX idx_events_device ON events(device_id, at);

CREATE TABLE audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  entity TEXT NOT NULL,
  before TEXT,
  after TEXT
);
CREATE INDEX idx_audit_at ON audit(at);

CREATE TABLE settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
```

### Broker shape (`jobs.db`)

```text
exchanges(id TEXT PK, name TEXT UNIQUE, kind TEXT, created_at TEXT)
queues(id TEXT PK, name TEXT UNIQUE, max_attempts INTEGER, created_at TEXT)
bindings(id TEXT PK, exchange_id TEXT, queue_id TEXT, routing_key TEXT, created_at TEXT)
messages(id TEXT PK, exchange_id TEXT, routing_key TEXT, payload TEXT,
         headers TEXT, published_at TEXT, available_at TEXT,
         attempts INTEGER, state TEXT)          -- ready|leased|acked|dead
leases(id TEXT PK, message_id TEXT, queue_id TEXT, claim_token TEXT,
       leased_until TEXT, acked_at TEXT, requeued_at TEXT,
       dead_lettered_at TEXT, attempts INTEGER, created_at TEXT)
queue_offsets(queue_id TEXT PK, next_offset INTEGER NOT NULL)
commands(id TEXT PK, kind TEXT, endpoint TEXT, status TEXT,
         request_json TEXT, result_json TEXT, problem_json TEXT,
         created_at TEXT, updated_at TEXT)      -- queued|running|applied|failed
command_log(id TEXT PK, endpoint TEXT, idempotency_key TEXT,
            request_hash TEXT, response_json TEXT, created_at TEXT,
            UNIQUE(endpoint, idempotency_key))
runtime_events(id INTEGER PK AUTOINCREMENT, seat TEXT, event TEXT,
               at TEXT, detail TEXT)
```

### API contract

| Method | Path | Auth | Result |
|---|---|---|---|
| GET | `/api/v1/health` | none | `{status:"ok", version}` |
| POST | `/api/v1/auth/login` | none | sets session cookie; `{user, csrfToken}` |
| POST | `/api/v1/auth/logout` | session + CSRF | `204` |
| GET | `/api/v1/auth/me` | session | `{authenticated, user, csrfToken}` |
| GET | `/api/v1/status` | session | `{online, appVersion, libraryRoot, retrySeconds, demoClockOffsetSeconds, seats, queues, counts}` |
| GET | `/api/v1/devices` | session | `{items:[DeviceSummary], nextCursor}` |
| GET | `/api/v1/devices/{id}` | session | `{device, interfaces, services, forwards, events}` |
| PATCH | `/api/v1/devices/{id}` | session + CSRF | `202 {commandId}`; body `{name?, ignored?}` |
| POST | `/api/v1/devices/{targetId}/merge` | session + CSRF | `202 {commandId}`; body `{sourceId}` |
| POST | `/api/v1/devices/{sourceId}/split` | session + CSRF | `202 {commandId}`; body `{interfaceId, name, kind?}` |
| GET | `/api/v1/forwards` | session | `{items:[ForwardView], unknownListeners:[ListenerView]}` |
| GET | `/api/v1/forwards/{id}` | session | `{forward, listeners, snippet, termius}` |
| POST | `/api/v1/forwards/dry-run` | session + CSRF | `200 DryRun` or `409 conflict` |
| POST | `/api/v1/forwards` | session + CSRF | `202 {commandId}` |
| POST | `/api/v1/forwards/{id}/verify` | session + CSRF | `202 {commandId}` |
| POST | `/api/v1/forwards/{id}/disable` | session + CSRF | `202 {commandId}` |
| DELETE | `/api/v1/forwards/{id}` | session + CSRF | `202 {commandId}` |
| GET | `/api/v1/collectors` | session | `{items:[CollectorView], banner}` |
| GET | `/api/v1/audit` | session | `{items:[AuditEntry], nextCursor}` |
| GET | `/api/v1/commands/{id}` | session | `Command` |
| POST | `/api/v1/ingest/scan` | device token | `202 {commandId}` |
| POST | `/api/v1/ingest/agent` | device token | `202 {commandId}` |
| POST | `/api/v1/lab/scan` | session + CSRF | `202 {commandId}` |
| POST | `/api/v1/lab/agent` | session + CSRF | `202 {commandId}` |
| POST | `/api/v1/lab/listener` | session + CSRF | `202 {commandId}` |
| POST | `/api/v1/lab/clock` | session + CSRF | `202 {commandId}` |
| GET | `/api/v1/lab/state` | session | `{clockOffsetSeconds, counts, queues, lastCommand}` |

`DeviceSummary` fields: `id, name, kind, state, ignored, segment, lastSeen, intermittent, needsReview, interfaces[], forwardCount, serviceCount`. Interface fields: `id, type, ip, mac, segment, source, confidence, lastSeen`. `ForwardView` fields: `id, deviceId, deviceName, direction, bindAddr, bindPort, targetHost, targetPort, protocol, enabled, desiredState, status, listener, snippet, termius, updatedAt`. `Command` fields: `id, status, result, problem, createdAt, updatedAt`.

### Design tokens and page shape

```css
--bg: #f7f8fa;        --surface: #ffffff;     --text: #17202a;
--muted: #667085;     --line: #e4e7ec;        --accent: #2563eb;
--online: #16a34a;    --offline: #98a2b3;     --warn: #d97706;
--danger: #dc2626;    --radius: 12px;         --shadow: 0 1px 2px rgba(16,24,40,.06);
```

Use a system font stack; monospace for IPs and MACs. Dashboard header: “Devices — every device, one list”, four summary cards, search, filter chips, then the table. Device detail: breadcrumb, device header with state chip, then Interfaces, Services, Forwards, Activity. Forwards: header with New forward, declaration table, Unknown listeners section. Collectors: status cards and banner. Audit: filter bar and expandable diff rows. Login: centered card. Lab: a small control panel with explanatory copy.

## Sample Data / Inputs

### Core seed rows

Seed these 16 devices, then generate the remaining 104 deterministically. `lastSeen` is relative to seed time. Interface format is `type/ip/mac/segment/source/lastSeen`; `-` means null MAC.

| id | name | kind | state | interfaces | notes |
|---|---|---|---|---|---|
| `dev-hub` | hub | vps | online | `public/203.0.113.10/-/vps/self/5s; loopback/127.0.0.1/-/vps/self/5s` | Public VPS; hosts the hub |
| `dev-kamino` | kamino | server | online | `lan/192.168.1.10/3c:7c:3f:8a:11:02/home/arp/8s; ssh/127.0.0.1/-/vps/ssh/18s` | Home server; runs the collector |
| `dev-nas` | nas | server | online | `lan/192.168.1.20/00:11:32:6a:0c:41/home/arp/35s` | TrueNAS |
| `dev-macbook` | MacBook Pro 14 | laptop | online | `wifi/192.168.1.31/6e:2a:7d:44:10:9c/home/arp/22s; ssh/127.0.0.1/-/vps/ssh/31s` | Agent tunnel |
| `dev-iphone` | iPhone 15 Pro | phone | online | `wifi/192.168.1.23/9a:1f:3c:22:8b:01/home/arp/12s; cellular/100.64.12.8/-/other/ssh/41s` | Termius over 4G; intermittent |
| `dev-pixel` | Pixel 8 | phone | offline | `wifi/192.168.1.24/5a:11:22:33:44:55/home/arp/7200s` | |
| `dev-printer` | HP LaserJet M404 | printer | online | `lan/192.168.1.44/3c:52:82:1d:77:be/home/arp/148s` | Scan-only |
| `dev-shelly-sala` | Shelly — Sala | shelly | online | `wifi/192.168.1.61/84:cc:a8:3f:10:21/home/shelly/61s` | Gen2 · SNSW-001X16EU · fw 1.2.0 |
| `dev-shelly-quarto` | Shelly — Quarto | shelly | online | `wifi/192.168.1.62/84:cc:a8:3f:10:22/home/shelly/64s` | Gen2 · SNSW-001X16EU · fw 1.2.0 |
| `dev-shelly-cozinha` | Shelly — Cozinha | shelly | online | `wifi/192.168.1.63/84:cc:a8:3f:10:23/home/shelly/58s` | Gen2 · SNSW-001X16EU · fw 1.2.0 |
| `dev-shelly-escritorio` | Shelly — Escritório | shelly | offline | `wifi/192.168.1.64/84:cc:a8:3f:10:24/home/shelly/7240s` | Gen2 · SNSW-001X16EU · fw 1.2.0 |
| `dev-backup` | backup | vps | offline | `public/198.51.100.22/-/vps/agent/259200s` | Off-site VPS; agent silent |
| `dev-work-laptop` | work-laptop | laptop | offline | `wifi/192.168.1.35/2e:33:44:55:66:77/home/arp/5400s` | |
| `dev-pi` | raspberry-pi | server | online | `lan/192.168.1.50/b8:27:eb:12:34:56/home/arp/95s` | DNS |
| `dev-tv` | smart-tv | iot | online | `wifi/192.168.1.70/f0:18:98:aa:bb:cc/home/arp/120s` | |
| `dev-unknown` | 192.168.1.77 | unknown | offline | `lan/192.168.1.77/aa:bb:cc:dd:ee:01/home/arp/7200s` | Unclaimed; vendor lookup pending |

Generate `n = 1..104` as `dev-node-001` … `dev-node-104`, name `atlas-node-001` … `atlas-node-104`, kind `["server","laptop","phone","iot","printer"][(n-1) % 5]`, state `online` when `n % 3 != 0` otherwise `offline`, one interface `lan/192.168.1.(99+n)/02:00:00:00:00:<hex(n)>/home/arp/<seconds>`. Use `lastSeen = 10 + (n * 37 % 7200)` for online rows and `400 + (n * 37 % 7200)` for offline rows. Notes: `Synthetic lab asset`.

### Services

| id | device | name | local | vps port | protocol | health path |
|---|---|---|---|---|---|---|
| `svc-hub-app` | `dev-hub` | inventory | `127.0.0.1:8742` | — | http | `/api/v1/health` |
| `svc-hub-sshd` | `dev-hub` | sshd | `0.0.0.0:22` | — | tcp | — |
| `svc-kamino-collector` | `dev-kamino` | collector | `127.0.0.1:9100` | 20001 | http | `/scan` |
| `svc-kamino-ssh` | `dev-kamino` | ssh | `0.0.0.0:22` | — | tcp | — |
| `svc-nas-ui` | `dev-nas` | web ui | `127.0.0.1:5000` | 20004 | http | `/` |
| `svc-macbook-agent` | `dev-macbook` | agent | `127.0.0.1:9200` | 20003 | http | `/inventory` |
| `svc-iphone-ssh` | `dev-iphone` | SSH (Termius) | `127.0.0.1:22` | 20002 | tcp | — |
| `svc-backup-agent` | `dev-backup` | agent | `127.0.0.1:9200` | 20005 | http | `/inventory` |
| `svc-pi-dns` | `dev-pi` | DNS | `127.0.0.1:53` | — | tcp | — |
| `svc-printer-web` | `dev-printer` | web | `127.0.0.1:80` | — | http | `/` |

### Forwards, listeners, sessions, collectors

Seed forwards: `fwd-kamino-collector` (`dev-kamino`, 20001 → `127.0.0.1:9100`, up, verified 5s ago), `fwd-iphone-ssh` (`dev-iphone`, 20002 → `127.0.0.1:22`, up, verified 12s ago), `fwd-macbook-agent` (`dev-macbook`, 20003 → `127.0.0.1:9200`, up, verified 15m ago), `fwd-nas-ui` (`dev-nas`, 20004 → `127.0.0.1:5000`, up, verified 35s ago), `fwd-backup-agent` (`dev-backup`, 20005 → `127.0.0.1:9200`, up, verified 3d ago), `fwd-pi-dns` (`dev-pi`, 20006 → `127.0.0.1:53`, down), `fwd-printer-web` (`dev-printer`, 20007 → `127.0.0.1:80`, up, created 30s ago, never verified).

Seed listeners: `127.0.0.1:20001` (sessions `sess-home`, user `pedro`, pid 4211, observed 5s ago), `127.0.0.1:20002` (`sess-phone`, `pedro`, pid 5120, 12s), `127.0.0.1:20004` (`sess-nas`, `pedro`, pid 3333, 35s), `127.0.0.1:20050` (`sess-adhoc`, `guest`, pid 7777, 3s). Seed sessions `sess-home` (source `192.168.1.10`), `sess-phone` (`100.64.12.8`), `sess-nas` (`192.168.1.20`), `sess-adhoc` (`203.0.113.77`). Seed collectors: `home` (collector, 60s, seen 20s ago), `vps-self` (self, 60s, seen 5s ago), `macbook-agent` (agent, 60s, seen 240s ago). Settings: `online_threshold_s=300`, `scan_interval_s=60`, `history_days=30`, `demo_clock_offset_s=0`, `vps_host=vps.local`, `ssh_user=pedro`, `admin_user=admin`. Seed one `seed` audit row and a few events: iPhone online 2h ago, Shelly Escritório offline 2h ago, backup offline 3d ago, Pixel offline 2h ago.

### Sample ingest payloads

Home scan:

```json
{
  "collectorId": "home",
  "subnet": "192.168.1.0/24",
  "hosts": [
    {"ip":"192.168.1.10","mac":"3c:7c:3f:8a:11:02","vendor":"ASUSTek","sources":["arp","icmp"]},
    {"ip":"192.168.1.78","mac":"aa:bb:cc:dd:ee:ff","vendor":"Acme Displays","sources":["arp"]},
    {"ip":"192.168.1.65","mac":"84:cc:a8:3f:10:25","vendor":"Shelly","sources":["arp","shelly"],
     "shelly":{"gen":2,"model":"SNSW-001X16EU","fw":"1.2.0"}}
  ]
}
```

Agent heartbeat:

```json
{
  "hostname": "macbook-pro",
  "os": "macOS 15.2",
  "uptimeSeconds": 98234,
  "interfaces": [
    {"name":"en0","ip":"192.168.1.31","mac":"6e:2a:7d:44:10:9c","networkType":"wifi","segment":"home"},
    {"name":"utun3","ip":"127.0.0.1","mac":null,"networkType":"ssh","segment":"vps"}
  ],
  "services": [
    {"name":"agent","localHost":"127.0.0.1","localPort":9200,"protocol":"http","healthPath":"/inventory"}
  ]
}
```

Listener attach/detach:

```json
{"action":"attach","bindAddr":"127.0.0.1","port":20010,"sshUser":"pedro","sessionId":"sess-lab","sourceIp":"192.168.1.40","pid":9001}
{"action":"detach","bindAddr":"127.0.0.1","port":20010}
```

Clock and dry-run:

```json
{"advanceSeconds":600}
```

```json
{
  "deviceId": "dev-kamino",
  "direction": "remote",
  "bindAddr": "127.0.0.1",
  "bindPort": 20010,
  "targetHost": "127.0.0.1",
  "targetPort": 8080,
  "protocol": "tcp",
  "enabled": true
}
```

The dry-run for 20010 must return no collision, a `+ add remote forward 127.0.0.1:20010 -> 127.0.0.1:8080` diff line, and the snippet below. A dry-run for 20001 must return `409 conflict`.

```text
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -R 127.0.0.1:20010:127.0.0.1:8080 pedro@vps.local
```

Termius: `{host:"vps.local", port:22, remoteForward:"20010 → 127.0.0.1:8080"}`.

Expected scan result: `dev-kamino` refreshes; a new unknown device `Acme Displays` appears at `192.168.1.78` with `needsReview`; a new Shelly device `Shelly · SNSW-001X16EU` appears at `192.168.1.65`; collector `home` refreshes. Repeating the scan creates no duplicates. Advancing the clock by 600 seconds flips stale devices offline, writes transition events, and makes the home collector banner appear; a subsequent scan brings updated devices back online.

## Deliverable

```text
homelab-atlas/
├── Makefile
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .gitignore
├── src/
│   ├── homelab_atlas/
│   │   ├── __init__.py
│   │   ├── __main__.py
│   │   ├── cli.py
│   │   ├── settings.py
│   │   ├── supervisor.py
│   │   ├── doctor.py
│   │   ├── log.py
│   │   ├── api/
│   │   │   ├── app.py
│   │   │   ├── server.py
│   │   │   ├── auth.py
│   │   │   ├── problems.py
│   │   │   ├── schemas.py
│   │   │   ├── reads.py
│   │   │   ├── commands.py
│   │   │   ├── lab.py
│   │   │   └── spa.py
│   │   ├── core/
│   │   │   ├── ids.py
│   │   │   ├── time.py
│   │   │   ├── identity.py
│   │   │   ├── presence.py
│   │   │   └── forwards.py
│   │   ├── store/
│   │   │   ├── db.py
│   │   │   ├── migrations.py
│   │   │   ├── paths.py
│   │   │   ├── lock.py
│   │   │   └── repository.py
│   │   ├── broker/
│   │   │   ├── topology.py
│   │   │   ├── publish.py
│   │   │   ├── claim.py
│   │   │   ├── worker.py
│   │   │   └── command_log.py
│   │   ├── pipeline/
│   │   │   ├── scan.py
│   │   │   ├── agent.py
│   │   │   ├── commands.py
│   │   │   └── verify.py
│   │   ├── workers/
│   │   │   ├── seat.py
│   │   │   ├── ingest.py
│   │   │   └── apply.py
│   │   └── migrations/
│   │       ├── app/0001_initial.sql
│   │       └── jobs/0001_initial.sql
│   └── web/
│       ├── package.json
│       ├── vite.config.ts
│       ├── tsconfig.json
│       ├── index.html
│       └── src/
│           ├── app/{main.tsx,router.tsx,Shell.tsx,ProtectedRoute.tsx}
│           ├── features/{devices,forwards,collectors,audit,lab,auth}/...
│           ├── lib/data/{contracts.ts,client.ts,models.ts}
│           ├── lib/query/{client.ts,keys.ts}
│           └── styles/{tokens.css,global.css}
└── .data/          # runtime, gitignored
```

Run:

```sh
make setup
make demo
# open http://127.0.0.1:8742
# login: admin / atlas-demo
```

Restart without reseeding:

```sh
make serve
```

Reset the demo:

```sh
make reset && make demo
```

Container:

```sh
docker compose up --build
```

## Done When

- [ ] `make setup && make demo` starts the app, prints the URL and credentials, and `admin` / `atlas-demo` logs in; a wrong password shows an inline problem rather than crashing.
- [ ] The dashboard shows 120 seeded devices with online/offline/unknown/active-forward counts; search for `kamino` returns one row; segment/kind/state filters and all three sorts work.
- [ ] At 390 px wide the dashboard is a usable card list; the detail, forwards, collectors, audit, and lab pages remain navigable.
- [ ] `dev-kamino` detail shows two interfaces, the collector service, the active 20001 forward, and an event timeline.
- [ ] Lab “Run home scan” creates the `Acme Displays` unknown device and the new Shelly, updates `dev-kamino`, refreshes the home collector, and reaches `applied`; running it again creates no duplicates.
- [ ] Merging the Acme device into another device moves its interface, deletes the source, writes an audit row, and later scans resolve the MAC to the surviving device.
- [ ] Splitting an interface creates a new device and writes an audit row.
- [ ] Dry-run for 20010 returns the diff, snippet, Termius fields, and no write; dry-run for 20001 returns a collision.
- [ ] Creating 20010 yields `pending`; attaching listener 20010 yields `active` with its session; detaching yields `unverified`; disabling while attached yields `still_listening`; detaching then deleting removes the declaration.
- [ ] The unknown listener on 20050 appears under Unknown listeners with its session and user, and “Create definition” opens a prefilled modal.
- [ ] Advancing the clock 600s flips stale devices offline and writes events, and the home collector banner appears; a scan brings the updated devices back.
- [ ] Audit shows create, merge, split, disable, and delete rows with before/after JSON and working filters.
- [ ] `curl http://127.0.0.1:8742/api/v1/devices` without a session returns a 401 `application/problem+json`; `/api/v1/health` returns 200.
- [ ] Ingest with `X-Device-Token: home-demo-token` returns 202 and applies; an invalid token returns 401.
- [ ] `make serve` after a stop preserves devices, forwards, listeners, and audit with no duplicates; deleting `jobs.db` while stopped and restarting loses only queued commands.
- [ ] `docker compose up --build` serves the same app on `127.0.0.1:8742` and persists `/data` across recreation.
- [ ] Every page has loading, empty, and error states; dialogs trap focus and close with Escape; no unhandled promise rejections appear in the browser console.
- [ ] The source uses only the declared dependencies, makes no runtime external network calls, and matches the required project tree.

## Stretch Goals (optional)

- Add a bundled offline OUI CSV and use it for unknown-device vendor names without any network lookup.
- Implement real `ip` / `ss` probe adapters behind the same interface, disabled by default, while keeping the lab adapter deterministic.
- Replace 15-second polling with Server-Sent Events for presence and command updates, without weakening the command/lease model.
