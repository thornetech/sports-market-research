"""Normalization tests: known-answer odds conversions + validation taxonomy."""

from __future__ import annotations

import pytest

from smresearch import normalize
from smresearch.errors import RejectClass, ValidationError


def test_american_to_decimal_known_answers():
    assert normalize.american_to_decimal(+100) == 2.0
    assert normalize.american_to_decimal(+150) == pytest.approx(2.5)
    assert normalize.american_to_decimal(+500) == pytest.approx(6.0)
    assert normalize.american_to_decimal(-110) == pytest.approx(1.909090909, rel=1e-9)
    assert normalize.american_to_decimal(-200) == pytest.approx(1.5)


def test_decimal_to_american_known_answers():
    assert normalize.decimal_to_american(2.0) == 100
    assert normalize.decimal_to_american(2.5) == 150
    assert normalize.decimal_to_american(1.5) == -200
    # round-trip
    for a in (+100, +150, -110, -200, +500):
        d = normalize.american_to_decimal(a)
        assert abs(normalize.decimal_to_american(d) - a) <= 1


def test_odds_range_rejected():
    with pytest.raises(ValidationError) as ei:
        normalize.american_to_decimal(0)
    assert ei.value.reject_class == RejectClass.ODDS_RANGE
    with pytest.raises(ValidationError):
        normalize.american_to_decimal(99999)
    with pytest.raises(ValidationError):
        normalize.decimal_to_american(0.5)  # <= 1.0


def test_implied_probability_and_overround():
    assert normalize.implied_probability(2.0) == pytest.approx(0.5)
    assert normalize.overround([0.55, 0.55]) == pytest.approx(0.10)
    assert normalize.overround([0.5, 0.5]) == pytest.approx(0.0)


def test_remove_vig_sums_to_one():
    p = normalize.remove_vig([0.55, 0.50])
    assert sum(p) == pytest.approx(1.0)
    assert p[0] > p[1]  # relative ordering preserved
    with pytest.raises(ValidationError):
        normalize.remove_vig([0.0, 0.5])  # non-positive


def test_normalize_price_record_valid():
    rec = normalize.normalize_price_record({
        "event_id": "E1", "book": "b", "market": "ml", "side": "home",
        "price_decimal": 1.9, "captured_at_utc": "2026-01-01T18:00:00Z",
        "reported_at_utc": "2026-01-01T18:00:02Z",
        "known_at_utc": "2026-01-01T18:00:05Z"})
    assert rec["price_decimal"] == 1.9
    assert rec["provider_stamp_after_capture"] is True  # reported > captured


def test_normalize_price_record_rejects():
    base = {"event_id": "E1", "book": "b", "market": "ml", "side": "home",
            "price_decimal": 1.9, "captured_at_utc": "2026-01-01T18:00:00Z",
            "reported_at_utc": "2026-01-01T18:00:02Z",
            "known_at_utc": "2026-01-01T18:00:05Z"}
    # missing field
    with pytest.raises(ValidationError) as ei:
        normalize.normalize_price_record({**base, "book": ""})
    assert ei.value.reject_class == RejectClass.SCHEMA_MISSING_FIELD
    # price out of range
    with pytest.raises(ValidationError) as ei:
        normalize.normalize_price_record({**base, "price_decimal": 0.5})
    assert ei.value.reject_class == RejectClass.ODDS_RANGE
    # naive timestamp
    with pytest.raises(ValidationError) as ei:
        normalize.normalize_price_record({**base, "captured_at_utc": "2026-01-01T18:00:00"})
    assert ei.value.reject_class == RejectClass.TIMESTAMP_NAIVE_AMBIGUOUS
    # american/decimal disagreement
    with pytest.raises(ValidationError) as ei:
        normalize.normalize_price_record({**base, "price_american": -500})
    assert ei.value.reject_class == RejectClass.SCHEMA_TYPE_ERROR


def test_validate_event_row_missing():
    with pytest.raises(ValidationError):
        normalize.validate_event_row({"a": 1}, ("a", "b"))