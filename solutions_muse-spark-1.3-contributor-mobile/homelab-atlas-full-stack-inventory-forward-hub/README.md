# Homelab Atlas

A local-first operations console for a small homelab: inventory, presence, and SSH remote
forward reachability. FastAPI + SQLite on the server, React + TypeScript in the browser, one
loopback origin.

> Produced 2026-12-13 21:15 UTC by **DeepSeek V4.1 Flash 1017**.

## Quick start

```sh
make setup
make demo
# open http://127.0.0.1:8742
# login: admin / atlas-demo
```

`make demo` applies migrations, seeds only when the library is empty, builds the SPA, and starts
the supervisor. It is safe to run again: the seed is skipped if devices already exist.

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

## What is inside

- **One loopback origin.** API routes live under `/api/v1`; the built SPA is mounted last with
  history fallback. Missing assets and unknown `/api/*` paths stay JSON `404` problems.
- **Single writer.** The API opens `app.db` read-only. Commands go to the durable broker in
  `jobs.db`; the `atlas-apply` seat is the only process that writes `app.db`. `atlas-ingest`
  reads `app.db` read-only, resolves identities, and publishes normalized work.
- **Real broker.** Exchanges, queues, bindings, messages, fenced leases, durable per-queue
  offsets, dead-lettering to `atlas.dlq`, idempotency keys, and a command log.
- **Presence.** Every device is recomputed on startup, every 15 seconds, and immediately after
  any ingest. One event is written per transition. `utc_now() + demo_clock_offset_s` is used
  everywhere.
- **Forwards that cannot lie.** A declaration is `pending`/`unverified` until a listener is
  observed. Disabling while an SSH session is attached yields `still_listening`; deletion keeps
  the row disabled until the listener is gone.
- **Lab mode.** Canned home scan and agent heartbeat, listener attach/detach, and a demo clock.
  Every lab action goes through the same command, identity, presence and read-back pipeline.

## Commands

| Command | Purpose |
|---|---|
| `make setup` | create `.venv`, install Python + SPA dependencies |
| `make demo` | migrate, seed-if-empty, build SPA, serve |
| `make serve` | serve the existing library without reseeding |
| `make migrate` | apply `app.db` / `jobs.db` migrations |
| `make seed` | seed demo data when empty (idempotent) |
| `make reset` | delete runtime data |
| `make web-build` | production SPA build |
| `make typecheck` | TypeScript check |
| `make doctor` | library, migrations, integrity, port, SPA, seat health |

The CLI also accepts `homelab-atlas migrate|seed|serve|doctor|reset` with `--library-root`,
`--host`, `--port` and `--web-dist`.

## Settings

Layered: CLI flag > `HUB_*` environment variable > default.

| Variable | Default |
|---|---|
| `HUB_LIBRARY_ROOT` | `~/.homelab-atlas` |
| `HUB_HOST` | `127.0.0.1` |
| `HUB_PORT` | `8742` |
| `HUB_WEB_DIST` | `src/web/dist` |
| `HUB_ADMIN_PASSWORD` | required by `serve` |
| `HUB_SESSION_SECRET` | required by `serve` |
| `HUB_VPS_HOST` | `vps.local` |
| `HUB_SSH_USER` | `pedro` |

`make demo` writes a local `.env` with the demo credentials. `serve` still refuses to start when
those two secrets are missing. The server only accepts loopback hosts. The container sets
`HUB_ALLOW_CONTAINER_BIND=1` so uvicorn can listen on the container interface while Compose
publishes only `127.0.0.1:8742` on the host.

## Demo tokens

Ingest routes accept `X-Device-Token` (only SHA-256 hashes are stored):

- `home-demo-token` — collector `home`
- `agent-demo-token` — device `dev-macbook` / collector `macbook-agent`

```sh
curl -s -X POST http://127.0.0.1:8742/api/v1/ingest/scan \
  -H 'Content-Type: application/json' \
  -H 'X-Device-Token: home-demo-token' \
  -d '{"hosts":[{"ip":"192.168.1.10","mac":"3c:7c:3f:8a:11:02","sources":["arp"]}]}'
```

## Layout

```
Makefile  pyproject.toml  Dockerfile  docker-compose.yml  .env.example
src/homelab_atlas/
  cli.py settings.py supervisor.py doctor.py log.py
  api/       app server auth problems schemas reads commands lab spa
  core/      ids time identity presence forwards
  store/     db migrations paths lock repository
  broker/    topology publish claim worker command_log
  pipeline/  scan agent commands verify
  workers/   seat ingest apply
  migrations/app/0001_initial.sql  migrations/jobs/0001_initial.sql
src/web/     Vite + React + TanStack Query + Phosphor + CSS Modules
```

Runtime data lives in `.data/` (gitignored) and is created with mode `0600` for the SQLite files.
