"""Import-clean contract test for the ORM models.

Asserts every model class from docs/BUILD_CONTRACT imports, carries the exact
``__tablename__`` pinned there, and that ``Base.metadata`` registers all 12
tables. Runs on Python 3.11 with only ``sqlalchemy`` installed (no live DB).
"""

from __future__ import annotations

import pytest

from garmindash.db import base as db_base
from garmindash.db import models

# Pinned class -> table mapping (docs/BUILD_CONTRACT.md).
CONTRACT: dict[str, str] = {
    "MetricDefinitionRow": "metric_definitions",
    "Observation": "observation",
    "SampledObservation": "sampled_observation",
    "FhirResource": "fhir_resources",
    "LabResult": "lab_results",
    "Report": "reports",
    "RawPayload": "raw_payloads",
    "DocChunk": "doc_chunks",
    "AuditLog": "audit_log",
    "SyncState": "sync_state",
    "DerivedMetric": "derived_metrics",
    "ProviderConsent": "provider_consent",
}


def test_exactly_twelve_models() -> None:
    assert len(CONTRACT) == 12


@pytest.mark.parametrize(("class_name", "table_name"), CONTRACT.items())
def test_class_exists_with_expected_tablename(class_name: str, table_name: str) -> None:
    cls = getattr(models, class_name, None)
    assert cls is not None, f"{class_name} missing from garmindash.db.models"
    assert cls.__tablename__ == table_name, (
        f"{class_name}.__tablename__={cls.__tablename__!r}, expected {table_name!r}"
    )


@pytest.mark.parametrize(("class_name", "table_name"), CONTRACT.items())
def test_class_exported(class_name: str, table_name: str) -> None:
    assert class_name in models.__all__


def test_metadata_contains_all_contract_tables() -> None:
    tables = set(db_base.Base.metadata.tables)
    missing = {t for t in CONTRACT.values() if t not in tables}
    assert not missing, f"missing from Base.metadata: {sorted(missing)}"


def test_each_model_maps_to_a_registered_table() -> None:
    for class_name, table_name in CONTRACT.items():
        cls = getattr(models, class_name)
        assert cls.__table__.name == table_name
        assert cls.__table__ in db_base.Base.metadata.tables.values()


def test_every_model_has_a_primary_key() -> None:
    for class_name in CONTRACT:
        cls = getattr(models, class_name)
        assert cls.__table__.primary_key.columns, f"{class_name} has no primary key"


def test_base_import_does_not_create_engine() -> None:
    # Importing the module must not have instantiated the async engine (no DB).
    assert db_base._engine is None
