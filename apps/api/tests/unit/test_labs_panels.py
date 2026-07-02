"""Panel categorization invariants: every lab metric belongs to exactly one panel."""

from __future__ import annotations

from garmindash.coverage.metric_key import MetricKey
from garmindash.ingest.labs.panels import PANEL_BY_METRIC_KEY, PANEL_LABELS, panel_for


def _lab_keys() -> list[str]:
    return [k.value for k in MetricKey if k.value.startswith("lab.")]


def test_every_lab_metric_has_a_panel() -> None:
    missing = [k for k in _lab_keys() if k not in PANEL_BY_METRIC_KEY]
    assert not missing, f"lab metrics without a panel: {missing}"


def test_no_stray_panel_entries() -> None:
    strays = [k for k in PANEL_BY_METRIC_KEY if not k.startswith("lab.")]
    assert not strays


def test_every_assigned_panel_has_a_label() -> None:
    unlabeled = {p for p in PANEL_BY_METRIC_KEY.values() if p not in PANEL_LABELS}
    assert not unlabeled


def test_panel_for_known_and_unknown() -> None:
    assert panel_for("lab.glucose") == "cmp"
    assert panel_for("lab.hdl_cholesterol") in PANEL_LABELS or panel_for("lab.hdl") in PANEL_LABELS
    assert panel_for("sleep.duration") is None
