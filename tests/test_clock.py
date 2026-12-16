"""Point-in-time correctness tests (clock module).

Covers directive §7.C and §12: as-of joins, information availability,
publication delays, freshness, TZ normalization, event-time boundaries,
outcome-leakage prevention, future-data rejection, temporal train/test
separation — including the ±5 h ambiguity cases. Schedule-revision
resolution is exercised in tests/test_artifacts.py (as-of flip on injected
revisions) and tests/test_storage.py (revision in the ingest key).
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from smresearch import clock as clk
from smresearch.errors import LeakageError


def test_parse_utc_rejects_naive():
    with pytest.raises(ValueError):
        clk.parse_utc("2026-01-01T12:00:00")  # naive: ambiguous


def test_parse_utc_accepts_z_and_offset():
    assert clk.parse_utc("2026-01-01T12:00:00Z") == clk.parse_utc("2026-01-01T12:00:00+00:00")
    assert clk.parse_utc("2026-01-01T07:00:00-05:00") == clk.parse_utc("2026-01-01T12:00:00Z")


def test_resolve_naive_explicit():
    naive = datetime(2026, 1, 1, 12, 0, 0)
    assert clk.resolve_naive(naive, assume="utc") == clk.parse_utc("2026-01-01T12:00:00Z")
    assert clk.resolve_naive(naive, assume="-05:00") == clk.parse_utc("2026-01-01T17:00:00Z")


def test_publication_delay():
    cap = clk.parse_utc("2026-01-01T12:00:00Z")
    assert clk.publication_delay(cap, 300) == cap + timedelta(seconds=300)
    with pytest.raises(ValueError):
        clk.publication_delay(cap, -1)


def test_safe_cutoff_5h_ambiguity():
    """The conservative +5 h safe-cutoff rule (TZ-ambiguity defense)."""
    event_start = clk.parse_utc("2026-01-01T19:00:00Z")
    cutoff = clk.safe_cutoff(event_start, ambiguity_hours=5.0)
    assert cutoff == clk.parse_utc("2026-01-01T14:00:00Z")
    # A record stamped after the conservative cutoff is NOT unambiguously
    # pre-event (its stamp could have been misread by up to 5 h).
    assert clk.parse_utc("2026-01-01T16:00:00Z") > cutoff
    # A record stamped at/before the cutoff IS unambiguously pre-event.
    assert clk.parse_utc("2026-01-01T13:00:00Z") <= cutoff


def test_is_knowable_strict_rejects_future():
    cutoff = clk.parse_utc("2026-01-01T12:00:00Z")
    assert clk.is_knowable(clk.parse_utc("2026-01-01T11:00:00Z"), cutoff) is True
    assert clk.is_knowable(clk.parse_utc("2026-01-01T12:00:00Z"), cutoff) is True  # boundary inclusive
    with pytest.raises(LeakageError):
        clk.is_knowable(clk.parse_utc("2026-01-01T13:00:00Z"), cutoff, strict=True)
    # Non-strict returns False instead of raising.
    assert clk.is_knowable(clk.parse_utc("2026-01-01T13:00:00Z"), cutoff, strict=False) is False


def test_freshness_buckets():
    as_of = clk.parse_utc("2026-01-01T12:00:00Z")
    assert clk.freshness(clk.parse_utc("2026-01-01T11:50:00Z"), as_of).bucket == "fresh"
    assert clk.freshness(clk.parse_utc("2026-01-01T11:00:00Z"), as_of).bucket == "stale"
    assert clk.freshness(clk.parse_utc("2025-12-01T11:00:00Z"), as_of).bucket == "too_stale"
    assert clk.freshness(clk.parse_utc("2026-01-01T13:00:00Z"), as_of).bucket == "future"


def test_as_of_join_picks_latest_knowable():
    rows = [
        {"key": "a", "known_at_utc": "2026-01-01T10:00:00Z", "v": 1},
        {"key": "a", "known_at_utc": "2026-01-01T11:00:00Z", "v": 2},
        {"key": "a", "known_at_utc": "2026-01-01T13:00:00Z", "v": 3},  # after cutoff
        {"key": "b", "known_at_utc": "2026-01-01T09:00:00Z", "v": 9},
    ]
    cutoff = clk.parse_utc("2026-01-01T12:00:00Z")
    joined = clk.as_of_join(rows, cutoff)
    by_key = {r["key"]: r["v"] for r in joined}
    assert by_key["a"] == 2  # latest knowable, not the future v=3
    assert by_key["b"] == 9
    assert len(joined) == 2


def test_as_of_join_key_fields():
    """Explicit key_fields group by identity, ignoring payload columns."""
    rows = [
        {"event": "E1", "book": "b1", "side": "home", "price": 1.9,
         "known_at_utc": "2026-01-01T10:00:00Z"},
        {"event": "E1", "book": "b1", "side": "home", "price": 2.1,
         "known_at_utc": "2026-01-01T11:00:00Z"},  # later, same identity
    ]
    cutoff = clk.parse_utc("2026-01-01T12:00:00Z")
    joined = clk.as_of_join(rows, cutoff, key_fields=("event", "book", "side"))
    assert len(joined) == 1
    assert joined[0]["price"] == 2.1  # latest knowable wins


def test_as_of_join_strict_raises_on_future():
    rows = [{"key": "a", "known_at_utc": "2026-01-01T13:00:00Z", "v": 3}]
    cutoff = clk.parse_utc("2026-01-01T12:00:00Z")
    with pytest.raises(LeakageError):
        clk.as_of_join(rows, cutoff, strict=True)


def test_temporal_split_drops_gap_and_is_disjoint():
    dates = [clk.parse_utc(f"2026-01-{d:02d}T00:00:00Z") for d in range(1, 29)]
    train, test = clk.temporal_split(
        dates, train_end=clk.parse_utc("2026-01-10T00:00:00Z"),
        test_start=clk.parse_utc("2026-01-12T00:00:00Z"), gap_seconds=0)
    # 01-01..01-10 train; 01-11 in the gap (dropped); 01-12..01-28 test.
    assert len(train) == 10
    assert len(test) == 17
    assert not (set(map(str, train)) & set(map(str, test)))
    assert clk.parse_utc("2026-01-11T00:00:00Z") not in train
    assert clk.parse_utc("2026-01-11T00:00:00Z") not in test


def test_temporal_split_rejects_overlap():
    dates = [clk.parse_utc("2026-01-05T00:00:00Z")]
    with pytest.raises(LeakageError):
        clk.temporal_split(dates, train_end=clk.parse_utc("2026-01-10T00:00:00Z"),
                           test_start=clk.parse_utc("2026-01-08T00:00:00Z"))


def test_outcome_admissible_fail_closed():
    avail = clk.parse_utc("2026-01-01T21:00:00Z")
    assert clk.outcome_admissible(avail, avail - timedelta(hours=1), outcome="home") is False
    assert clk.outcome_admissible(avail, avail, outcome="home") is True
    assert clk.outcome_admissible(None, avail, outcome="home") is False
    assert clk.outcome_admissible(avail, avail, outcome=None) is False


def test_event_window_boundaries():
    start = clk.parse_utc("2026-01-01T19:00:00Z")
    end = clk.parse_utc("2026-01-01T21:00:00Z")
    s, e = clk.event_window(start, end, pre_seconds=3600)
    assert s == clk.parse_utc("2026-01-01T18:00:00Z")
    assert e == end
    with pytest.raises(ValueError):
        clk.event_window(end, start)  # end before start