# GarminDash Operations Runbook

Operate, back up, restore, re-authenticate, and prove coverage for the
single-user, local-first GarminDash stack. Companion to
[DEPLOYMENT.md](DEPLOYMENT.md) (install/bring-up walkthrough),
[ARCHITECTURE.md](ARCHITECTURE.md) (§10 Grafana, §11 Security) and
[secrets/README.md](../secrets/README.md).

All commands assume repo root as CWD and a Linux deploy host (macOS dev notes
called out inline). Timestamps are UTC everywhere.

---

## 0. Bring the stack up / down

First-time setup lives in [DEPLOYMENT.md](DEPLOYMENT.md) (env, build, first
login). In production, secrets are decrypted at launch by SOPS and handed to
Compose as `--env-file`; plaintext never lands on disk in the repo. In local
dev a plain `.env` + `docker compose up -d` works too.

```sh
# Up (decrypt secrets -> ephemeral env-file -> compose)
sops exec-file --no-fifo --input-type dotenv --output-type dotenv \
  secrets/app.env.enc 'docker compose --env-file {} up -d'

# Optional profiles: grafana (dashboards), backup (restic sidecar).
# 'workers' is a placeholder profile — see the notes in docker-compose.yml.

# Status / logs
docker compose ps
docker compose logs -f api sync-worker

# Down (keep data volumes)
docker compose down
```

Published ports (all loopback-only — remote access via SSH tunnel forwarding
3000 **and** 8000): web `127.0.0.1:3000`, API `127.0.0.1:8000`, Grafana
`127.0.0.1:3001` (profile).

Health gates:

- `GET http://127.0.0.1:8000/healthz` (liveness) and `/readyz` (DB reachable).
- `http://127.0.0.1:3000` renders the dashboard (the frontend healthcheck
  probes the same URL in-container).
- Grafana at `http://127.0.0.1:3001` → **Connections → Data sources →
  GarminDash TimescaleDB** shows a green "Data source is working".
- Postgres has **no** published port — reachable only by service DNS on the
  internal `data` network.

---

## 1. Grafana dashboards

Provisioned entirely as code under `grafana/` (git is the source of truth;
`allowUiUpdates: false`). Two mounts: `./grafana/provisioning →
/etc/grafana/provisioning`, `./grafana/dashboards → /var/lib/grafana/dashboards`.

- **Datasource:** `grafana/provisioning/datasources/garmin.yaml`, uid
  `garmin-timescaledb`, password from `${GRAFANA_DB_PASSWORD}`.
- **Dashboards:** `overview`, `sleep`, `activity`, `labs` (stable uids
  `garmin-overview` / `-sleep` / `-activity` / `-labs`).
- **Change a dashboard:** edit the JSON, `jq . grafana/dashboards/<f>.json` to
  validate, commit. The provider reloads within `updateIntervalSeconds: 10`.
  For interactive design, spin a throwaway Grafana with `allowUiUpdates: true`,
  edit in-UI, export the JSON model back into the repo, revert the flag.
- **Verify a panel:** open a timeseries panel → Query Inspector → confirm the
  compiled SQL uses `time_bucket(...)` (proves `jsonData.timescaledb: true`).
- **Telemetry:** confirmed off via `grafana/grafana.ini`
  (`reporting_enabled=false`, `check_for_updates=false`,
  `GF_USERS_ALLOW_SIGN_UP=false`).

The `labs` dashboard trend/table panels filter
`verification_status IN ('final','amended','corrected')` — unverified lab values
never appear. Lab-draw annotations read a `lab_draws` view (columns
`effective_time`, `test_name`, `loinc_code`).

---

## 2. Backups

Engine: **restic**, running in the compose `backup` sidecar
(`infra/backup/Dockerfile`: alpine + restic + postgresql17-client, so
`pg_dumpall` and `restic` share one container). Local repo default `/repo`
(bind-mounted `./backups`), S3 offsite opt-in. Postgres is dumped with
`pg_dumpall` streamed into restic via `--stdin-from-command` so a failed dump
aborts the snapshot. Roles/globals are included (needed for TimescaleDB
restore).

```sh
# Manual runs (normally driven by systemd timers on the host)
docker compose --profile backup run --rm backup /scripts/backup.sh daily    # backup + forget (no prune)
docker compose --profile backup run --rm backup /scripts/backup.sh weekly   # backup + forget --prune
docker compose --profile backup run --rm backup /scripts/backup.sh monthly  # + check --read-data-subset=10%
# (make backup = the daily variant)

# Inspect
docker compose --profile backup run --rm backup restic snapshots --tag pgdump
docker compose --profile backup run --rm backup restic stats
```

Retention policy (applied by `forget`): `--keep-daily 7 --keep-weekly 5
--keep-monthly 12 --keep-yearly 5 --keep-within 14d`. There is **no retention
policy on the health data itself** — the DB is a lifetime record; only backup
*snapshots* are pruned.

**Scheduling (Linux):** systemd timers `garmindash-backup-daily.timer`
(`OnCalendar=*-*-* 03:30`), `-weekly` (Sun), `-monthly` (1st). On macOS dev, use
launchd (`StartCalendarInterval`).

**Offsite (opt-in):** enable `backup.offsite.enabled`, then `restic copy` to a
second S3 repo with matching `--copy-chunker-params`, path-style URLs, an
append-only backup key + a separate delete-capable prune key.

**Required env:** compose wires everything on the backup service
(`RESTIC_REPOSITORY=/repo`, `RESTIC_PASSWORD` from `.env`/SOPS, `PGHOST`,
`PGPASSWORD`). Outside compose, prefer `RESTIC_PASSWORD_FILE` (0600) over
`RESTIC_PASSWORD`. On Linux, `./backups` must be writable by uid 10001.

---

## 3. Restore drill

TimescaleDB needs `timescaledb_pre_restore()` / `timescaledb_post_restore()`
around the load or chunk metadata corrupts. `scripts/restore.sh` does the full
drill into a **scratch** database (`garmindash_restore` by default) — it never
clobbers the live DB unless you point `RESTORE_DB` at it.

```sh
# Restore latest snapshot into a scratch DB and count hypertables
docker compose --profile backup run --rm backup /scripts/restore.sh
# Restore a specific snapshot into a named scratch DB
docker compose --profile backup run --rm \
  -e SNAPSHOT_ID=<id> -e RESTORE_DB=garmindash_dr backup /scripts/restore.sh
```

**Test the restore before you rely on it** (DoD, §11.3). Steps performed:
create scratch DB → `CREATE EXTENSION timescaledb`/`vector` → `pre_restore()` →
`restic dump | psql` → `post_restore()` → count hypertables. Inspect, then drop
the scratch DB.

Real disaster recovery: stop the app, set `RESTORE_DB` to the live database name
(recreate it), run the script, restart.

---

## 4. Garmin re-authentication

Daily sync resumes an OAuth token store; it must **never** credential-login on a
schedule (the #1 cause of multi-day 429 lockouts).

- **Normal:** `Garmin().login(TOKENSTORE)` resumes from `~/.garminconnect`
  (OAuth1 **and** OAuth2 persisted, mode 0600). No action needed.
- **429 backpressure:** the worker sets `sync_state.circuit_open=true` and
  `backoff_until` ≥24h (24h→48h exponential) and STOPS all Garmin calls. Do
  **not** retry login. Wait out `backoff_until`; the circuit clears on the next
  successful resume.
- **Re-auth required** (OAuth1 refresh token ~1yr expired, or repeated login
  failures flipped `circuit_open`): run the one-time interactive bootstrap on
  the host to refresh the token store, then clear the circuit.

```sh
# One-time interactive re-auth (prompts for MFA) — refreshes /data/garminconnect
# in the garmin_tokens volume. There is no dedicated bootstrap CLI module yet;
# use the documented inline snippet from docs/DEPLOYMENT.md §2.6:
docker compose run --rm sync-worker python -c "<see DEPLOYMENT.md §2.6>"

# Clear the circuit breaker after a successful re-auth
docker compose exec timescaledb psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "UPDATE sync_state SET circuit_open=false, consecutive_login_failures=0, \
   backoff_until=NULL WHERE source='connect_api';"
```

The Settings/Today UI surfaces "re-auth required" when `circuit_open=true`.

---

## 5. Egress kill-switch verification

Deny-by-default at the network layer; only `egress-proxy` joins a non-internal
network. Cloud LLM requires per-request consent (re-read of
`provider_consent.opted_in` on every call — never cached).

```sh
# Assert no non-proxy container can reach the internet (CI + on demand)
scripts/egress-check.sh                        # defaults to <project>_app network
EGRESS_CHECK_NETWORK=garmindash_data scripts/egress-check.sh

# What left the device (audited egress events)
docker compose exec timescaledb psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT recorded, provider, model, egress_host, input_tokens, output_tokens \
   FROM audit_log WHERE is_egress ORDER BY recorded DESC LIMIT 20;"
```

A non-zero exit from `egress-check.sh` means a container is dual-homed onto a
non-internal network — audit `docker compose config` network attachments; only
`egress-proxy` may join `egress`.

---

## 6. Coverage report ("all health data supported per the standard")

The load-bearing acceptance gate: every metric the ingesters can emit has
exactly one `metric_definitions` row with a valid LOINC-or-local code + valid
UCUM unit; unknown suffixes/FIT fields fail loudly.

```sh
# Run the coverage-matrix acceptance test (from apps/api)
cd apps/api && PYTHONPATH=. uv run --no-project --with pytest \
  python -m pytest tests/unit/test_coverage_matrix.py -q

# Dump the live coverage matrix from the DB for review
docker compose exec timescaledb psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
  "SELECT metric_key, code_system, code, is_official, ucum_code, category \
   FROM metric_definitions ORDER BY category, metric_key;"
```

"100% coverage green" = the test passes for both Garmin and lab domains. A new
ingester metric MUST add a `MetricKey` member **and** a `MATRIX` row or this
test fails — do not weaken it.

---

## 7. Secrets & audit quick reference

- **Rotate a secret:** `sops secrets/app.env.enc` (edit) →
  `sops rotate -i secrets/app.env.enc` on compromise → restart the stack.
- **Add a recipient (backup age key):** edit `secrets/.sops.yaml` →
  `sops updatekeys secrets/app.env.enc`.
- **Audit log is append-only:** `UPDATE`/`DELETE` are revoked from the app role;
  rows are hash-chained (`row_hash = sha256(prev_hash || canonical_json(row))`).
  Retain ≥6 years. Written at the repository layer + LLM gateway.

---

## 8. Common incidents

| Symptom | Likely cause | Action |
|---|---|---|
| Grafana panel "datasource not found" | dashboard uid drift | ensure panels reference uid `garmin-timescaledb` |
| Grafana panel empty, no error | time column not aliased `AS time` / not `ORDER BY time` | fix the panel SQL |
| Sync stuck, "re-auth required" | 429 circuit open or token expired | §4 re-auth + clear circuit |
| `egress-check.sh` fails in CI | container dual-homed onto non-internal net | audit `docker compose config` networks |
| Restore counts 0 hypertables | forgot `pre/post_restore` or extension | use `scripts/restore.sh` (drill handles it) |
| Coverage test red | new metric without `MATRIX` row / unknown suffix | add `MetricKey` + `MATRIX` row |
