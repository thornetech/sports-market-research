"""Expiry tests: immutable expiry, fail-closed, 30-day code cap, no renewal,
boundary conditions.

Covers directive §12: expiration boundaries, fail-closed behavior.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from smresearch.errors import ExpiryInvalidError, HaltStateError
from smresearch.expiry import ExpiryEnforcer, HARD_EXPIRY_CAP_DAYS

UTC = timezone.utc


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def test_activate_writes_immutable_expiry(conn):
    ex = ExpiryEnforcer(conn)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    st = ex.activate(duration_days=10.0, now=now)
    assert st["status"] == "active"
    assert st["expires_at_utc"].startswith("2026-01-11")
    # Re-activation refused (immutable).
    with pytest.raises(ExpiryInvalidError):
        ex.activate(duration_days=5.0, now=now)


def test_hard_cap_30_days_in_code(conn):
    ex = ExpiryEnforcer(conn)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    st = ex.activate(duration_days=60.0, now=now)  # requests 60, capped to 30
    assert float(st["duration_requested_days"]) == 60.0
    assert float(st["duration_effective_days"]) == 30.0
    assert st["expires_at_utc"].startswith("2026-01-31")  # 30 days after Jan 1


def test_hard_cap_constant_is_30():
    assert HARD_EXPIRY_CAP_DAYS == 30
    # The enforcer refuses a hard_cap_days beyond the code constant.
    c = sqlite3.connect(":memory:")
    with pytest.raises(ValueError):
        ExpiryEnforcer(c, hard_cap_days=60)
    c.close()


def test_ensure_active_before_expiry(conn):
    ex = ExpiryEnforcer(conn)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    ex.activate(duration_days=10.0, now=now)
    st = ex.ensure_active(now=now + timedelta(days=5))
    assert st["status"] == "active"


def test_expiry_boundary_exact(conn):
    ex = ExpiryEnforcer(conn)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    ex.activate(duration_days=10.0, now=now)
    expires = now + timedelta(days=10)
    # Just before expiry: active.
    assert ex.ensure_active(now=expires - timedelta(seconds=1))["status"] == "active"
    # Exactly at expiry: refused (fail-closed, >= comparison).
    with pytest.raises(HaltStateError):
        ex.ensure_active(now=expires)
    # After expiry: still refused.
    with pytest.raises(HaltStateError):
        ex.ensure_active(now=expires + timedelta(days=1))


def test_corrupt_expiry_fail_closed(conn):
    ex = ExpiryEnforcer(conn)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    ex.activate(duration_days=10.0, now=now)
    conn.execute("UPDATE authorization SET value='not-a-date' WHERE key='expires_at_utc'")
    conn.commit()
    with pytest.raises(HaltStateError):
        ex.ensure_active(now=now)


def test_missing_expiry_fail_closed(conn):
    ex = ExpiryEnforcer(conn)
    # No activation: expires_at missing -> fail closed, never infinite.
    with pytest.raises(ExpiryInvalidError):
        ex.expires_at()
    with pytest.raises(HaltStateError):
        ex.ensure_active()


def test_no_renewal_path(conn):
    ex = ExpiryEnforcer(conn)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    ex.activate(duration_days=1.0, now=now)
    # reactivate is explicitly refused (no renewal by code).
    with pytest.raises(HaltStateError):
        ex.reactivate(duration_days=30.0)


def test_status_after_expiry(conn):
    ex = ExpiryEnforcer(conn)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    ex.activate(duration_days=1.0, now=now)
    later = now + timedelta(days=5)
    st = ex.status(now=later)
    assert st["status"] == "expired"
    assert st["days_remaining"] < 0