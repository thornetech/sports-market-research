"""Collector reporting-accuracy regressions (SPORTS-02.2 Phase 1).

Covers the two deferred §8 P2 findings (`review/s8-ops.md`) — both FAILED
against the pre-remediation code, proving the defects — plus the reporting
scenarios pinned HERE: expiry before execution and mid-loop, previously spent
credits, a gate-disabled refusal, existing completed windows (re-run
denominator), durable halt, failed crash recovery, a run-level reconciliation
mismatch, and mixed outcome buckets.

Pinned in ``tests/test_pipelines.py`` instead: interrupted execution + restart
(redispatch / unique log_id), provider outage, budget exhaustion, retry
exhaustion, expiry fail-closed across restart, the capped zero-request
outcome, and the ``_reconcile()``-level mismatch check.

The corrected invariants:
- authorization expiry is a distinct outcome bucket, surfaced in the report
  (never laundered into benign "unavailable", never clobbered by the final
  ledger read);
- every return path reports authoritative ledger state (credits spent /
  remaining), never dataclass defaults;
- `reconciles` is tri-state — `None` means "never evaluated" (a refused run),
  which must not read as a reconciliation *failure*;
- the outcome buckets reconcile against THIS run's planned-window denominator
  (current-run activity vs cumulative persisted state).
"""

from __future__ import annotations

from datetime import datetime, timezone

from fixtures import generate_dataset
from pipelines.collect_demo import CollectorConfig, DemoCollector


def _denominator(r) -> int:
    return (r.windows_done + r.windows_missed + r.windows_capped
            + r.windows_unavailable + r.windows_halted + r.windows_outage
            + r.windows_expired)


# ---------------------------------------------------------------- S8-1 / S8-2

def test_s8_1_mid_loop_expiry_surfaced_not_benign(tmp_path):
    """Authorization lapsing mid-loop is an irreversible run stop: a distinct
    bucket + a surfaced reason, never a benign 'unavailable' window."""
    events = generate_dataset().events
    # 0.00002 days = 1.728 s of virtual time; the clock advances 1 s per
    # dispatch, so a 4-window run lapses the authorization after window 2.
    cfg = CollectorConfig(ceiling_credits=100.0, expiry_days=0.00002,
                          cost_per_request=3.0, windows_to_plan=4)
    c = DemoCollector(tmp_path / "s81.db", cfg,
                      virtual_start_utc="2026-01-01T00:00:00+00:00")
    r = c.run(events)
    c.close()
    assert r.halted is True, "mid-loop expiry must surface as a run stop"
    assert r.halt_reason is not None and r.halt_reason.startswith("expiry:")
    assert r.windows_expired == 2
    assert r.windows_unavailable == 0, "expiry must not launder into 'unavailable'"
    assert r.windows_done == 2
    assert r.credits_spent == 6.0  # zero-cost refusal: only pre-expiry billed
    assert r.windows_planned == 4  # pin the denominator (never a degenerate 0 == 0)
    assert _denominator(r) == r.windows_planned


def test_s8_2_guard_refusal_reports_ledger_state(tmp_path):
    """A guard-refused run over a ledger with prior spend reports the
    authoritative ledger accounting — not defaults — and does not read
    reconciliation-as-failure when it was never evaluated."""
    events = generate_dataset().events
    cfg = CollectorConfig(ceiling_credits=100.0, windows_to_plan=4)
    c = DemoCollector(tmp_path / "s82.db", cfg)
    c.ledger.book("prior:0", window_id="W-prior", cost=12.0, kind="request")
    c.ledger.halt("operator halt")
    r = c.run(events)  # guard refuses (durable halt) before any dispatch
    c.close()
    assert r.halted is True
    assert r.halt_reason is not None and r.halt_reason.startswith("halted:")
    assert r.credits_spent == 12.0
    assert r.credits_remaining == 88.0
    assert r.reconciles is None  # never evaluated != failure
    assert r.windows_planned == 4  # planning precedes the guard refusal


# ------------------------------------------------- directive scenario coverage

def test_expiry_before_execution_uses_expired_bucket(tmp_path):
    """Scenario 1 — authorization already lapsed at run start: the guard
    refuses and the pending windows bucket as EXPIRED (not halted), zero cost."""
    events = generate_dataset().events
    db = tmp_path / "exp_bucket.db"
    c1 = DemoCollector(db, CollectorConfig(ceiling_credits=100.0, expiry_days=1.0,
                                           windows_to_plan=4),
                       virtual_start_utc="2026-01-01T00:00:00+00:00")
    c1.expiry.activate(duration_days=1.0, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    c1.close()
    c2 = DemoCollector(db, CollectorConfig(ceiling_credits=100.0, windows_to_plan=4),
                       virtual_start_utc="2026-03-01T00:00:00+00:00")
    r = c2.run(events)
    c2.close()
    assert r.halted is True
    assert r.halt_reason.startswith("expiry:")
    assert r.windows_planned == 4  # pin the denominator (never a degenerate 0 == 0)
    assert r.windows_expired == r.windows_planned  # expiry bucket, not halted
    assert r.windows_halted == 0
    assert r.credits_spent == 0.0  # zero-cost refusal
    assert _denominator(r) == r.windows_planned


def test_rerun_over_completed_windows_denominator(tmp_path):
    """Scenarios 4 + 11 — a re-run over windows a prior run completed processes
    only the still-pending windows; THIS run's denominator is the pending set,
    and the buckets reconcile against it (current-run vs cumulative state)."""
    events = generate_dataset().events
    db = tmp_path / "rerun.db"
    c1 = DemoCollector(db, CollectorConfig(ceiling_credits=100.0, windows_to_plan=4))
    r1 = c1.run(events)
    assert r1.windows_done == 4  # fresh run completes all four
    target = c1.conn.execute("SELECT MIN(window_id) FROM plan_windows").fetchone()[0]
    c1.conn.execute("UPDATE plan_windows SET status='planned' WHERE window_id=?",
                    (target,))
    c1.conn.commit()
    c1.close()
    c2 = DemoCollector(db, CollectorConfig(ceiling_credits=100.0, windows_to_plan=4))
    r2 = c2.run(events)
    c2.close()
    # Only the one re-opened window is this run's work; the three completed
    # windows are NOT reprocessed.
    assert r2.windows_planned == 1
    assert r2.windows_done == 1
    assert _denominator(r2) == r2.windows_planned


def test_recovery_halt_reports_ledger_credits(tmp_path):
    """Scenario 6 — a crash-recovery halt reports the ledger state recovery
    just booked (not defaults) and accounts the unprocessed windows."""
    events = generate_dataset().events
    c = DemoCollector(tmp_path / "rec_cred.db",
                      CollectorConfig(ceiling_credits=100.0, windows_to_plan=4))
    c.inject_unlinked_dispatch("W-crash:poll:0", "W-crash", 7.0, completed=False)
    r = c.run(events)
    c.close()
    assert r.halted is True
    assert r.halt_reason == "crash_recovery"
    assert r.credits_spent == 7.0  # recovery conservatively booked the dispatch
    assert r.credits_remaining == 93.0
    assert r.windows_planned == 4  # pin the denominator (never a degenerate 0 == 0)
    assert r.windows_halted == r.windows_planned  # unprocessed windows accounted
    assert _denominator(r) == r.windows_planned


def test_durable_halt_reports_ledger_and_buckets(tmp_path):
    """Scenario 5 — a durable halt refuses at zero cost, buckets the pending
    windows as halted, reports authoritative ledger state, and leaves
    reconciliation unevaluated (None, not a false failure)."""
    events = generate_dataset().events
    c = DemoCollector(tmp_path / "halt_bucket.db",
                      CollectorConfig(ceiling_credits=100.0, windows_to_plan=4))
    c.ledger.book("prior:0", window_id="W-prior", cost=10.0, kind="request")
    c.ledger.halt("operator halt")
    r = c.run(events)
    c.close()
    assert r.halted is True
    assert r.halt_reason.startswith("halted:")
    assert r.windows_planned == 4  # pin the denominator (never a degenerate 0 == 0)
    assert r.windows_halted == r.windows_planned
    assert r.credits_spent == 10.0
    assert r.credits_remaining == 90.0
    assert r.reconciles is None  # never evaluated on a refused run


def test_mixed_outcomes_full_denominator(tmp_path):
    """Scenarios 7 + 11 — a run spanning multiple outcome buckets (capped +
    unavailable here) reconciles every planned window into exactly one bucket."""
    events = generate_dataset().events
    # ceiling 6 / cost 3 / reserve 0 / always-transient: window 1 books two
    # attempts then caps; the soft budget is spent, so later windows are
    # unavailable. Two distinct buckets, one denominator.
    cfg = CollectorConfig(ceiling_credits=6.0, reserve_credits=0.0,
                          cost_per_request=3.0, windows_to_plan=4,
                          transient_failure_rate=1.0, max_retries=3)
    c = DemoCollector(tmp_path / "mixed.db", cfg)
    r = c.run(events)
    c.close()
    assert r.windows_capped >= 1
    assert r.windows_unavailable >= 1
    assert r.credits_spent == 6.0
    assert _denominator(r) == r.windows_planned
    assert r.reconciles is True  # a normal (non-refused) run does reconcile


# -------------------------------------------------- gate / run-level recon

def test_gate_disabled_refusal_reports_ledger_state(tmp_path):
    """A gate-disabled run (``enabled=False``) refuses before any dispatch and
    still reports the AUTHORITATIVE ledger state — the credit-report lines on
    this path are the S8-2 invariant; deleting them would silently regress to
    a 0.0/ceiling-default report."""
    events = generate_dataset().events
    c = DemoCollector(tmp_path / "gate_off.db",
                      CollectorConfig(enabled=False, ceiling_credits=100.0,
                                      windows_to_plan=4))
    c.ledger.book("prior:0", window_id="W-prior", cost=12.0, kind="request")
    r = c.run(events)  # gate refuses before any dispatch
    c.close()
    assert r.halted is True
    assert r.halt_reason == "gate_disabled"
    assert r.credits_spent == 12.0  # authoritative ledger state, not defaults
    assert r.credits_remaining == 88.0
    assert r.reconciles is None  # never evaluated on a refused run


def test_run_level_reconciliation_mismatch_halts(tmp_path):
    """A reconciliation mismatch fails closed end-to-end through ``run()``: an
    orphan ledger charge (no matching fetch_log row) breaks identity 1, and the
    report surfaces ``reconciles is False`` + a durable halt — never a
    silently-green run. (``tests/test_pipelines.py`` pins the same mismatch at
    the ``_reconcile()`` level.)"""
    events = generate_dataset().events
    c = DemoCollector(tmp_path / "recon_run.db",
                      CollectorConfig(ceiling_credits=100.0, windows_to_plan=4))
    # A ledger charge with NO matching fetch_log row breaks identity 1.
    c.ledger.book("orphan:charge", window_id="W-x", cost=3.0, kind="request")
    r = c.run(events)  # processes the planned windows, then reconciles + halts
    c.close()
    assert r.windows_done == 4  # the run processed its windows before failing
    assert r.reconciles is False
    assert r.halted is True
    assert r.halt_reason.startswith("reconciliation")