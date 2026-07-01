"""initial schema — tables, hypertables, columnstore, caggs, pgvector index

Order (ARCHITECTURE.md §4): extensions first → create_table → create_hypertable
(while empty) → unique/composite indexes → columnstore policy → continuous
aggregates (daily → weekly/monthly) → pgvector HNSW index LAST in an
autocommit_block() with CREATE INDEX CONCURRENTLY.

All TimescaleDB/pgvector DDL is emitted as raw SQL via ``op.execute`` so plain
SQLAlchemy autogenerate never touches it.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-07-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# --------------------------------------------------------------------------- #
# Upgrade
# --------------------------------------------------------------------------- #
def upgrade() -> None:
    _create_extensions()
    _create_tables()
    _create_generated_columns()
    _create_hypertables()
    _create_indexes()
    _create_side_tables_and_triggers()
    _harden_audit_log()
    _create_columnstore_policy()
    _create_continuous_aggregates()
    _create_vector_index()


def downgrade() -> None:
    # Reverse order of upgrade.
    _drop_vector_index()
    _drop_continuous_aggregates()
    # Columnstore/compression policies drop with the hypertable.
    _drop_side_tables_and_triggers()
    _drop_tables()
    # Extensions intentionally left installed (other DBs/objects may depend on
    # them and dropping timescaledb is destructive). Uncomment to fully reverse:
    # op.execute("DROP EXTENSION IF EXISTS vector")
    # op.execute("DROP EXTENSION IF EXISTS timescaledb")


# --------------------------------------------------------------------------- #
# Extensions
# --------------------------------------------------------------------------- #
def _create_extensions() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector CASCADE")


# --------------------------------------------------------------------------- #
# Tables (plain SQLAlchemy)
# --------------------------------------------------------------------------- #
def _create_tables() -> None:
    op.create_table(
        "metric_definitions",
        sa.Column("metric_key", sa.Text(), primary_key=True, nullable=False),
        sa.Column("code_system", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("is_official", sa.Boolean(), nullable=False),
        sa.Column("display", sa.Text(), nullable=False),
        sa.Column("ucum_code", sa.Text(), nullable=False),
        sa.Column("ucum_display", sa.Text(), nullable=False),
        sa.Column("fhir_value_type", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("native_unit", sa.Text()),
        sa.Column("conversion", postgresql.JSONB()),
        sa.Column("crosswalk_note", sa.Text()),
        sa.Column("loinc_version", sa.Text(), nullable=False),
    )

    op.create_table(
        "raw_payloads",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("content_hash", sa.LargeBinary(), nullable=False),
        sa.Column("metric", sa.Text()),
        sa.Column("source_date", sa.Date()),
        sa.Column("source", sa.Text()),
        sa.Column("payload_json", postgresql.JSONB()),
        sa.Column("payload_pdf", sa.LargeBinary()),
        sa.Column("payload_text", sa.Text()),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("content_hash", name="uq_raw_payloads_content_hash"),
    )
    # lz4 compression per §4.7 (payload_json/payload_text).
    op.execute("ALTER TABLE raw_payloads ALTER COLUMN payload_json SET COMPRESSION lz4")
    op.execute("ALTER TABLE raw_payloads ALTER COLUMN payload_text SET COMPRESSION lz4")

    op.create_table(
        "observation",
        sa.Column("effective_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("loinc_code", sa.Text(), nullable=False),
        sa.Column("series_offset", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("tz_offset_min", sa.Integer()),
        sa.Column("metric_id", sa.Integer(), nullable=False),
        sa.Column("group_id", postgresql.UUID(as_uuid=True)),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("source_priority", sa.SmallInteger(), nullable=False),
        sa.Column("value_num", sa.Double()),
        sa.Column("value_text", sa.Text()),
        sa.Column("value_code", sa.Text()),
        sa.Column("value_bool", sa.Boolean()),
        sa.Column("unit", sa.Text()),
        sa.Column("method", sa.Text()),
        sa.Column("context", sa.Text()),
        sa.Column(
            "raw_ingestion_id",
            sa.BigInteger(),
            sa.ForeignKey("raw_payloads.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("source_ref", sa.Text()),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        # PK includes the partition column (effective_time), required by Timescale.
        sa.PrimaryKeyConstraint(
            "effective_time",
            "effective_date",
            "user_id",
            "loinc_code",
            "series_offset",
            name="pk_observation",
        ),
        sa.CheckConstraint(
            "(value_num IS NOT NULL)::int + (value_text IS NOT NULL)::int + "
            "(value_code IS NOT NULL)::int + (value_bool IS NOT NULL)::int = 1",
            name="ck_observation_one_value",
        ),
    )

    op.create_table(
        "sampled_observation",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("effective_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("metric_id", sa.Integer(), nullable=False),
        sa.Column("origin", sa.Double()),
        sa.Column("period_ms", sa.Double()),
        sa.Column("factor", sa.Double()),
        sa.Column("lower_limit", sa.Double()),
        sa.Column("upper_limit", sa.Double()),
        sa.Column("dimensions", sa.Integer()),
        sa.Column("data", postgresql.ARRAY(postgresql.REAL())),
        sa.Column(
            "raw_ingestion_id",
            sa.BigInteger(),
            sa.ForeignKey("raw_payloads.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        # Timescale needs the time column in the PK.
        sa.PrimaryKeyConstraint("id", "effective_time", name="pk_sampled_observation"),
    )

    op.create_table(
        "fhir_resources",
        sa.Column("resource_id", sa.Text(), primary_key=True, nullable=False),
        sa.Column("resource_type", sa.Text(), nullable=False),
        sa.Column("resource", postgresql.JSONB(), nullable=False),
        # loinc_code / effective / value_num added as STORED generated columns below.
        sa.Column("value_unit", sa.Text()),
        sa.Column("status", sa.Text()),
        sa.Column("row_hash", sa.Text()),
    )

    op.create_table(
        "reports",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("source_pdf_hash", sa.CHAR(64), nullable=False),
        sa.Column("lab_name", sa.Text()),
        sa.Column("vendor", sa.Text()),
        sa.Column("report_date", sa.Date()),
        sa.Column("binary_resource_id", sa.Text()),
        sa.Column("extracted_text", sa.Text()),
        sa.Column("page_count", sa.Integer()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("source_pdf_hash", name="uq_reports_source_pdf_hash"),
    )
    op.execute("ALTER TABLE reports ALTER COLUMN extracted_text SET COMPRESSION lz4")

    op.create_table(
        "lab_results",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("analyte_code", sa.Text(), nullable=False),
        sa.Column(
            "analyte_system",
            sa.Text(),
            server_default=sa.text("'http://loinc.org'"),
            nullable=False,
        ),
        sa.Column("value_num", sa.Double()),
        sa.Column("value_text", sa.Text()),
        sa.Column("unit", sa.Text()),
        sa.Column("reference_low", sa.Double()),
        sa.Column("reference_high", sa.Double()),
        sa.Column("reference_text", sa.Text()),
        sa.Column("interpretation_flag", sa.Text()),
        sa.Column("specimen", sa.Text()),
        sa.Column(
            "verification_status",
            sa.Text(),
            server_default=sa.text("'preliminary'"),
            nullable=False,
        ),
        sa.Column("gd_confidence", sa.Double()),
        sa.Column("gd_confidence_signals", postgresql.JSONB()),
        sa.Column(
            "source_report_id",
            sa.BigInteger(),
            sa.ForeignKey("reports.id", ondelete="SET NULL"),
        ),
        sa.Column("fhir_resource_id", sa.Text()),
        sa.Column("ingest_key", sa.CHAR(64), nullable=False),
        # Timescale hypertable on collected_at: PK/unique must include it.
        sa.PrimaryKeyConstraint("id", "collected_at", name="pk_lab_results"),
        sa.UniqueConstraint("ingest_key", "collected_at", name="uq_lab_results_ingest_key"),
    )

    op.create_table(
        "doc_chunks",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("chunk_text", sa.Text()),
        sa.Column("source_doc_id", sa.BigInteger()),
        sa.Column("effective_date", sa.DateTime(timezone=True)),
        sa.Column("loinc_codes", postgresql.ARRAY(sa.Text())),
        sa.Column("doc_type", sa.Text()),
        # embedding created as HALFVEC(768) below (needs the vector extension).
        sa.Column("model", sa.Text()),
        sa.Column("dim", sa.Integer()),
        sa.Column("metadata", postgresql.JSONB()),
    )
    op.execute("ALTER TABLE doc_chunks ADD COLUMN embedding halfvec(768)")

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("recorded", sa.DateTime(timezone=True), nullable=False),
        sa.Column("type_code", sa.Text()),
        sa.Column("subtype_code", sa.Text()),
        sa.Column("action", sa.CHAR(1)),
        sa.Column("outcome", sa.SmallInteger()),
        sa.Column("outcome_desc", sa.Text()),
        sa.Column("agent_who", sa.Text()),
        sa.Column("agent_requestor", sa.Boolean()),
        sa.Column("agent_network_address", sa.Text()),
        sa.Column("agent_network_type", sa.SmallInteger()),
        sa.Column("source_observer", sa.Text()),
        sa.Column("purpose_of_event", sa.Text()),
        sa.Column("provider", sa.Text()),
        sa.Column("model", sa.Text()),
        sa.Column("is_egress", sa.Boolean()),
        sa.Column("egress_host", sa.Text()),
        sa.Column("request_hash", sa.CHAR(64)),
        sa.Column("response_hash", sa.CHAR(64)),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("cached_tokens", sa.Integer()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("status", sa.Text()),
        sa.Column("entities", postgresql.JSONB()),
        sa.Column("metadata", postgresql.JSONB()),
        sa.Column("prev_hash", sa.CHAR(64)),
        sa.Column("row_hash", sa.CHAR(64)),
        sa.PrimaryKeyConstraint("id", "recorded", name="pk_audit_log"),
    )

    op.create_table(
        "sync_state",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("watermark_date", sa.Date()),
        sa.Column("last_sync_at", sa.DateTime(timezone=True)),
        sa.Column("last_sync_status", sa.Text()),
        sa.Column(
            "circuit_open", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("backoff_until", sa.DateTime(timezone=True)),
        sa.Column(
            "consecutive_login_failures",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("user_id", "source", name="pk_sync_state"),
    )

    op.create_table(
        "derived_metrics",
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("metric_key", sa.Text(), nullable=False),
        sa.Column("value_num", sa.Double()),
        sa.Column("inputs", postgresql.JSONB()),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint(
            "effective_date", "user_id", "metric_key", name="pk_derived_metrics"
        ),
    )

    op.create_table(
        "provider_consent",
        sa.Column("provider", sa.Text(), primary_key=True, nullable=False),
        sa.Column("opted_in", sa.Boolean()),
        sa.Column("consented_at", sa.DateTime(timezone=True)),
        sa.Column("consent_version", sa.String(64)),
    )


# --------------------------------------------------------------------------- #
# STORED generated columns on fhir_resources (§4.4)
# --------------------------------------------------------------------------- #
def _create_generated_columns() -> None:
    op.execute(
        "ALTER TABLE fhir_resources ADD COLUMN loinc_code TEXT "
        "GENERATED ALWAYS AS (resource #>> '{code,coding,0,code}') STORED"
    )
    op.execute(
        "ALTER TABLE fhir_resources ADD COLUMN effective TIMESTAMPTZ "
        "GENERATED ALWAYS AS ((resource #>> '{effectiveDateTime}')::timestamptz) STORED"
    )
    op.execute(
        "ALTER TABLE fhir_resources ADD COLUMN value_num NUMERIC "
        "GENERATED ALWAYS AS ((resource #>> '{valueQuantity,value}')::numeric) STORED"
    )


# --------------------------------------------------------------------------- #
# Hypertables (must run while tables are empty)
# --------------------------------------------------------------------------- #
def _create_hypertables() -> None:
    op.execute(
        "SELECT create_hypertable('observation', "
        "by_range('effective_time', INTERVAL '7 days'), migrate_data => true)"
    )
    op.execute(
        "SELECT create_hypertable('sampled_observation', "
        "by_range('effective_time', INTERVAL '1 day'), migrate_data => true)"
    )
    op.execute(
        "SELECT create_hypertable('lab_results', "
        "by_range('collected_at', INTERVAL '90 days'), migrate_data => true)"
    )
    op.execute(
        "SELECT create_hypertable('audit_log', "
        "by_range('recorded', INTERVAL '30 days'), migrate_data => true)"
    )


# --------------------------------------------------------------------------- #
# Indexes (unique/composite per §4)
# --------------------------------------------------------------------------- #
def _create_indexes() -> None:
    # observation: composite covering index for the hot query path (§4.2).
    op.execute(
        "CREATE INDEX ix_observation_user_metric_time ON observation "
        "(user_id, metric_id, effective_time DESC) INCLUDE (value_num, unit)"
    )
    op.create_index(
        "ix_sampled_observation_user_time",
        "sampled_observation",
        ["user_id", "metric_id", "effective_time"],
    )

    # fhir_resources: btree on generated columns + GIN jsonb_path_ops (§4.4).
    op.create_index("ix_fhir_resources_loinc_code", "fhir_resources", ["loinc_code"])
    op.create_index("ix_fhir_resources_effective", "fhir_resources", ["effective"])
    op.create_index("ix_fhir_resources_value_num", "fhir_resources", ["value_num"])
    op.create_index("ix_fhir_resources_status", "fhir_resources", ["status"])
    op.execute(
        "CREATE INDEX ix_fhir_resources_resource_gin ON fhir_resources "
        "USING gin (resource jsonb_path_ops)"
    )

    # lab_results: fast trend index (§4.5).
    op.create_index(
        "ix_lab_results_user_analyte_time",
        "lab_results",
        ["user_id", "analyte_code", "collected_at"],
    )

    # doc_chunks: btree on effective_date, GIN on loinc_codes for metadata pre-filter (§4.8).
    op.create_index("ix_doc_chunks_effective_date", "doc_chunks", ["effective_date"])
    op.execute(
        "CREATE INDEX ix_doc_chunks_loinc_codes ON doc_chunks USING gin (loinc_codes)"
    )

    op.execute("CREATE INDEX ix_audit_log_recorded ON audit_log (recorded DESC)")


# --------------------------------------------------------------------------- #
# fhir_coding token side-table + trigger (§4.4)
# --------------------------------------------------------------------------- #
def _create_side_tables_and_triggers() -> None:
    op.create_table(
        "fhir_coding",
        sa.Column(
            "resource_id",
            sa.Text(),
            sa.ForeignKey("fhir_resources.resource_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("system", sa.Text(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("resource_id", "system", "code", name="pk_fhir_coding"),
    )
    op.create_index("ix_fhir_coding_system_code", "fhir_coding", ["system", "code"])

    # Populate fhir_coding from resource.code.coding[*] on insert/update.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION gd_sync_fhir_coding()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            DELETE FROM fhir_coding WHERE resource_id = NEW.resource_id;
            INSERT INTO fhir_coding (resource_id, system, code)
            SELECT NEW.resource_id,
                   coalesce(c ->> 'system', ''),
                   coalesce(c ->> 'code', '')
            FROM jsonb_array_elements(
                     coalesce(NEW.resource #> '{code,coding}', '[]'::jsonb)
                 ) AS c
            WHERE c ? 'code'
            ON CONFLICT DO NOTHING;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_fhir_coding AFTER INSERT OR UPDATE OF resource "
        "ON fhir_resources FOR EACH ROW EXECUTE FUNCTION gd_sync_fhir_coding()"
    )


# --------------------------------------------------------------------------- #
# audit_log append-only hardening (§4.9 / §11.6)
# --------------------------------------------------------------------------- #
def _harden_audit_log() -> None:
    # Block in-transaction UPDATE/DELETE at the row level. The GRANT-level REVOKE
    # from the app role is applied at role-provisioning time (out of scope here);
    # this trigger enforces append-only regardless of role.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION gd_audit_log_immutable()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log is append-only';
        END;
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_audit_log_no_update BEFORE UPDATE OR DELETE "
        "ON audit_log FOR EACH ROW EXECUTE FUNCTION gd_audit_log_immutable()"
    )


# --------------------------------------------------------------------------- #
# Columnstore / compression policy (§4.2)
# --------------------------------------------------------------------------- #
def _create_columnstore_policy() -> None:
    op.execute(
        """
        ALTER TABLE observation SET (
            timescaledb.compress,
            timescaledb.compress_segmentby = 'metric_id',
            timescaledb.compress_orderby = 'effective_time DESC'
        )
        """
    )
    # No retention policy — lifetime record.
    op.execute(
        "SELECT add_compression_policy('observation', compress_after => INTERVAL '14 days')"
    )


# --------------------------------------------------------------------------- #
# Continuous aggregates: daily -> weekly + monthly (§4.13)
# --------------------------------------------------------------------------- #
def _create_continuous_aggregates() -> None:
    # Daily (materialized_only=false so "today" is live).
    op.execute(
        """
        CREATE MATERIALIZED VIEW observation_daily
        WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
        SELECT
            user_id,
            metric_id,
            loinc_code,
            time_bucket(INTERVAL '1 day', effective_time) AS bucket,
            avg(value_num) AS avg_value,
            min(value_num) AS min_value,
            max(value_num) AS max_value,
            count(*) AS sample_count
        FROM observation
        GROUP BY user_id, metric_id, loinc_code,
                 time_bucket(INTERVAL '1 day', effective_time)
        WITH NO DATA
        """
    )
    # Weekly built DIRECTLY on daily (never weekly-on-monthly).
    op.execute(
        """
        CREATE MATERIALIZED VIEW observation_weekly
        WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
        SELECT
            user_id,
            metric_id,
            loinc_code,
            time_bucket(INTERVAL '7 days', bucket) AS bucket,
            avg(avg_value) AS avg_value,
            min(min_value) AS min_value,
            max(max_value) AS max_value,
            sum(sample_count) AS sample_count
        FROM observation_daily
        GROUP BY user_id, metric_id, loinc_code,
                 time_bucket(INTERVAL '7 days', bucket)
        WITH NO DATA
        """
    )
    # Monthly ALSO built directly on daily (fixed-on-variable is illegal, so
    # variable monthly buckets aggregate the fixed daily buckets).
    op.execute(
        """
        CREATE MATERIALIZED VIEW observation_monthly
        WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
        SELECT
            user_id,
            metric_id,
            loinc_code,
            time_bucket(INTERVAL '1 month', bucket) AS bucket,
            avg(avg_value) AS avg_value,
            min(min_value) AS min_value,
            max(max_value) AS max_value,
            sum(sample_count) AS sample_count
        FROM observation_daily
        GROUP BY user_id, metric_id, loinc_code,
                 time_bucket(INTERVAL '1 month', bucket)
        WITH NO DATA
        """
    )

    # Refresh policies with start_offset wide enough for late Garmin/lab backfill.
    op.execute(
        "SELECT add_continuous_aggregate_policy('observation_daily', "
        "start_offset => INTERVAL '90 days', end_offset => INTERVAL '1 hour', "
        "schedule_interval => INTERVAL '1 hour')"
    )
    op.execute(
        "SELECT add_continuous_aggregate_policy('observation_weekly', "
        "start_offset => INTERVAL '180 days', end_offset => INTERVAL '1 day', "
        "schedule_interval => INTERVAL '1 day')"
    )
    op.execute(
        "SELECT add_continuous_aggregate_policy('observation_monthly', "
        "start_offset => INTERVAL '365 days', end_offset => INTERVAL '1 day', "
        "schedule_interval => INTERVAL '1 day')"
    )


# --------------------------------------------------------------------------- #
# pgvector HNSW index — LAST, in autocommit block with CONCURRENTLY (§4.8)
# --------------------------------------------------------------------------- #
def _create_vector_index() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_doc_chunks_embedding_hnsw "
            "ON doc_chunks USING hnsw (embedding halfvec_cosine_ops) "
            "WITH (m = 16, ef_construction = 64)"
        )


# --------------------------------------------------------------------------- #
# Downgrade helpers
# --------------------------------------------------------------------------- #
def _drop_vector_index() -> None:
    with op.get_context().autocommit_block():
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_doc_chunks_embedding_hnsw")


def _drop_continuous_aggregates() -> None:
    for view in ("observation_monthly", "observation_weekly", "observation_daily"):
        op.execute(f"DROP MATERIALIZED VIEW IF EXISTS {view} CASCADE")


def _drop_side_tables_and_triggers() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_log_no_update ON audit_log")
    op.execute("DROP FUNCTION IF EXISTS gd_audit_log_immutable()")
    op.execute("DROP TRIGGER IF EXISTS trg_fhir_coding ON fhir_resources")
    op.execute("DROP FUNCTION IF EXISTS gd_sync_fhir_coding()")
    op.execute("DROP TABLE IF EXISTS fhir_coding CASCADE")


def _drop_tables() -> None:
    for table in (
        "provider_consent",
        "derived_metrics",
        "sync_state",
        "audit_log",
        "doc_chunks",
        "lab_results",
        "reports",
        "fhir_resources",
        "sampled_observation",
        "observation",
        "raw_payloads",
        "metric_definitions",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
