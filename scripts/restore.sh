#!/usr/bin/env bash
#
# restore.sh — GarminDash TimescaleDB restore drill from a restic snapshot (§11.3).
#
# TimescaleDB CANNOT be restored with a plain `psql < dump`: hypertable chunk
# metadata mis-orders/corrupts unless the DB is put into restoring mode. This
# script performs the documented drill:
#
#   1. restic dump the pg_dumpall snapshot back to stdout.
#   2. CREATE EXTENSION timescaledb (must exist BEFORE data loads).
#   3. SELECT timescaledb_pre_restore()  — quiesces background workers + jobs.
#   4. psql the dump (roles/globals included because pg_dumpall produced it).
#   5. SELECT timescaledb_post_restore() — re-enables jobs, restores catalog.
#
# Restore TO A SCRATCH DATABASE first (RESTORE_DB, default garmindash_restore) —
# this is a drill/verification, not an in-place clobber. Point it at the live DB
# only in a real disaster recovery, with the app stopped.
#
# HOW TO RUN (shipped path): inside the compose `backup` sidecar (image has
# restic + psql; env pre-wired, script mounted at /scripts):
#
#   docker compose --profile backup run --rm backup /scripts/restore.sh
#   docker compose --profile backup run --rm -e SNAPSHOT_ID=<id> \
#     backup /scripts/restore.sh
#
# Required environment (compose provides all of these on the backup service):
#   RESTIC_REPOSITORY        e.g. /repo (compose)
#   RESTIC_PASSWORD          (or RESTIC_PASSWORD_FILE outside compose)
#   POSTGRES_USER            superuser to run restore as (default: garmindash)
#   PGPASSWORD               password for that role (psql reads it)
# Optional:
#   PGHOST / PGPORT          default timescaledb / 5432
#   SNAPSHOT_ID              restic snapshot to restore (default: latest)
#   RESTORE_DB               target database name (default: garmindash_restore)
#   STDIN_FILENAME           filename inside the snapshot (default: garmindash.sql)
#
set -euo pipefail

PG_USER="${POSTGRES_USER:-garmindash}"
PGHOST="${PGHOST:-timescaledb}"
PGPORT="${PGPORT:-5432}"
SNAPSHOT_ID="${SNAPSHOT_ID:-latest}"
RESTORE_DB="${RESTORE_DB:-garmindash_restore}"
STDIN_FILENAME="${STDIN_FILENAME:-garmindash.sql}"

export PGHOST PGPORT

log() { printf '%s restore.sh: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }

require_env() {
  local missing=0
  if [ -z "${RESTIC_REPOSITORY:-}" ]; then
    log "ERROR: RESTIC_REPOSITORY is not set"; missing=1
  fi
  if [ -z "${RESTIC_PASSWORD_FILE:-}" ] && [ -z "${RESTIC_PASSWORD:-}" ]; then
    log "ERROR: set RESTIC_PASSWORD_FILE (preferred) or RESTIC_PASSWORD"; missing=1
  fi
  [ "$missing" -eq 0 ] || exit 2
}

psql_super() {
  # Run a single SQL statement against the target database as the restore user.
  psql --set ON_ERROR_STOP=1 -U "$PG_USER" -d "$1" -c "$2"
}

main() {
  require_env

  log "recreating scratch database ${RESTORE_DB} (drop if exists)"
  psql_super postgres "DROP DATABASE IF EXISTS \"${RESTORE_DB}\";"
  psql_super postgres "CREATE DATABASE \"${RESTORE_DB}\";"

  log "installing timescaledb extension into ${RESTORE_DB}"
  psql_super "$RESTORE_DB" "CREATE EXTENSION IF NOT EXISTS timescaledb;"
  psql_super "$RESTORE_DB" "CREATE EXTENSION IF NOT EXISTS vector;"

  log "entering restoring mode (timescaledb_pre_restore)"
  psql_super "$RESTORE_DB" "SELECT timescaledb_pre_restore();"

  log "streaming snapshot ${SNAPSHOT_ID}:${STDIN_FILENAME} into ${RESTORE_DB}"
  # `restic dump` writes the stored SQL to stdout; pipe straight into psql. Any
  # failure in the pipeline aborts (pipefail + ON_ERROR_STOP).
  restic dump "$SNAPSHOT_ID" "$STDIN_FILENAME" \
    | psql --set ON_ERROR_STOP=1 -U "$PG_USER" -d "$RESTORE_DB"

  log "leaving restoring mode (timescaledb_post_restore)"
  psql_super "$RESTORE_DB" "SELECT timescaledb_post_restore();"

  log "verifying: counting hypertables"
  psql_super "$RESTORE_DB" \
    "SELECT count(*) AS hypertables FROM timescaledb_information.hypertables;"

  log "restore drill complete -> database ${RESTORE_DB}"
  log "NOTE: this is a scratch DB. Inspect it, then DROP it or promote as needed."
}

main "$@"
