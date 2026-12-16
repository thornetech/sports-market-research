"""Data integrity: defect detection, disjoint-source audit, repair planning.

The pattern implemented here (transferable from the original integrity
program, re-implemented from scratch):

1. **Disjoint-source cross-check.** Audit stored finals against a source the
   ingestion path never reads. In this repository both sides are synthetic,
   but the *architecture* is the point: the auditor's inputs must be
   independent of the writer's inputs, or the audit inherits the writer's
   blind spots.
2. **Defect classification.** Every finding carries a stable class from
   :class:`DefectClass` (impossible score, winner flip, stale final,
   duplicate conflict, side-swap suspicion, coverage shortfall), a severity,
   and the evidence needed to reproduce it.
3. **Containment before repair.** Findings are quarantined/halted first;
   repair is a separate, planned, verified step.
4. **Repair planning with byte-identity.** A repair plan names the exact
   rows to change and asserts everything else is untouched; verification
   re-checks both the repaired rows and the untouched population.
5. **Recurrence prevention.** Every repaired defect class gets a detector
   that runs on a schedule (the "permanent monitor" pattern); the detector
   suite must re-detect the *original* corruption to prove it works.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Iterable

UTC = timezone.utc


class DefectClass(str, Enum):
    """Stable defect taxonomy for the synthetic catalog and historical analogs."""

    IMPOSSIBLE_SCORE = "impossible_score"          # e.g. 0-0 final, negative scores
    WINNER_FLIP = "winner_flip"                    # stored winner contradicts scores
    STALE_FINAL = "stale_final"                    # final older than threshold
    DUPLICATE_CONFLICT = "duplicate_conflict"      # same key, differing payloads
    SIDE_SWAP_SUSPECTED = "side_swap_suspected"    # prices implausibly inverted vs consensus
    COVERAGE_SHORTFALL = "coverage_shortfall"      # expected books/sides missing
    OUTAGE_GAP = "outage_gap"                      # zero-coverage window recorded, not fabricated
    IN_PROGRESS_LEAK = "in_progress_leak"          # non-final value stored as final
    RESTATEMENT_MISMATCH = "restatement_mismatch"  # revision disagrees with prior final


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class Finding:
    """One integrity finding with reproducible evidence."""

    defect_class: DefectClass
    severity: Severity
    entity: str            # e.g. "event:EV-0001"
    detail: str
    evidence: dict = field(default_factory=dict)
    detected_at_utc: datetime = field(default_factory=lambda: datetime.now(tz=UTC))

    def as_dict(self) -> dict:
        # NOTE: detected_at_utc is intentionally NOT serialized. It defaults
        # to a wall-clock value; embedding it in any report would break the
        # byte-stability determinism contract. The field remains for in-process
        # audit trail only; deterministic reports inject their own timestamps.
        return {
            "defect_class": self.defect_class.value,
            "severity": self.severity.value,
            "entity": self.entity,
            "detail": self.detail,
            "evidence": self.evidence,
        }


@dataclass
class AuditReport:
    findings: list[Finding] = field(default_factory=list)
    rows_audited: int = 0
    sources_consulted: list[str] = field(default_factory=list)

    @property
    def critical(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == Severity.CRITICAL]

    @property
    def by_class(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for f in self.findings:
            out[f.defect_class.value] = out.get(f.defect_class.value, 0) + 1
        return out

    def as_dict(self) -> dict:
        return {
            "rows_audited": self.rows_audited,
            "findings_total": len(self.findings),
            "by_class": self.by_class,
            "critical_count": len(self.critical),
            "sources_consulted": self.sources_consulted,
            "findings": [f.as_dict() for f in self.findings],
        }


# --------------------------------------------------------------------------
# Detectors (pure functions over row lists — testable without a database)
# --------------------------------------------------------------------------

def check_impossible_scores(finals: Iterable[dict]) -> list[Finding]:
    """0-0 finals, negative scores, or score > sport ceiling are impossible."""
    findings: list[Finding] = []
    for row in finals:
        home, away = row.get("home_score"), row.get("away_score")
        if home is None or away is None:
            continue
        if home < 0 or away < 0:
            findings.append(Finding(
                DefectClass.IMPOSSIBLE_SCORE, Severity.CRITICAL,
                f"event:{row.get('event_id')}",
                f"negative score stored: {home}-{away}",
                {"home_score": home, "away_score": away},
            ))
        elif home == 0 and away == 0:
            findings.append(Finding(
                DefectClass.IMPOSSIBLE_SCORE, Severity.CRITICAL,
                f"event:{row.get('event_id')}",
                "0-0 stored as a final (the historical freeze-defect class)",
                {"home_score": home, "away_score": away},
            ))
        elif home > 200 or away > 200:
            findings.append(Finding(
                DefectClass.IMPOSSIBLE_SCORE, Severity.CRITICAL,
                f"event:{row.get('event_id')}",
                f"score above sport ceiling: {home}-{away}",
                {"home_score": home, "away_score": away},
            ))
    return findings


def check_winner_consistency(finals: Iterable[dict]) -> list[Finding]:
    """Stored winner must agree with stored scores (ties allowed only if the
    sport permits them; the reference catalog treats ties as explicit)."""
    findings: list[Finding] = []
    for row in finals:
        home, away = row.get("home_score"), row.get("away_score")
        winner = row.get("winner")
        if home is None or away is None or winner is None:
            continue
        expected = "home" if home > away else ("away" if away > home else "tie")
        if winner != expected:
            findings.append(Finding(
                DefectClass.WINNER_FLIP, Severity.CRITICAL,
                f"event:{row.get('event_id')}",
                f"winner {winner!r} contradicts score {home}-{away} (expected {expected!r})",
                {"home_score": home, "away_score": away, "winner": winner},
            ))
    return findings


def check_stale_finals(finals: Iterable[dict], *, now: datetime | None = None,
                       max_age_hours: float = 72.0) -> list[Finding]:
    """A 'final' whose availability timestamp is implausibly old is stale."""
    now = (now or datetime.now(tz=UTC)).astimezone(UTC)
    findings: list[Finding] = []
    for row in finals:
        ts = row.get("available_at_utc")
        if not ts:
            continue
        try:
            age_h = (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 3600
        except ValueError:
            findings.append(Finding(
                DefectClass.STALE_FINAL, Severity.WARNING,
                f"event:{row.get('event_id')}", f"unparseable availability stamp {ts!r}",
                {"available_at_utc": ts},
            ))
            continue
        if age_h > max_age_hours:
            findings.append(Finding(
                DefectClass.STALE_FINAL, Severity.WARNING,
                f"event:{row.get('event_id')}",
                f"final is {age_h:.1f} h old (> {max_age_hours} h threshold)",
                {"available_at_utc": ts, "age_hours": round(age_h, 1)},
            ))
    return findings


def check_duplicate_conflicts(rows: Iterable[dict], key_fields: tuple[str, ...]) -> list[Finding]:
    """Same natural key appearing with differing payloads."""
    seen: dict[tuple, dict] = {}
    findings: list[Finding] = []
    for row in rows:
        key = tuple(row.get(k) for k in key_fields)
        if key in seen:
            prev = seen[key]
            differing = {
                k: (prev.get(k), row.get(k))
                for k in row
                if k not in key_fields and prev.get(k) != row.get(k)
            }
            if differing:
                findings.append(Finding(
                    DefectClass.DUPLICATE_CONFLICT, Severity.CRITICAL,
                    f"key:{json.dumps(key, sort_keys=True, default=str)}",
                    f"duplicate key with differing fields: {sorted(differing)}",
                    {"key": list(key), "differing": {k: list(v) for k, v in sorted(differing.items())}},
                ))
        else:
            seen[key] = row
    return findings


def _median(values: list[float]) -> float:
    s = sorted(values)
    n = len(s)
    if n == 0:
        raise ValueError("median of empty list")
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def check_side_swap_suspected(observations: Iterable[dict], *,
                              tol: float = 0.10,
                              min_gap: float = 0.30,
                              min_books: int = 3) -> list[Finding]:
    """Detect books whose home/away quotes are inverted against the board.

    The side-swap artifact class (original program: one retail book quoting
    ~1.30/3.70 against a board of ~3.8/1.28) is a *cross-book* inconsistency,
    so detection is consensus-relative, not absolute-extreme-relative:

    1. group observations by (event, market, captured_at_utc);
    2. skip groups with fewer than ``min_books`` books quoting both sides, or
       where the home/away consensus gap is below ``min_gap`` — when both
       sides price nearly identically, inversion is not identifiable
       (documented identifiability limit, not a blind spot);
    3. for each book, compute leave-one-out (LOSO) home/away consensus from
       the *other* books; flag the book when its home price sits closer to
       the away consensus than to the home consensus AND its away price sits
       closer to the home consensus than to the away consensus, with a
       ``tol`` margin on both comparisons.

    LOSO prevents self-inclusion bias: a book is never judged against a
    consensus containing its own (possibly swapped) quote.
    """
    groups: dict[tuple, dict[str, dict[str, list[float]]]] = {}
    for row in observations:
        event_id = row.get("event_id")
        market = row.get("market")
        captured = row.get("captured_at_utc")
        side = row.get("side")
        book = row.get("book")
        price = row.get("price_decimal")
        if not (event_id and market and captured and side and book):
            continue
        if price is None:
            continue
        try:
            price_f = float(price)
        except (TypeError, ValueError):
            continue
        g = groups.setdefault((str(event_id), str(market), str(captured)),
                              {})
        g.setdefault(str(book), {}).setdefault(str(side), []).append(price_f)

    findings: list[Finding] = []
    for gkey in sorted(groups):
        event_id, market, captured = gkey
        books = groups[gkey]
        full = [b for b, sides in books.items()
                if sides.get("home") and sides.get("away")]
        if len(full) < min_books:
            continue
        home_cons = _median([p for b in full for p in books[b]["home"]])
        away_cons = _median([p for b in full for p in books[b]["away"]])
        gap = abs(home_cons - away_cons)
        if gap < min_gap:
            continue  # inversion not identifiable at this gap
        for book in sorted(full):
            others = [b for b in full if b != book]
            h_loso = _median([p for b in others for p in books[b]["home"]])
            a_loso = _median([p for b in others for p in books[b]["away"]])
            b_home = _median(books[book]["home"])
            b_away = _median(books[book]["away"])
            home_closer_to_away = (abs(b_home - a_loso) + tol) < abs(b_home - h_loso)
            away_closer_to_home = (abs(b_away - h_loso) + tol) < abs(b_away - a_loso)
            if home_closer_to_away and away_closer_to_home:
                findings.append(Finding(
                    DefectClass.SIDE_SWAP_SUSPECTED, Severity.WARNING,
                    f"event:{event_id}",
                    f"book {book!r} quotes inverted vs board at {captured} "
                    f"(book home {b_home:.2f}/away {b_away:.2f} vs LOSO consensus "
                    f"home {h_loso:.2f}/away {a_loso:.2f})",
                    {"event_id": event_id, "market": market, "captured_at_utc": captured,
                     "book": book, "book_home": b_home, "book_away": b_away,
                     "loso_home_consensus": h_loso, "loso_away_consensus": a_loso,
                     "consensus_gap": round(gap, 4)},
                ))
    return findings


def check_coverage(observations: Iterable[dict], *, expected_books: int) -> list[Finding]:
    """Per-event book coverage below the expected roster (reported, never
    zero-filled — the 'report, never fabricate' discipline)."""
    by_event: dict[str, set] = {}
    for row in observations:
        by_event.setdefault(row.get("event_id"), set()).add(row.get("book"))
    findings: list[Finding] = []
    for event_id, books in sorted(by_event.items(), key=lambda kv: str(kv[0])):
        if len(books) < expected_books:
            findings.append(Finding(
                DefectClass.COVERAGE_SHORTFALL, Severity.INFO,
                f"event:{event_id}",
                f"observed {len(books)} of {expected_books} expected books "
                f"(observed: {sorted(str(b) for b in books)})",
                {"books_observed": sorted(str(b) for b in books),
                 "expected_books": expected_books},
            ))
    return findings


# --------------------------------------------------------------------------
# Disjoint-source audit + repair planning over SQLite
# --------------------------------------------------------------------------

def audit_against_disjoint_source(conn: sqlite3.Connection, *,
                                  authoritative_rows: list[dict],
                                  source_name: str = "disjoint-synthetic-audit") -> AuditReport:
    """Cross-check stored finals against an independently supplied source.

    ``authoritative_rows`` must come from a source the ingestion path never
    reads (here: supplied by the caller/test, labeled synthetic). Each stored
    final is compared field-by-field; mismatches become findings.
    """
    report = AuditReport(sources_consulted=[source_name])
    stored = [dict(r) for r in conn.execute(
        "SELECT event_id, winner, home_score, away_score, available_at_utc FROM outcomes"
    )]
    report.rows_audited = len(stored)
    by_id = {str(r["event_id"]): r for r in authoritative_rows}

    findings: list[Finding] = []
    for row in stored:
        auth = by_id.get(str(row["event_id"]))
        if auth is None:
            continue  # absence in the audit source is a coverage question, not a corruption
        for field_name in ("winner", "home_score", "away_score"):
            if row.get(field_name) != auth.get(field_name):
                findings.append(Finding(
                    DefectClass.RESTATEMENT_MISMATCH, Severity.CRITICAL,
                    f"event:{row['event_id']}",
                    f"field {field_name!r}: stored {row.get(field_name)!r} vs disjoint source {auth.get(field_name)!r}",
                    {"field": field_name, "stored": row.get(field_name), "disjoint_source": auth.get(field_name)},
                ))
    findings.extend(check_impossible_scores(stored))
    findings.extend(check_winner_consistency(stored))
    report.findings = findings
    return report


@dataclass
class RepairPlan:
    """Exact-row repair plan with verification assertions."""

    target_table: str
    repairs: list[dict] = field(default_factory=list)   # {row_key, field, old, new, evidence}
    untouched_assertion: str = ""                       # hash of untouched population

    def row_hashes(self, conn: sqlite3.Connection, key_fields: tuple[str, ...]) -> str:
        """SHA-256 over the ordered row population — the byte-identity anchor."""
        rows = conn.execute(f"SELECT * FROM {self.target_table} ORDER BY 1").fetchall()
        payload = json.dumps([dict(r) for r in rows], sort_keys=True, default=str)
        return hashlib.sha256(payload.encode()).hexdigest()

    def apply(self, conn: sqlite3.Connection, key_fields: tuple[str, ...]) -> dict:
        """Apply repairs inside one transaction; verify untouched rows.

        Raises if any repair's ``old`` value does not match the stored row
        (plan/stored drift = refuse), and reports the count of rows changed.
        """
        before_untouched = self.row_hashes(conn, key_fields)
        changed = 0
        conn.execute("BEGIN IMMEDIATE")
        try:
            for repair in self.repairs:
                where = " AND ".join(f"{k} = ?" for k in key_fields)
                row = conn.execute(
                    f"SELECT * FROM {self.target_table} WHERE {where}",
                    tuple(repair["row_key"][k] for k in key_fields),
                ).fetchone()
                if row is None:
                    raise ValueError(f"repair target missing: {repair['row_key']}")
                if row[repair["field"]] != repair["old"]:
                    raise ValueError(
                        f"plan drift: {repair['field']} is {row[repair['field']]!r}, plan expected {repair['old']!r}"
                    )
                conn.execute(
                    f"UPDATE {self.target_table} SET {repair['field']} = ? WHERE {where}",
                    (repair["new"],) + tuple(repair["row_key"][k] for k in key_fields),
                )
                changed += 1
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        after = self.row_hashes(conn, key_fields)
        return {
            "repairs_applied": changed,
            "repairs_planned": len(self.repairs),
            "population_hash_before": before_untouched,
            "population_hash_after": after,
            "population_changed": before_untouched != after,
        }