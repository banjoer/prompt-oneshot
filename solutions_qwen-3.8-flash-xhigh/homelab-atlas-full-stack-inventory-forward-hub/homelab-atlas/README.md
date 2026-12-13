# Homelab Atlas

A local-first homelab inventory, presence and SSH-forward hub: FastAPI + SQLite on the
server, React + Vite in the browser, one loopback origin, and a durable SQLite broker
between the API and two worker seats.

**Produced:** 2026-12-13T20:22:51Z · **Author:** DeepSeek V4.1 Flash 1017

## Run

```sh
make setup
make demo
# open http://127.0.0.1:8742
# login: admin / atlas-demo
```

`make demo` runs migrations, seeds only when the library is empty, builds the SPA, prints
the URL and demo credentials, then starts the supervisor. It is safe to run twice.

```sh
make serve        # start without reseeding
make reset        # delete .data/ entirely
make web-build
make typecheck
make doctor
docker compose up --build
```

The runtime library lives in `.data/` for the Makefile (default `~/.homelab-atlas` for the
CLI). `app.db` is `0600`; `jobs.db` is disposable while stopped.

## Settings

Layering is **CLI flag → `HUB_*` environment variable → default**.

| Flag | Env | Default |
|---|---|---|
| `--library-root` | `HUB_LIBRARY_ROOT` | `~/.homelab-atlas` |
| `--host` | `HUB_HOST` | `127.0.0.1` |
| `--port` | `HUB_PORT` | `8742` |
| `--web-dist` | `HUB_WEB_DIST` | `src/web/dist` |
| — | `HUB_ADMIN_PASSWORD` | required by `serve` |
| — | `HUB_SESSION_SECRET` | required by `serve` |
| — | `HUB_VPS_HOST` | `vps.local` |
| — | `HUB_SSH_USER` | `pedro` |

`serve` refuses to start without the admin password and session secret. The API binds
loopback only. The container image opts into a single `0.0.0.0` bind with
`HUB_CONTAINER=1`; compose still publishes it only on `127.0.0.1:8742`.

## Architecture

- **API process** opens `app.db` read-only for every request. It writes commands and
  broker messages to `jobs.db`.
- **`atlas-ingest` seat** claims `atlas.ingest.scan` / `atlas.ingest.agent`, reads
  `app.db` read-only, normalizes observations, and publishes `atlas.ingest.apply`.
- **`atlas-apply` seat** is the only writer of `app.db`. It applies identity resolution,
  commands, forward verification and presence (every 15 s and immediately after ingest).
- **Supervisor** holds an exclusive `flock` on `.lock`, starts the API and both seats,
  restarts crashes with capped backoff, and reports seat state in `/api/v1/status`.
- **Broker** has exchanges, queues, bindings, offset-assigned messages, fenced leases,
  idempotency records and a dead-letter hop to `atlas.dlq`.
- **Mutations** enqueue a command, return `202 {commandId}`, and the UI polls
  `/api/v1/commands/{id}` until `applied` or `failed`, then refetches.

Demo identities:

| Token | Credential owner |
|---|---|
| `home-demo-token` | collector `home` |
| `agent-demo-token` | device `dev-macbook` |

Only SHA-256 hashes of those tokens live in `device_credentials`.

## Lab mode

`/lab` runs canned scans and heartbeats, attaches/detaches loopback listeners, and moves
the demo clock by 10 minutes, 1 hour or back to zero. Every lab action is a command that
goes through the same identity, presence and forward read-back logic as a production
observation.

## Repository layout

```
src/homelab_atlas/   FastAPI app, supervisor, core logic, broker, pipeline, seats
src/web/             React 19 + Vite + TypeScript SPA (CSS Modules, TanStack Query)
src/homelab_atlas/migrations/  app.db and jobs.db SQL migrations
Dockerfile           multi-stage SPA build + non-root Python runtime + healthcheck
docker-compose.yml   loopback publish, /data volume, migrate + seed + serve
```

No runtime external network calls, no CDNs, fonts, images or UI kits.
