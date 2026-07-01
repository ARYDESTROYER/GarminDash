# GarminDash

**A self-hosted, local-first personal health platform.** It unifies your Garmin
wearable data and your blood-lab reports under one clinical standard, stores
everything on your own hardware, visualizes it in a modern dashboard + Grafana,
and lets you chat with a local-default (cloud-opt-in) AI grounded strictly in
your own records.

> **Privacy stance:** everything runs on your machine. Cloud LLMs are
> **default-off** and gated at the network layer — nothing leaves your device
> unless you explicitly opt in per request, and every egress is audited.

## The standard: HL7 FHIR R4 + LOINC + UCUM

Every datum — a Garmin metric or a lab analyte — is normalized to an **HL7 FHIR
R4 Observation** coded with **LOINC** and measured in **UCUM** units. Where a
Garmin-proprietary metric (Body Battery, stress, readiness…) has no LOINC code,
we mint a stable **local code** and record a LOINC crosswalk.

The guarantee that *"all health data is supported per the standard"* is
**machine-checked**: a [coverage matrix](apps/api/garmindash/coverage/matrix.py)
maps every ingestible metric to a code + unit, and
[`test_coverage_matrix.py`](apps/api/tests/unit/test_coverage_matrix.py) fails CI
if any metric lacks a well-formed, standard-coded mapping.

Current coverage: **82 metrics — 56 official LOINC + 26 crosswalked local codes.**

## Architecture

The authoritative design lives in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
(synthesized from a 100+ agent research pass; per-domain notes in
[docs/design/](docs/design/)). The build contract that keeps the codebase
coherent is [docs/BUILD_CONTRACT.md](docs/BUILD_CONTRACT.md).

| Layer | Stack |
|---|---|
| Data store | PostgreSQL 17 + TimescaleDB + pgvector |
| API | FastAPI (async, Python ≥3.12) |
| Ingestion | `python-garminconnect` + GDPR ZIP importer + FIT parser |
| Labs | PDF extract → LLM parse → LOINC map → human verify |
| AI | LiteLLM router (Ollama local default; OpenAI/Claude opt-in) |
| Dashboard | Next.js 16 (App Router) + uPlot/Recharts + shadcn/ui, dark-first |
| Dashboards | Grafana (provisioned as code) |
| Security | LUKS2 at-rest, SOPS+age secrets, restic backups, iron-session auth |

## Repository layout

```
apps/api/      FastAPI backend + coverage matrix + FHIR/normalize + ingest + llm + analytics
apps/web/      Next.js 16 dashboard (8 pages, dark-first)
grafana/       Provisioned datasource + dashboards (as code)
docs/          ARCHITECTURE.md, design/, BUILD_CONTRACT.md
docker-compose.yml, .env.example
```

## Quick start (dev)

```bash
cp .env.example .env            # then edit secrets
docker compose up -d            # timescaledb + api + web + grafana + workers
# API      http://127.0.0.1:8443
# Web       http://127.0.0.1:3000
# Grafana   http://127.0.0.1:3001
```

Run the backend unit suite (no Docker needed):

```bash
cd apps/api && uv run pytest tests/unit
```

## Status

Working end-to-end skeleton with two acceptance gates green:

- **Standard coverage gate** — 82 metrics coded to FHIR/LOINC/UCUM (56 official
  LOINC + 26 crosswalked local codes); `test_coverage_matrix.py` enforces it.
- **UI gate** — all 8 dashboard pages build (`next build`) and render (Playwright
  8/8): Today, Trends, Sleep, Activity, Labs, Correlations, Chat, Settings —
  dark-first, information-dense, WCAG color+icon+text status.

**Tested:** 627 backend unit tests + 23 docker-gated integration tests, all
Playwright smoke tests, `ruff`/`tsc`/`eslint` clean. The API serves rich
deterministic **mock data** by default so the UI runs with no backend; set
`USE_MOCK_DATA=false` (+ `DATABASE_URL`) to serve real ingested data through the
repository layer.

**Built, pending a live environment to exercise:** the Garmin daily sync +
GDPR importer, lab-PDF pipeline, and LLM gateway are implemented and unit-tested
at the logic layer; they require Garmin credentials / Ollama / a Postgres+
TimescaleDB instance (Docker) to run against real inputs. See the phased plan and
definitions-of-done in [docs/ARCHITECTURE.md §13](docs/ARCHITECTURE.md).

## License

AGPL-3.0-or-later.
