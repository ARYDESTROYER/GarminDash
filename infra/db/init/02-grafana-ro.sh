#!/bin/bash
#
# 02-grafana-ro.sh — create the SELECT-only Grafana datasource role.
#
# Runs via /docker-entrypoint-initdb.d on FIRST database init (empty PGDATA),
# as the Postgres superuser (${POSTGRES_USER}). Inputs come from the container
# environment (passed by docker-compose.yml on the timescaledb service):
#
#   GRAFANA_DB_USER       role name (default grafana_ro)
#   GRAFANA_DB_PASSWORD   role password — EMPTY SKIPS creation (grafana profile
#                         is optional; run this script later via
#                         `docker compose exec timescaledb bash /docker-entrypoint-initdb.d/02-grafana-ro.sh`
#                         after setting the env var, it is idempotent)
#
# Grants: CONNECT + USAGE + SELECT on everything in schema public, plus
# DEFAULT PRIVILEGES so tables created LATER by Alembic migrations (run as
# ${POSTGRES_USER}) are SELECT-able too. Never INSERT/UPDATE/DELETE.
set -euo pipefail

GRAFANA_ROLE="${GRAFANA_DB_USER:-grafana_ro}"

if [ -z "${GRAFANA_DB_PASSWORD:-}" ]; then
  echo "02-grafana-ro.sh: GRAFANA_DB_PASSWORD not set — skipping ${GRAFANA_ROLE} creation" >&2
  exit 0
fi

echo "02-grafana-ro.sh: ensuring read-only role ${GRAFANA_ROLE}" >&2

# ON_ERROR_STOP + a DO block make role creation idempotent (CREATE ROLE has no
# IF NOT EXISTS). ALTER ROLE always runs so a changed password is applied.
psql -v ON_ERROR_STOP=1 \
  --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" \
  -v role="${GRAFANA_ROLE}" -v pass="${GRAFANA_DB_PASSWORD}" <<'EOSQL'
SELECT format('CREATE ROLE %I LOGIN', :'role')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'role')
\gexec

ALTER ROLE :"role" WITH LOGIN PASSWORD :'pass' NOSUPERUSER NOCREATEDB NOCREATEROLE;

GRANT CONNECT ON DATABASE :"DBNAME" TO :"role";
GRANT USAGE ON SCHEMA public TO :"role";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"role";
-- Tables created later by Alembic (as the superuser) stay readable.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO :"role";
EOSQL

echo "02-grafana-ro.sh: ${GRAFANA_ROLE} ready (SELECT-only)" >&2
