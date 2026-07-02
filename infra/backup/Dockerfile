# syntax=docker/dockerfile:1.7
# GarminDash backup sidecar — restic + postgresql client in ONE image so
# scripts/backup.sh can stream `pg_dumpall | restic backup --stdin-from-command`
# without host tooling (docs/RUNBOOK.md §2, docs/DEPLOYMENT.md).
#
# postgresql17-client matches the timescaledb-ha pg17 server major version
# (pg_dumpall must not be older than the server). bash: the scripts are bash.
FROM alpine:3.21

RUN apk add --no-cache bash restic postgresql17-client ca-certificates \
    && addgroup -g 10001 app \
    && adduser -D -H -u 10001 -G app app \
    && restic version

USER 10001:10001

# Idle by default; compose (or an operator) runs /scripts/backup.sh on demand:
#   docker compose run --rm backup /scripts/backup.sh daily
CMD ["sleep", "infinity"]
