# Homelab Atlas

Local-first homelab inventory, presence, and SSH forward hub. One loopback origin serves a
FastAPI + SQLite API and a React SPA. The app treats every observation as production data even
though a deterministic lab adapter is the only source of scans, listeners, sessions, and agent
inventory.

- **Produced:** 2026-12-13T21:24:40Z (2026-12-13 21:24 UTC)
- **Author / model:** DeepSeek V4.1 Flash 1017
- **Stack:** Python 3.12, FastAPI, SQLite (`sqlite3`, no ORM), React + Vite + TypeScript

## Quickstart

```sh
make setup
make demo
# open http://127.0.0.1:8742
# login: admin / atlas-demo
```

The demo runs migrations, seeds only when the library is empty, builds the SPA, prints the URL
and credentials, and starts the supervisor. Stop it with Ctrl-C.

```sh
make serve       # start again without reseeding
make reset       # delete runtime data (must be stopped)
make demo        # migrate + seed + build + serve
make web-build   # production SPA build
make typecheck   # TypeScript
make doctor      # library, migrations, integrity, port, SPA, seat health
```

Direct CLI:

```sh
HUB_ADMIN_PASSWORD=atlas-demo HUB_SESSION_SECRET=... \
  .venv/bin/homelab-atlas --library-root .data migrate
.venv/bin/homelab-atlas --library-root .data seed
.venv/bin/homelab-atlas --library-root .data serve
.venv/bin/homelab-atlas --library-root .data --port 8742 doctor
```

Settings are layered **CLI flag → `HUB_*` environment variable → default**:

| Flag | Env | Default |
|---|---|---|
| `--library-root` | `HUB_LIBRARY_ROOT` | `~/.homelab-atlas` |
| `--host` | `HUB_HOST` | `127.0.0.1` |
| `--port` | `HUB_PORT` | `8742` |
| `--web-dist` | `HUB_WEB_DIST` | `src/web/dist` |
| — | `HUB_ADMIN_PASSWORD` | required to serve |
| — | `HUB_SESSION_SECRET` | required to serve |
| — | `HUB_VPS_HOST` | `vps.local` |
| — | `HUB_SSH_USER` | `pedro` |

`serve` refuses non-loopback binds and refuses to start without the admin password and session
secret.

## Container

```sh
docker compose up --build
# same app on http://127.0.0.1:8742
```

The multi-stage image builds the SPA with Node 24, installs the Python service, runs as the
non-root `atlas` user, has a healthcheck, mounts the `atlas-data` volume at `/data`, and runs
migrate + seed + serve. Devices, forwards, listeners, and audit survive container recreation.
Inside the container the service binds `0.0.0.0` (the only way a published port can reach it);
Compose publishes that port on `127.0.0.1` only, so there is still no public listener.

## Architecture

- **Single origin, loopback only.** API routes mount under `/api/v1` before the SPA. Client routes
  fall back to `index.html`; missing `/assets/*` and unknown `/api/*` are JSON
  `application/problem+json` 404s.
- **Single writer.** The API opens `app.db` read-only. The `atlas-apply` seat is the only writer.
  `atlas-ingest` reads `app.db` read-only and publishes normalized apply work. `migrate`, `seed`,
  and `reset` are the documented offline exceptions. The API writes commands to `jobs.db`.
- **Durable broker.** `jobs.db` holds exchanges, queues, bindings, per-queue message copies,
  fenced leases with claim tokens, durable offsets, a command log, and runtime seat events.
  Required queues: `atlas.ingest.scan`, `atlas.ingest.agent`, `atlas.ingest.apply`,
  `atlas.forward.verify`, `atlas.command.apply`, and `atlas.dlq`. Leases renew at half their
  duration; exhausted messages take one hop to the DLQ.
- **Seats.** `serve` acquires an exclusive `.lock`, starts the API and seats `atlas-ingest` and
  `atlas-apply`, restarts crashes with capped backoff, and reports seat state in
  `/api/v1/status`. Shutdown is graceful.
- **Presence.** The apply seat recomputes every 15 seconds and immediately after a touching
  ingest. Newest interface `last_seen` within 300 seconds means online; no interfaces means
  unknown. Exactly one event row is written per online/offline transition.
- **Forwards.** Status is derived from read-back: `active` only when a listener is observed at
  the bind address/port; `pending` for a never-observed declaration younger than 120 seconds;
  `unverified` after an earlier observation disappears or after 120 seconds; `still_listening`
  when a disabled/deleted declaration still has a listener; `down` otherwise.
- **Auth.** scrypt password verification, signed `HttpOnly; SameSite=Strict; Path=/` session
  cookie (12 hours), per-session CSRF token required in `X-CSRF-Token` for mutations, five failed
  logins per minute per client, and SHA-256-only ingest token storage.

Demo ingest tokens (plaintext, only hashes are stored):

- home collector: `X-Device-Token: home-demo-token`
- MacBook agent: `X-Device-Token: agent-demo-token`

Seeded admin: `admin` / `atlas-demo`.

## API surface

`GET /api/v1/health` and `POST /api/v1/auth/login` are public. Every other API route requires a
session, except `/api/v1/ingest/scan` and `/api/v1/ingest/agent`, which require
`X-Device-Token`. See the challenge contract for the full list. Errors use
`application/problem+json` with `{type, title, status, code, detail, instance?}` and stable codes
including `unauthenticated`, `field_invalid`, `not_found`, `conflict`, `rate_limited`,
`library_offline`, and `invalid_cursor`.

## Demo walkthrough

1. **Lab → Run home scan.** An Acme Displays unknown device appears at `192.168.1.78`, a new
   Shelly appears at `192.168.1.65`, `kamino` refreshes, and the home collector becomes healthy.
   Running it again creates no duplicates.
2. **Merge** the Acme device into another device on its detail page. Interfaces move, the source
   is deleted, audit records before/after, and later scans resolve its MAC to the survivor.
3. **Forwards → New forward.** Enter `20010 → 127.0.0.1:8080`; the dry-run shows the exact diff,
   SSH snippet, and Termius fields with no write. Port `20001` returns a 409 collision.
4. Create the forward: it is `pending`. Attach listener `20010` in Lab: it becomes `active`.
   Detach: `unverified`. Disable while attached: `still_listening`. Detach and delete: the
   declaration is removed.
5. The undeclared listener on `20050` appears under **Unknown listeners**; “Create definition”
   opens the modal prefilled with that port.
6. Advance the demo clock by 10 minutes: stale devices flip offline with transition events, the
   home-collector banner appears, and a scan brings updated devices back.
7. **Audit** shows create/merge/split/disable/delete rows with expandable before/after JSON.

## Layout

```
src/homelab_atlas/    CLI, settings, supervisor, API, core rules, broker, pipelines, seats, SQL
src/web/              React Router + TanStack Query + Phosphor icons + CSS Modules
.data/                runtime library root (gitignored)
```

## Recovery

- Restart with `make serve`: devices, interfaces, services, forwards, listeners, events, and audit
  persist with no duplicate devices.
- Deleting `jobs.db` while stopped loses only queued commands; `serve` recreates and migrates it.
- A missing/corrupt `app.db` makes API reads return `503 library_offline`; `homelab-atlas migrate`
  repairs an empty library root.
- Every computed time is `utc_now() + demo_clock_offset_s`; stored strings are ISO-8601 UTC ending
  in `Z`.
