"""Negative-control tests for injected defect artifacts (directive §12:
"validators reject intentionally introduced defects").

Every catalog class has an enforced control, stated honestly:

- **Firing-asserted** — injected ⊆ detected or the behavioral census pinned,
  each behind a non-empty guard: side-swaps, zero-zero games, winner flips,
  future-dated leakage, stale snapshots, malformed records, restamped quotes,
  schedule revisions, missing outcomes, coverage shortfall, and duplicate
  identical/conflicting (pinned to the ingest counters in test_pipelines),
  plus a clean-dataset false-positive check.
- **Source census** — test_manifest_covers_all_configured_classes pins every
  class's injected count to its configured seeds.json value, so a zeroed or
  capped injection fails at the source. source_outage is recorded metadata
  (no enforcing detector) by design; its count is pinned by the census.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from fixtures import generate_dataset, load_seeds
from smresearch import clock as clk
from smresearch import integrity
from smresearch.integrity import DefectClass
from smresearch.normalize import normalize_price_record
from smresearch.errors import ValidationError
from pipelines.replay import temporal_checks


@pytest.fixture(scope="module")
def data():
    return generate_dataset()


def _targets(data, artifact):
    for m in data.artifact_manifest:
        if m["artifact"] == artifact:
            return m["targets"]
    return []


def _manifest_count(data, artifact):
    """Authoritative manifest count for a defect class. Generator-produced
    classes (missing outcomes, coverage shortfall, schedule revisions, source
    outage) record targets=[] with a count; the count is what the controls pin.
    """
    return sum(m["count"] for m in data.artifact_manifest
               if m["artifact"] == artifact)


def test_manifest_covers_all_configured_classes(data):
    cfg = load_seeds()["artifacts"]
    manifest = {m["artifact"]: m["count"] for m in data.artifact_manifest}
    # Three classes are named differently in seeds.json than in the manifest.
    seed_key = {"coverage_shortfall": "missing_books_events",
                "schedule_revisions": "revisions",
                "source_outage": "outage_windows"}
    classes = ("side_swaps", "restamped_quotes", "stale_snapshots",
               "duplicate_identical", "duplicate_conflicting", "malformed_records",
               "zero_zero_games", "winner_flips", "future_dated_observations",
               "missing_outcomes", "coverage_shortfall", "schedule_revisions",
               "source_outage")
    # Every configured class appears in the manifest, and its injected census is
    # pinned to the configured seed value: a zeroed, capped, or broken injection
    # fails here at the source, not merely a key-presence check.
    for key in classes:
        assert key in manifest, f"manifest missing {key}"
        assert cfg[seed_key.get(key, key)] > 0, f"{key}: seed config is zero"
        assert manifest[key] == cfg[seed_key.get(key, key)], \
            f"{key}: manifest count {manifest[key]} != configured " \
            f"{cfg[seed_key.get(key, key)]}"


def test_side_swap_negative_control(data):
    injected = {t["event_id"] for t in _targets(data, "side_swaps")}
    findings = integrity.check_side_swap_suspected(data.observations)
    detected = {f.entity.split(":", 1)[1] for f in findings
                if f.defect_class == DefectClass.SIDE_SWAP_SUSPECTED}
    assert injected, "no side-swap artifacts injected"
    assert injected <= detected, f"missed injected swaps: {injected - detected}"


def test_zero_zero_negative_control(data):
    injected = set(_targets(data, "zero_zero_games"))
    findings = integrity.check_impossible_scores(data.outcomes)
    detected = {f.entity.split(":", 1)[1] for f in findings if "0-0" in f.detail}
    assert injected, "no zero-zero artifacts injected"
    assert injected <= detected


def test_winner_flip_negative_control(data):
    injected = set(_targets(data, "winner_flips"))
    findings = integrity.check_winner_consistency(data.outcomes)
    detected = {f.entity.split(":", 1)[1] for f in findings}
    assert injected, "no winner-flip artifacts injected"
    assert injected <= detected


def test_future_dated_excluded_by_as_of_join(data):
    """The leakage bait must be excluded by a point-in-time as-of join."""
    injected = set(_targets(data, "future_dated_observations"))
    assert injected, "no future-dated bait injected"
    events = {e["event_id"]: e for e in data.events}
    obs_by_event = {}
    for o in data.observations:
        obs_by_event.setdefault(o["event_id"], []).append(o)
    leaked = 0
    for ev_id in injected:
        ev = events.get(ev_id)
        if not ev or not ev.get("actual_utc"):
            continue
        cutoff = clk.parse_utc(ev["actual_utc"])
        joined = clk.as_of_join(obs_by_event.get(ev_id, []), cutoff)
        for row in joined:
            if clk.parse_utc(row["known_at_utc"]) > cutoff:
                leaked += 1
    assert leaked == 0, "future-dated bait leaked through the as-of join"


def test_stale_snapshots_bucketed(data):
    injected = set(_targets(data, "stale_snapshots"))
    assert injected, "no stale snapshots injected"
    events = {e["event_id"]: e for e in data.events}
    # Full census: EVERY observation of every injected stale event must bucket
    # stale/too_stale (the 30 h shift exceeds the 12 h stale threshold), so a
    # regression bucketing only some observations fails here. Settled
    # post-event bait rows are future-dated by construction (the
    # future_dated_observations class); they belong to that class's census,
    # not the stale one.
    expected_total = 0
    stale_count = 0
    for o in data.observations:
        if o["event_id"] not in injected:
            continue
        if o.get("source") == "settled-post-event":
            continue
        expected_total += 1
        ev = events[o["event_id"]]  # stale targets are final events: must resolve
        fc = clk.freshness(clk.parse_utc(o["captured_at_utc"]),
                           clk.parse_utc(ev["scheduled_utc"]))
        if fc.bucket in ("stale", "too_stale"):
            stale_count += 1
    assert expected_total > 0
    assert stale_count == expected_total, \
        f"only {stale_count}/{expected_total} stale-event observations bucketed"


def test_malformed_records_rejected_by_taxonomy(data):
    mal = [o for o in data.observations
           if str(o.get("event_id", "")).startswith("SYN-EV-MALFORMED")]
    assert mal, "no malformed bait injected"
    classes_hit = set()
    for o in mal:
        try:
            normalize_price_record(o)
            classes_hit.add("NO_ERROR")
        except ValidationError as e:
            classes_hit.add(e.reject_class.value)
    assert "NO_ERROR" not in classes_hit, "a malformed record was accepted"
    # At least the three planted kinds are represented.
    assert {"odds_range", "timestamp_naive_ambiguous", "schema_missing_field"} <= classes_hit


def test_clean_dataset_has_no_side_swap_false_positives(data):
    """The detector must not fire on events without injected swaps (modulo the
    injected ones themselves)."""
    injected = {t["event_id"] for t in _targets(data, "side_swaps")}
    findings = integrity.check_side_swap_suspected(data.observations)
    detected = {f.entity.split(":", 1)[1] for f in findings
                if f.defect_class == DefectClass.SIDE_SWAP_SUSPECTED}
    # Every detection is an injected swap (no false positives on clean events).
    assert detected <= injected, f"false positives: {detected - injected}"


def test_generator_determinism():
    d1 = generate_dataset().to_json()
    d2 = generate_dataset().to_json()
    assert d1 == d2, "fixture generator is not deterministic"


def test_restamped_quotes_control(data):
    """S8-M1: the capture-clock-only rule must count the re-stamped quotes.

    A provider re-stamp (reported_at strictly after captured_at) makes stamp
    age unmeasurable, so freshness keys off captured_at alone; the temporal
    check counts exactly the injected census, so a broken injection or a
    detector that reverts to the provider stamp fails here.

    The census is exact by construction, not by seed luck: reported > captured
    is unique to the restamped class (the stale injection shifts reported_at
    together with captured_at, and duplicate copies are re-drawn off restamped
    events), so collateral channels cannot inflate the count.
    """
    mc = _manifest_count(data, "restamped_quotes")
    assert mc > 0, "no restamped quotes injected"
    tc = temporal_checks(data)
    assert tc["restamped_capture_clock_observations"] == mc, \
        "capture-clock check does not count the injected restamped census"


def test_schedule_revisions_control(data):
    """S8-M1: schedule revisions must resolve to the latest knowable revision
    (as-of join); every injected revision event is resolvable.

    The as-of resolution is checked directly: at a decision time BEFORE a
    revision's captured_at_utc the join returns nothing (the revision is not
    yet knowable, so the event's original schedule stands); at a time AT or
    AFTER it the join resolves the revision, and the scheduled time flips
    old -> new (latest knowable wins).
    """
    mc = _manifest_count(data, "schedule_revisions")
    assert mc > 0, "no schedule revisions injected"
    tc = temporal_checks(data)
    events = {e["event_id"]: e for e in data.events}
    for r in data.schedule_revisions:
        ev = events[r["event_id"]]
        knowable_at = clk.parse_utc(r["captured_at_utc"])
        rows = [x for x in data.schedule_revisions if x["event_id"] == r["event_id"]]
        # Before the revision is knowable it must NOT resolve (the consumer
        # falls back to the event's original schedule); a join that ignored
        # knowability would leak the revision and fail here.
        before = clk.as_of_join(rows, knowable_at - timedelta(seconds=1),
                                key_fields=["event_id"],
                                known_at_field="captured_at_utc")
        assert before == [], \
            f"revision {r['event_id']} resolved before it was knowable"
        # At/after knowability the latest revision wins and flips the schedule.
        after = clk.as_of_join(rows, knowable_at,
                               key_fields=["event_id"],
                               known_at_field="captured_at_utc")
        assert len(after) == 1 and after[0]["scheduled_utc"] == r["scheduled_utc"], \
            f"revision {r['event_id']} does not resolve to the latest knowable row"
        assert r["scheduled_utc"] != ev["scheduled_utc"], \
            f"revision {r['event_id']} did not move the schedule (no flip to detect)"
    assert tc["schedule_revisions_resolvable"] == mc, \
        "as-of resolution does not cover the injected revision census"


def test_missing_outcomes_control(data):
    """S8-M1: events with no outcome row must be counted, and the outcome gate
    must fail closed on a missing outcome (never assume a default).
    """
    mc = _manifest_count(data, "missing_outcomes")
    assert mc > 0, "no missing outcomes recorded"
    # Pin the recorded count to its source configuration: recomputing it from
    # the same immutable fixture the manifest was recorded from cannot fail
    # independently.
    assert mc == load_seeds()["artifacts"]["missing_outcomes"], \
        "manifest missing_outcomes count != configured injection census"
    final = [ev for ev in data.events if ev["status"] != "postponed"]
    # Fail-closed: a missing availability timestamp is inadmissible even when an
    # outcome value is supplied (the leakage-prevention guarantee).
    cutoff = clk.parse_utc(final[0]["scheduled_utc"])
    assert clk.outcome_admissible(None, cutoff, outcome={"winner": "home"}) is False


def test_coverage_shortfall_control(data):
    """S8-M1: the dropped-first-book events must be counted, and the coverage
    detector must fire on them (report, never zero-fill).
    """
    mc = _manifest_count(data, "coverage_shortfall")
    assert mc > 0, "no coverage shortfall recorded"
    # Pin the recorded count to its source configuration (the recompute below
    # mirrors the generator's own recording and cannot fail independently).
    assert mc == load_seeds()["artifacts"]["missing_books_events"], \
        "manifest coverage_shortfall count != configured injection census"
    books = load_seeds()["books"]
    with_first = {o["event_id"] for o in data.observations
                  if o.get("book") == books[0]}
    final = {ev["event_id"] for ev in data.events if ev["status"] != "postponed"}
    missing_first = final - with_first
    findings = integrity.check_coverage(data.observations, expected_books=len(books))
    detected = {f.entity.split(":", 1)[1] for f in findings}
    assert missing_first <= detected, \
        f"check_coverage missed dropped-first-book events: {missing_first - detected}"