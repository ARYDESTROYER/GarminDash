# syntax=docker/dockerfile:1.7
# GarminDash web (Next.js) image — docs/DEPLOYMENT.md.
#
# Multi-stage: pnpm install -> next build (output: "standalone", see
# next.config.ts) -> minimal node runtime with only the standalone bundle.
# Non-root uid 10001; the server writes only to .next/cache (compose mounts
# tmpfs there) so the rootfs can be read-only.

ARG NODE_IMAGE=node:22-alpine3.21

# ---------------------------------------------------------------------------
# Stage 1 — deps: locked install with pnpm (via corepack, pinned).
# package.json has no "packageManager" field, so pin explicitly here.
# ---------------------------------------------------------------------------
FROM ${NODE_IMAGE} AS deps
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable && corepack prepare pnpm@9.15.0 --activate
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

# ---------------------------------------------------------------------------
# Stage 2 — build: next build (standalone output).
# ---------------------------------------------------------------------------
FROM ${NODE_IMAGE} AS build
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 \
    NEXT_TELEMETRY_DISABLED=1
RUN corepack enable && corepack prepare pnpm@9.15.0 --activate
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
# NEXT_PUBLIC_* are inlined into the client bundle at BUILD time (lib/api.ts):
#   NEXT_PUBLIC_API_MOCK=0  -> talk to the real API (default here; the bare
#                              `pnpm dev` default is mock mode)
#   NEXT_PUBLIC_API_BASE    -> where the BROWSER reaches the API. Compose
#                              publishes the API on 127.0.0.1:8000, hence the
#                              default. Changing either requires a rebuild.
ARG NEXT_PUBLIC_API_MOCK=0
ARG NEXT_PUBLIC_API_BASE=http://127.0.0.1:8000
ENV NEXT_PUBLIC_API_MOCK=${NEXT_PUBLIC_API_MOCK} \
    NEXT_PUBLIC_API_BASE=${NEXT_PUBLIC_API_BASE}
RUN pnpm build

# ---------------------------------------------------------------------------
# Stage 3 — runtime: standalone server only (no pnpm, no full node_modules).
# ---------------------------------------------------------------------------
FROM ${NODE_IMAGE} AS runtime
RUN addgroup -g 10001 app && adduser -D -H -u 10001 -G app app
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

# Standalone bundle = server.js + pruned node_modules; static assets and
# public/ are NOT included by `next build` and must be copied alongside.
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public

USER 10001:10001
EXPOSE 3000
CMD ["node", "server.js"]
