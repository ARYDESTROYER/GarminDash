# CLAUDE.md — working agreement for this repo

GarminDash is a **self-hosted, local-first personal health platform**: Garmin
wearable data + blood-lab PDFs, normalized to **HL7 FHIR R4 + LOINC + UCUM**,
served by a FastAPI backend and a Next.js dashboard, deployable with Docker
Compose. Read `docs/ARCHITECTURE.md` (design) and `docs/BUILD_CONTRACT.md`
(pinned shapes) before changing anything structural.

## The journal — non-negotiable

**Every work session must be documented in [`journal.md`](journal.md).**
Treat it like a literal journal, not a changelog:

- Add a dated entry (`## YYYY-MM-DD — short title`) for each session.
- Write what you set out to do, what you found (especially surprises), what
  you changed, what you verified (exact test/build results), and what remains
  open. Honest narration beats polish — "X is still broken because Y" is a
  perfectly good journal line.
- Update it **as you work**, not only at the end; a half-finished entry from
  an interrupted session is exactly what the next session needs.
- Never delete old entries; append. The journal is the project's memory.

## Repository map

```
apps/api/           FastAPI backend (package: garmindash)
  garmindash/coverage/    the metric -> FHIR/LOINC/UCUM matrix — THE standard gate
  garmindash/fhir/        Observation/DiagnosticReport builders, UCUM validation
  garmindash/normalize/   unit conversion + interpretation flags (pure)
  garmindash/ingest/garmin/  Connect sync, GDPR ZIP import, FIT parsing, mappers
  garmindash/ingest/labs/    PDF extract -> parse (deterministic + LLM) -> LOINC
                             -> panels (categorization) -> confidence routing
  garmindash/analytics/   readiness, HRV baselines, RCV, sleep, training load
  garmindash/llm/         gateway (LiteLLM), registry, RAG, tools, safety
  garmindash/repository/  async Postgres access (observations, labs, audit)
  garmindash/api/         routers + transform + uploads + deps (mock-default)
  alembic/                migrations (source of schema truth — keep models.py in sync)
apps/web/           Next.js 16 App Router dashboard (pnpm), dark-first
grafana/            provisioned datasource + dashboards as code
infra/, scripts/    compose networks, db init, egress proxy, backup scripts
docs/               ARCHITECTURE.md, BUILD_CONTRACT.md, DEPLOYMENT.md, RUNBOOK.md, design/
```

## Commands

Backend (from `apps/api/`, Python ≥3.12 — use uv):

```bash
uv run --python 3.12 --all-extras pytest tests/unit -q   # unit suite (no Docker)
uv run --python 3.12 --all-extras pytest -m integration  # needs Docker (testcontainers)
uv run --python 3.12 --all-extras ruff check . && uv run --python 3.12 --all-extras ruff format .
uv run --python 3.12 --all-extras mypy --strict garmindash
uv run --python 3.12 --all-extras uvicorn garmindash.app:app --reload  # mock-mode API on :8000
```

Frontend (from `apps/web/`, pnpm only — never npm/yarn):

```bash
pnpm dev          # NEXT_PUBLIC_API_MOCK=1 by default — runs with no backend
pnpm build && pnpm exec tsc --noEmit && pnpm exec eslint .
pnpm exec playwright test   # e2e smoke (mock mode)
```

Full stack: see `docs/DEPLOYMENT.md`. `docker compose up -d` builds the images
and the API entrypoint runs Alembic migrations when `RUN_MIGRATIONS=true`.

## House rules

1. **The coverage matrix is law.** Every ingestible metric must have a row in
   `garmindash/coverage/matrix.py` (official LOINC or a local code with a
   crosswalk note) — `test_coverage_matrix.py` gates this in CI. Adding a
   metric = key in `metric_key.py` + matrix row + a producer (mapper or
   manual-entry) + tests.
2. **Mock mode must always work with zero infrastructure.** `USE_MOCK_DATA`
   defaults true; every router serves deterministic mock data without a DB.
   Real mode (`USE_MOCK_DATA=false` + `DATABASE_URL`) goes through
   `garmindash/repository/`. Never break either path.
3. **Pure logic separated from I/O.** Heavy deps (pdfplumber, litellm,
   sqlalchemy engines, garminconnect) are imported *inside* the functions that
   need them, so `tests/unit` collects and runs anywhere. Keep it that way.
4. **Schema truth lives in `alembic/versions/`**; `db/models.py` mirrors it.
   If you change one, change the other, and remember `observation` and
   `lab_results` are Timescale hypertables — unique indexes must include the
   partition key, and `ON CONFLICT` arbiters must match a real unique index.
5. **Labs are safety-critical.** Never let a parser *infer* values, flags, or
   codes: Layer 1 copies verbatim, Layer 2 recomputes deterministically, and
   printed-vs-computed mismatches route to human review. Unverified rows must
   never move a trendline (`verification_status IN (final, amended, corrected)`).
6. **Privacy defaults.** Cloud LLM calls are opt-in per provider and fail
   closed; everything else is local. Do not add default-on egress.
7. **Tests accompany every behavior change**; never weaken an existing test to
   get green without explaining why its pinned behavior was wrong. Ruff
   (line-length 100) and `mypy --strict garmindash` must stay clean.
8. **Module docstrings state invariants** — follow the existing style: say
   *why* and *what must remain true*, not what the code does line-by-line.
9. **Document the session in `journal.md`** (see above) before you finish.
