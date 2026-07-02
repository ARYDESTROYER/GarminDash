# GarminDash Deployment Guide

How to run GarminDash: from a zero-infrastructure demo on your laptop to the
hardened single-host production stack. Companion to
[ARCHITECTURE.md](ARCHITECTURE.md) (topology, §3) and
[RUNBOOK.md](RUNBOOK.md) (day-2 operations). All commands assume repo root as
CWD.

**Ports at a glance (everything loopback-only, never LAN-exposed):**

| Service  | URL                     | Notes                              |
|----------|-------------------------|------------------------------------|
| Web      | `http://127.0.0.1:3000` | Next.js dashboard                  |
| API      | `http://127.0.0.1:8000` | FastAPI; `/healthz`, `/docs`       |
| Grafana  | `http://127.0.0.1:3001` | only with `--profile grafana`      |
| Postgres | *(not published)*       | service-DNS only, internal network |

Remote access = SSH tunnel: `ssh -L 3000:127.0.0.1:3000 -L 8000:127.0.0.1:8000 host`.
The browser calls the API directly at `NEXT_PUBLIC_API_BASE`
(default `http://127.0.0.1:8000`), so tunnel **both** ports.

---

## 1. Five-minute dev/demo path (mock mode, no Docker)

The API serves rich deterministic mock data by default (`USE_MOCK_DATA=true`
is the code default) — no database, no Docker, no secrets.

```sh
# Terminal 1 — API on :8000 (uv resolves everything; Python 3.12)
cd apps/api && uv run --python 3.12 --extra api \
  uvicorn garmindash.app:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — dashboard on :3000
cd apps/web && pnpm install && pnpm dev
```

Or with make: `make dev` (API) and `make dev-web` (dashboard).

- `pnpm dev` runs the frontend in **its own mock mode** (`NEXT_PUBLIC_API_MOCK`
  unset ⇒ mock fixtures, no API needed at all). To point the dev frontend at
  the real local API: `NEXT_PUBLIC_API_MOCK=0 NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000 pnpm dev`.
- Sanity checks: `curl http://127.0.0.1:8000/healthz` → `{"status":"ok"}`;
  `http://127.0.0.1:3000` renders the Today page.
- Login in dev mode accepts the password `dev` (or `OWNER_PASSWORD` if set).

---

## 2. Full stack via Docker Compose

### 2.1 Environment

```sh
cp .env.example .env
$EDITOR .env        # every variable is documented inline
```

Minimum you must change (compose refuses to start otherwise, via `:?` guards):

- `POSTGRES_PASSWORD` — also update it inside `DATABASE_URL`.
- `SESSION_SECRET` — `openssl rand -base64 48`.
- `GRAFANA_ADMIN_PASSWORD`, `GRAFANA_DB_PASSWORD` — only if you use the
  `grafana` profile, but **set `GRAFANA_DB_PASSWORD` before the first `up`**:
  the read-only `grafana_ro` role is created by
  `infra/db/init/02-grafana-ro.sh` on first database init (it can be re-run
  later, see §2.5).
- `OWNER_PASSWORD` — empty means the login endpoint returns 503 in prod;
  set it to actually log in.
- `CORS_ORIGINS` is a **JSON array string** (pydantic `list[str]`), e.g.
  `CORS_ORIGINS=["http://localhost:3000","http://127.0.0.1:3000"]` — a plain
  comma-separated list fails API startup.

### 2.2 Build and start

```sh
docker compose build          # api (uv --frozen from uv.lock) + web (pnpm/standalone)
docker compose up -d          # timescaledb, api, sync-worker, frontend, egress-proxy
docker compose ps             # wait for api + frontend to report healthy
```

What happens on first start:

1. `timescaledb` initializes an empty PGDATA, runs
   `infra/db/init/01-extensions.sql` (timescaledb + pgvector) and
   `02-grafana-ro.sh` (SELECT-only Grafana role, skipped if
   `GRAFANA_DB_PASSWORD` is empty).
2. `api` runs `alembic upgrade head` (its entrypoint honors
   `RUN_MIGRATIONS=true`, set in compose) and then serves on :8000.
3. `sync-worker` starts supercronic with the baked-in crontab
   (`apps/api/supercronic/garmin.cron`, 04:00 container-local per `SYNC_TZ`).
   The job **no-ops unless `ENABLE_SYNC=true`** — fail-closed by default.
4. `frontend` serves the standalone Next.js build on :3000.

Not started by default (profile-gated): `grafana`, `backup`, and the
`workers` profile (`lab-parser`, `llm-gateway`) — the latter two are **honest
placeholders**: lab-PDF parsing currently runs *inside the API process*
(`POST /api/labs/upload`), the API talks to Ollama directly, and those modules
have no long-running entrypoint yet. Don't enable `workers` expecting a
service.

### 2.3 First login

```sh
curl -i -X POST http://127.0.0.1:8000/api/auth/login \
  -H 'content-type: application/json' \
  -d '{"password":"<OWNER_PASSWORD>"}'
```

or just open `http://127.0.0.1:3000` and log in through the UI. With
`ENVIRONMENT=prod` and an empty `OWNER_PASSWORD`, login is disabled (503) by
design.

### 2.4 Mock vs real data

Compose sets `USE_MOCK_DATA=${USE_MOCK_DATA:-false}` on the API: the full
stack serves **real data from the DB** by default, which is empty until you
ingest something (Garmin sync, GDPR ZIP import, or lab uploads). For a
looks-populated demo of the containerized stack, set `USE_MOCK_DATA=true` in
`.env` and `docker compose up -d api` again. Real mode **requires** the DB and
migrations (both automatic in compose).

### 2.5 Grafana profile

```sh
docker compose --profile grafana up -d      # http://127.0.0.1:3001
```

Login `admin` / `GRAFANA_ADMIN_PASSWORD`. The TimescaleDB datasource is
provisioned from `grafana/provisioning/datasources/garmin.yaml`; compose passes
`GRAFANA_DB_HOST/USER/NAME/PASSWORD` into the container for Grafana's own
`${VAR}` expansion. If you enabled Grafana *after* the database was first
initialized, create the role now (idempotent):

```sh
docker compose exec -e GRAFANA_DB_PASSWORD="$GRAFANA_DB_PASSWORD" timescaledb \
  bash /docker-entrypoint-initdb.d/02-grafana-ro.sh
```

### 2.6 Enabling the Garmin daily sync

1. One-time interactive credential bootstrap (MFA prompt) to create the OAuth
   token store in the `garmin_tokens` volume. **Never credential-login on a
   schedule** — resume-only, or you earn a multi-day 429 lockout
   (RUNBOOK §4):

   ```sh
   docker compose run --rm sync-worker python -c \
     "from garminconnect import Garmin; import getpass; \
      g = Garmin(email=input('email: '), password=getpass.getpass(), return_on_mfa=True); \
      r = g.login(); \
      g.resume_login(r[1], input('MFA code: ')) if isinstance(r, tuple) and r[0]=='needs_mfa' else None; \
      g.garth.dump('/data/garminconnect'); print('token store written')"
   ```

   (A dedicated `bootstrap` CLI module is planned; until it lands this inline
   snippet is the documented path.)

2. Set `ENABLE_SYNC=true` in `.env`, then `docker compose up -d sync-worker`.
   The cron fires at 04:00 (`SYNC_TZ`); logs show either a sync run or
   `garmin sync skipped: ENABLE_SYNC != true`.

### 2.7 Enabling chat / lab-parse LLM escalation (Ollama)

Run Ollama on the host (`ollama serve`; default `OLLAMA_HOST=
http://host.docker.internal:11434` reaches it from containers — on Linux add
`--add-host=host.docker.internal:host-gateway` or point `OLLAMA_HOST` at the
host IP). Pull the local model from `LLM_LOCAL_MODEL` (default `qwen3:32b`).
Cloud escalation additionally needs `ENABLE_EGRESS=true`, an API key, **and**
per-provider consent in the Settings UI — all three, fail-closed.

---

## 3. Production hardening

What the compose file already does: non-root users everywhere, `cap_drop: ALL`,
`no-new-privileges`, read-only rootfs + tmpfs scratch, pids/mem limits, pinned
image tags, an internal-only `data` network, no Postgres port, loopback-only
publishing, and a deny-by-default egress topology.

### 3.1 Secrets via SOPS+age (scaffolded in `secrets/`)

Keep the real `.env` out of plaintext on disk: encrypt it as
`secrets/app.env.enc` per [secrets/README.md](../secrets/README.md) and launch
with an ephemeral decrypted env-file:

```sh
sops exec-file --no-fifo --input-type dotenv --output-type dotenv \
  secrets/app.env.enc 'docker compose --env-file {} up -d'
```

### 3.2 Backups (restic) — `backup` profile

The `backup` sidecar image (`infra/backup/Dockerfile`, alpine + restic +
postgresql17-client) has everything `scripts/backup.sh` needs;
`RESTIC_REPOSITORY=/repo` is bind-mounted to `./backups`:

```sh
make backup            # = docker compose --profile backup run --rm backup /scripts/backup.sh daily
make restore-drill     # restore latest into a scratch DB + count hypertables
```

Schedule `daily`/`weekly`/`monthly` modes via systemd timers on the host
(RUNBOOK §2). On Linux, make sure `./backups` is writable by uid 10001
(`sudo chown 10001 backups/`). **A backup you haven't restore-drilled is not a
backup** — run `make restore-drill` after the first snapshot. Note: alpine's
`restic` package version follows the alpine 3.21 repo (0.17.x) rather than an
exact pin; the repo format is stable across these versions.

### 3.3 Disk encryption

Health data is lifetime data: put Docker's data-root (or at least the
`timescale_data` volume and `./backups`) on a LUKS2-encrypted volume (FileVault
on macOS dev machines). This protects offline/at-rest copies only — runtime
compromise is out of scope for disk crypto.

### 3.4 Egress limits — honest status

- **Verified by design (compose-level):** the `data` network is
  `internal: true`; only `egress-proxy` joins the `egress` network; cloud
  traffic from the API is pointed at `HTTPS_PROXY=http://egress-proxy:3128`;
  Squid (`infra/egress/squid.conf`) allowlists only `.anthropic.com` /
  `.openai.com` CONNECT on 443.
- **Partial:** the allowlist does not include Garmin or Ollama-cloud hosts —
  the sync-worker reaches Garmin via the *default bridge route*, not the
  proxy (its `HTTPS_PROXY` points at squid, which will **deny** Garmin
  CONNECTs; Garmin's SDK also uses HTTPS without honoring the proxy in all
  code paths). If you want the sync to work with strict egress, either add
  `.garmin.com` to `squid.conf` or accept that sync egress bypasses the proxy
  on the `app` bridge network.
- **Unverified without a live host:** actual leak-testing needs a running
  Docker daemon. On the deploy host, run `scripts/egress-check.sh` (probes an
  internal network for internet reachability, IP + DNS) and treat any
  non-zero exit as an incident (RUNBOOK §5). This has not been exercised in
  this environment — no daemon available.

### 3.5 Watchdog basics

`restart: unless-stopped` (or `on-failure` for batch services) is set
everywhere; healthchecks gate `depends_on`. Add host-level monitoring
(systemd unit for `docker compose up -d` at boot, plus a disk-space alarm for
`./backups` and the Docker data-root) to taste.

---

## 4. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `docker compose up` exits: `POSTGRES_PASSWORD is required` | `.env` missing/not filled | `cp .env.example .env`, set the `REQUIRED` values |
| API container restarts, logs `SESSION_SECRET` error | prod refuses default/short secret | set a ≥32-byte `SESSION_SECRET` |
| API healthy but every page empty | real mode + empty DB | ingest data, or set `USE_MOCK_DATA=true` for a demo |
| API startup error parsing `CORS_ORIGINS` | comma list instead of JSON array string | `CORS_ORIGINS=["http://localhost:3000"]` |
| Login returns 503 | `OWNER_PASSWORD` empty in prod | set it in `.env`, restart api |
| Browser can't reach API from another machine | loopback-only publish + baked `NEXT_PUBLIC_API_BASE` | SSH-tunnel 3000 **and** 8000 |
| Frontend shows mock data against the full stack | image built with `NEXT_PUBLIC_API_MOCK≠0` | rebuild: `docker compose build frontend` with `NEXT_PUBLIC_API_MOCK=0` |
| `alembic upgrade` fails on api start | DB not ready / wrong `DATABASE_URL` | check `docker compose logs timescaledb`; DSN must use `timescaledb` host + asyncpg driver |
| Grafana datasource "connection refused/auth failed" | `grafana_ro` role missing (password set after first init) | re-run `02-grafana-ro.sh` (§2.5) |
| Grafana panels empty | datasource fine but DB empty / uid drift | ingest data; panels must reference uid `garmin-timescaledb` |
| Sync never runs | `ENABLE_SYNC` not `true`, or no token store | §2.6; check `docker compose logs sync-worker` for the skip line |
| Sync logs `reauth required` / 429 circuit open | token expired or scheduled credential login | RUNBOOK §4 — bootstrap once, wait out backoff |
| Chat errors "cannot reach model" | Ollama not running / wrong `OLLAMA_HOST` | §2.7; on Linux map `host.docker.internal` |
| Cloud LLM calls rejected | consent chain incomplete | need `ENABLE_EGRESS=true` + API key + per-provider consent |
| `backup` service: restic "permission denied" on /repo | `./backups` not writable by uid 10001 | `sudo chown 10001 backups/` (Linux) |
| `lab-parser`/`llm-gateway` exit immediately | expected — placeholders (no `__main__`) | don't enable `--profile workers`; parsing runs in-API |
