"""ORM models for every GarminDash table (ARCHITECTURE.md §4).

Plain SQLAlchemy 2.x models only. TimescaleDB-specific DDL (hypertable creation,
continuous aggregates, columnstore/compression policies) and the pgvector HNSW
index live in Alembic migrations, NOT here, so this module imports on Python 3.11
with only ``sqlalchemy`` installed. Hot-path columns that are actually vectors or
generated columns in Postgres are declared here as plain JSON/typed placeholders
(annotated in comments + created via raw DDL in the migration).

Table/class name pairs are pinned by docs/BUILD_CONTRACT.md and must not drift.

All timestamps are stored in UTC; daily rows are bucketed by ``effective_date``
(the source-local calendar date).
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, REAL, UUID
from sqlalchemy.orm import Mapped, mapped_column

from garmindash.db.base import Base

# TIMESTAMPTZ helper: SQLAlchemy DateTime(timezone=True) maps to TIMESTAMPTZ on PG.
_TZ = DateTime(timezone=True)


class MetricDefinitionRow(Base):
    """Coverage matrix — the single source of coding truth (§4.1).

    Dimension table driving BOTH the Garmin and lab pipelines. ``is_official=false``
    renders as a "provisional" badge in the UI.
    """

    __tablename__ = "metric_definitions"

    metric_key: Mapped[str] = mapped_column(Text, primary_key=True)
    code_system: Mapped[str] = mapped_column(Text, nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    is_official: Mapped[bool] = mapped_column(Boolean, nullable=False)
    display: Mapped[str] = mapped_column(Text, nullable=False)
    ucum_code: Mapped[str] = mapped_column(Text, nullable=False)
    ucum_display: Mapped[str] = mapped_column(Text, nullable=False)
    fhir_value_type: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    native_unit: Mapped[str | None] = mapped_column(Text)
    conversion: Mapped[dict | None] = mapped_column(JSONB)
    crosswalk_note: Mapped[str | None] = mapped_column(Text)
    loinc_version: Mapped[str] = mapped_column(Text, nullable=False)


class Observation(Base):
    """Canonical numeric fact table (§4.2) — narrow/long EAV, TimescaleDB hypertable.

    Partitioned on ``effective_time`` (7-day chunks) by the migration. The unique
    ``(effective_date, user_id, loinc_code, series_offset)`` is both the dedup
    anchor and query index; ``series_offset`` uses non-NULL sentinel 0 for daily
    rows (NULLs are not deduped).
    """

    __tablename__ = "observation"

    # TimescaleDB requires the partitioning column (effective_time) in every
    # unique/primary key. The dedup tuple (effective_date, user_id, loinc_code,
    # series_offset) is enforced by a separate unique index below; the PK here
    # simply carries the partition column so the ORM has a mapped primary key.
    effective_time: Mapped[dt.datetime] = mapped_column(_TZ, primary_key=True, nullable=False)
    effective_date: Mapped[dt.date] = mapped_column(Date, primary_key=True, nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, nullable=False)
    loinc_code: Mapped[str] = mapped_column(Text, primary_key=True, nullable=False)
    series_offset: Mapped[int] = mapped_column(
        Integer, primary_key=True, nullable=False, server_default=text("0")
    )
    tz_offset_min: Mapped[int | None] = mapped_column(Integer)
    # §4.2 declares metric_id as INTEGER "REFERENCES metric_definitions". The
    # coverage-matrix PK is TEXT (metric_key), so the numeric surrogate is kept
    # unconstrained here; resolution to metric_definitions happens at the
    # normalizer/repository layer via metric_key + loinc_code.
    metric_id: Mapped[int] = mapped_column(Integer, nullable=False)
    group_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source: Mapped[str] = mapped_column(Text, nullable=False)
    source_priority: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    value_num: Mapped[float | None] = mapped_column(Double)
    value_text: Mapped[str | None] = mapped_column(Text)
    value_code: Mapped[str | None] = mapped_column(Text)
    value_bool: Mapped[bool | None] = mapped_column(Boolean)
    unit: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str | None] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(Text)
    raw_ingestion_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("raw_payloads.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_ref: Mapped[str | None] = mapped_column(Text)
    ingested_at: Mapped[dt.datetime] = mapped_column(_TZ, nullable=False, server_default=func.now())

    __table_args__ = (
        # The composite PK (effective_time, effective_date, user_id, loinc_code,
        # series_offset) is the dedup anchor and query index; TimescaleDB requires
        # the partition column (effective_time) in it. The §4.2 dedup tuple
        # (effective_date, user_id, loinc_code, series_offset) is a prefix of the
        # PK, so ON CONFLICT targets it via the migration's named unique index.
        Index(
            "ix_observation_user_metric_time",
            "user_id",
            "metric_id",
            text("effective_time DESC"),
            postgresql_include=["value_num", "unit"],
        ),
        CheckConstraint(
            "(value_num IS NOT NULL)::int + (value_text IS NOT NULL)::int + "
            "(value_code IS NOT NULL)::int + (value_bool IS NOT NULL)::int = 1",
            name="ck_observation_one_value",
        ),
    )


class SampledObservation(Base):
    """FHIR SampledData waveform / high-frequency store (§4.3) — hypertable.

    Beat-to-beat HR, HRV RR-intervals, sleep-stage vectors, stress. Never exploded
    to one EAV row per sample.
    """

    __tablename__ = "sampled_observation"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    effective_time: Mapped[dt.datetime] = mapped_column(_TZ, nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    metric_id: Mapped[int] = mapped_column(Integer, nullable=False)
    origin: Mapped[float | None] = mapped_column(Double)
    period_ms: Mapped[float | None] = mapped_column(Double)
    factor: Mapped[float | None] = mapped_column(Double)
    lower_limit: Mapped[float | None] = mapped_column(Double)
    upper_limit: Mapped[float | None] = mapped_column(Double)
    dimensions: Mapped[int | None] = mapped_column(Integer)
    # FLOAT4[] in Postgres; compressed bytea per-window is an alternative encoding.
    data: Mapped[list[float] | None] = mapped_column(ARRAY(REAL))
    raw_ingestion_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("raw_payloads.id", ondelete="RESTRICT"),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_sampled_observation_user_time", "user_id", "metric_id", "effective_time"),
    )


class FhirResource(Base):
    """JSONB source of truth for labs/summaries/derived (§4.4).

    STORED generated columns (loinc_code, effective, value_num) are created by the
    migration via raw DDL; here they are plain nullable columns so the ORM never
    tries to write them. Never reassemble a resource from columns — always return
    the stored JSONB.
    """

    __tablename__ = "fhir_resources"

    resource_id: Mapped[str] = mapped_column(Text, primary_key=True)
    resource_type: Mapped[str] = mapped_column(Text, nullable=False)
    resource: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # Generated STORED columns (declared as read-only in the migration):
    loinc_code: Mapped[str | None] = mapped_column(Text)
    effective: Mapped[dt.datetime | None] = mapped_column(_TZ)
    value_num: Mapped[float | None] = mapped_column(Numeric)
    value_unit: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    row_hash: Mapped[str | None] = mapped_column(Text)


class LabResult(Base):
    """Relational lab mirror for fast trend queries (§4.5) — hypertable on collected_at.

    Trend queries filter ``verification_status IN ('final','amended','corrected')``
    at the DB layer so unverified values never move a trendline.
    """

    __tablename__ = "lab_results"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    collected_at: Mapped[dt.datetime] = mapped_column(_TZ, nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    analyte_code: Mapped[str] = mapped_column(Text, nullable=False)
    analyte_system: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'http://loinc.org'")
    )
    value_num: Mapped[float | None] = mapped_column(Double)
    value_text: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    reference_low: Mapped[float | None] = mapped_column(Double)
    reference_high: Mapped[float | None] = mapped_column(Double)
    reference_text: Mapped[str | None] = mapped_column(Text)
    interpretation_flag: Mapped[str | None] = mapped_column(Text)
    specimen: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'preliminary'")
    )
    gd_confidence: Mapped[float | None] = mapped_column(Double)
    gd_confidence_signals: Mapped[dict | None] = mapped_column(JSONB)
    source_report_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("reports.id", ondelete="SET NULL")
    )
    fhir_resource_id: Mapped[str | None] = mapped_column(Text)
    ingest_key: Mapped[str] = mapped_column(CHAR(64), nullable=False)

    __table_args__ = (
        # Mirrors the migration exactly: lab_results is a Timescale hypertable
        # partitioned on collected_at, so the dedup unique index must include
        # the partition key. The upsert's ON CONFLICT arbiter targets this.
        UniqueConstraint("ingest_key", "collected_at", name="uq_lab_results_ingest_key"),
        Index("ix_lab_results_user_analyte_time", "user_id", "analyte_code", "collected_at"),
    )


class Report(Base):
    """Lab PDF provenance (§4.6)."""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_pdf_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    lab_name: Mapped[str | None] = mapped_column(Text)
    vendor: Mapped[str | None] = mapped_column(Text)
    report_date: Mapped[dt.date | None] = mapped_column(Date)
    binary_resource_id: Mapped[str | None] = mapped_column(Text)
    # COMPRESSION lz4 applied via raw DDL in the migration.
    extracted_text: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = mapped_column(_TZ, nullable=False, server_default=func.now())

    __table_args__ = (UniqueConstraint("source_pdf_hash", name="uq_reports_source_pdf_hash"),)


class RawPayload(Base):
    """Append-only provenance store (§4.7).

    ``content_hash`` is the SHA-256 of the ORIGINAL raw bytes (not re-serialized
    JSON). ``ON CONFLICT (content_hash) DO NOTHING`` makes backfill/replay
    idempotent. Every normalized row carries ``raw_ingestion_id`` FK (NOT NULL).
    """

    __tablename__ = "raw_payloads"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    content_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    metric: Mapped[str | None] = mapped_column(Text)
    source_date: Mapped[dt.date | None] = mapped_column(Date)
    source: Mapped[str | None] = mapped_column(Text)
    # COMPRESSION lz4 on payload_json / payload_text applied via raw DDL.
    payload_json: Mapped[dict | None] = mapped_column(JSONB)
    payload_pdf: Mapped[bytes | None] = mapped_column(LargeBinary)
    payload_text: Mapped[str | None] = mapped_column(Text)
    ingested_at: Mapped[dt.datetime] = mapped_column(_TZ, nullable=False, server_default=func.now())

    __table_args__ = (UniqueConstraint("content_hash", name="uq_raw_payloads_content_hash"),)


class DocChunk(Base):
    """pgvector narrative-text chunks for RAG (§4.8, ``doc_chunks``).

    ``embedding`` is HALFVEC(768) in Postgres; declared here as a plain float
    array placeholder so the ORM imports without pgvector installed. The HNSW
    index (``halfvec_cosine_ops``) is built in an autocommit block in the
    migration. nomic prefixes + model/dim are stored per row; re-embed on model
    change.
    """

    __tablename__ = "doc_chunks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chunk_text: Mapped[str | None] = mapped_column(Text)
    source_doc_id: Mapped[int | None] = mapped_column(BigInteger)
    effective_date: Mapped[dt.datetime | None] = mapped_column(_TZ)
    loinc_codes: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    doc_type: Mapped[str | None] = mapped_column(Text)
    # HALFVEC(768) in PG; plain array placeholder for import-clean ORM.
    embedding: Mapped[list[float] | None] = mapped_column(ARRAY(REAL))
    model: Mapped[str | None] = mapped_column(Text)
    dim: Mapped[int | None] = mapped_column(Integer)
    doc_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB)

    __table_args__ = (
        Index("ix_doc_chunks_effective_date", "effective_date"),
        Index("ix_doc_chunks_loinc_codes", "loinc_codes", postgresql_using="gin"),
    )


class AuditLog(Base):
    """FHIR AuditEvent hypertable, append-only, hash-chained (§4.9).

    ``REVOKE UPDATE, DELETE`` from the app role is applied in the migration.
    Stores resource IDs + SHA-256 hashes of REDACTED prompts, never PHI values.
    """

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    recorded: Mapped[dt.datetime] = mapped_column(_TZ, nullable=False)
    type_code: Mapped[str | None] = mapped_column(Text)
    subtype_code: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str | None] = mapped_column(CHAR(1))  # C/R/U/D/E
    outcome: Mapped[int | None] = mapped_column(SmallInteger)  # 0/4/8/12
    outcome_desc: Mapped[str | None] = mapped_column(Text)
    agent_who: Mapped[str | None] = mapped_column(Text)
    agent_requestor: Mapped[bool | None] = mapped_column(Boolean)
    agent_network_address: Mapped[str | None] = mapped_column(Text)
    agent_network_type: Mapped[int | None] = mapped_column(SmallInteger)
    source_observer: Mapped[str | None] = mapped_column(Text)
    purpose_of_event: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    is_egress: Mapped[bool | None] = mapped_column(Boolean)
    egress_host: Mapped[str | None] = mapped_column(Text)
    request_hash: Mapped[str | None] = mapped_column(CHAR(64))
    response_hash: Mapped[str | None] = mapped_column(CHAR(64))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cached_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str | None] = mapped_column(Text)
    entities: Mapped[dict | None] = mapped_column(JSONB)
    audit_metadata: Mapped[dict | None] = mapped_column("metadata", JSONB)
    prev_hash: Mapped[str | None] = mapped_column(CHAR(64))
    row_hash: Mapped[str | None] = mapped_column(CHAR(64))

    __table_args__ = (Index("ix_audit_log_recorded", text("recorded DESC")),)


class SyncState(Base):
    """Per-source sync watermark + circuit breaker state (§4.10)."""

    __tablename__ = "sync_state"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[str] = mapped_column(Text, primary_key=True)
    watermark_date: Mapped[dt.date | None] = mapped_column(Date)
    last_sync_at: Mapped[dt.datetime | None] = mapped_column(_TZ)
    last_sync_status: Mapped[str | None] = mapped_column(Text)
    circuit_open: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    backoff_until: Mapped[dt.datetime | None] = mapped_column(_TZ)
    consecutive_login_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )


class DerivedMetric(Base):
    """Materialized recursive/EWMA outputs mirrored for fast plotting (§4.11)."""

    __tablename__ = "derived_metrics"

    effective_date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    metric_key: Mapped[str] = mapped_column(Text, primary_key=True)
    value_num: Mapped[float | None] = mapped_column(Double)
    inputs: Mapped[dict | None] = mapped_column(JSONB)
    computed_at: Mapped[dt.datetime] = mapped_column(_TZ, nullable=False, server_default=func.now())


class ProviderConsent(Base):
    """Per-provider cloud egress consent (§4.12).

    ``opted_in`` is re-read on every cloud LLM call (never cached) to avoid TOCTOU.
    """

    __tablename__ = "provider_consent"

    provider: Mapped[str] = mapped_column(Text, primary_key=True)
    opted_in: Mapped[bool | None] = mapped_column(Boolean)
    consented_at: Mapped[dt.datetime | None] = mapped_column(_TZ)
    consent_version: Mapped[str | None] = mapped_column(String(64))


__all__ = [
    "MetricDefinitionRow",
    "Observation",
    "SampledObservation",
    "FhirResource",
    "LabResult",
    "Report",
    "RawPayload",
    "DocChunk",
    "AuditLog",
    "SyncState",
    "DerivedMetric",
    "ProviderConsent",
]
