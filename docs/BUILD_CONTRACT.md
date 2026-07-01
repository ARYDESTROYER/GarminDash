# GarminDash — Build Contract

**Read this + [ARCHITECTURE.md](ARCHITECTURE.md) + your domain file in
[design/](design/) before writing code.** This pins the shared names, paths, and
ownership so parallel agents produce code that integrates on the first pass. Do
not rename anything defined here.

## Ground rules

- **Python ≥3.11 compatible** for everything under `tests/unit` (must run on 3.11
  in this env). Anything importing `garminconnect`/`litellm`/`camelot`/`pdfplumber`
  must be import-guarded so unit tests never import heavy/py3.12-only deps at
  collection time. Prod targets 3.12.
- **Do NOT edit** already-authored spine files: `garmindash/coverage/*`,
  `garmindash/fhir/codesystems.py`, `garmindash/fhir/ucum.py`,
  `tests/unit/test_coverage_matrix.py`. Import them; never redefine.
- Every ingester that can emit a new metric MUST add a `MetricKey` member **and**
  a `MATRIX` row (else `test_coverage_matrix` fails). Do not weaken that test.
- No secrets in code. No cloud egress except through the LLM gateway's consent gate.
- Each agent writes AND runs its own unit tests (`uv run --no-project --with pytest
  --with hypothesis python -m pytest tests/unit/<yours> -q`, PYTHONPATH=apps/api).

## Canonical package layout (`apps/api/garmindash/`)

```
config.py            Settings (pydantic-settings); env-driven; DATABASE_URL, etc.
logging.py           structlog setup: configure_logging(), get_logger()
app.py               create_app() -> FastAPI; includes routers; /healthz /readyz
db/base.py           Base(DeclarativeBase); engine + async_session_factory; get_session()
db/models.py         ALL ORM models (table names below)
fhir/codesystems.py  [DONE] system URLs + LOINC_VERSION
fhir/ucum.py         [DONE] VALID_UCUM, is_valid_ucum, ucum_display
fhir/observation.py  build_observation(defn, *, value, effective_time, subject_id, ...) -> dict
fhir/diagnostic_report.py  build_diagnostic_report(...), build_specimen(...), build_document_reference(...)
fhir/naming.py       local CodeSystem + NamingSystem FHIR resources (from coverage matrix)
coverage/*           [DONE] MetricKey, MATRIX, MetricDefinition, get()
normalize/normalizer.py  normalize_metric(...) -> NormalizedPoint (dataclass)
normalize/units.py   convert(value, from_unit, to_ucum, metric_key) helpers
normalize/interpretation.py  interpret(value, low, high) -> 'H'|'L'|'N'|None
ingest/garmin/endpoints.py  thin garminconnect wrapper (import-guarded)
ingest/garmin/sync.py       daily sync worker (watermark, trailing-7d, 429 circuit breaker)
ingest/garmin/gdpr_import.py  GDPR ZIP importer (suffix dispatch)
ingest/garmin/fit_parser.py   FIT epoch/semicircle/enhanced fields (import-guarded)
ingest/labs/extract.py  tiered extractor (import-guarded)
ingest/labs/parse.py    two-layer LLM parse + Pydantic schema
ingest/labs/loinc_map.py  analyte-name -> LOINC resolver
ingest/labs/pipeline.py   orchestration
ingest/labs/verify.py     confidence + status lifecycle
llm/gateway.py       call_llm(provider, request) choke-point + egress consent + audit
llm/registry.py      MODEL_REGISTRY: alias -> ModelSpec
llm/tools.py         tool defs + adapters (toOpenAI/toAnthropic) + run_readonly_sql guard
llm/safety.py        crisis_short_circuit(text) + SYSTEM_PROMPT
llm/rag.py           chunk/embed/retrieve helpers
analytics/hrv.py readiness.py training_load.py sleep.py correlations.py rcv.py
repository/observations.py labs.py audit.py  (async DB access; upsert w/ priority guard)
api/deps.py          require_session(), get_db()
api/routers/{health,metrics,labs,chat,sync,settings}.py
```

Frontend lives in `apps/web/` (Next.js 16). Grafana in `grafana/`.
Alembic in `apps/api/alembic/`. Tests in `apps/api/tests/{unit,integration}/`,
E2E in `apps/web/e2e/`.

## DB model class names (`db/models.py`) ↔ tables (ARCHITECTURE.md §4)

| Class | Table |
|---|---|
| `MetricDefinitionRow` | `metric_definitions` |
| `Observation` | `observation` (hypertable) |
| `SampledObservation` | `sampled_observation` |
| `FhirResource` | `fhir_resources` |
| `LabResult` | `lab_results` |
| `Report` | `reports` |
| `RawPayload` | `raw_payloads` |
| `DocChunk` | `doc_chunks` |
| `AuditLog` | `audit_log` |
| `SyncState` | `sync_state` |
| `DerivedMetric` | `derived_metrics` |
| `ProviderConsent` | `provider_consent` |

Use SQLAlchemy 2.x `Mapped[...]`/`mapped_column`. TimescaleDB-specific DDL
(hypertables, continuous aggregates, columnstore, vector index) lives in Alembic
migrations, NOT in the ORM. Keep ORM models plain so they import on 3.11.

## Core shared types

```python
# normalize/normalizer.py
@dataclass(frozen=True)
class NormalizedPoint:
    metric_key: str
    loinc_code: str          # or local code
    code_system: str
    value_num: float | None
    value_text: str | None
    unit: str | None         # UCUM
    category: str
    effective_time: datetime # UTC
    effective_date: date     # source-local calendar date
    source: str              # gdpr_export | connect_api | lab_pdf | manual
    is_official: bool
```

`normalize_metric(metric_key, *, value=None, value_text=None, effective_time, effective_date, source, tz_offset_min=0)`
looks up `MATRIX`, applies any UCUM conversion, and returns a `NormalizedPoint`.
Both Garmin and lab pipelines MUST go through it.

## API response shapes (frontend depends on these)

- `GET /api/metrics/timeseries?loinc=8867-4&start=&end=&agg=avg|min|max|raw`
  → `{ "loinc": str, "unit": str, "points": [[epoch_ms:int, value:float], ...] }`
- `GET /api/metrics/today` → `{ "metrics": [{ "metric_key", "loinc", "display", "value", "unit", "as_of", "delta_7d", "is_official" }], "readiness": {...} }`
- `GET /api/labs?panel=&status=` → `{ "results": [{ "analyte_code","display","value","unit","ref_low","ref_high","interpretation","collected_at","verification_status","confidence" }] }`
- `POST /api/labs/{id}/verify` body `{ "status":"final"|"amended"|"entered-in-error", "value?":..., "unit?":... }`
- `GET /api/settings/consent` / `PUT /api/settings/consent` → `{ provider, opted_in }[]`
- `GET /api/settings/egress` → `{ "events": [{ "at","provider","model","host","input_tokens","output_tokens" }] }`
- `POST /api/chat` (SSE stream) body `{ "messages":[...], "model": "<alias>" }`

Frontend must be able to render entirely against MSW mocks of these shapes (for
local `next build` + Playwright without a backend).

## Coding standards

- Backend: ruff (E,F,I,UP,B,SIM), mypy-friendly, type hints, `structlog` logging.
- Frontend: TypeScript strict, ESLint flat config, Tailwind v4, dark-first,
  Okabe-Ito status palette (`--status-normal #009E73`, `--status-warning #E69F00`,
  `--status-critical #D55E00`, `--status-info #0072B2`), every status carries a
  non-color channel (icon + text).
- All timestamps stored UTC; bucket by source-local `effective_date`.
