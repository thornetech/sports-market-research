"""Integrity tests: defect detectors, disjoint-source audit, repair planning,
byte-identity verification.

Covers directive §12: data-integrity failures, negative controls (validators
reject intentionally introduced defects).
"""

from __future__ import annotations

import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from smresearch import integrity, storage
from smresearch.integrity import DefectClass, Severity


def _final(event_id, home, away, winner=None, available="2026-01-01T21:00:00+00:00"):
    if winner is None:
        winner = "home" if home > away else ("away" if away > home else "tie")
    return {"event_id": event_id, "home_score": home, "away_score": away,
            "winner": winner, "available_at_utc": available}


def test_impossible_score_detection():
    finals = [_final("E1", 0, 0), _final("E2", 250, 240), _final("E3", -5, 10),
              _final("E4", 100, 90)]
    f = integrity.check_impossible_scores(finals)
    entities = {x.entity for x in f}
    assert "event:E1" in entities  # 0-0
    assert "event:E2" in entities  # above ceiling
    assert "event:E3" in entities  # negative
    assert "event:E4" not in entities  # plausible
    assert all(x.severity == Severity.CRITICAL for x in f)


def test_winner_consistency_detection():
    finals = [_final("E1", 100, 90, winner="away"),   # flip
              _final("E2", 100, 90, winner="home"),   # correct
              _final("E3", 90, 90, winner="home")]    # tie stored as home
    f = integrity.check_winner_consistency(finals)
    entities = {x.entity for x in f}
    assert "event:E1" in entities
    assert "event:E3" in entities
    assert "event:E2" not in entities


def test_stale_final_detection():
    now = datetime(2026, 1, 5, tzinfo=timezone.utc)
    finals = [_final("E1", 100, 90, available="2026-01-04T21:00:00+00:00"),  # ~1 day
              _final("E2", 100, 90, available="2025-12-01T21:00:00+00:00")]  # very old
    f = integrity.check_stale_finals(finals, now=now, max_age_hours=72.0)
    entities = {x.entity for x in f}
    assert "event:E2" in entities
    assert "event:E1" not in entities


def test_duplicate_conflict_detection():
    rows = [
        {"event_id": "E1", "book": "b", "price": 1.9},
        {"event_id": "E1", "book": "b", "price": 2.1},  # conflict
        {"event_id": "E2", "book": "b", "price": 1.5},
    ]
    f = integrity.check_duplicate_conflicts(rows, key_fields=("event_id", "book"))
    assert len(f) == 1
    assert f[0].defect_class == DefectClass.DUPLICATE_CONFLICT


def _board(event, inverted_book=None):
    obs = []
    for book in ("b1", "b2", "b3", "b4"):
        home = 2.80 if book == inverted_book else 1.50
        away = 1.50 if book == inverted_book else 2.80
        cap = "2026-01-01T00:00:00+00:00"
        obs.append({"event_id": event, "market": "ml", "captured_at_utc": cap,
                    "book": book, "side": "home", "price_decimal": home})
        obs.append({"event_id": event, "market": "ml", "captured_at_utc": cap,
                    "book": book, "side": "away", "price_decimal": away})
    return obs


def test_side_swap_consensus_inversion():
    # Consistent board -> no findings.
    assert integrity.check_side_swap_suspected(_board("E1")) == []
    # One inverted book -> flagged, and only that book.
    f = integrity.check_side_swap_suspected(_board("E1", inverted_book="b2"))
    assert {x.evidence["book"] for x in f} == {"b2"}
    assert all(x.defect_class == DefectClass.SIDE_SWAP_SUSPECTED for x in f)


def test_coverage_shortfall_reported_not_filled():
    obs = [
        {"event_id": "E1", "book": "b1", "side": "home", "price_decimal": 1.5},
        {"event_id": "E1", "book": "b2", "side": "home", "price_decimal": 1.6},
        {"event_id": "E2", "book": "b1", "side": "home", "price_decimal": 1.7},
    ]
    f = integrity.check_coverage(obs, expected_books=3)
    entities = {x.entity for x in f}
    assert "event:E2" in entities
    assert all(x.severity == Severity.INFO for x in f)  # reported, not critical


def test_disjoint_source_audit_catches_mismatch():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "audit.db"
        with storage.writer(p) as (conn, lock):
            clean = [_final("E1", 100, 90, winner="home"),
                     _final("E2", 80, 95, winner="away")]
            storage.ingest_table(conn, "outcomes", clean)
            conn.execute("UPDATE outcomes SET winner='away' WHERE event_id='E1'")
            conn.commit()
            report = integrity.audit_against_disjoint_source(
                conn, authoritative_rows=clean, source_name="authority")
            classes = {f.defect_class for f in report.findings}
            assert DefectClass.RESTATEMENT_MISMATCH in classes or DefectClass.WINNER_FLIP in classes


def test_repair_plan_restores_byte_identity():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "repair.db"
        with storage.writer(p) as (conn, lock):
            clean = [_final("E1", 100, 90, winner="home"),
                     _final("E2", 80, 95, winner="away"),
                     _final("E3", 110, 100, winner="home")]
            storage.ingest_table(conn, "outcomes", clean)
            baseline = integrity.RepairPlan(target_table="outcomes").row_hashes(conn, ("event_id",))
            conn.execute("UPDATE outcomes SET winner='home' WHERE event_id='E2'")
            conn.execute("UPDATE outcomes SET home_score=250, away_score=240 WHERE event_id='E3'")
            conn.commit()
            corrupted = integrity.RepairPlan(target_table="outcomes").row_hashes(conn, ("event_id",))
            assert corrupted != baseline
            auth = {o["event_id"]: o for o in clean}
            plan = integrity.RepairPlan(target_table="outcomes")
            for ev_id in ("E2", "E3"):
                row = conn.execute("SELECT * FROM outcomes WHERE event_id=?", (ev_id,)).fetchone()
                a = auth[ev_id]
                for fld in ("winner", "home_score", "away_score"):
                    if row[fld] != a[fld]:
                        plan.repairs.append({"row_key": {"event_id": ev_id}, "field": fld,
                                             "old": row[fld], "new": a[fld], "evidence": "authority"})
            result = plan.apply(conn, key_fields=("event_id",))
            assert result["repairs_applied"] == len(plan.repairs)
            restored = integrity.RepairPlan(target_table="outcomes").row_hashes(conn, ("event_id",))
            assert restored == baseline  # byte-identity restored
            assert storage.integrity_check(conn) == "ok"


def test_repair_plan_refuses_drift():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "drift.db"
        with storage.writer(p) as (conn, lock):
            storage.ingest_table(conn, "outcomes", [_final("E1", 100, 90, winner="home")])
            conn.execute("UPDATE outcomes SET winner='away' WHERE event_id='E1'")
            conn.commit()
            plan = integrity.RepairPlan(target_table="outcomes")
            # Plan expects old='home' but stored is 'away' -> drift -> refuse.
            plan.repairs.append({"row_key": {"event_id": "E1"}, "field": "winner",
                                 "old": "home", "new": "home", "evidence": "x"})
            with pytest.raises(ValueError):
                plan.apply(conn, key_fields=("event_id",))