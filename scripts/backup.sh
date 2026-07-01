#!/usr/bin/env bash
#
# backup.sh — GarminDash restic backup of the Postgres logical dump (§11.3).
#
# Streams `pg_dumpall` straight into restic via --stdin-from-command so that a
# FAILED dump ABORTS the snapshot (bare --stdin would happily store a truncated
# dump). Roles/globals are included because pg_dumpall dumps them — required for
# a clean TimescaleDB restore. Retention is applied by mode:
#
#   daily    : backup + `forget` (no prune — cheap, keeps repo consistent)
#   weekly   : backup + `forget --prune` (removes + repacks old snapshots)
#   monthly  : backup + `check --read-data-subset=10%` (integrity verification)
#
# Schedule via systemd timers on the Linux deploy host (launchd on macOS dev).
#
# Required environment (from SOPS-injected app.env, see secrets/README.md):
#   RESTIC_REPOSITORY        e.g. /data/backups/restic  (or s3:https://... path-style)
#   RESTIC_PASSWORD_FILE     path to a 0600 file holding the repo password
#                            (preferred over RESTIC_PASSWORD to keep it off argv/env dumps)
#   POSTGRES_USER            role used for pg_dumpall (default: garmindash)
# Optional:
#   PGHOST / PGPORT          Postgres host/port (default: timescaledb / 5432)
#   BACKUP_TAGS              extra comma-separated restic tags
#
set -euo pipefail

MODE="${1:-daily}"
PG_USER="${POSTGRES_USER:-garmindash}"
PGHOST="${PGHOST:-timescaledb}"
PGPORT="${PGPORT:-5432}"
STDIN_FILENAME="garmindash.sql"
EXTRA_TAGS="${BACKUP_TAGS:-}"

export PGHOST PGPORT

log() { printf '%s backup.sh: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }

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

ensure_repo() {
  # Initialise a repo-version-2 (zstd) repo on first run; no-op if it exists.
  if ! restic cat config >/dev/null 2>&1; then
    log "initialising restic repo at ${RESTIC_REPOSITORY} (repo-version 2, zstd)"
    restic init --repository-version 2
  fi
}

do_backup() {
  local tags="pgdump"
  [ -n "$EXTRA_TAGS" ] && tags="${tags},${EXTRA_TAGS}"
  log "backing up pg_dumpall (user=${PG_USER}) -> restic tag=${tags}"
  # --stdin-from-command: restic runs the command itself; non-zero exit aborts
  # the snapshot (the whole point — never store a partial dump).
  restic backup \
    --stdin-from-command \
    --stdin-filename "$STDIN_FILENAME" \
    --tag "$tags" \
    --compression auto \
    -- pg_dumpall -U "$PG_USER"
}

retain_daily() {
  log "forget (keep policy, no prune)"
  restic forget \
    --tag pgdump \
    --keep-daily 7 --keep-weekly 5 --keep-monthly 12 --keep-yearly 5 --keep-within 14d
}

retain_weekly() {
  log "forget --prune (repack + remove)"
  restic forget --prune \
    --tag pgdump \
    --keep-daily 7 --keep-weekly 5 --keep-monthly 12 --keep-yearly 5 --keep-within 14d
}

verify_monthly() {
  log "check --read-data-subset=10%"
  restic check --read-data-subset=10%
}

main() {
  require_env
  ensure_repo
  case "$MODE" in
    daily)
      do_backup
      retain_daily
      ;;
    weekly)
      do_backup
      retain_weekly
      ;;
    monthly)
      do_backup
      retain_weekly
      verify_monthly
      ;;
    *)
      log "ERROR: unknown mode '${MODE}' (expected daily|weekly|monthly)"
      exit 2
      ;;
  esac
  log "done (mode=${MODE})"
}

main "$@"
