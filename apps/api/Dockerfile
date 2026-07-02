# syntax=docker/dockerfile:1.7
# GarminDash API image — serves api, sync-worker, lab-parser, llm-gateway
# (docs/ARCHITECTURE.md §3.1, docs/DEPLOYMENT.md).
#
# Multi-stage:
#   supercronic  pinned static cron binary (arch-selected, checksum-verified)
#   builder      uv --frozen install of the locked deps + the project
#   runtime      python:3.12-slim, non-root uid 10001, read-only-rootfs friendly
#
# Invariants:
#   * Everything installs from uv.lock (--frozen) — no network resolution drift.
#   * The runtime writes ONLY under /tmp and /data (compose mounts tmpfs/volumes
#     there); the rootfs can be mounted read-only.
#   * ENTRYPOINT runs `alembic upgrade head` iff RUN_MIGRATIONS=true, then execs
#     the CMD (default: uvicorn on 0.0.0.0:8000).

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

# ---------------------------------------------------------------------------
# Stage 1 — supercronic (aptible/supercronic v0.2.46, static Go binary).
# Checksums from the official release notes:
#   https://github.com/aptible/supercronic/releases/tag/v0.2.46
# ---------------------------------------------------------------------------
FROM debian:bookworm-slim AS supercronic
ARG TARGETARCH
ARG SUPERCRONIC_VERSION=v0.2.46
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
RUN set -eux; \
    case "${TARGETARCH}" in \
      amd64) sha256="5adff01c5a797663948e656d2b61d10932369ee437eb5cb54fa872b2960f222b" ;; \
      arm64) sha256="c0576a8eb092e3f79108ed0a2155a25c7766af78456e5a6070e54757ef513bfe" ;; \
      *) echo "unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /usr/local/bin/supercronic \
      "https://github.com/aptible/supercronic/releases/download/${SUPERCRONIC_VERSION}/supercronic-linux-${TARGETARCH}"; \
    echo "${sha256}  /usr/local/bin/supercronic" | sha256sum -c -; \
    chmod 0755 /usr/local/bin/supercronic

# ---------------------------------------------------------------------------
# Stage 2 — builder: locked dependency install with uv.
# Two layers: deps first (cache-friendly), then the project itself.
# ---------------------------------------------------------------------------
FROM ghcr.io/astral-sh/uv:0.9.4-python3.12-bookworm-slim AS builder
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependency layer — invalidated only when the lock/manifest changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --frozen --no-dev --no-install-project \
      --extra api --extra labs --extra ingest --extra llm

# Project layer — source + alembic; installed non-editable into the venv.
COPY pyproject.toml uv.lock README.md alembic.ini ./
COPY alembic ./alembic
COPY garmindash ./garmindash
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable \
      --extra api --extra labs --extra ingest --extra llm

# ---------------------------------------------------------------------------
# Stage 3 — runtime. Non-root, no compilers, no uv.
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

# libglib2.0-0: required by opencv-python-headless (camelot lattice backend).
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --home-dir /nonexistent \
       --no-create-home --shell /usr/sbin/nologin app \
    # /data is the only writable app path (token store, uploads); compose
    # mounts named volumes over the subdirectories.
    && mkdir -p /data/garminconnect /data/uploads \
    && chown -R 10001:10001 /data

COPY --from=supercronic /usr/local/bin/supercronic /usr/local/bin/supercronic
# App tree (source + venv + alembic) stays root-owned: read-only for uid 10001.
COPY --from=builder /app /app
COPY supercronic/garmin.cron /etc/supercronic/garmin.cron

# Entrypoint: optional migrations, then exec the service command. Inlined so
# the image is fully described by this Dockerfile.
COPY <<'EOF' /usr/local/bin/docker-entrypoint.sh
#!/bin/sh
# GarminDash entrypoint. RUN_MIGRATIONS=true (api service only) applies Alembic
# migrations before start; every other value skips. Always exec "$@" so PID 1
# is the real service and signals propagate.
set -eu
if [ "${RUN_MIGRATIONS:-false}" = "true" ]; then
    echo "entrypoint: applying alembic migrations (RUN_MIGRATIONS=true)"
    alembic -c /app/alembic.ini upgrade head
fi
exec "$@"
EOF
RUN chmod 0755 /usr/local/bin/docker-entrypoint.sh

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
USER 10001:10001
EXPOSE 8000

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "garmindash.app:app", "--host", "0.0.0.0", "--port", "8000"]
