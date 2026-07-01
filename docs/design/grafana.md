# Design Synthesis — grafana

## Firm Decisions

- Connect Grafana to TimescaleDB using the built-in core PostgreSQL datasource (plugin id `grafana-postgresql-datasource`) with jsonData.timescaledb: true. No separate Timescale plugin exists.
- Provision the datasource as code at grafana/provisioning/datasources/garmin.yaml with a FIXED uid `garmin-timescaledb`, sslmode: disable (localhost), postgresVersion: 1600 (PG16), maxOpenConns/maxIdleConns: 10, and password injected from an env var via secureJsonData. Every dashboard references datasource by that uid.
- Use native YAML file provisioning for dashboards (grafana/provisioning/dashboards/garmin.yaml) pointing at git-tracked JSON models mounted at /var/lib/grafana/dashboards. Do NOT adopt Grizzly (deprecated) or Terraform for the single-user local-first stack.
- Set allowUiUpdates: false and foldersFromFilesStructure: true in the dashboard provider so git is the source of truth and the repo folder layout mirrors into Grafana.
- Every dashboard JSON gets a stable human-readable top-level `uid` (e.g. `garmin-daily-vitals`) and `id: null`. Never rely on the auto-generated numeric id.
- All time-series panel SQL uses the pattern: SELECT $__timeGroupAlias(effective_time, $__interval), avg(value_quantity) ... WHERE loinc_code = '<code>' AND $__timeFilter(effective_time) GROUP BY 1 ORDER BY 1. Always use $__timeGroupAlias (not $__timeGroup) to avoid the GROUP BY macro bug (grafana/grafana #100377).
- Store FHIR Observations in a TimescaleDB hypertable with a timestamptz column `effective_time` and a NUMERIC/double `value_quantity` column (never text/jsonb for aggregated values). Partition/index on effective_time.
- Create Timescale continuous aggregates (1-hour buckets) for high-frequency Garmin metrics (HR, steps, HRV) and point 'overview' dashboards at the aggregate; use the raw hypertable only for zoomed-in ranges.
- Panel-type mapping is fixed: continuous vitals (HR, HRV, SpO2, respiration, stress, weight) = `timeseries`; sleep stages = `state-timeline` (mergeValues=true); today KPIs = `stat` (reduce=last, colorMode=background); bounded-target metrics (step goal 0-10000, SpO2 90-100, body battery 0-100) = `gauge`; hour-of-day intensity = `heatmap` (Calculate-from-data mode, X bucket 1h); raw/lab records = `table`.
- Sleep-stage state-timeline colors driven by Value mappings with Color scheme = 'Classic palette' (NOT 'From thresholds', which hides the mappings). Stage stored as small int: 0=Awake/orange, 1=Light/lightblue, 2=Deep/darkblue, 3=REM/purple.
- Metric picker = a single Custom template variable named `metric` using 'LOINC : Label' pairs. Do NOT build a custom date-range variable; rely on Grafana's native time picker and $__timeFilter.
- Add an Interval variable `bucket` (1m,5m,15m,1h,6h,1d + Auto) for user-controlled resolution, used as $__timeGroupAlias(effective_time, $bucket) where manual bucketing is wanted.
- Inject the metric variable safely with ${metric:sqlstring} in single-select string context, or IN (${metric:sqlstring}) when multi-value is enabled. Never use = with a multi-value variable.
- Lab draws / events overlay as dashboard-level Postgres annotation queries (POINT annotations: single `time`). Reserve RANGE annotations (add `timeend`) for spans (fasting windows, medication courses, illness).
- Annotation SQL returns lowercase columns `time` (timestamptz), `text`, and a single comma-separated `tags` string built with concat_ws. Always emit a non-empty `text` to dodge the empty-annotation non-render bug (#60601). Filter with $__timeFilter(effective_time).
- Set each panel's Standard options > Unit from the UCUM/source unit (bpm for /min, %, kg, mg/dL) rather than encoding units in variables.

## Key Facts (exact codes / APIs / versions)

- Datasource plugin id: `grafana-postgresql-datasource` (modern); legacy alias `postgres` still works. Provisioning apiVersion: 1.
- Datasource provisioning jsonData keys: sslmode, timescaledb (bool, enables time_bucket in timeGroup macros), postgresVersion (int, e.g. 1600 for PG16), maxOpenConns, maxIdleConns. Password goes in secureJsonData.password.
- $__timeFilter(col) -> col BETWEEN '<from RFC3339>' AND '<to RFC3339>'; put in WHERE. NOT affected by the timescaledb toggle.
- $__timeGroupAlias(col,'5m') with timescaledb:true -> time_bucket('300s', col) AS "time"; without toggle -> floor(extract(epoch from col)/300)*300 AS "time". Use in SELECT for time-series panels.
- $__timeGroup/$__timeGroupAlias optional 3rd fill arg (0 / 'NULL' / 'previous') ONLY works in 'Time series' format, silently ignored in 'Table' format.
- $__interval / $__interval_ms = Grafana auto-calculated bucket width from panel width + range. $__unixEpochFilter(col) / $__unixEpochGroup only for integer-epoch columns.
- Time column MUST be aliased AS `time` and results ORDER BY time or Postgres panels plot nothing.
- Panel JSON `type` IDs (not menu labels): timeseries, state-timeline, status-history, stat, gauge, heatmap, table, barchart, histogram, piechart.
- state-timeline merges consecutive equal values (mergeValues default true); status-history does NOT merge (per-sample cells). Sleep = state-timeline.
- Heatmap SQL source must use 'Calculate from data' mode with X bucket size (e.g. 1h); Prometheus 'Format as: Heatmap' mode is not interchangeable.
- LOINC/UCUM anchors: Heart rate 8867-4 (/min); Resting HR 40443-4; Body weight 29463-7 (kg); SpO2/pulse-ox 59408-5 (%); Respiratory rate 9279-1 (/min); Body temp 8310-5 (Cel); HbA1c 4548-4 (%); Total cholesterol 2093-3 (mg/dL); Triglycerides 2571-8; Serum glucose 2345-7 (mg/dL); Sleep duration 93832-4 (h/min). Steps and HRV have NO universal LOINC: use a documented custom Observation code, UCUM {steps} for steps, ms for HRV RMSSD.
- UCUM for heart rate is `/min` (annotated {beats}/min optional); free-text 'bpm' is NOT valid UCUM.
- Custom variable syntax: comma-separated 'value : Label' pairs; the value (LOINC) interpolates, the label displays. Query-variable label/value via __text and __value column aliases.
- Time-range vars: ${__from}/${__to} default to ms epoch. Formats: ${__from:date:iso} (RFC3339), ${__from:date:seconds} (unix sec), ${__from:date:YYYY-MM-DD}. Custom date format tokens CANNOT contain a literal colon.
- Grafana auto-quotes ONLY multi-value variables; single-value custom vars insert raw -> must wrap with :sqlstring in string context.
- Variable format modifiers: :sqlstring, :csv, :pipe, :singlequote, :doublequote, :regex, :raw.
- Annotation columns: required `time` (timestamptz or unix-epoch int); optional lowercase `timeend` (range; write `as timeend`, NOT quoted "timeEnd"), `text`, `tags` (single comma-separated string via concat_ws). No `title` column for SQL annotations.
- Dashboard JSON annotations live under annotations.list[] with { datasource, enable, iconColor, name, target: { rawSql, format: 'table' } }. Annotations render on time-series/graph panels ONLY (not stat/table/gauge).
- Dashboard provider YAML options: name, orgId:1, folder, folderUid, type:file, disableDeletion:false, updateIntervalSeconds:10, allowUiUpdates:false, options.path, options.foldersFromFilesStructure.
- docker-compose volume mounts: ./grafana/provisioning:/etc/grafana/provisioning and ./grafana/dashboards:/var/lib/grafana/dashboards.
- Grizzly (grafana/grizzly) is DEPRECATED (last release ~Jan 2025), superseded by grafanactl. Terraform provider grafana/grafana v4.39.0 (2026-06-18) exists but is not used here.
- gauge REQUIRES min/max + thresholds; omitting them yields a meaningless auto-scaled track. Do NOT use gauge for unbounded metrics (HRV, absolute steps, calories).

## Open Questions / Risks

- Exact Grafana version to pin in docker-compose (11.x vs 12.x) — affects Switch variable availability and any experimental Dashboard API usage; recommend pinning a specific stable tag.
- Whether Garmin high-frequency data volume justifies continuous aggregates from day one or can be added later once ingest rates are measured.
- Whether HRV is stored as RMSSD or SDNN (research notes both) — pick one canonical metric + custom Observation code and document it in the LOINC/UCUM coverage matrix.
- Dashboard generation approach: hand-authored JSON vs Foundation SDK/Grafonnet generator. Research recommends generator-then-commit if panels become numerous/FHIR-derived, but adds a build step.
- How the explicit LLM egress gate (north-star) interacts with Grafana — likely out of scope for Grafana itself, but confirm no Grafana plugin phones home / analytics/reporting disabled for local-first privacy.
- Timezone handling: confirm dashboard timezone setting and that effective_time timestamptz aligns with Garmin device local time vs UTC storage.
- Whether the metric picker should be a static Custom variable or a DB-driven Query variable off a metric_catalog table — depends on how dynamic the collected-metric set is.

## Build Notes

Build the Grafana layer entirely as version-controlled config under grafana/ in the repo, mounted into a single Grafana container in docker-compose. Two mounts: ./grafana/provisioning -> /etc/grafana/provisioning and ./grafana/dashboards -> /var/lib/grafana/dashboards.

1) Datasource. Create grafana/provisioning/datasources/garmin.yaml (apiVersion: 1). One datasource, type grafana-postgresql-datasource, uid: garmin-timescaledb, url: <db-host>:5432, database/user set, secureJsonData.password from ${GRAFANA_DB_PASSWORD}. jsonData: { sslmode: disable, timescaledb: true, postgresVersion: 1600, maxOpenConns: 10, maxIdleConns: 10 }. The timescaledb:true flag is what makes $__timeGroupAlias emit native time_bucket(); without it you get the slower epoch-floor SQL. Every dashboard must reference this datasource by uid garmin-timescaledb or panels break with 'datasource not found'.

2) Dashboard provider. grafana/provisioning/dashboards/garmin.yaml (apiVersion: 1) with one provider: type file, options.path /var/lib/grafana/dashboards, foldersFromFilesStructure: true, allowUiUpdates: false, updateIntervalSeconds: 10. Git is the source of truth; UI edits are blocked. For interactive dev, spin a throwaway instance with allowUiUpdates:true, edit, then export JSON back into the repo.

3) Data model prerequisite (owned by DB domain but required here): FHIR Observations in a Timescale hypertable with effective_time timestamptz and a numeric value_quantity column, indexed on effective_time. Continuous aggregates at 1h for HR/steps/HRV feed overview dashboards.

4) Panels. Hand-author dashboard JSON with stable uid and id:null. Panel type IDs: timeseries (all continuous vitals), state-timeline (sleep stages, mergeValues true, Classic palette color scheme + value mappings 0-3), stat (today KPIs, reduce last, colorMode background), gauge (only bounded metrics with explicit min/max/thresholds), heatmap (Calculate-from-data, X bucket 1h), table (raw/lab records). Every time-series query: SELECT $__timeGroupAlias(effective_time, $__interval), avg(value_quantity) FROM observations WHERE loinc_code='8867-4' AND $__timeFilter(effective_time) GROUP BY 1 ORDER BY 1. Always $__timeGroupAlias, never bare $__timeGroup (GROUP BY bug #100377). Set each panel's Standard options > Unit to the source UCUM-derived display unit.

5) Variables. Custom variable `metric` with 'LOINC : Label' pairs; Interval variable `bucket`. No date-range variable — the native time picker + $__timeFilter drives every panel. Wrap single-select injections as ${metric:sqlstring}; use IN (...) for multi.

6) Annotations. Dashboard-level Postgres annotation query over the lab/event view: SELECT effective_time AS time, concat(test_name,' draw') AS text, concat_ws(',', 'lab', loinc_code) AS tags FROM lab_draws WHERE $__timeFilter(effective_time). Lowercase `timeend` only for ranges. Always emit text. These overlay every time-series panel automatically.

Verify: docker compose up, confirm datasource health, dashboards auto-load, and a HR panel renders time_bucket SQL (check query inspector). Ensure Grafana analytics/reporting are disabled for local-first privacy.
