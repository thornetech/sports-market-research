"""Ledger tests: cap-before-network, restart immunity, reserve, anomaly
booking, recovery ladder, reconciliation, duplicate billing, hard exhaustion.

Covers directive §12: ledger persistence, hard budget exhaustion.
"""

from __future__ import annotations

import sqlite3

import pytest

from smresearch.errors import (
    CapExceededError,
    DuplicateChargeError,
    HaltStateError,
    ReconciliationError,
)
from smresearch.ledger import CreditLedger, RecoveryOutcome


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def _ledger(conn, ceiling=30.0, reserve=0.0, cost=3.0):
    return CreditLedger(conn, ceiling_credits=ceiling, reserve_credits=reserve,
                        cost_per_request=cost)


def test_authorize_before_charge(conn):
    led = _ledger(conn)
    a = led.authorize()
    assert a.allowed and not a.capped
    assert led.spent() == 0.0  # authorize does not charge


def test_cap_before_network_zero_requests_when_capped(conn):
    led = _ledger(conn, ceiling=6.0, cost=3.0)
    led.book("l1")  # spent 3
    led.book("l2")  # spent 6
    a = led.authorize()  # projected 9 > 6 -> capped
    assert not a.allowed and a.capped
    # A capped decision makes zero requests: spent unchanged.
    assert led.spent() == 6.0


def test_hard_budget_exhaustion(conn):
    led = _ledger(conn, ceiling=9.0, cost=3.0)
    led.book("l1"); led.book("l2"); led.book("l3")  # spent 9 = ceiling
    assert led.spent() == 9.0
    assert led.remaining() == 0.0
    a = led.authorize()
    assert a.capped and not a.allowed


def test_restart_immunity(conn):
    # Spend, then create a NEW ledger over the same connection (simulating a
    # process restart: state lives in the DB, not memory).
    led1 = _ledger(conn, ceiling=30.0, cost=3.0)
    led1.book("l1"); led1.book("l2")
    assert led1.spent() == 6.0
    led2 = _ledger(conn, ceiling=30.0, cost=3.0)  # fresh instance, same DB
    assert led2.spent() == 6.0  # recovered from persistent state
    assert led2.remaining() == 24.0


def test_reserve_held_back(conn):
    led = _ledger(conn, ceiling=30.0, reserve=6.0, cost=3.0)
    assert led.usable_remaining() == 24.0  # ceiling - reserve - spent
    led.book("l1")
    assert led.usable_remaining() == 21.0


def test_duplicate_billing_conflict_halts(conn):
    led = _ledger(conn)
    led.book("l1", cost=3.0, detail="a")
    with pytest.raises(DuplicateChargeError):
        led.book("l1", cost=5.0, detail="b")  # conflicting
    assert led.is_halted()


def test_identical_rebook_idempotent(conn):
    led = _ledger(conn)
    led.book("l1", cost=3.0, detail="a")
    led.book("l1", cost=3.0, detail="a")  # identical -> idempotent
    assert led.spent() == 3.0
    assert not led.is_halted()


def test_halted_refuses_operations(conn):
    led = _ledger(conn)
    led.halt("owner")
    assert led.is_halted()
    with pytest.raises(HaltStateError):
        led.authorize()
    with pytest.raises(HaltStateError):
        led.book("l1")


def test_anomaly_charge_counts_toward_cap(conn):
    led = _ledger(conn, ceiling=10.0, cost=3.0)
    led.book("l1")  # 3
    led.book("anomaly-1", cost=4.0, kind="anomaly")  # +4 -> 7
    assert led.spent() == 7.0
    a = led.authorize(cost=3.0)  # 7+3=10 <= 10 ok
    assert a.allowed


def test_recovery_ladder_finalize_completed(conn):
    led = _ledger(conn, ceiling=100.0, cost=3.0)
    rep = led.recover(pending_fetch_log=[{"log_id": "p1", "cost_credits": 3.0, "completed": True}])
    outs = [a["outcome"] for a in rep["actions"]]
    assert RecoveryOutcome.FINALIZE_SNAPSHOT.value in outs
    assert led.spent() == 3.0
    assert led.is_halted()  # recovery halts for owner review


def test_recovery_ladder_conervative_incomplete(conn):
    led = _ledger(conn, ceiling=100.0, cost=3.0)
    rep = led.recover(pending_fetch_log=[{"log_id": "p1", "cost_credits": 3.0, "completed": False}])
    outs = [a["outcome"] for a in rep["actions"]]
    assert RecoveryOutcome.CONSERVATIVE_BOOK.value in outs
    assert led.spent() == 3.0  # over-charge, never under-count


def test_recovery_ladder_provider_delta(conn):
    led = _ledger(conn, ceiling=100.0, cost=3.0)
    led.book("l1", cost=3.0)  # ledger 3
    # Provider reports 10; ledger has 3 -> book delta 7 as anomaly.
    rep = led.recover(provider_reported_spend=10.0)
    outs = [a["outcome"] for a in rep["actions"]]
    assert RecoveryOutcome.PROVIDER_DELTA_BOOK.value in outs
    assert led.spent() == 10.0  # over-charge never under-count


def test_recovery_nothing_found_abandoned(conn):
    led = _ledger(conn, ceiling=100.0, cost=3.0)
    rep = led.recover(pending_fetch_log=[], provider_reported_spend=None)
    assert rep["actions"] == [{"outcome": RecoveryOutcome.ABANDONED_PRECRASH.value}]
    assert led.spent() == 0.0
    assert not led.is_halted()  # nothing to book -> no halt


def test_recovery_skips_already_booked(conn):
    led = _ledger(conn, ceiling=100.0, cost=3.0)
    led.book("p1", cost=3.0)  # already booked
    rep = led.recover(pending_fetch_log=[{"log_id": "p1", "cost_credits": 3.0, "completed": True}])
    # p1 already in ledger -> not double-booked.
    assert led.spent() == 3.0


def test_reconciliation_identity(conn):
    led = _ledger(conn, ceiling=100.0, cost=2.0)
    led.book("l1"); led.book("l2")  # 4
    rec = led.reconcile(4.0)
    assert rec["match"]
    with pytest.raises(ReconciliationError):
        led.reconcile(5.0)


def test_summary(conn):
    led = _ledger(conn, ceiling=30.0, reserve=3.0, cost=3.0)
    led.book("l1")
    s = led.summary()
    assert s["ceiling_credits"] == 30.0
    assert s["spent"] == 3.0
    assert s["remaining"] == 27.0
    assert s["charge_count"] == 1