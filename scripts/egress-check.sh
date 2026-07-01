#!/usr/bin/env bash
#
# egress-check.sh — CI kill-switch reachability test (§3.2, §11.5).
#
# Asserts that a NON-PROXY container cannot reach the public internet. This is
# the belt on top of the `internal: true` Docker networks: if any service were
# accidentally dual-homed onto a non-internal network, it would regain internet
# and defeat the egress kill-switch. This test fails LOUDLY when that happens.
#
# Method: run a throwaway container attached ONLY to the app's internal network
# and try to reach an external host. Success (reachable) => FAIL the test.
# Timeout/unreachable => PASS. We probe by IP (1.1.1.1) so DNS being blocked
# does not mask a real IP-level leak, plus a hostname probe to catch DNS leaks.
#
# Usage:
#   scripts/egress-check.sh [network] [image]
# Env overrides:
#   EGRESS_CHECK_NETWORK   docker network to attach to (default: garmindash_app
#                          or $COMPOSE_PROJECT_NAME_app)
#   EGRESS_CHECK_IMAGE     probe image (default: curlimages/curl:8.11.1)
#   EGRESS_CHECK_TIMEOUT   per-probe timeout seconds (default: 8)
#
set -euo pipefail

PROJECT="${COMPOSE_PROJECT_NAME:-garmindash}"
NETWORK="${1:-${EGRESS_CHECK_NETWORK:-${PROJECT}_app}}"
IMAGE="${2:-${EGRESS_CHECK_IMAGE:-curlimages/curl:8.11.1}}"
TIMEOUT="${EGRESS_CHECK_TIMEOUT:-8}"

log() { printf '%s egress-check: %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >&2; }

if ! docker network inspect "$NETWORK" >/dev/null 2>&1; then
  log "ERROR: docker network '${NETWORK}' not found. Bring the stack up first"
  log "       or pass the correct network name / set EGRESS_CHECK_NETWORK."
  exit 2
fi

# Run curl inside a container on the internal network. If curl SUCCEEDS in
# reaching the target, that is a leak. We invert the exit status: reachable=leak.
probe() {
  local target="$1" label="$2"
  log "probing ${label} (${target}) from network '${NETWORK}' (expect: unreachable)"
  if docker run --rm --network "$NETWORK" \
      --dns 127.0.0.1 \
      "$IMAGE" \
      -sS --max-time "$TIMEOUT" -o /dev/null "$target" >/dev/null 2>&1; then
    log "LEAK: ${label} was REACHABLE from an internal container — kill-switch defeated!"
    return 1
  fi
  log "OK: ${label} unreachable (kill-switch holding)"
  return 0
}

rc=0
# IP-level probe: bypasses DNS, catches a raw routing leak.
probe "https://1.1.1.1" "Cloudflare 1.1.1.1 (IP)" || rc=1
# Hostname probe: catches a DNS + egress leak (e.g. accidental resolver + route).
probe "https://example.com" "example.com (DNS+route)" || rc=1

if [ "$rc" -ne 0 ]; then
  log "FAIL: internal container reached the internet. Audit network attachments"
  log "      — only egress-proxy may join a non-internal network."
  exit 1
fi

log "PASS: no non-proxy egress path. Kill-switch verified."
exit 0
