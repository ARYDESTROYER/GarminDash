# Journal

Working journal for GarminDash. Every session gets a dated entry: what we set
out to do, what we found, what changed, what was verified, what's still open.
Append-only — see CLAUDE.md for the rules.

---

## 2026-07-02 — Readiness audit + lab-PDF upload + deployability wave

**Goal.** Answer honestly: "is this app fully ready and feature-packed?" —
specifically (a) tracks *all* health metrics, (b) upload a lab-test PDF and
have it auto-categorized, (c) beautiful UI, (d) detailed, working deployment.
Then close the gaps.

### What the deep audit found (5 subsystem auditors + a cross-checking critic)

The honest answer was **no, not fully ready**. The libraries are genuinely
well-built and heavily unit-tested, but almost nothing was *wired*:

- **No PDF upload existed at all** — no endpoint, no UI, and the parsing
  pipeline had zero non-test callers. "Auto-categorization" existed nowhere:
  every lab analyte's only category was the FHIR code `laboratory`.
- **Packaging was broken on a fresh machine**: a phantom `iron-session-py`
  dependency (unsatisfiable on PyPI — it's a JS library), `readme = README.md`
  pointing at a file that didn't exist in `apps/api/`, missing
  `sqlalchemy[asyncio]` (greenlet), no `uv.lock` while CI runs `--locked`,
  and the integration suite couldn't even be *collected* (pytest-asyncio and
  testcontainers absent).
- **Persistence write paths were schema-incompatible**: `upsert_lab_results`
  used `ON CONFLICT (ingest_key)` but the migration's unique index is
  `(ingest_key, collected_at)` (hypertable rule); `upsert_points`' 4-column
  arbiter matches **no** unique index in any schema — first insert errors.
  Two divergent ingest-key hash implementations produced different keys for
  the same row.
- **The real LLM path crashed**: `extract_verbatim` called `call_llm` with a
  signature that doesn't exist (verified TypeError); chat streamed a canned
  paragraph regardless of input; `OLLAMA_HOST` and all model env vars were
  dead config.
- **Garmin sync fetched only sleep and persisted nothing**; 12 of 39 garmin
  matrix keys had no producing mapper; hydration, menstrual cycle, training
  effect, fitness age, endurance/hill scores weren't tracked at all; no
  manual-entry path for BP/weight/height.
- **Deployment was fiction**: zero Dockerfiles for five `build:` services, no
  migration runner, no browser→API route (`NEXT_PUBLIC_API_BASE` set nowhere),
  Grafana datasource env never reached the container, CI red on all three
  jobs (npm vs pnpm, mypy config, uncollectable tests), backup container
  unable to run its own script.
- **Frontend**: cohesive and honestly good dark-first design, but real-mode
  wiring hit three wrong endpoints, Sleep page was 100 % mock in every mode,
  labs trends showed fabricated history even against a real backend, charts
  didn't re-theme on dark/light toggle, "System" theme option was dead.

### What was fixed today (by hand, verified)

- Packaging: removed `iron-session-py`, added `sqlalchemy[asyncio]`,
  `python-multipart`, `pytest-asyncio`, `testcontainers[postgres]`; added
  `apps/api/README.md`; generated `uv.lock`. `get_db` now short-circuits in
  mock mode (no accidental engine; fixed `/readyz` + a test-isolation bug).
  **647/647 unit tests green** (was: suite unrunnable).
- **Lab-PDF upload, end-to-end** (`POST /api/labs/upload`):
  - `ingest/labs/fallback.py` — new deterministic (zero-LLM) parser built on
    the curated LOINC synonym table + UCUM lexicon, so uploads work on a
    fresh install with no Ollama. Token-exact flag detection (`mmol/L` is not
    an `L` flag), labeled-date-only extraction (never guesses DOB), unknown
    analytes surfaced for review rather than guessed.
  - `ingest/labs/panels.py` — new curated panel map: every one of the 38
    `lab.*` metrics belongs to exactly one clinical panel (lipid, CMP, CBC,
    thyroid, diabetes, vitamins, iron, inflammation, hormones, renal, other);
    a test pins that no lab metric is ever uncategorized. **This is the
    auto-categorization.**
  - `api/uploads.py` — orchestration: content-hash + save file → extract
    (pdfplumber tier for PDFs) → deterministic parse (LLM escalation only if
    it finds nothing) → LOINC code → panel → confidence route → respond;
    DB mode persists via repository (+ new `upsert_report` provenance row),
    mock mode uses an in-process store merged into `GET /api/labs`.
  - 20 new unit tests: parse grammar, categorization counts, idempotent
    re-upload, panel filtering, flag-mismatch → review routing, 415/400s.
- `CLAUDE.md` and this `journal.md` created.

### In flight (parallel implementation wave, 6 agents)

A: labs persistence arbiter + unified ingest keys + response contract
(id/panel/value_text/ref_text) + real verify wiring. B: every garmin matrix
key gets a producer, sync fetches all endpoints + persists + watermarks + cron
entrypoint, new metrics (hydration, menstrual, training effect, fitness age,
endurance/hill, lactate threshold), manual-entry endpoint. C: LLM signature
fix, registry honors settings, real chat streaming + `/api/chat/models`.
D: upload UI + review flow on Labs page, real-mode endpoint fixes, chart
re-theming, a11y, polish. E: Dockerfiles, compose (migrations, Grafana env,
worker profiles), `.env.example`, CI, `docs/DEPLOYMENT.md`. F: real HMAC
session auth + login/logout + security headers + global error handler.

### Known integrator work after the wave (cross-boundary, found by the critic)

- `observation` unique index for the `upsert_points` arbiter (migration +
  models) — without it all Garmin/manual writes fail on first insert.
- Browser→API route: `NEXT_PUBLIC_API_BASE` / Next.js rewrite + compose port
  alignment.
- Seed `metric_definitions` from the coverage matrix at startup/migration.
- README corrections (iron-session claim, port 8443, stale test counts).

### Still honest-open (not closable from a laptop)

Live Garmin sync, real-PDF OCR tier (scanned PDFs), LLM chat against a real
Ollama, egress-proxy enforcement, restic backups — implemented/configured but
need a real environment (credentials, Docker daemon, Ollama) to exercise.
