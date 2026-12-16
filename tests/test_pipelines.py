"""Pipeline end-to-end tests: ingest, collector, replay, incident.

Covers directive §12 areas exercised through the full pipelines: missing
data, duplicate ingestion, interrupted transactions, ledger persistence,
hard budget exhaustion, retry behavior, data-integrity failures, schema
consistency.
"""

from __future__ import annotations

import pytest

from fixtures import generate_dataset
from pipelines.ingest import run_ingest, run_ingest_with_recovery
from pipelines.collect_demo import run_demo, CollectorConfig
from pipelines.replay import run_replay
from pipelines.incident_demo import run_incident_demo


def test_ingest_end_to_end(tmp_path):
    data = generate_dataset()
    r = run_ingest(tmp_path / "ingest.db", dataset=data).as_dict()
    assert r["reconciliation_ok"] is True
    assert r["audit_chain_ok"] is True
    # Every table reconciles.
    for tname, t in r["tables"].items():
        assert t["reconciles"], tname
    # Malformed bait is quarantined (not silently dropped or accepted).
    assert sum(r["quarantined_by_class"].values()) >= 9
    # S8-M1: pin the injected duplicate census to ingest behavior so a broken
    # or zeroed duplicate injection fails the suite (the `>= 9` above is
    # satisfied by the malformed bait alone and would not catch it).
    def _mc(artifact):
        return sum(m["count"] for m in data.artifact_manifest
                   if m["artifact"] == artifact)
    assert _mc("duplicate_identical") > 0 and _mc("duplicate_conflicting") > 0
    assert r["tables"]["observations"]["unchanged_duplicates"] == _mc("duplicate_identical")
    assert r["quarantined_by_class"]["duplicate_conflict"] == _mc("duplicate_conflicting")


def test_ingest_recovery_idempotent(tmp_path):
    out = run_ingest_with_recovery(tmp_path / "rec.db", fault_table="observations",
                                   fault_index=500)
    assert out["interrupted"] is True
    assert out["rows_in_faulted_table_after_interrupt"] == 0  # rollback
    assert out["recovery_run"]["reconciliation_ok"] is True
    assert out["idempotent_run"]["inserted"] == 0
    assert out["idempotent_run"]["reconciles"] is True


def test_collector_budget_exhaustion(tmp_path):
    events = generate_dataset().events
    cfg = CollectorConfig(ceiling_credits=30.0, reserve_credits=3.0,
                          cost_per_request=3.0, windows_to_plan=12)
    out = run_demo(tmp_path / "col.db", cfg, events=events)
    r = out["report"]
    assert r["credits_spent"] == 27.0  # soft budget = 30 - 3 reserve
    assert r["credits_remaining"] == 3.0  # reserve intact
    assert r["reconciles"] is True
    assert not r["halted"]
    # No window exceeded the soft budget.
    assert r["windows_done"] + r["windows_capped"] + r["windows_unavailable"] == r["windows_planned"]


def test_collector_retry_billing(tmp_path):
    events = generate_dataset().events
    cfg = CollectorConfig(ceiling_credits=100.0, reserve_credits=3.0,
                          cost_per_request=3.0, windows_to_plan=4,
                          transient_failure_rate=1.0, max_retries=2)
    out = run_demo(tmp_path / "col_retry.db", cfg, events=events)
    r = out["report"]
    # Every window exhausts retries (3 attempts) and bills each.
    assert r["windows_missed"] == 4
    assert r["credits_spent"] == 4 * 3 * 3  # 4 windows x 3 attempts x 3 cr
    assert r["reconciles"] is True


def test_collector_expiry_fail_closed(tmp_path):
    from datetime import datetime, timezone
    from pipelines.collect_demo import DemoCollector
    events = generate_dataset().events
    # Activate a 1-day authorization at a fixed virtual time.
    c1 = DemoCollector(tmp_path / "exp.db",
                       CollectorConfig(ceiling_credits=100.0, expiry_days=1.0, windows_to_plan=4),
                       virtual_start_utc="2026-01-01T00:00:00+00:00")
    c1.expiry.activate(duration_days=1.0, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    c1.close()
    # Restart well past expiry -> refused at zero cost.
    c2 = DemoCollector(tmp_path / "exp.db",
                       CollectorConfig(ceiling_credits=100.0, windows_to_plan=4),
                       virtual_start_utc="2026-03-01T00:00:00+00:00")
    r = c2.run(events)
    assert r.halted and r.credits_spent == 0.0
    c2.close()


def test_collector_crash_recovery_books_and_halts(tmp_path):
    from pipelines.collect_demo import DemoCollector
    events = generate_dataset().events
    db = tmp_path / "rec.db"
    c = DemoCollector(db, CollectorConfig(ceiling_credits=100.0, windows_to_plan=4))
    # Crash between dispatch and book: a fetch_log row exists, the ledger
    # charge does not, outcome unknown (completed=False).
    c.inject_unlinked_dispatch("W-crash:poll:0", "W-crash", 3.0, completed=False)
    r = c.run(events)
    assert r.halted
    assert r.halt_reason == "crash_recovery"
    # The ladder conservatively booked the unknown-outcome dispatch
    # (over-charge, never under-count) and halted for owner review.
    assert r.halt_detail["ledger_total_after"] == 3.0
    assert r.halt_detail["halted"] is True
    c.close()


def test_collector_halted_refuses_before_recovery_at_zero_cost(tmp_path):
    # M-1 guard-order fix: a HALTED collector with unlinked dispatches must
    # refuse at zero cost, NOT raise HaltStateError out of the recovery
    # ladder (recovery runs after the halt/expiry guard).
    from pipelines.collect_demo import DemoCollector
    events = generate_dataset().events
    db = tmp_path / "halt.db"
    c = DemoCollector(db, CollectorConfig(ceiling_credits=100.0, windows_to_plan=4))
    c.ledger.halt("test halt")
    c.inject_unlinked_dispatch("W-x:poll:0", "W-x", 3.0, completed=False)
    r = c.run(events)  # must not raise
    assert r.halted
    assert r.halt_reason.startswith("halted:")
    assert r.credits_spent == 0.0  # recovery never ran: refused at zero cost
    c.close()


def test_collector_reconciliation_mismatch_halts(tmp_path):
    # M-2: a reconciliation mismatch is a hard failure, never silent noise.
    from pipelines.collect_demo import DemoCollector
    db = tmp_path / "recon.db"
    c = DemoCollector(db, CollectorConfig(ceiling_credits=100.0))
    # A ledger charge with NO matching fetch_log row breaks identity 1.
    c.ledger.book("orphan:charge", window_id="W-x", cost=3.0, kind="request")
    assert c._reconcile() is False
    assert c.ledger.is_halted()  # fail-closed
    c.close()


def test_collector_capped_outcome_makes_zero_requests(tmp_path):
    # m-2: the pipeline-level CAPPED outcome (hard-ceiling refusal, zero
    # requests for the capped attempt) is reachable and accounted.
    events = generate_dataset().events
    # ceiling=6, cost=3, reserve=0, every request transient: window 1 makes
    # 2 dispatches (spent 6), then the 3rd attempt is capped (zero requests);
    # later windows are unavailable (soft budget exhausted).
    cfg = CollectorConfig(ceiling_credits=6.0, reserve_credits=0.0,
                          cost_per_request=3.0, windows_to_plan=4,
                          transient_failure_rate=1.0, max_retries=3)
    out = run_demo(tmp_path / "capped.db", cfg, events=events)
    r = out["report"]
    assert r["windows_capped"] >= 1
    assert r["credits_spent"] == 6.0  # 2 attempts x 3 cr; the capped attempt booked nothing
    assert r["reconciles"] is True


def test_collector_outage_not_counted_as_done(tmp_path):
    # M-4: a provider outage collected nothing; it is recorded as an outage,
    # never fabricated as a completed window.
    events = generate_dataset().events
    cfg = CollectorConfig(ceiling_credits=100.0, windows_to_plan=4, outage_rate=1.0)
    out = run_demo(tmp_path / "outage.db", cfg, events=events)
    r = out["report"]
    assert r["windows_outage"] == 4
    assert r["windows_done"] == 0
    assert r["observations_stored"] == 0
    assert r["reconciles"] is True


def test_collector_redispatch_after_crash_unique_log_id(tmp_path):
    # C-2: re-processing a window whose pre-crash rows are linked but whose
    # status was never set must re-dispatch with a UNIQUE log_id and bill the
    # new request — never collide with, or silently drop, the pre-crash cost.
    from pipelines.collect_demo import DemoCollector
    events = generate_dataset().events
    db = tmp_path / "redispatch.db"
    cfg = CollectorConfig(ceiling_credits=100.0, windows_to_plan=4)
    c1 = DemoCollector(db, cfg)
    r1 = c1.run(events)
    assert r1.windows_done == 4
    target = c1.conn.execute(
        "SELECT window_id FROM plan_windows WHERE status='done' "
        "ORDER BY window_id LIMIT 1").fetchone()[0]
    # Crash AFTER book, BEFORE status-set: rows stay linked, status 'planned'.
    c1.conn.execute("UPDATE plan_windows SET status='planned' WHERE window_id=?", (target,))
    c1.conn.commit()
    before = int(c1.conn.execute(
        "SELECT COUNT(*) FROM fetch_log WHERE window_id=?", (target,)).fetchone()[0])
    c1.close()
    c2 = DemoCollector(db, cfg)  # restart over the same DB
    r2 = c2.run(events)
    ids = [row[0] for row in c2.conn.execute(
        "SELECT log_id FROM fetch_log WHERE window_id=?", (target,))]
    after = int(c2.conn.execute(
        "SELECT COUNT(*) FROM fetch_log WHERE window_id=?", (target,)).fetchone()[0])
    assert len(ids) == len(set(ids))  # no log_id collision
    assert after == before + 1         # re-dispatch billed as a NEW request
    assert r2.reconciles is True
    c2.close()


def test_replay_leakage_demo_shows_inflation():
    r = run_replay().as_dict()
    # On the bait events, the naive (leaky) analysis beats the correct one.
    subset = r["leakage_subset"]
    assert subset["scored"] > 0
    assert subset["naive"]["accuracy"] > subset["correct"]["accuracy"]
    # Aggregate inflation is present and honest.
    assert r["leakage_inflation"]["accuracy_naive_minus_correct"] > 0
    # Temporal correctness invariants hold.
    tc = r["temporal_checks"]
    assert tc["future_dated_leak_count"] == 0
    assert tc["outcome_admissible_violations"] == 0
    assert tc["temporal_split_disjoint"] is True


def test_incident_lifecycle_end_to_end():
    r = run_incident_demo().as_dict()
    assert r["corruption_injected"] > 0
    assert r["findings_total"] > 0
    assert r["byte_identity_restored"] is True
    assert r["integrity_check"] == "ok"
    assert r["post_repair_findings"] == 0
    assert r["recurrence_gate_rejected"] == 1
    assert r["repair_applied_rows"] == r["repair_plan_rows"] > 0


def test_validate_event_wraps_timestamp_errors():
    """m5 negative control: a malformed event row must raise ValidationError
    (so ingest quarantines just that row), not a bare KeyError/ValueError
    that would propagate, roll back the whole events batch, and lose every
    well-formed row with it.
    """
    from pipelines.ingest import _validate_event
    from smresearch.errors import RejectClass, ValidationError

    # missing scheduled_utc -> schema_missing_field (not KeyError)
    with pytest.raises(ValidationError) as ei:
        _validate_event({"event_id": "E1", "league": "SYN"})
    assert ei.value.reject_class == RejectClass.SCHEMA_MISSING_FIELD
    # naive scheduled_utc -> timestamp_naive_ambiguous (not bare ValueError)
    with pytest.raises(ValidationError) as ei:
        _validate_event({"event_id": "E1", "league": "SYN",
                         "scheduled_utc": "2026-01-01T19:00:00"})
    assert ei.value.reject_class == RejectClass.TIMESTAMP_NAIVE_AMBIGUOUS
    # malformed scheduled_utc -> malformed (not bare ValueError)
    with pytest.raises(ValidationError) as ei:
        _validate_event({"event_id": "E1", "league": "SYN",
                         "scheduled_utc": "not-a-timestamp"})
    assert ei.value.reject_class == RejectClass.MALFORMED