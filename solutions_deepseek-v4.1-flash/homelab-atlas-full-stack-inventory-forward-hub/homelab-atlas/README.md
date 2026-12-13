# Homelab Atlas

A local-first homelab inventory, presence and SSH-forward hub: FastAPI + SQLite on
the server, a React SPA on the same loopback origin.

**Produced 2026-12-13 20:23 UTC by DeepSeek V4.1 Flash (opencode).**

## Quick start

```sh
make setup     # Python venv + package, SPA dependencies
make demo      # migrate, seed if empty, build SPA, run supervisor
# open http://127.0.0.1:8742
# login: admin / atlas-demo
```

`make demo` is safe to run twice: migrations are idempotent and the seeder only
runs when the database has no devices. `make serve` starts again without
reseeding. `make reset` deletes runtime data (`.data`), after which `make demo`
recreates the demo.

```sh
make serve       # migrate + serve, no reseed
make reset       # delete .data
make web-build   # build the SPA only
make typecheck   # TypeScript type check
make doctor      # library, migrations, integrity, port, SPA, seats
```

Demo credentials are printed by `make demo`; the application itself never logs
passwords, cookies, CSRF tokens or device tokens.

## Environment

Settings are layered: CLI flag > `HUB_*` environment variable > default.

| Setting | Env | Default |
|---|---|---|
| library root | `HUB_LIBRARY_ROOT` | `~/.homelab-atlas` |
| bind host | `HUB_HOST` | `127.0.0.1` |
| port | `HUB_PORT` | `8742` |
| SPA build | `HUB_WEB_DIST` | `src/web/dist` |
| admin password | `HUB_ADMIN_PASSWORD` | required to serve |
| session secret | `HUB_SESSION_SECRET` | required to serve |
| VPS host | `HUB_VPS_HOST` | `vps.local` |
| SSH user | `HUB_SSH_USER` | `pedro` |

`serve` refuses to start when the password or session secret is missing, and
refuses any non-loopback bind.

## CLI

```text
homelab-atlas migrate   # apply app + jobs migrations (offline exception)
homelab-atlas seed      # seed only when the database is empty
homelab-atlas serve     # lock the root, run API + atlas-ingest + atlas-apply
homelab-atlas doctor    # diagnose the installation
```

## Architecture

```text
browser ──► API (read-only app.db) ──► jobs.db broker ──► atlas-ingest (read-only app.db)
                                                        └─► atlas-apply (only app.db writer)
```

* `app.db` holds devices, interfaces, services, forwards, sessions, listeners,
  collectors, credentials, events, audit and settings.
* The API opens `app.db` with `mode=ro`; the ingest seat also only reads it.
  `atlas-apply` is the sole writer (migrations/seed/reset are documented offline
  exceptions). The API writes commands to `jobs.db`.
* `jobs.db` is a real broker: exchanges, queues, bindings, one materialized
  message per bound queue, durable per-queue offsets, fenced leases with renewal,
  ack/requeue/reject, dead-lettering to `atlas.dlq`, a command log and idempotent
  replay.
* Every UI mutation enqueues a command, returns `202 {commandId}`, and the client
  polls `/api/v1/commands/{id}` until `applied` or `failed`, then refetches.

The supervisor acquires an exclusive `.lock`, starts the API and the two named
seats as subprocesses, restarts crashed seats with capped backoff and publishes
seat state in `/api/v1/status`. A second `serve` against the same root exits with
a clear message.

### Presence and forwards are never optimistic

Presence is computed from observed interface `last_seen` values against
`demo_now()`. A forward is `active` only when a listener exists at its bind
address and port. Creating a forward yields `pending`; an observed listener
makes it `active`; a vanished listener makes it `unverified`; disabling while
attached reports `still_listening`; deleting while attached keeps the disabled
row and tells you to disconnect the session. Failed or absent observations stay
visible.

All computed times use `utc_now() + demo_clock_offset_s`; client `scannedAt` is
ignored. Timestamps are stored as UTC ISO-8601 strings ending in `Z`.

## Demo walkthrough

1. Log in at `/login`; the session survives refresh.
2. Dashboard: 120 seeded assets, summary counts, search (`kamino` → one row),
   state/segment/kind filters and three sorts. Below 760 px it becomes cards.
3. Device `dev-kamino`: two interfaces, collector service, the 20001 forward and
   its activity timeline. Rename, ignore, merge and split are asynchronous
   commands with audit rows.
4. Lab → **Run home scan**: `Acme Displays` appears as an unknown device,
   `Shelly · SNSW-001X16EU` appears as a Shelly, `dev-kamino` refreshes and the
   home collector becomes healthy. Run it again: no duplicates.
5. Forwards → **New forward**: dry-run `20010 → 127.0.0.1:8080` shows the diff,
   `ssh -R` snippet and Termius fields. Dry-run 20001 returns a collision.
   Confirming creates a `pending` row; the Lab listener attach makes it
   `active`, detach makes it `unverified`.
6. Lab → **+10 minutes**: stale devices flip offline with exactly one event per
   transition and the home collector banner appears. Reset the clock and run a
   scan to bring observations back.
7. Audit shows seed/create/merge/split/disable/delete rows with expandable
   before/after JSON.

## API

All routes live under `/api/v1`, return camelCase JSON and use
`application/problem+json` for errors (`unauthenticated`, `forbidden`,
`field_invalid`, `not_found`, `conflict`, `rate_limited`, `library_offline`,
`invalid_cursor`, `internal_error`). `/api/v1/health` is the only unauthenticated
route besides login and machine ingest. See `api/reads.py`, `api/commands.py`,
`api/lab.py` and `api/auth.py` for the full contract.

Session auth uses a signed `HttpOnly`, `SameSite=Strict`, `Path=/` cookie with a
12-hour expiry, a per-process scrypt password hash, constant-time comparisons,
CSRF headers on mutations and a five-failures-per-minute login limit. Ingest
tokens are SHA-256 hashed at rest; the demo tokens are `home-demo-token` and
`agent-demo-token`.

## Docker

```sh
docker compose up --build
```

The multi-stage image builds the SPA, runs the Python service as the non-root
`atlas` user, publishes only `127.0.0.1:8742:8742` and persists `/data` in the
`atlas-data` volume across recreation. The container command runs migrate, seed
and serve. Inside the container the process listens on `0.0.0.0` (required for
Docker port forwarding) with `HUB_ALLOW_ANY_BIND=1`; the host mapping is
loopback-only, so there is still no public listener. On the host, `serve`
refuses any non-loopback bind unless that explicit opt-in is present.

## Notes

* `jobs.db` is disposable: deleting it while stopped loses only queued commands.
* A missing or corrupt `app.db` returns `503 library_offline` (not a crash);
  `homelab-atlas migrate` repairs an empty library root.
* The lab adapter is the only source of listeners, scans, sessions and agent
  inventory; no `ss`/`ip`/`ssh`/`ps` probing is performed.
* The seeded generator has explicit states, but the presence engine recomputes
  from seeded `last_seen` values on boot, so the honest computed state can differ
  from the generator's hint. That is intentional: observations win.
