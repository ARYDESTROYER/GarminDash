"""Unit tests for the PURE confidence blend, routing, and status lifecycle."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.ingest.labs.verify import (
    AUTO_FINAL_THRESHOLD,
    REVIEW_THRESHOLD,
    ReviewBucket,
    Status,
    can_transition,
    gd_confidence,
    initial_status,
    moves_trend,
    route,
    transition,
)


# ------------------------------ confidence -------------------------------- #
def test_all_signals_perfect_is_one() -> None:
    signals = {
        "model_self": 1.0,
        "loinc_match": True,
        "ucum_valid": True,
        "range_plausible": True,
        "ocr_clean": 1.0,
        "multi_pass_agreement": True,
    }
    assert gd_confidence(signals) == pytest.approx(1.0)


def test_all_signals_zero_is_zero() -> None:
    signals = {
        "model_self": 0.0,
        "loinc_match": False,
        "ucum_valid": False,
        "range_plausible": False,
        "ocr_clean": 0.0,
        "multi_pass_agreement": False,
    }
    assert gd_confidence(signals) == 0.0


def test_confidence_never_logprob_based_is_bounded() -> None:
    # blend stays in [0,1] even with out-of-range inputs
    assert 0.0 <= gd_confidence({"model_self": 5.0, "loinc_match": True}) <= 1.0
    assert gd_confidence({"model_self": -3.0}) == 0.0


def test_missing_signals_renormalize() -> None:
    # only model_self + loinc supplied; both perfect -> 1.0 (renormalized)
    assert gd_confidence({"model_self": 1.0, "loinc_match": True}) == pytest.approx(1.0)


def test_empty_signals_is_zero() -> None:
    assert gd_confidence({}) == 0.0


# ------------------------------ routing ----------------------------------- #
def _perfect() -> dict:
    return {
        "model_self": 1.0,
        "loinc_match": True,
        "ucum_valid": True,
        "range_plausible": True,
        "ocr_clean": 1.0,
        "multi_pass_agreement": True,
    }


def test_route_auto_final() -> None:
    r = route(_perfect())
    assert r.bucket is ReviewBucket.AUTO_FINAL
    assert r.gd_confidence >= AUTO_FINAL_THRESHOLD
    assert r.hard_gate_failed is False


def test_route_review_bucket_on_soft_fail() -> None:
    signals = _perfect()
    signals["model_self"] = 0.5  # drags confidence below 0.95 but hard gates pass
    signals["ocr_clean"] = 0.5
    r = route(signals)
    assert REVIEW_THRESHOLD <= r.gd_confidence < AUTO_FINAL_THRESHOLD
    assert r.bucket is ReviewBucket.REVIEW


def test_route_manual_on_hard_gate_fail_even_if_high_conf() -> None:
    signals = _perfect()
    signals["loinc_match"] = False  # hard gate fails
    r = route(signals)
    assert r.bucket is ReviewBucket.MANUAL
    assert r.hard_gate_failed is True
    assert "loinc_match" in r.failed_signals


def test_route_manual_on_low_conf() -> None:
    signals = {
        "model_self": 0.1,
        "loinc_match": True,
        "ucum_valid": True,
        "range_plausible": True,
        "ocr_clean": 0.1,
        "multi_pass_agreement": False,
    }
    r = route(signals)
    assert r.gd_confidence < REVIEW_THRESHOLD
    assert r.bucket is ReviewBucket.MANUAL


def test_initial_status_from_bucket() -> None:
    assert initial_status(ReviewBucket.AUTO_FINAL) is Status.FINAL
    assert initial_status(ReviewBucket.REVIEW) is Status.PRELIMINARY
    assert initial_status(ReviewBucket.MANUAL) is Status.PRELIMINARY


# ------------------------------ lifecycle --------------------------------- #
def test_preliminary_to_final_allowed() -> None:
    assert can_transition(Status.PRELIMINARY, Status.FINAL)
    assert transition("preliminary", "final") is Status.FINAL


def test_final_to_amended_and_corrected() -> None:
    assert can_transition(Status.FINAL, Status.AMENDED)
    assert can_transition(Status.FINAL, Status.CORRECTED)
    assert transition(Status.FINAL, Status.AMENDED) is Status.AMENDED


def test_reject_to_entered_in_error() -> None:
    assert transition(Status.PRELIMINARY, Status.ENTERED_IN_ERROR) is Status.ENTERED_IN_ERROR
    assert transition(Status.FINAL, Status.ENTERED_IN_ERROR) is Status.ENTERED_IN_ERROR


def test_entered_in_error_is_terminal() -> None:
    assert not can_transition(Status.ENTERED_IN_ERROR, Status.FINAL)
    with pytest.raises(ValueError, match="illegal status transition"):
        transition(Status.ENTERED_IN_ERROR, Status.FINAL)


def test_preliminary_cannot_jump_to_amended() -> None:
    assert not can_transition(Status.PRELIMINARY, Status.AMENDED)
    with pytest.raises(ValueError):
        transition(Status.PRELIMINARY, Status.AMENDED)


def test_final_cannot_go_back_to_preliminary() -> None:
    assert not can_transition(Status.FINAL, Status.PRELIMINARY)


# ------------------------- trend-safety invariant ------------------------- #
@pytest.mark.parametrize(
    "status,expected",
    [
        (Status.FINAL, True),
        (Status.AMENDED, True),
        (Status.CORRECTED, True),
        (Status.PRELIMINARY, False),
        (Status.REGISTERED, False),
        (Status.CANCELLED, False),
        (Status.ENTERED_IN_ERROR, False),
        (Status.UNKNOWN, False),
    ],
)
def test_trend_safety_invariant(status: Status, expected: bool) -> None:
    assert moves_trend(status) is expected
    assert moves_trend(status.value) is expected


# ------------------------------ hypothesis -------------------------------- #
@given(
    model_self=st.floats(min_value=0, max_value=1),
    ocr=st.floats(min_value=0, max_value=1),
)
def test_confidence_in_unit_interval(model_self: float, ocr: float) -> None:
    c = gd_confidence(
        {
            "model_self": model_self,
            "loinc_match": True,
            "ucum_valid": True,
            "range_plausible": True,
            "ocr_clean": ocr,
            "multi_pass_agreement": True,
        }
    )
    assert 0.0 <= c <= 1.0


@given(
    loinc=st.booleans(),
    ucum=st.booleans(),
    plausible=st.booleans(),
)
def test_any_hard_gate_fail_forces_manual(loinc: bool, ucum: bool, plausible: bool) -> None:
    signals = {
        "model_self": 1.0,
        "loinc_match": loinc,
        "ucum_valid": ucum,
        "range_plausible": plausible,
        "ocr_clean": 1.0,
        "multi_pass_agreement": True,
    }
    r = route(signals)
    if not (loinc and ucum and plausible):
        assert r.bucket is ReviewBucket.MANUAL
