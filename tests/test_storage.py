"""Storage tests: idempotent ingest, duplicates, final-only gate, quarantine,
interrupted transactions, single-writer lock, audit hash chain, schema.

Covers directive §12: duplicate ingestion, interrupted transactions,
concurrent writers, schema consistency, data-integrity failures.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from smresearch import storage
from smresearch.errors import LockHeldError, RejectClass


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "test.db"
    with storage.writer(p) as (conn, lock):
        yield conn, p
    # conn closed by the context manager


def _ev(i, **kw):
    base = {"event_id": f"EV-{i}", "league": "SYN", "season": "2026",
            "home_team": "A", "away_team": "B",
            "scheduled_utc": "2026-01-01T19:00:00+00:00", "status": "scheduled",
            "synthetic": 1}
    base.update(kw)
    return base


def test_migrate_idempotent(db):
    conn, _ = db
    v1 = storage.migrate(conn)
    v2 = storage.migrate(conn)
    assert v1 == v2 == storage.SCHEMA_VERSION


def test_ingest_insert_then_idempotent(db):
    conn, _ = db
    rows = [_ev(1), _ev(2)]
    r1 = storage.ingest_table(conn, "events", rows)
    assert r1.inserted == 2 and r1.unchanged_duplicates == 0
    # Re-ingest identical -> all unchanged duplicates, nothing inserted.
    r2 = storage.ingest_table(conn, "events", rows)
    assert r2.inserted == 0 and r2.unchanged_duplicates == 2
    assert r2.as_dict()["reconciles"]


def test_ingest_conflicting_duplicate_quarantined(db):
    conn, _ = db
    storage.ingest_table(conn, "events", [_ev(1)])
    # Same key, different payload -> conflict, quarantined, NOT overwritten.
    r = storage.ingest_table(conn, "events", [_ev(1, home_team="ZZZ")])
    assert r.conflicts_quarantined == 1 and r.inserted == 0
    stored = conn.execute("SELECT home_team FROM events WHERE event_id='EV-1'").fetchone()
    assert stored["home_team"] == "A"  # original preserved


def test_ingest_invalid_quarantined_with_class(db):
    conn, _ = db
    from smresearch.errors import ValidationError
    from smresearch import normalize

    def validate(raw):
        # Mirror the pipeline: normalize validates + converts timestamps, then
        # merge back over the raw record so non-price fields (known_at, status,
        # source, ...) are preserved for the insert.
        n = normalize.normalize_price_record(raw)
        return {**raw, "captured_at_utc": n["captured_at_utc"].isoformat(),
                "reported_at_utc": n["reported_at_utc"].isoformat()}

    # Use observations table with a price validator.
    good = {"event_id": "E1", "book": "b", "market": "ml", "side": "home",
            "price_decimal": 1.9, "captured_at_utc": "2026-01-01T18:00:00+00:00",
            "reported_at_utc": "2026-01-01T18:00:00+00:00", "known_at_utc": "2026-01-01T18:00:05+00:00",
            "status": "final", "revision": 0, "source": "synthetic", "synthetic": 1}
    bad_price = {**good, "price_decimal": 0.5, "event_id": "E2"}
    bad_naive = {**good, "captured_at_utc": "2026-01-01T18:00:00", "event_id": "E3"}
    r = storage.ingest_table(conn, "observations", [good, bad_price, bad_naive], validate=validate)
    assert r.inserted == 1
    assert r.invalid_quarantined == 2
    classes = {row["reject_class"] for row in conn.execute("SELECT reject_class FROM quarantine")}
    assert RejectClass.ODDS_RANGE.value in classes
    assert RejectClass.TIMESTAMP_NAIVE_AMBIGUOUS.value in classes


def test_final_only_gate(db):
    conn, _ = db
    obs = {"event_id": "E1", "book": "b", "market": "ml", "side": "home",
           "price_decimal": 1.9, "captured_at_utc": "2026-01-01T18:00:00+00:00",
           "reported_at_utc": "2026-01-01T18:00:00+00:00", "known_at_utc": "2026-01-01T18:00:05+00:00",
           "status": "final", "revision": 0, "source": "synthetic", "synthetic": 1}
    storage.ingest_table(conn, "observations", [obs])
    # Attempt to replace the final with an in-progress value -> gated.
    inprog = {**obs, "status": "in_progress"}
    r = storage.ingest_table(conn, "observations", [inprog])
    assert r.gated_rejections == 1
    assert conn.execute("SELECT status FROM observations WHERE event_id='E1'").fetchone()["status"] == "final"


def test_interrupted_transaction_rolls_back(db):
    conn, _ = db
    rows = [_ev(i) for i in range(10)]
    with pytest.raises(InterruptedError):
        storage.ingest_table(conn, "events", rows, fault_after=5)
    # The whole batch rolled back: zero rows landed.
    count = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    assert count == 0


def test_single_writer_lock(tmp_path):
    p = tmp_path / "lock.db"
    lock1 = storage.SingleWriterLock(p)
    lock1.acquire()
    try:
        lock2 = storage.SingleWriterLock(p)
        with pytest.raises(LockHeldError):
            lock2.acquire()
    finally:
        lock1.release()
    # After release, a new lock can be acquired.
    lock3 = storage.SingleWriterLock(p)
    lock3.acquire()
    lock3.release()


def test_audit_hash_chain(db):
    conn, _ = db
    storage.ingest_table(conn, "events", [_ev(1), _ev(2)])
    ok, n = storage.audit_verify(conn)
    assert ok and n >= 2
    # Tamper with an audit row -> chain verification fails.
    conn.execute("UPDATE audit_log SET detail = 'tampered' WHERE seq = (SELECT MIN(seq) FROM audit_log)")
    conn.commit()
    ok2, _ = storage.audit_verify(conn)
    assert not ok2


def test_reconciliation_identity(db):
    conn, _ = db
    before = storage.table_counts(conn)
    rows = [_ev(1), _ev(2), _ev(3)]
    r = storage.ingest_table(conn, "events", rows)
    after = storage.table_counts(conn)
    d = r.as_dict()
    assert d["reconciles"]
    assert d["rows_seen"] == d["inserted"] + d["unchanged_duplicates"] + d["conflicts_quarantined"] + d["invalid_quarantined"] + d["gated_rejections"]
    # Not merely by construction: the inserted counter must equal the actual
    # change in stored row count. The identity above holds by construction
    # (every row lands in exactly one bucket), so on its own it would not
    # catch a path that forgets to increment a bucket.
    assert after["events"] - before["events"] == d["inserted"] == 3


def test_table_counts_and_integrity(db):
    conn, _ = db
    storage.ingest_table(conn, "events", [_ev(1)])
    counts = storage.table_counts(conn)
    assert counts["events"] == 1
    assert storage.integrity_check(conn) == "ok"


def test_schedules_revision_key(db):
    conn, _ = db
    base = {"league": "SYN", "event_id": "E1", "season": "2026",
            "scheduled_utc": "2026-01-01T19:00:00+00:00", "revision": 0,
            "source": "gen", "captured_at_utc": "2026-01-01T00:00:00+00:00", "synthetic": 1}
    rev = {**base, "revision": 1, "scheduled_utc": "2026-01-01T21:00:00+00:00"}
    r = storage.ingest_table(conn, "schedules", [base, rev])
    assert r.inserted == 2 and r.conflicts_quarantined == 0  # revision in key


def test_datetime_values_reingest_idempotent(db):
    """M1 negative control: datetime-typed field values must not break
    idempotency. The write path stores datetimes as ISO-8601; the key lookup
    and the duplicate compare canonicalize through the same form. Before the
    fix, a datetime key bound via the sqlite3 default adapter (space
    separated) never matched the stored T-separated value, so an identical
    re-ingest produced a spurious duplicate conflict instead of an unchanged
    duplicate.
    """
    from datetime import datetime, timezone
    conn, _ = db
    ts = datetime(2026, 1, 1, 18, 0, tzinfo=timezone.utc)
    obs = {"event_id": "E-DT", "book": "b", "market": "ml", "side": "home",
           "price_decimal": 1.9, "captured_at_utc": ts, "reported_at_utc": ts,
           "known_at_utc": ts, "status": "final", "revision": 0,
           "source": "synthetic", "synthetic": 1}
    r1 = storage.ingest_table(conn, "observations", [dict(obs)])
    assert r1.inserted == 1, r1.as_dict()
    r2 = storage.ingest_table(conn, "observations", [dict(obs)])
    assert r2.unchanged_duplicates == 1, r2.as_dict()
    assert r2.conflicts_quarantined == 0, r2.as_dict()
    assert r2.inserted == 0


def test_missing_known_at_utc_quarantined_as_schema(db):
    """M4 negative control: an observation missing known_at_utc must be
    quarantined as a schema violation, not misclassified as a duplicate
    conflict. known_at_utc is the availability clock that drives
    point-in-time correctness, so its absence is a validity failure.
    """
    from smresearch import normalize
    conn, _ = db

    def validate(raw):
        n = normalize.normalize_price_record(raw)
        return {**raw,
                "captured_at_utc": n["captured_at_utc"].isoformat(),
                "reported_at_utc": n["reported_at_utc"].isoformat(),
                "known_at_utc": n["known_at_utc"].isoformat()}

    good = {"event_id": "E-KN", "book": "b", "market": "ml", "side": "home",
            "price_decimal": 1.9, "captured_at_utc": "2026-01-01T18:00:00+00:00",
            "reported_at_utc": "2026-01-01T18:00:00+00:00",
            "known_at_utc": "2026-01-01T18:00:05+00:00",
            "status": "final", "revision": 0, "source": "synthetic", "synthetic": 1}
    missing = {k: v for k, v in good.items() if k != "known_at_utc"}
    missing["event_id"] = "E-KN2"
    r = storage.ingest_table(conn, "observations", [good, missing], validate=validate)
    assert r.inserted == 1
    assert r.invalid_quarantined == 1
    classes = {row["reject_class"] for row in conn.execute("SELECT reject_class FROM quarantine")}
    assert RejectClass.SCHEMA_MISSING_FIELD.value in classes
    assert RejectClass.DUPLICATE_CONFLICT.value not in classes


def test_audit_middle_row_deletion_detected(db):
    """m7 negative control: deleting a MIDDLE audit row must be detected.
    The hash chain links each row to its predecessor, so removing a middle
    row breaks the linkage (the following row's prev_hash no longer matches
    the surviving predecessor). Tail truncation remains a documented
    limitation: without an external head-hash anchor it is not detectable.
    """
    conn, _ = db
    for i in range(3):
        storage.ingest_table(conn, "events", [_ev(i)])
    ok0, n0 = storage.audit_verify(conn)
    assert ok0 and n0 >= 3
    conn.execute("DELETE FROM audit_log WHERE seq = (SELECT MIN(seq) FROM audit_log) + 1")
    conn.commit()
    ok1, _ = storage.audit_verify(conn)
    assert not ok1