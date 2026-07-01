# GarminDash — Master Architecture

**Status:** Authoritative single source of truth for the build team.
**Date:** 2026-07-02
**Owner:** Chief Architect
**Scope:** Single-user, local-first, self-hosted personal health data platform unifying Garmin wearable data and blood-lab PDFs under one clinical standard, with a local-first LLM assistant, Grafana dashboards, and hardened security.

---

## 1. Executive Summary & Health-Data Standard

### 1.1 What GarminDash is

GarminDash is a **single-user, local-first** personal health platform. It ingests two data sources — **Garmin wearable metrics** (via the unofficial Connect API for ongoing sync and a GDPR export ZIP for bulk backfill) and **blood-lab PDFs** (parsed and human-verified) — normalizes everything to one clinical standard, stores it in a TimescaleDB + pgvector Postgres, surfaces it through a dark-first Next.js dashboard and Grafana, and lets the user chat with a **local-default, cloud-opt-in** LLM grounded strictly in their own records. Cloud egress is default-off and gated at the network layer.

### 1.2 The committed standard: HL7 FHIR R4 + LOINC + UCUM

**Decision (final, no alternatives):**

- **Canonical model:** HL7 **FHIR R4 (4.0.1)**. Every ingested datum — Garmin metric or lab analyte — is normalized to a FHIR **Observation** (or DiagnosticReport/Specimen for labs). Target **US Core IG v9.0.0 (STU9)** profile shapes (Vital Signs, Laboratory Result, Patient, DiagnosticReport-lab). IPS (uv.ips v2.0.1) is an **on-demand export format only**, never storage.
- **Codes:** **LOINC** (`http://loinc.org`) is the primary code system for **all** Observations (labs + vitals + Garmin metrics). SNOMED CT is primary **only** for Condition/Procedure/AllergyIntolerance and qualitative `valueCodeableConcept` results (deferred; not in v1 scope for a labs+wearables app).
- **Units:** **UCUM** (`http://unitsofmeasure.org`), machine `code` + human `unit` on every `valueQuantity`.
- **OMOP CDM is explicitly rejected** as over-engineering for n=1. No OMOP export view.

**Storage-vs-standard split (critical):** FHIR JSONB is the source of truth for **labs, daily summaries/aggregates, and derived metrics**. High-frequency intraday wearable samples (per-second HR, 3-min Body Battery, HRV readings) go into **TimescaleDB hypertables keyed on the UTC instant** — they are **never** wrapped one-FHIR-resource-per-sample (volume explosion). Daily rollups bucketed by the source's **local calendar date** become FHIR Observations.

### 1.3 How Garmin metrics map to FHIR

Each Garmin daily-summary metric → one FHIR Observation with:
- `status='final'`, explicit `category` (`vital-signs` for HR/RHR/SpO2/temp/weight/resp-rate; `activity` for steps/sleep/floors/calories/distance; `survey` for composite readiness),
- `code.coding` = LOINC (or local code — see §1.5),
- `subject` → the single Patient,
- `effective[x]` = `effectiveDateTime` (point) or `effectivePeriod` (interval), bucketed by **Garmin local `calendarDate`** (wake date for sleep),
- `valueQuantity` with both `.code` (UCUM) and `.unit` + `system`,
- deterministic `id = sha1('garmin|'+userId+'|'+code+'|'+isoInstant)`.

Intraday streams (HR samples, stress, Body Battery, SpO2, respiration, HRV readings, per-second activity records) are stored in TimescaleDB hypertables/`sampled_observation`, **not** as individual FHIR resources.

### 1.4 How lab analytes map to FHIR

One PDF ≠ one DiagnosticReport. Split by **(specimen collection datetime + accession/order id)** → one **DiagnosticReport** per collection event (category `http://terminology.hl7.org/CodeSystem/v2-0074#LAB`, code = panel LOINC where known, `presentedForm`). Each analyte → one leaf **Observation** (category `laboratory`, LOINC code, `valueQuantity`, `referenceRange.low/high` as SimpleQuantity, `interpretation`), plus one **Specimen** and one **DocumentReference** for the PDF. The **trend time axis is always `effectiveDateTime = Specimen.collection.collectedDateTime`** (the draw date), never issued/report/verify date. Persisted atomically as a transaction Bundle with `urn:uuid` fullUrls.

### 1.5 The Coverage Matrix — the guarantee that "all health data is supported per the standard"

A single **`metric_definitions` table** (a.k.a. the coverage matrix) is the one source of coding truth, keyed by internal `metric_key`. Both the Garmin pipeline and the lab pipeline resolve codes through it. Every row asserts a **complete, standard-coded mapping**:

| Field | Meaning |
|---|---|
| `metric_key` | internal enum (e.g. `garmin.body_battery`, `lab.hba1c`) |
| `code_system` | `http://loinc.org` **or** a local CodeSystem URL |
| `code` | LOINC code **or** local code |
| `is_official` | `true` = LOINC/standard, `false` = local (provisional-visual flag in UI) |
| `ucum_code` / `ucum_display` | machine + human unit |
| `fhir_value_type` | Quantity / SampledData / CodeableConcept |
| `category` | vital-signs / activity / laboratory / survey |
| `native_unit` + `conversion` | source→UCUM conversion applied at parser boundary |
| `crosswalk_note` | for local codes: nearest-LOINC rationale / why no LOINC |

**Local CodeSystems (permanent, not placeholders):**
- `https://garmindash.local/fhir/CodeSystem/garmin-metrics` — Body Battery (`GD-BODYBATTERY`), all-day Stress (`GD-STRESS`), sleep score (`GD-SLEEPSCORE`), intensity minutes, training readiness/status/load, endurance/hill scores. UCUM `{score}` or `1`, **never `%`**.
- `https://garmindash.local/CodeSystem/hrv#rmssd` — Garmin HRV RMSSD (UCUM `ms`), with `Observation.method.text='rMSSD'`. **Never** LOINC 80404-7 (that is SDNN — a different statistic).
- `https://garmindash.local/sleep` — `sleep-efficiency`, `sleep-regularity-index`, per-stage % where no confirmed LOINC.
- `https://garmindash.local/fhir/CodeSystem/derived-metrics` — `readiness-score`, `training-load-ewma`, `acwr-ra-7-28`, `acwr-ewma-7-28`. UCUM `1`.

**Naming convention (committed to resolve the open question):** all local systems use `https://garmindash.local/CodeSystem/{domain}` going forward; the two legacy `.../fhir/CodeSystem/...` URLs above are retained as-is for the two named systems to avoid churn, and both forms are registered in a `NamingSystem` resource. A **LOINC release is pinned as a config constant (LOINC 2.81, Aug 2025)**; each code's display text is stored so a later upgrade cannot silently change meaning, and CI checks none of the chosen codes are deprecated at upgrade time.

**The provable guarantee:** a CI test (`test_coverage_matrix`) enumerates every metric the ingesters can emit (a static `MetricKey` enum) and asserts **each has exactly one `metric_definitions` row with a valid code + valid UCUM string** (validated with `@lhncbc/ucum-lhc` / `pglast`-style checks). Unknown JSON filename suffixes and `unknown_*` FIT fields are **logged loudly**, never silently dropped, so schema drift surfaces as a failing metric rather than lost data. "100% coverage green" = this test passes.

**Canonical code decisions (resolving open questions):**
- **Steps:** raw interval/session `55423-8` (UCUM `{steps}`); daily rollup `41950-7` (UCUM `/d`). Both retained; category `activity`.
- **SpO2:** `59408-5` (pulse oximetry), never `2708-6`/deprecated `2710-2`.
- **VO2max:** `60842-2` (UCUM code `mL/(kg.min)`, display `mL/kg/min`), `method`=device-estimated, `device`→Garmin. Verify `60842-2`/`92857-9` at build against the pinned LOINC release; fall back to a local code if absent.
- **Sleep:** total `93832-4`, deep `93831-6`, light `93830-8`, REM `93829-0` (valueQuantity seconds, UCUM `s`). Sleep efficiency/SRI = local codes. TST = deep+light+REM (Garmin has no total field).
- **HRV:** local `rmssd` (`ms`), never SDNN 80404-7.
- **BP:** ONE Observation `85354-9` with two components (systolic `8480-6`, diastolic `8462-4`), **no** top-level value[x].
- **Heart/respiratory rate UCUM = `/min`** (not `{beats}/min`) for US Core vital-signs conformance.

---

## 2. Final Tech Stack

| Layer | Choice | Version (pinned) |
|---|---|---|
| Language (backend) | Python | ≥3.12 (hard req of garminconnect) |
| API framework | FastAPI (async) | current stable |
| Frontend | Next.js App Router + React + TypeScript | next@16.2.x, react@19.2 |
| DB | PostgreSQL + TimescaleDB + pgvector | timescale/timescaledb-ha:pg17.10-ts2.28.1-oss, pgvector 0.8.4 |
| Garmin sync | python-garminconnect | 0.3.6 |
| FIT parser | garmin-fit-sdk (primary), fitdecode (fallback) | ≥21.208.0, ==0.11.0 |
| Migrations | Alembic | current |
| Lab table extract | Camelot (pdfium) + pdfplumber | camelot-py==2.0.0, pdfplumber≥0.11.10 |
| OCR | PaddleOCR (default), Tesseract (fallback) | current |
| Fuzzy match | rapidfuzz (MIT) | current |
| LOINC embed | sentence-transformers all-MiniLM-L6-v2 | 384-dim |
| LLM router | LiteLLM SDK (in-process) | **litellm==1.80.11** (EXCLUDE 1.82.7/1.82.8 — supply-chain compromise) |
| Local LLM | Ollama → Qwen3-32B Q4_K_M | via `ollama_chat/` |
| Local high-throughput | vLLM (opt-in, FP8, Blackwell) | nightly cu128 |
| Cloud LLM (opt-in) | Anthropic (claude-haiku-4-5 default), OpenAI | official SDKs |
| Chat UI | Vercel AI SDK + AI Elements | `ai` v5 (pin exact major) |
| Data fetching | TanStack Query | 5.101.x |
| Dense charts | uPlot | uplot@1.6.32 |
| Declarative charts | Recharts | recharts@3.9.x |
| Table | @tanstack/react-table | 8.21.3 |
| Virtualization | @tanstack/react-virtual | 3.14.x |
| Heatmaps | @uiw/react-heat-map | 2.3.4 |
| Stats | simple-statistics (FE), statsmodels≥0.14 + pymannkendall + pingouin (BE) | 7.9.2 / current |
| Components | shadcn/ui + Tailwind v4 + Radix + next-themes | tailwind v4 |
| Dashboards | Grafana + core postgres datasource | pin stable 12.x tag at build |
| Embeddings | nomic-embed-text-v1.5 (768-dim, Ollama) | halfvec(768) |
| Reranker | bge-reranker-v2-m3 | via local TEI service |
| At-rest encryption | LUKS2 (Linux prod) / FileVault (macOS dev) | argon2id + aes-xts-plain64 |
| Secrets | SOPS + age | sops v3.13.x |
| Backups | restic | 0.19.0 |
| Auth | iron-session + @node-rs/argon2 | iron-session v8.0.1 |
| Scheduler | supercronic (Go static binary) | current |
| Logging | structlog | 26.1.x |
| Metrics (opt-in) | prometheus-fastapi-instrumentator | 8.0.x |
| CI | GitHub Actions + uv | setup-uv@v8.1.0 |
| Tests | pytest + Hypothesis + testcontainers + Playwright + MSW | testcontainers 4.x, Playwright 1.x, MSW 2.x |

**Deployment target decision:** production runs on a **Linux host** (LUKS2 FDE + systemd timers). macOS is dev-only and relies on FileVault; the at-rest gap on macOS is documented and accepted for dev.

---

## 3. System Architecture

### 3.1 Services

| Service | Responsibility | Networks | Published ports |
|---|---|---|---|
| **timescaledb** | Postgres 17 + TimescaleDB 2.28 + pgvector. Canonical store: FHIR JSONB, hypertables, embeddings, audit, sync_state. | data | none |
| **api** | FastAPI. Serves FHIR + query tools to frontend, owns repository/normalizer layer, LLM gateway choke-point, auth (`requireSession`), audit writes. Only cross-tier service. | edge, app, data | none (behind proxy) |
| **sync-worker** | supercronic + Garmin sync CLI. Daily pull, GDPR ZIP importer, backfill reconciliation. Shares backend image/env/DB. | app, data | none |
| **lab-parser** | PDF extract → parse → LOINC map → units → verify queue. Calls llm-gateway. | app, data | none |
| **llm-gateway** | LiteLLM in-process router (or thin service): local-default, cloud-opt-in behind egress gate, per-call audit. | app **only** | none |
| **frontend** | Next.js 16 dashboard + chat. SSR. | edge | 3000 (loopback) |
| **grafana** | Early-visibility dashboards, provisioned as code. | edge, data | 3001→3000 (loopback) |
| **backup** | restic local repo (offsite opt-in). pg_dumpall + file blobs. | data | none |
| **egress-proxy** | Squid SNI-allowlist sidecar (`.openai.com`, `.anthropic.com` only). | egress **only** | none |

### 3.2 Networks (Docker bridge)

- **edge** (bridge): frontend, api, grafana. Reverse proxy nginx-unprivileged on 8443 bound to `127.0.0.1`.
- **app** (bridge, outbound-capable via egress-proxy): api, sync-worker, lab-parser, llm-gateway.
- **data** (bridge, `internal: true`): timescaledb, api, sync-worker, lab-parser, grafana, backup. **Postgres has NO `ports:` mapping** — reachable only by service DNS.
- **egress** (non-internal): **only** egress-proxy attaches. App reaches cloud LLM via `HTTPS_PROXY=http://egress-proxy:3128`.

**Kill-switch:** deny-by-default at the network layer. `llm-gateway` never joins `data` or `edge`. Any container dual-homed onto a non-internal network defeats the switch — a CI reachability test asserts every non-proxy container cannot reach an external host (curl 1.1.1.1 times out).

### 3.3 Compose invariants

- Every image tag pinned; first-party images tagged by git SHA. No floating tags.
- **timescaledb data volume mounts at `/home/postgres/pgdata/data`** (the `-ha` image path — the #1 data-loss pitfall). Bootstrap runs `CREATE EXTENSION timescaledb; CREATE EXTENSION vector;`.
- Hardening on every service: non-root `user:`, `read_only: true`, `cap_drop:[ALL]`, `security_opt:["no-new-privileges:true","apparmor=docker-default"]`, `pids_limit`, memory limits. Postgres under read_only needs tmpfs `/tmp` **and** `/var/run/postgresql` plus writable pgdata.
- Healthcheck: `["CMD-SHELL","pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]`, interval 10s, retries 5, start_period 30s (doubled `$$` mandatory).
- `depends_on: {condition: service_healthy, restart: true}` on all DB-dependent services; lab-parser also gates on llm-gateway `/health`.
- `restart: unless-stopped` on long-lived services; `on-failure` for batch. grafana/backup behind Compose profiles.

---

## 4. Database Schema

All health data lives in one PostgreSQL 17 + TimescaleDB + pgvector instance. **FHIR JSONB is the source of truth for labs/summaries/derived; hypertables hold intraday + the canonical numeric fact table.** Alembic order per revision: extensions first → create_table → create_hypertable (while empty) → vector index LAST in `autocommit_block()` with `CREATE INDEX CONCURRENTLY`. `include_object` filter in `env.py` suppresses TimescaleDB's auto time-index drop.

### 4.1 `metric_definitions` (coverage matrix — dimension table)

```
metric_key       TEXT PRIMARY KEY        -- internal enum
code_system      TEXT NOT NULL           -- http://loinc.org | local URL
code             TEXT NOT NULL
is_official      BOOLEAN NOT NULL
display          TEXT NOT NULL           -- stored LOINC/local display (pin release)
ucum_code        TEXT NOT NULL
ucum_display     TEXT NOT NULL
fhir_value_type  TEXT NOT NULL           -- Quantity|SampledData|CodeableConcept
category         TEXT NOT NULL           -- vital-signs|activity|laboratory|survey
native_unit      TEXT
conversion       JSONB                   -- {op, factor, offset}
crosswalk_note   TEXT
loinc_version    TEXT NOT NULL           -- e.g. '2.81'
```
Drives BOTH pipelines. `is_official=false` renders as a "provisional" visual badge in the UI.

### 4.2 `observation` (canonical numeric fact table — hypertable)

Narrow/long EAV, partitioned on **time only**, chunk 7 days.
```
effective_time   TIMESTAMPTZ NOT NULL    -- UTC canonical
effective_date   DATE NOT NULL           -- source LOCAL calendarDate (bucketing key)
tz_offset_min    INTEGER
user_id          BIGINT NOT NULL
metric_id        INTEGER NOT NULL REFERENCES metric_definitions
loinc_code       TEXT NOT NULL           -- denormalized for Grafana/query
series_offset    INTEGER NOT NULL DEFAULT 0   -- 0=daily rollup; seconds-into-day=intraday
group_id         UUID                    -- multi-component (BP)
source           TEXT NOT NULL           -- gdpr_export|connect_api|lab_pdf|manual
source_priority  SMALLINT NOT NULL       -- connect=20, gdpr=10, lab/manual=30
value_num        DOUBLE PRECISION
value_text       TEXT
value_code       TEXT
value_bool       BOOLEAN
unit             TEXT
method           TEXT
context          TEXT                    -- nocturnal|spot for HRV
raw_ingestion_id BIGINT NOT NULL REFERENCES raw_payloads
source_ref       TEXT                    -- vendor activityId/summaryId (audit only)
ingested_at      TIMESTAMPTZ NOT NULL DEFAULT now()
```
- `SELECT create_hypertable('observation', by_range('effective_time', INTERVAL '7 days'))`.
- **UNIQUE (effective_date, user_id, loinc_code, series_offset)** — the dedup anchor **and** query index; TimescaleDB requires the time-ish column in every unique index. `series_offset` uses non-NULL sentinel 0 for daily rows (NULLs are not deduped).
- Composite index `(user_id, metric_id, effective_time DESC) INCLUDE (value_num, unit)`.
- CHECK/trigger: exactly one `value_*` non-null per row, matching the metric's `fhir_value_type`.
- Columnstore: `compress_segmentby='metric_id', compress_orderby='effective_time DESC'`; `CALL add_columnstore_policy('observation', after => INTERVAL '14 days')`. **No retention policy — lifetime record.**

### 4.3 `sampled_observation` (waveform/high-freq — hypertable)

FHIR SampledData for beat-to-beat HR, HRV RR-intervals, sleep-stage vectors, stress.
```
effective_time TIMESTAMPTZ NOT NULL, user_id, metric_id,
origin DOUBLE PRECISION, period_ms DOUBLE PRECISION, factor DOUBLE PRECISION,
lower_limit, upper_limit, dimensions INTEGER,
data FLOAT4[] (or compressed bytea per window),
raw_ingestion_id BIGINT NOT NULL
```
Never exploded to one EAV row per sample.

### 4.4 `fhir_resources` (JSONB source of truth for labs/summaries/derived)

```
resource_id   TEXT PRIMARY KEY         -- deterministic (sha1) or urn:uuid
resource_type TEXT NOT NULL            -- Observation|DiagnosticReport|Specimen|DocumentReference|Patient|Binary|Provenance
resource      JSONB NOT NULL
-- STORED generated columns for hot paths (declare STORED explicitly; PG18 defaults VIRTUAL):
loinc_code    TEXT GENERATED ALWAYS AS (resource #>> '{code,coding,0,code}') STORED,
effective     TIMESTAMPTZ GENERATED ALWAYS AS ((resource #>> '{effectiveDateTime}')::timestamptz) STORED,
value_num     NUMERIC GENERATED ALWAYS AS ((resource #>> '{valueQuantity,value}')::numeric) STORED,
value_unit    TEXT,
status        TEXT,
row_hash      TEXT
```
- btree on each generated column; one `GIN (resource jsonb_path_ops)` per table.
- **`fhir_coding` token side-table** (`resource_id, system, code`) populated by trigger — `coding[0]` alone misses secondary codes.
- ON CONFLICT (resource_id) DO UPDATE for idempotent upsert (FHIR PUT semantics). **Never reassemble a resource from columns — always return the stored JSONB.**

### 4.5 `lab_results` (hypertable, partitioned on collected_at)

Relational mirror for fast trend queries (in addition to the FHIR JSONB):
```
collected_at TIMESTAMPTZ NOT NULL, user_id, analyte_code TEXT (LOINC),
analyte_system TEXT DEFAULT 'http://loinc.org',
value_num DOUBLE PRECISION, value_text TEXT, unit TEXT,
reference_low, reference_high DOUBLE PRECISION, reference_text TEXT,
interpretation_flag TEXT, specimen TEXT,
verification_status TEXT NOT NULL DEFAULT 'preliminary',
gd_confidence DOUBLE PRECISION, gd_confidence_signals JSONB,
source_report_id BIGINT REFERENCES reports, fhir_resource_id TEXT,
ingest_key CHAR(64) UNIQUE NOT NULL
```
Index `(user_id, analyte_code, collected_at)`. **Trend queries filter `verification_status IN ('final','amended','corrected')`** at the DB layer.

### 4.6 `reports` (lab PDF provenance)

```
id BIGSERIAL PK, user_id, source_pdf_hash CHAR(64) UNIQUE,
lab_name TEXT, vendor TEXT, report_date DATE,
binary_resource_id TEXT, extracted_text TEXT COMPRESSION lz4,
page_count INT, created_at TIMESTAMPTZ
```

### 4.7 `raw_payloads` (append-only provenance)

```
id BIGSERIAL PK,
content_hash BYTEA UNIQUE NOT NULL,   -- SHA-256 of ORIGINAL raw bytes, not re-serialized jsonb
metric TEXT, source_date DATE, source TEXT,
payload_json JSONB COMPRESSION lz4,
payload_pdf BYTEA, payload_text TEXT COMPRESSION lz4,
ingested_at TIMESTAMPTZ DEFAULT now()
```
`INSERT ... ON CONFLICT (content_hash) DO NOTHING` → idempotent backfill/replay. Every normalized row carries `raw_ingestion_id` FK (NOT NULL).

### 4.8 `embeddings` / `doc_chunks` (pgvector)

```
id BIGSERIAL PK, chunk_text TEXT, source_doc_id BIGINT,
effective_date TIMESTAMPTZ, loinc_codes TEXT[], doc_type TEXT,
embedding HALFVEC(768), model TEXT, dim INT, metadata JSONB
```
- `CREATE INDEX ON doc_chunks USING hnsw (embedding halfvec_cosine_ops)` (m=16, ef_construction=64).
- btree on `effective_date`, GIN on `loinc_codes` for metadata pre-filter.
- nomic prefixes mandatory (`search_document:` / `search_query:`), Ollama `num_ctx=8192`. Model+dim stored per row; re-embed on model change.

### 4.9 `audit_log` (FHIR AuditEvent hypertable, append-only)

```
id BIGSERIAL, recorded TIMESTAMPTZ NOT NULL, type_code, subtype_code,
action CHAR(1),                       -- C/R/U/D/E
outcome SMALLINT,                     -- 0/4/8/12 numeric
outcome_desc, agent_who, agent_requestor BOOLEAN,
agent_network_address, agent_network_type SMALLINT,
source_observer, purpose_of_event,
provider TEXT, model TEXT, is_egress BOOLEAN, egress_host TEXT,
request_hash CHAR(64), response_hash CHAR(64),   -- SHA-256 of REDACTED prompt; store hashes not PHI
input_tokens INT, output_tokens INT, cached_tokens INT,
latency_ms INT, status TEXT,
entities JSONB, metadata JSONB,
prev_hash CHAR(64), row_hash CHAR(64)  -- sha256(prev_hash || canonical_json(row))
```
Hypertable on `recorded`. `REVOKE UPDATE, DELETE` from app role. Retain ≥6 years. Written at TWO choke points: repository layer + LLM gateway.

### 4.10 `sync_state`

```
user_id BIGINT, source TEXT,
watermark_date DATE, last_sync_at TIMESTAMPTZ, last_sync_status TEXT,
circuit_open BOOLEAN DEFAULT false, backoff_until TIMESTAMPTZ,
consecutive_login_failures INT DEFAULT 0
PRIMARY KEY (user_id, source)
```

### 4.11 `derived_metrics`

Materialized recursive/EWMA outputs (readiness, ACWR-EWMA, training load), stored as FHIR Observations (`derivedFrom`, private CodeSystem, UCUM `1`) in `fhir_resources` AND mirrored here for fast plotting:
```
effective_date DATE, user_id, metric_key TEXT, value_num DOUBLE PRECISION,
inputs JSONB, computed_at TIMESTAMPTZ, PK (effective_date, user_id, metric_key)
```

### 4.12 `provider_consent`

```
provider TEXT PRIMARY KEY, opted_in BOOLEAN, consented_at TIMESTAMPTZ, consent_version TEXT
```

### 4.13 Continuous aggregates

Hierarchical cascade on `observation`: raw → **daily** (`time_bucket '1 day'`, `materialized_only=false` for live today) → **weekly** (`7 days`) AND **monthly** (`1 month`) BOTH built directly on daily (never weekly-on-monthly; fixed-on-variable is illegal). `add_continuous_aggregate_policy` with `start_offset` large enough for late Garmin/lab backfill. Dashboards serve from CAggs, never raw multi-year scans. 1-hour CAggs for HR/steps/HRV feed overview dashboards.

---

## 5. Garmin Ingestion

Adapter-based ingest layer, two sources → one normalization pipeline → raw_payloads → hypertables (intraday) + FHIR Observations (daily).

### 5.1 Source A — daily sync (python-garminconnect 0.3.6)

**Auth (once):** one-time interactive bootstrap on the user's machine: `Garmin(email, pw, prompt_mfa=lambda: input('MFA: ')).login(TOKENSTORE)`, persisting `~/.garminconnect` (OAuth1 **and** OAuth2, mode 0600 — persisting both guards GH #312) to a Docker volume. Every scheduled run does `Garmin().login(TOKENSTORE)` to resume. **Never credential-login on a schedule** (the #1 cause of multi-day 429 lockouts). Credential re-login only when the OAuth1 refresh token (~1yr) is truly expired.

**Cadence:** once/day default (04:00 container-local via supercronic `0 4 * * * python -m garmindash.sync_garmin`), max 4 pulls/day ≥4-6h apart. Space endpoint calls 0.5-1s. Rely on library `retry_attempts=3` for transient 5xx only, **never** for 429.

**Rate-limit policy:** 429 = hard multi-day per-account backpressure. On 429: STOP all Garmin calls, do NOT retry login, set `backoff_until` ≥24h (24h→48h exponential). Circuit breaker: after 1-2 failed credential logins, `circuit_open=true`, disable auto-login, surface UI "re-auth required".

**Sync window:** compute from `watermark_date` through **yesterday** (never finalize "today"), PLUS re-fetch a **trailing 7-day window** every run (device day + Body Battery/steps/sleep keep updating). Chunk wide-range getters to ≤27 days.

**Endpoints (per date):** `get_sleep_data`, `get_heart_rates`, `get_stress_data`/`get_all_day_stress`, `get_hrv_data` (→dict|None), `get_spo2_data`, `get_respiration_data`, `get_rhr_day`, `get_training_readiness` (list — take `AFTER_WAKEUP_RESET`), `get_max_metrics`, `get_user_summary`, `get_intensity_minutes_data`, `get_floors`. **Range getters:** `get_daily_steps` (auto-chunks), `get_body_battery(start,end)` (~3-min samples), `get_body_composition`, `get_activities_by_date(start,end)`. **Never** `get_activities(offset,limit)` for date windows.

**Activities (FIT = source of truth):** enumerate IDs via `get_activities_by_date` → `download_activity(id, ActivityDownloadFormat.ORIGINAL)` returns a ZIP → unzip → parse `.fit` with garmin-fit-sdk (`apply_scale_and_offset=True, enable_crc_check=True`), then **inspect the returned `errors` list** (`read()` collects errors, does not raise). FIT epoch: `unix = fit_ts + 631065600`. Semicircles→deg: `sc * 180 / 2147483648`. Reconstruct `timestamp_16` manually. Prefer `enhanced_speed`/`enhanced_altitude` and session/lap summaries over recomputation. Per-second records → TimescaleDB; Connect IQ dev fields → JSONB.

**Sentinel handling:** stress `-1` (no data)/`-2` (too much motion) → drop/flag, never store as 0. `get_hrv_data`→None (unsupported/insufficient baseline) → skip. Empty daily response = "synced, no data" → **advance watermark**; transport/auth error → **do not advance** (retry).

### 5.2 Source B — GDPR ZIP importer (drop-zone)

User manually requests the export at Garmin's data-management page (~hours to 30 days GDPR SLA; download link expires in a few days — UI copy says "download promptly"). GarminDash **never** triggers/polls it. Drop-zone accepts the nested-ZIP (`DI_CONNECT` root). Importer:
- **Dispatch on filename suffix; iterate ALL `DI-Connect-*` dirs** (folder set is account/device-dependent — never hard-code). Paths: `DI-Connect-Aggregator/UDSFile_*.json` (richest daily rollups), `DI-Connect-Wellness/*_sleepData.json` etc., `DI-Connect-Fitness-Uploaded-Files/` raw `.fit` (often double-zipped), `DI-Connect-Metrics/MetricsMaxMetData_*.json` (VO2max), `DI-Connect-User/user_profile.json` (tz/units).
- `effective_date = record.calendarDate` verbatim — **never** the filename epoch.
- Log any unknown suffix / `unknown_*` FIT field.

### 5.3 Idempotency & backfill reconciliation

**One source-agnostic upsert** for both sources:
```sql
INSERT ... ON CONFLICT (effective_date,user_id,loinc_code,series_offset)
DO UPDATE SET value_num=EXCLUDED.value_num, ...
WHERE EXCLUDED.source_priority >= observation.source_priority;
```
Column-inference form (TimescaleDB rejects `ON CONFLICT ON CONSTRAINT`). **Source priority:** connect_api=20 (wins recent/corrected days), gdpr_export=10 (wins deep history the API can't return), lab/manual=30. Idempotency comes solely from the unique key + priority guard — re-imports are no-ops. FHIR Observations use deterministic `id` + `ON CONFLICT (resource_id) DO UPDATE` with a content `row_hash` for no-op re-runs. Normalize to LOINC+UCUM at the parser edge before upsert; the upsert layer sees only canonical codes.

---

## 6. FHIR / LOINC / UCUM Mapping Strategy

### 6.1 Shared normalizer

One `metric_definitions` table (§4.1) drives Garmin and lab pipelines. Both funnel through a normalizer yielding `{code_system+code, ucum_code, ucum_display, category, is_official, raw_provider_value}`. The dashboard uses `is_official` to visually distinguish standardized vs provisional data.

### 6.2 Anchor codes (canonical, committed)

**Vitals:** HR `8867-4` `/min`; RHR `40443-4` `/min`; resp `9279-1` `/min`; temp `8310-5` `Cel`; skin temp `8331-1` `Cel`; SpO2 `59408-5` `%`; weight `29463-7` `kg`; height `8302-2` `cm`; BMI `39156-5` `kg/m2`; systolic `8480-6` / diastolic `8462-4` `mm[Hg]`; BP panel `85354-9`.
**Activity:** steps interval `55423-8` `{steps}` / daily `41950-7` `/d`; sleep total `93832-4`/deep `93831-6`/light `93830-8`/REM `93829-0` (`s`); efficiency local `%`.
**Labs:** glucose `2345-7`, total chol `2093-3`, HDL `2085-9`, LDL calc `13457-7`, triglycerides `2571-8`, creatinine `2160-0`, eGFR `62238-1`, ALT `1742-6`, TSH `3016-3` `m[IU]/L`, HbA1c `4548-4` `%`, ferritin `2276-4`, hemoglobin `718-7`. Panels: CBC `58410-2`, CMP `24323-8`, BMP `24320-4`, lipid `57698-3`, hepatic `24325-3`.
**Local:** Body Battery/stress/sleep-score/training-load/readiness → `garmin-metrics` `{score}`/`1`; RMSSD → `hrv#rmssd` `ms`; VO2max `60842-2` `mL/(kg.min)`.

### 6.3 UCUM validity (case-sensitive traps)

Valid: `mm[Hg]` (not `mmHg`), `kcal` (not `[Cal]`), `kg/m2` (not `kg/m^2`/`kg/m²`), `/min` (not `bpm`/`beats/min`), `Cel`, `ms`, `%`, `{steps}`, `10*3/uL` (asterisk exponent, not `^`/`K/uL`), `m[IU]/L`, `mL/(kg.min)` (period = multiply). Every unit validated at ingest with `@lhncbc/ucum-lhc` / NLM UCUM REST.

### 6.4 Interpretation & reference ranges

`interpretation` computed server-side at ingest (`value<low→L`, `value>high→H`, else `N`) using `http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation`. `HH/LL/AA` only from explicit critical thresholds. `referenceRange` holds bounds only (`low`/`high` SimpleQuantity, or `text` for one-sided like "LDL <100"). Resolve the single applicable range by sex + age-at-specimen. Satisfy obs-3/obs-6/obs-7/vs-1.

### 6.5 Coverage-matrix CI assertion

`test_coverage_matrix` iterates the static `MetricKey` enum, asserts each has one `metric_definitions` row with valid code + valid UCUM, and that display text matches the pinned LOINC release. Unknown suffixes/fields fail loudly. This is the acceptance gate for "100% coverage green."

---

## 7. Lab PDF Parsing Pipeline

Linear, deterministic-first, opt-in cloud escalation. Modules: `extract/`, `normalize/`, `fhir/`, `dedup/`, `review/`.

### 7.1 Extract (tiered)

- **Vendor detect** by header/footer regex (LabCorp / Quest / hospital LIS) → column profile. **Quest CRITICAL:** abnormality = value placement in the "OUT OF RANGE" column, no H/L letter — a LabCorp flag-letter parser would mark all Quest abnormals normal. Detect columns by header keyword + token regex, never fixed indices.
- **Stage 0:** native-vs-scanned gate via `pdfplumber page.chars` emptiness.
- **Stage 1 (native tables):** Camelot 2.0 (pdfium) `flavor='lattice'`, `process_background=True`, `copy_text=['h','v']`, `split_text=True`, `line_scale=40`. On `parsing_report.accuracy<90` or `whitespace>30` → retry `flavor='network'/'auto'`.
- **Stage 2 (borderless):** pdfplumber `extract_tables(strategy='text')` + `extract_text(layout=True)`.
- **Stage 3 (scanned):** local OCR (PaddleOCR default, Tesseract fallback).
- **Stage 4 (frontier vision, opt-in, egress-gated):** Claude Sonnet (low hallucination — preferred for clinical values) / Gemini Flash (cost). Triggered ONLY by router: image-only+low OCR conf, multi-column/rotated, validation-gate failure, or explicit request.

**License bans:** PyMuPDF (AGPL) not bundled; tabula-py (JVM) excluded; fuzzywuzzy (GPL) → rapidfuzz (MIT). Provenance captured per row: tool+version, page, bbox, raw string, PDF hash.

### 7.2 Parse (two-layer LLM, never single-pass)

- **Layer 1:** grammar-constrained LLM emits **verbatim strings only** (no LOINC, no UCUM, no computed flags). Schema single-sourced from ONE Pydantic v2 model via `model_json_schema()` + strict-transform (inject `additionalProperties:false`, full `required`). Fixed analyte object: `{analyte_name, value|null, value_text|null, unit(verbatim), reference_range{low,high,low_inclusive,high_inclusive,text}, flag∈[H,L,HH,LL,A,N,null], specimen_date, page}`, Pydantic validator enforces exactly-one-of(value, value_text). Treat `stop_reason` refusal/max_tokens as failure → retry/chunk. **Strict mode does NOT enforce min/max — Pydantic second pass mandatory.**
- **Layer 2 (deterministic):** normalize units→UCUM (case-sensitive lookup), reference ranges (normalize unicode dashes first), flags→interpretation. **Recompute** flag from value vs range; HH/LL only from explicit critical marker; on printed-vs-computed mismatch → `needs_review`.

### 7.3 LOINC map

(1) persistent local override map first → (2) all-MiniLM-L6-v2 embedding index in pgvector over LONG_COMMON_NAME+RELATEDNAMES2+CONSUMER_NAME → (3) rapidfuzz `token_set_ratio` re-rank → (4) NLM Clinical Tables LOINC API (egress-gated, positional JSON array parsed by index). Regenstrief `fhir.loinc.org $lookup` = opt-in validation only. **Auto-accept only when** score high AND unit compatible with candidate's `EXAMPLE_UCUM_UNITS` AND SYSTEM/specimen disambiguates (serum vs plasma vs urine differ only in SYSTEM axis). Otherwise queue for confirmation.

### 7.4 Units normalize + FHIR + dedup

Conversions gated behind LOINC identity (glucose 0.0555, chol 0.0259, creatinine 88.42), never a generic table. Split by (collection datetime + accession) → DiagnosticReports; each analyte a leaf Observation with `effectiveDateTime = specimen collectedDateTime` (never issued/report date). **Dedup key** = SHA-256 over RFC 8785 (JCS) canonical JSON of `{patient_id, code_system, code, effective(ISO date-truncated), value(normalized), unit(canonical UCUM), specimen?, component_key?}`. Enforced via Postgres `ingest_key CHAR(64) UNIQUE + ON CONFLICT`; FHIR `ifNoneExist` secondary guard only (HAPI conditional-create race). Persist DocumentReference + DiagnosticReport + Observations + Specimen + Binary atomically as a transaction Bundle.

### 7.5 Verification workflow (HITL)

Confidence is **multi-signal, never token-logprob** (Anthropic exposes none; logprobs only 0.705 AUC on OCR noise). `gd_confidence` = weighted blend of model self-report + deterministic signals (LOINC resolved, UCUM valid+convertible, value in physiologic/reference range, OCR-artifact-clean, multi-pass agreement). Signals + source page/bbox stored so the reviewer sees which signal failed.

Lifecycle keyed to `Observation.status`:
- Parsed rows START `preliminary`.
- **Three-bucket routing:** `≥0.95` AND all hard gates pass → auto `final`; `0.70-0.95` or any soft-gate fail → review queue (pre-filled form: value + UCUM dropdown + LOINC autocomplete + PDF snippet); `<0.70` or hard-gate fail → needs-manual (still pre-fill best guess). Thresholds configurable per-analyte.
- Human approve → `final`; edit of a final → `amended` (sub-code `corrected`) with `derivedFrom`/`replaces`; reject → `entered-in-error` (soft, keeps audit, never hard-delete).

**Trend safety invariant (DB layer, not just UI):** trend/aggregate queries filter `status IN ('final','amended','corrected')` and exclude preliminary/cancelled/entered-in-error. Unverified values never move a trendline.

---

## 8. LLM Layer

### 8.1 Provider abstraction (LiteLLM in-process)

`litellm==1.80.11` (EXCLUDE 1.82.7/1.82.8), `litellm.drop_params=True` at import. One `callLLM(provider, req)` choke-point speaking OpenAI schema to all backends via model-string prefix: `ollama_chat/<m>` (default, `http://localhost:11434`), `openai/<m>`, `anthropic/<m>`, vLLM via `openai/` + api_base ending `/v1`. Catch `litellm.exceptions` (RateLimit/APIConnection/Timeout/ContextWindowExceeded) → fall back to local model.

### 8.2 Model registry & picker

Settings map `{alias → {model, api_base, api_key_env, is_local, is_egress}}`. Default alias → `ollama_chat/qwen3:32b` (Qwen3-32B Q4_K_M, native tools + `<think>` — strip before FHIR parsing). Cloud opt-in: Anthropic `claude-haiku-4-5` default (escalate to `claude-opus-4-8` on demand), OpenAI `gpt-*`. Model IDs are config constants (no date suffixes — aliases 404 with dates). Anthropic: `thinking:{type:'adaptive'}` + `output_config:{effort:'high'}`; never send budget_tokens/temperature/top_p (400). In-conversation picker via `PromptInputModelSelect`, passed **per-request** via `sendMessage(text,{body:{selectedModel}})` (avoids the stale-transport-body bug vercel/ai#7109). Keys never in client code.

### 8.3 Tool-calling DB access with guardrails

Canonical tool type `{name, description, parameters(JSON Schema)}`, two adapters (toOpenAIChat nests under `function`; toAnthropic renames `parameters`→`input_schema`). Normalize responses to `{id, name, args}` — JSON.parse OpenAI/local `arguments` string in try/catch, use Anthropic `input` object directly. For streamed tool turns, reassemble via `litellm.stream_chunk_builder(chunks, messages=messages)` before executing.

DB access = **narrow parameterized query tools** (`get_metric_timeseries(loinc,start,end,agg)`, `get_latest_labs(loinc_codes[])`, `get_daily_metrics`) bound as `$1/$2`. ONE guarded `run_readonly_sql(sql)` escape hatch: parse with `pglast` (Python) → assert single `SelectStmt` → deny non-SELECT → inject `LIMIT 1000` → execute on the `llm_readonly` role inside `BEGIN READ ONLY; SET LOCAL statement_timeout='10s'; ... ROLLBACK`. Dedicated role: `GRANT SELECT` only + `default_transaction_read_only=on` + `statement_timeout='10s'`; the SELECT-only grant is the load-bearing control. All guards server-side.

### 8.4 RAG

Two-path split: (1) **structured** lab analytes → FHIR Observation rows answer exact date/analyte and numeric-trend queries with **no embeddings**; (2) **narrative** report text chunked (256-512 tokens, 20% overlap), embedded with nomic (`search_document:`/`search_query:`, num_ctx=8192) into `doc_chunks.embedding halfvec(768)` HNSW cosine. Route by intent — numeric questions from structured rows, qualitative from RAG. Retrieval = metadata pre-filter (`effective_date BETWEEN … AND loinc_codes && ARRAY[…]`) + vector ANN, RRF fuse (k=60) with full-text, rerank top ~20 with bge-reranker-v2-m3 → top 3-5. Never embed numeric values as prose.

### 8.5 Context strategy

Tool-fetch on demand, NOT stuffing. System prompt = static safety sections + compact "latest snapshot" (flat rows: LOINC | display | latest value+UCUM | timestamp | 7d trend). Flatten FHIR to CSV-like rows (never raw Observation JSON — 393 tokens each). Keep effective context 4K-32K. Feed the LLM **derived, baseline-relative** context (z-scores, SWC bands, RCV thresholds, BH q-values), never raw single readings or population norms. Gate Anthropic prompt caching (`cache_control ephemeral`) on `provider==anthropic` only.

### 8.6 Safety prompt & crisis

**Deterministic crisis short-circuit runs BEFORE the model:** regex/classifier scans input for self-harm/emergency language → bypass LLM, return fixed crisis card (988 call/text; Crisis Text Line HOME→741741; 911; 988lifeline.org chat). Emergency-symptom carve-out (chest pain, FAST/stroke, breathing, anaphylaxis, severe bleeding) → advise emergency services, stop analysis. Safety never depends on model capability.

Fixed versioned system prompt (labeled ROLE, NON-DIAGNOSTIC BOUNDARIES, DATA-GROUNDING, UNCERTAINTY, ESCALATION, CRISIS, STYLE), identical across providers. Cite ONLY the user's own FHIR records inline (metric, value+unit, date, LOINC); forbid external study/URL citations. Wrap ingested data in a delimited **untrusted DATA block**, re-assert non-diagnostic + crisis rules AFTER the block. FDA general-wellness safe-harbor: never emit specific diagnosis or drug/dose.

### 8.7 Egress opt-in + per-call audit

Cloud is default-off, gated per-provider. Inside `callLLM`, if provider is cloud, **re-read** `provider_consent.opted_in==true` on every call (never cache the decision — avoid TOCTOU) BEFORE constructing the client; classify `is_egress` off the provider enum, not the URL. Per-request human consent surfaces exactly what PHI is sent; never silent local→cloud fallback (fail closed). Every call (local and cloud) writes an append-only, hash-chained `audit_log` row from the SDK usage object; redact PHI before egress (keep only LOINC+UCUM+values), keep the redaction map local. Dashboard surfaces an `is_egress=1` "what left your device" view. Disable OTel/Langfuse prompt-content capture.

---

## 9. Frontend / UX

### 9.1 Framework & data layer

Next.js 16 (16.2.x) App Router + React 19.2 + TypeScript. Server Components default; interactivity in `"use client"` leaf components. **Params/searchParams are Promises — must `await`.** Cache Components (dynamicIO) on; dynamic-by-default; `use cache` + cacheLife + cacheTag only on immutable historical aggregates, tagged per-metric for surgical `revalidateTag` on ingest. TanStack Query v5 RSC hydration (per-request QueryClient via `cache()` on server, singleton in browser, `prefetchInfiniteQuery` in Server Component → `HydrationBoundary` + `dehydrate()`), `staleTime=60_000`. Time-window **cursor** pagination (FHIR Bundle next-link as pageParam), DOM virtualization via react-virtual, server-side downsampling (LTTB / TimescaleDB `time_bucket`).

### 9.2 Pages & navigation

Route group `app/(dashboard)/` with 8 top-level routes:

| Route | Purpose | Chart lib |
|---|---|---|
| `/` **Today** | KPI snapshot, readiness gauge, latest labs | stat cards + Recharts RadialBar |
| `/trends` **Trends** | dense multi-metric time-series | uPlot |
| `/sleep` **Sleep** | stages, SRI, timing consistency | uPlot state-timeline-style + Recharts |
| `/activity` **Activity** | per-second streams, load, ACWR | uPlot + Recharts |
| `/labs` **Labs** | analyte table + trend bands + verify queue | react-table + Recharts |
| `/correlations` **Correlations** | n-of-1 cross-correlation, partial corr | Recharts + simple-statistics |
| `/chat` **Chat** | LLM assistant + model picker | AI Elements |
| `/settings` **Settings** | consent toggles, egress view, sync state | — |

**Navigation:** desktop = persistent shadcn Sidebar (`collapsible='icon'`, groups: Overview→Today; Metrics→Trends/Sleep/Activity; Lab & Insights→Labs/Correlations; Footer→Chat/Settings; read `sidebar_state` cookie in server layout → `defaultOpen`). Mobile = off-canvas Sheet + bottom tab bar (5 items: Today, Trends, Labs, Chat, More). **Chat is ALSO a parallel-route slot** `@chat/` (with `default.tsx`) so it stays mounted with page context; full-page `/chat` on mobile. Drill-downs (single lab result, day detail) use intercepting + parallel routes: modal-on-desktop / full-page-on-mobile, deep-linkable.

### 9.3 Charting per view

- **Dense streams (HR/HRV/SpO2/sleep/steps):** uPlot (uplot@1.6.32), columnar `[epochSeconds[], values[]]` sorted ascending; wheel-zoom/drag-pan via hooks; multi-metric `uPlot.sync('garmindash')` + bottom brush chart. LTTB downsample to ~2× pixel width + per-bucket min/max envelope band (LTTB drops spikes).
- **Sparse/declarative (lab trends with reference bands, KPI sparklines, readiness gauge):** Recharts (client-only, always inside `h-[300px]` parent). Reference bands: `<ReferenceArea y1 y2 ifOverflow="extendDomain">` BEFORE `<Line>`; resolve the single FHIR referenceRange (age+sex) at query time.
- **Readiness:** single-value RadialBarChart gauge [0,100] + centered Label; contributions (sleep/HRV/stress) as horizontal stacked bar; baseline as low-opacity secondary arc + signed delta chip. Modeled as derived Observation (`category='survey'`, `derivedFrom`).
- **Calendar heatmaps:** @uiw/react-heat-map (2.3.4), per-metric quantile thresholds, bucketed by user LOCAL timezone, `date:'YYYY/MM/DD'` slashes, accessible tooltips.

### 9.4 Labs table

@tanstack/react-table@8.21.3 + shadcn Data Table (openstatus pattern). Inline `EditableCell` via `meta.updateData`; verify/approve maps to Observation.status transitions. Panel filter via `getFacetedUniqueValues` + `arrIncludesSome`. Virtualize past ~50 rows. Persist sort/filter/visibility to URL via nuqs. **Exclude table components from the React 19 Compiler** (v8 adapter re-render quirks).

### 9.5 Correlations

simple-statistics (7.9.2): Pearson (`sampleCorrelation`) + Spearman (`sampleRankCorrelation`, headline for health data); OLS via `linearRegression`+`linearRegressionLine` as a two-point ReferenceLine; show R², n, 95% CI via Fisher-z. Lagged cross-correlation implemented manually (±30d on daily-aligned inner-joined series). Non-causal framing first-class, n/significance-gated. **All math on-device**, never to cloud LLMs.

### 9.6 Dark-first, information-dense visual system

shadcn/ui (copy-paste, committed to repo) + Tailwind v4 (CSS-first `@theme`, no config file) + Radix + next-themes `defaultTheme='dark'` + Tremor copy-paste blocks. Semantic CSS custom-property tokens driven by the **Okabe-Ito CVD-safe palette**: `--status-normal #009E73`, `--status-warning #E69F00`, `--status-critical #D55E00`, `--status-info #0072B2`. Sleep: Awake #E69F00, REM #CC79A7, Light #56B4E9, Deep #0072B2. Continuous scales cividis/viridis. **Every status carries a second non-color channel** (lucide icon + text) per WCAG 1.4.1. CI test asserts ≥3:1 (1.4.11) / ≥4.5:1 (1.4.3) contrast in both themes via chroma-js. Never yellow #F0E442 for text/thin lines (<2:1 on white). AI SDK major pinned to 5.x before build.

---

## 10. Grafana Dashboards (early visibility)

Entirely version-controlled under `grafana/`, mounted into one container. Two mounts: `./grafana/provisioning → /etc/grafana/provisioning`, `./grafana/dashboards → /var/lib/grafana/dashboards`.

- **Datasource** (`provisioning/datasources/garmin.yaml`, apiVersion 1): type `grafana-postgresql-datasource`, **uid `garmin-timescaledb`**, `jsonData: {sslmode: disable, timescaledb: true, postgresVersion: 1600, maxOpenConns: 10, maxIdleConns: 10}`, password from `${GRAFANA_DB_PASSWORD}` in secureJsonData. `timescaledb: true` is what makes `$__timeGroupAlias` emit native `time_bucket()`. Every dashboard references this uid.
- **Dashboard provider** (`provisioning/dashboards/garmin.yaml`): type file, `options.path`, `foldersFromFilesStructure: true`, `allowUiUpdates: false` (git is source of truth), `updateIntervalSeconds: 10`.
- **Dashboards:** hand-authored JSON, stable human-readable `uid`, `id: null`. Panel type IDs: `timeseries` (continuous vitals), `state-timeline` (sleep stages, `mergeValues=true`, Classic palette + value mappings 0=Awake/orange,1=Light/lightblue,2=Deep/darkblue,3=REM/purple), `stat` (Today KPIs, reduce=last, colorMode=background), `gauge` (bounded metrics only, explicit min/max/thresholds), `heatmap` (Calculate-from-data, X bucket 1h), `table` (raw/lab).
- **Query pattern:** `SELECT $__timeGroupAlias(effective_time, $__interval), avg(value_quantity) FROM observation WHERE loinc_code='8867-4' AND $__timeFilter(effective_time) GROUP BY 1 ORDER BY 1`. Always `$__timeGroupAlias` (never bare `$__timeGroup` — GROUP BY bug #100377). Alias time column `AS time`, ORDER BY time. Set panel Unit from UCUM-derived display.
- **Variables:** Custom `metric` ('LOINC : Label' pairs, inject `${metric:sqlstring}`), Interval `bucket`. No date-range variable — native time picker + `$__timeFilter`.
- **Annotations:** dashboard-level Postgres query over lab/event view: `SELECT effective_time AS time, concat(test_name,' draw') AS text, concat_ws(',', 'lab', loinc_code) AS tags FROM lab_draws WHERE $__timeFilter(effective_time)`. Lowercase columns; always emit non-empty `text` (bug #60601).
- **Privacy:** Grafana `reporting_enabled=false`, `check_for_updates=false`, `GF_USERS_ALLOW_SIGN_UP=false`.

---

## 11. Security

### 11.1 Encryption at rest

**Linux prod:** LUKS2 full-disk (`argon2id` + `aes-xts-plain64`, AES-256-XTS, <10% overhead) on the block device holding PGDATA/pg_wal/temp/logs/backups; swap encrypted with random-key dm-crypt. Bind-mount the LUKS-decrypted path into the Postgres container (not a named volume — encryption boundary explicit; Docker has NO native volume encryption). **macOS dev:** FileVault (documented gap). Reject pgcrypto (keys leak via SQL/logs, breaks indexing) and Percona pg_tde (forked binary).

### 11.2 Secrets

SOPS v3.13.x + age. Commit `secrets/app.env.enc`; age private key at `~/.config/sops/age/keys.txt` (chmod 600), outside repo, backed up offline. Inject at container start via `sops exec-file --no-fifo --input-type dotenv --output-type dotenv secrets/app.env.enc 'docker compose --env-file {} up -d'`. `.sops.yaml` dotenv rule with `unencrypted_regex` for non-secrets. **Do NOT** use Docker Compose `secrets:` as at-rest (plaintext 0444). gitleaks pre-commit hook.

### 11.3 Backups

restic 0.19.0, repo-version 2 (zstd). Postgres via `restic backup --stdin-from-command --stdin-filename garmindash.sql -- sh -c 'pg_dumpall -U garmindash'` (fails abort the snapshot). Local repo default (`/data/backups/restic`); S3 offsite opt-in (`backup.offsite.enabled=false`), path-style URLs, append-only backup key + delete-capable prune key. Retention: daily backup + `forget` (no prune); weekly `forget --prune --keep-daily 7 --keep-weekly 5 --keep-monthly 12 --keep-yearly 5 --keep-within 14d`; monthly `check --read-data-subset=10%`. **TimescaleDB restore:** `CREATE EXTENSION timescaledb` + `timescaledb_pre_restore()`/`timescaledb_post_restore()` before/after load; include roles via `pg_dumpall`. Test end-to-end restore before relying on it. Schedule via systemd timers (Linux).

### 11.4 Single-user auth

iron-session v8.0.1 (`SESSION_SECRET` ≥32 bytes, fail startup if missing/shorter; httpOnly, sameSite='lax', secure in prod) + Argon2id via @node-rs/argon2 (m=19456, t=2, p=1). One username/password. `sameSite='lax'` does not stop cross-site POST — add origin/Referer check + CSRF token on mutations + login rate-limit. **Pin Next.js ≥15.2.3** (16.2.x satisfies) — CVE-2025-29927 middleware bypass. **`requireSession()` called inside EVERY route handler / server action / API route** — never rely on middleware alone. LLM chat and PDF-ingest endpoints gated identically. TOTP MFA deferred (single-user local).

### 11.5 Egress threat model & kill-switch

Deny-by-default at the **network layer**. Every service on `internal: true` networks with no gateway; only egress-proxy joins `egress`. Squid SNI-CONNECT allowlist for `.openai.com` + `.anthropic.com` only (`ssl_bump peek step1`, `http_access deny all` otherwise — SNI matching, no MITM cert). App reaches cloud via `HTTPS_PROXY`. Local LLM (Ollama) has no egress. Cloud requires per-request consent showing the PHI payload; never silent fallback. `dns:` pinned to internal resolver. Host-level nftables outbound DROP for the compose subnet except the proxy. CI reachability test asserts non-proxy containers can't reach the internet.

### 11.6 Audit

Append-only FHIR R4 AuditEvent hypertable (§4.9), written at the repository layer + LLM gateway so no path bypasses it. Logs resource IDs + hashes, **never** PHI values or raw prompt/completion text. `REVOKE UPDATE/DELETE` from app role; hash-chain (`row_hash = sha256(prev_hash || canonical_json(row))`). Numeric outcome codes (0/4/8/12). Retain ≥6 years. Records that egress happened regardless of provider retention.

---

## 12. Testing & CI

### 12.1 Test pyramid

- **Unit** (`tests/unit`, no I/O): parsers/mappers/converters, Hypothesis property tests (FIT epoch/semicircle round-trips, UCUM conversions), coverage-matrix assertion, log-normal RCV validation (HbA1c ≈ ±5%), circular-stat timing SD, SRI epoch math. Mapper outputs validated against `fhir.resources` Pydantic models + LOINC/UCUM constants.
- **Integration** (`tests/integration`): testcontainers-python 4.x booting the **timescale/timescaledb image** (+ `CREATE EXTENSION timescaledb`/`vector` — plain postgres fails hypertable/vector queries), session-scoped container + per-test transaction rollback/TRUNCATE. Tests: upsert idempotency + source-priority guard, dedup key uniqueness, CAgg cascade, trend-safety status filter, Alembic migrations, read-only SQL guard, egress consent re-read.
- **E2E** (`tests/e2e`): Playwright 1.x against `next build && next start` with **MSW 2.x `setupServer`** intercepting all API/LLM calls (SSR needs server-side interception, `workers:1`). Flows: navigation, chart render, lab verify workflow (preliminary→final→corrected), chat model-picker per-request body, readiness gauge, correlation gating, crisis short-circuit card.
- **Feature coverage:** every user-facing feature (each page, sync, GDPR import, lab pipeline, LLM tools, egress gate, backup restore, coverage matrix) has at least one integration or e2e test.

### 12.2 Fixtures

Labs from **Synthea** FHIR R4 bundles. Garmin from a **custom seeded deterministic generator** emitting BOTH raw Garmin-shaped JSON and expected FHIR Observation golden bundles, under `tests/fixtures/garmin/` and `tests/fixtures/labs/`. Vendor-specific PDF templates (LabCorp/Quest/LIS) validated before locking parser thresholds.

### 12.3 GitHub Actions

Single `.github/workflows/ci.yml`, three jobs, top-level concurrency cancels superseded runs:
- **python** (matrix 3.11/3.12/3.13): `astral-sh/setup-uv@v8.1.0` (full pin — moving tags dropped) `enable-cache:true` → `uv sync --locked --all-extras --dev` → `uv run ruff check --output-format=github .` → `uv run ruff format --check .` → `uv run mypy --strict .` → `uv run pytest --cov`. ruff replaces flake8/black/isort.
- **node** (matrix 20/22): `actions/setup-node@v5` cache npm → `npm ci` → `npx tsc --noEmit` → `npx eslint .` (flat config).
- **build-images** (needs both): `docker/setup-buildx-action@v3` (BEFORE build-push) → `docker/login-action@v3` (ghcr.io, GITHUB_TOKEN) → `docker/metadata-action@v5` → `docker/build-push-action@v6` (cache-from/to `type=gha,mode=max`, push only on non-PR, multi-arch amd64+arm64 only on main/tags, amd64 on PRs). `permissions: {contents: read, packages: write}`.

CI must pre-pull the timescale image and have a reachable Docker socket.

---

## 13. Phased Implementation Plan

Each phase's Definition of Done (DoD) **explicitly includes** UI quality criteria and coverage-matrix-green where applicable.

### Phase 0 — Foundation & standard scaffolding

**Deliverables:** greenfield monorepo (`apps/api` FastAPI/uv, `apps/web` Next.js 16, `grafana/`, `tests/`, root `docker-compose.yml`). Compose stack with 3 networks + hardening + healthchecks (timescaledb volume at `/home/postgres/pgdata/data`, extensions bootstrapped). `metric_definitions` (coverage matrix) module + `garmindash/fhir/codes.py`. Alembic baseline (extensions → tables → hypertables → vector index in autocommit block). LUKS2/FileVault, SOPS+age, restic scaffold. iron-session auth + `requireSession()`. structlog pipeline, `/healthz` + `/readyz`. CI (3 jobs). Egress-proxy + network kill-switch + CI reachability test.
**DoD:** stack `docker compose up` healthy; datasource health green; auth blocks unauthenticated routes; **coverage-matrix CI test compiles and runs** (may be partial); CI all-green; egress kill-switch test passes; **UI shell well implemented** — dark-first theme applied, sidebar (cookie-persisted defaultOpen) + mobile Sheet, all 8 routes reachable with skeleton/empty states, Okabe-Ito tokens + contrast CI test passing, no layout shift/flash.

### Phase 1 — Garmin ingestion + core storage

**Deliverables:** one-time auth bootstrap; sync-worker (supercronic, daily + trailing-7-day window, backfill from watermark, 429/circuit-breaker); GDPR ZIP importer (suffix dispatch, all `DI-Connect-*` dirs); FIT parser (epoch/semicircle/enhanced fields, error-list inspection); source-agnostic upsert (priority guard); `observation`/`sampled_observation`/`raw_payloads`/`sync_state`; FHIR Observation emission for daily summaries; CAgg cascade (daily/weekly/monthly) + columnstore policy.
**DoD:** daily sync idempotent (re-run = no-op); GDPR + API reconcile by priority; sentinels dropped/flagged; watermark advances on success-empty, not on error; **every collected Garmin metric maps through the coverage matrix — coverage-matrix test green for Garmin domain**; sync state + last-sync surfaced on Today page; **UI well implemented** — Trends page renders real uPlot streams with sync + brush + downsample envelope, Today KPIs live, dark-first, information-dense, responsive, accessible (icon+text status).

### Phase 2 — Lab PDF pipeline + verification

**Deliverables:** tiered extractor (vendor detect, Camelot→pdfplumber→OCR→opt-in vision), two-layer LLM parse (Pydantic strict + deterministic normalize), LOINC map stack, units normalize, FHIR DiagnosticReport/Observation/Specimen/DocumentReference, JCS dedup + `ingest_key`, `lab_results`/`reports`, HITL verify queue (three-bucket, gd_confidence multi-signal), status lifecycle + trend-safety DB filter.
**DoD:** LabCorp + Quest + LIS fixtures parse correctly (Quest OUT-OF-RANGE column honored); dedup no-ops on re-upload; `effectiveDateTime`=collection date; **preliminary values excluded from trends at DB layer**; corrected values version via amended/derivedFrom; **all lab analytes in fixtures map through coverage matrix — coverage-matrix test green for labs**; **UI well implemented** — Labs page: virtualized editable table, inline verify (status transitions), reference-band trend charts, PDF-snippet review form with UCUM dropdown + LOINC autocomplete, per-analyte sparklines, URL-persisted state.

### Phase 3 — LLM assistant + RAG + analytics

**Deliverables:** LiteLLM router + registry + per-request model picker; parameterized DB tools + guarded `run_readonly_sql` on `llm_readonly` role; two-path RAG (structured + narrative embeddings, RRF + rerank); safety prompt + deterministic crisis short-circuit; egress consent (per-call re-read) + hash-chained audit; nightly analytics job (HRV baselines/readiness, TRIMP/ACWR, SRI/timing SD, RCV/Mann-Kendall); `derived_metrics`; correlation engine (prewhitened CCF, n_eff, BH-FDR, partial_corr); `provider_consent`/`audit_log`/`embeddings`.
**DoD:** local model default, cloud only after per-call consent (fail-closed verified); crisis card short-circuits before model; every LLM call audited (hashes, is_egress) with PHI redacted before egress; readiness/ACWR/RCV computed on baselines with correct gates (≥14d/≥28d/≥8pts); LLM fed derived baseline-relative context only; **UI well implemented** — Chat (mounted parallel slot + full-page mobile, AI Elements parts/tool rendering, model picker), Correlations page (Spearman headline, significance-gated, on-device), Sleep/Activity analytics pages with readiness gauge + contributions, "what left your device" egress view in Settings.

### Phase 4 — Grafana, hardening, backups, release

**Deliverables:** provisioned Grafana dashboards (datasource uid, `$__timeGroupAlias`, panel-type mapping, annotations, Custom `metric`/Interval `bucket` variables); full backup automation (systemd timers, offsite opt-in, tested restore); nftables outbound DROP; Prometheus opt-in behind `observability` profile; telemetry disabled everywhere; docs (runbook, restore drill, coverage-matrix report); e2e suite complete.
**DoD:** dashboards auto-load and render `time_bucket` SQL (query inspector verified); end-to-end restore drill succeeds; audit log append-only enforced (UPDATE/DELETE revoked, hash-chain verified); backups encrypted + retained per policy; **coverage-matrix test green for 100% of collected metrics across BOTH domains (Garmin + labs) — the "all health data supported per the standard" acceptance gate**; **UI well implemented (final bar)** — all 8 pages polished and consistent: dark-first, information-dense, WCAG contrast + non-color status channels passing CI, responsive desktop/mobile, no layout shift, deep-linkable drill-downs, loading/empty/error states everywhere, keyboard navigable, charts performant (uPlot for dense, Recharts for declarative), model picker + egress transparency functional.

---

### Cross-cutting acceptance invariant (all phases)

Two gates are load-bearing and re-checked at every phase boundary:
1. **Coverage matrix green** — every metric the ingesters can emit has exactly one `metric_definitions` row with a valid LOINC-or-local code + valid UCUM unit; unknown suffixes/fields fail loudly. This is what makes "all health data is supported per the standard" provably true.
2. **UI well implemented** — dark-first, information-dense, WCAG 1.4.1/1.4.3/1.4.11 compliant (color + icon + text), responsive, no flash/layout shift, correct chart library per view (uPlot dense / Recharts declarative), complete loading/empty/error states, deep-linkable navigation, and the model-picker + egress-transparency surfaces functional.
