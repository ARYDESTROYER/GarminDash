# garmindash (API)

FastAPI backend for GarminDash — a self-hosted, local-first personal health
platform. Normalizes Garmin wearable data and blood-lab reports to HL7 FHIR R4
Observations coded with LOINC and measured in UCUM units.

See the repository root [README](../../README.md) and
[docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md) for the full picture.

## Layout

```
garmindash/
  coverage/    the machine-checked metric -> FHIR/LOINC/UCUM matrix (the standard gate)
  fhir/        Observation / DiagnosticReport builders, UCUM validation
  normalize/   unit conversion + interpretation flags
  ingest/      garmin/ (API sync, GDPR ZIP, FIT) and labs/ (PDF -> parsed -> coded)
  analytics/   readiness, HRV baselines, RCV, sleep, training load, correlations
  llm/         LiteLLM gateway, RAG, tools, safety (local-default, egress-gated)
  repository/  async Postgres access (observations, labs, audit, idempotency)
  api/         FastAPI routers + transform layer (mock-default)
  db/          SQLAlchemy models (mirrors alembic/versions)
```

## Run the unit suite

```bash
uv run pytest tests/unit          # pure-Python, no Docker needed
uv run pytest -m integration      # requires Postgres/TimescaleDB (docker compose)
```
