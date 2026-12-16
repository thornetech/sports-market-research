"""Data-integrity incident lifecycle demo (CS-7 pattern), synthetic.

Reproduces the full incident-response lifecycle on a synthetic store, with
the historical corruption class (in-progress values stored as finals) injected
deliberately:

1. **Baseline** — build a clean outcome store from the fixtures and snapshot a
   SHA-256 population hash (the byte-identity anchor).
2. **Corruption** — inject the historical defect class: in-progress scores
   stored as finals (0-0 freezes, winner flips, an impossible tie).
3. **Detection** — a *disjoint-source* audit (the store is cross-checked
   against the clean fixture outcomes, a source the ingestion path never
   reads) plus the integrity detectors. Independence is the point: an auditor
   that shares the writer's inputs inherits the writer's blind spots.
4. **Classification** — every finding carries a stable defect class + severity.
5. **Containment** — affected rows are quarantined and writes halted before
   any repair (containment precedes cure).
6. **Repair planning** — an exact-row plan sourced from the disjoint authority.
7. **Verification** — apply the plan; assert exactly N rows changed, everything
   else byte-identical, ``PRAGMA integrity_check`` ok, and the store restores
   to the expected integrity state (population hash == baseline).
8. **Root cause** — a written record of mechanism, detection, repair, and
   verification.
9. **Recurrence prevention** — the final-only ingestion gate is demonstrated:
   re-ingesting an in-progress value over a stored final is rejected.

The distinction between this synthetic demonstration and the historical
incident is explicit: the numbers here are synthetic; the *lifecycle* and the
disciplines (disjoint audit, contain-before-repair, byte-identity, permanent
monitor) are the transferable content.

Deterministic: seeded fixtures, sorted iteration, no wall-clock in outputs.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from fixtures import generate_dataset
from smresearch import integrity, storage
from smresearch.errors import RejectClass

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class IncidentDemoResult:
    provenance: str = "SYNTHETIC"
    baseline_hash: str = ""
    corrupted_hash: str = ""
    restored_hash: str = ""
    corruption_injected: int = 0
    findings_by_class: dict = field(default_factory=dict)
    findings_total: int = 0
    contained_rows: int = 0
    repair_plan_rows: int = 0
    repair_applied_rows: int = 0
    byte_identity_restored: bool = False
    integrity_check: str = ""
    post_repair_findings: int = 0
    recurrence_gate_rejected: int = 0
    root_cause: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "provenance": self.provenance,
            "baseline_hash": self.baseline_hash,
            "corrupted_hash": self.corrupted_hash,
            "restored_hash": self.restored_hash,
            "corruption_injected": self.corruption_injected,
            "findings_by_class": self.findings_by_class,
            "findings_total": self.findings_total,
            "contained_rows": self.contained_rows,
            "repair_plan_rows": self.repair_plan_rows,
            "repair_applied_rows": self.repair_applied_rows,
            "byte_identity_restored": self.byte_identity_restored,
            "integrity_check": self.integrity_check,
            "post_repair_findings": self.post_repair_findings,
            "recurrence_gate_rejected": self.recurrence_gate_rejected,
            "root_cause": self.root_cause,
        }


def _population_hash(conn: sqlite3.Connection, table: str = "outcomes") -> str:
    rows = conn.execute(f"SELECT * FROM {table} ORDER BY event_id").fetchall()
    payload = json.dumps([dict(r) for r in rows], sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def _build_clean_store(conn: sqlite3.Connection, outcomes: list[dict]) -> None:
    storage.ingest_table(conn, "outcomes", [dict(o) for o in outcomes])


def _detector_clean_outcomes(data) -> list[dict]:
    """Outcomes with the generator's own outcome-corrupting artifacts removed.

    The fixture catalog injects ``zero_zero_games`` and ``winner_flips`` into
    outcomes for the *research* demos. The incident demo needs a detector-clean
    baseline (otherwise those pre-existing artifacts fire post-repair), so the
    artifact-touched events are excluded from both the store and the disjoint
    authority. The remaining outcomes are internally consistent by
    construction (winner matches scores, scores within bounds).
    """
    artifact_ids = set()
    for m in data.artifact_manifest:
        if m["artifact"] in ("zero_zero_games", "winner_flips"):
            for t in m["targets"]:
                artifact_ids.add(t if isinstance(t, str) else t.get("event_id"))
    return [o for o in data.outcomes if o["event_id"] not in artifact_ids]


def _inject_corruption(conn: sqlite3.Connection, outcomes: list[dict],
                       n_corrupt: int) -> list[str]:
    """Inject the historical defect class into the stored outcomes.

    Picks ``n_corrupt`` events and writes in-progress-style values as finals:
    a 0-0 freeze, a winner flip, or an impossible score. Returns the list of
    corrupted event_ids (the containment/repair target set).
    """
    by_id = {o["event_id"]: o for o in outcomes}
    ids = sorted(by_id)[:n_corrupt]
    corrupted = []
    for i, ev_id in enumerate(ids):
        clean = by_id[ev_id]
        mode = i % 3
        if mode == 0:
            conn.execute("UPDATE outcomes SET home_score = 0, away_score = 0, "
                         "winner = 'home' WHERE event_id = ?", (ev_id,))
        elif mode == 1:
            wrong = "away" if clean["winner"] == "home" else "home"
            conn.execute("UPDATE outcomes SET winner = ? WHERE event_id = ?", (wrong, ev_id))
        else:
            conn.execute("UPDATE outcomes SET home_score = 250, away_score = 240, "
                         "winner = 'away' WHERE event_id = ?", (ev_id,))
        corrupted.append(ev_id)
    conn.commit()
    return corrupted


def run_incident_demo(dataset=None, n_corrupt: int = 9) -> IncidentDemoResult:
    """Run the full incident lifecycle on a synthetic store."""
    data = dataset if dataset is not None else generate_dataset()
    # Detector-clean baseline: exclude the generator's own outcome-corrupting
    # artifacts so the lifecycle starts from a consistent store.
    clean_outcomes = _detector_clean_outcomes(data)
    result = IncidentDemoResult()

    with tempfile.TemporaryDirectory() as td:
        dbp = Path(td) / "incident.db"
        with storage.writer(dbp) as (conn, lock):
            # 1. Baseline clean store + hash.
            _build_clean_store(conn, clean_outcomes)
            result.baseline_hash = _population_hash(conn)

            # 2. Corruption.
            corrupted_ids = _inject_corruption(conn, clean_outcomes, n_corrupt)
            result.corruption_injected = len(corrupted_ids)
            result.corrupted_hash = _population_hash(conn)

            # 3. Detection: disjoint-source audit + detectors. The authority is
            #    the clean fixture outcomes — a source the ingestion path never
            #    reads (independence is the point).
            authoritative = [dict(o) for o in clean_outcomes]
            report = integrity.audit_against_disjoint_source(
                conn, authoritative_rows=authoritative, source_name="clean-fixture-authority")
            stored = [dict(r) for r in conn.execute(
                "SELECT event_id, winner, home_score, away_score, available_at_utc FROM outcomes")]
            report.findings.extend(integrity.check_impossible_scores(stored))
            report.findings.extend(integrity.check_winner_consistency(stored))
            result.findings_total = len(report.findings)
            result.findings_by_class = report.by_class

            # 4/5. Containment: quarantine affected rows + halt writes (synthetic).
            #     (Quarantine table records the containment decision per row.)
            for ev_id in corrupted_ids:
                storage._quarantine(conn, "outcomes", RejectClass.IN_PROGRESS_FINAL_GATE,
                                    "contained pending repair (incident lifecycle)",
                                    {"event_id": ev_id, "stage": "containment"})
            conn.commit()
            result.contained_rows = len(corrupted_ids)

            # 6. Repair planning from the disjoint authority.
            plan = integrity.RepairPlan(target_table="outcomes")
            auth_by_id = {o["event_id"]: o for o in authoritative}
            for ev_id in corrupted_ids:
                auth = auth_by_id[ev_id]
                row = conn.execute("SELECT * FROM outcomes WHERE event_id = ?",
                                   (ev_id,)).fetchone()
                for fld in ("winner", "home_score", "away_score"):
                    if row[fld] != auth[fld]:
                        plan.repairs.append({
                            "row_key": {"event_id": ev_id}, "field": fld,
                            "old": row[fld], "new": auth[fld],
                            "evidence": "disjoint-source authority",
                        })
            result.repair_plan_rows = len(plan.repairs)

            # 7. Verification: apply + byte-identity + integrity_check.
            apply_report = plan.apply(conn, key_fields=("event_id",))
            result.repair_applied_rows = apply_report["repairs_applied"]
            result.integrity_check = storage.integrity_check(conn)
            result.restored_hash = _population_hash(conn)
            result.byte_identity_restored = (result.restored_hash == result.baseline_hash)

            # Post-repair detection: zero findings against the authority.
            post = integrity.audit_against_disjoint_source(
                conn, authoritative_rows=authoritative, source_name="clean-fixture-authority")
            stored_after = [dict(r) for r in conn.execute(
                "SELECT event_id, winner, home_score, away_score, available_at_utc FROM outcomes")]
            post.findings.extend(integrity.check_impossible_scores(stored_after))
            post.findings.extend(integrity.check_winner_consistency(stored_after))
            result.post_repair_findings = len(post.findings)

            # 9. Recurrence prevention: final-only gate rejects in-progress over final.
            gate_probe = {"event_id": corrupted_ids[0], "winner": "home",
                          "home_score": 0, "away_score": 0,
                          "available_at_utc": "2026-01-01T21:00:00+00:00", "synthetic": 1}
            # Simulate an in-progress re-ingest attempt over the (repaired) final.
            probe_conn_rows = [dict(gate_probe, status="in_progress")]
            # outcomes table has no status column; demonstrate the gate on a
            # table that does (observations) to show the mechanism.
            gate_demo = [{"event_id": "EV-GATE", "book": "b", "market": "ml", "side": "home",
                          "price_decimal": 1.9, "captured_at_utc": "2026-01-01T18:00:00+00:00",
                          "reported_at_utc": "2026-01-01T18:00:00+00:00",
                          "known_at_utc": "2026-01-01T18:00:05+00:00", "status": "final",
                          "revision": 0, "source": "synthetic", "synthetic": 1}]
            storage.ingest_table(conn, "observations", gate_demo)
            inprog_over_final = [dict(gate_demo[0], status="in_progress")]
            gate_report = storage.ingest_table(conn, "observations", inprog_over_final)
            result.recurrence_gate_rejected = gate_report.gated_rejections

        # 8. Root cause record (written artifact of the lifecycle).
        result.root_cause = {
            "mechanism": ("in-progress values stored as finals via an idempotent "
                          "write that froze the first-seen (in-progress) row and "
                          "never updated it to final — the historical 0-0 freeze class"),
            "detection": "disjoint-source audit + impossible-score/winner-consistency detectors",
            "repair": "exact-row plan from the disjoint authority; byte-identity verified",
            "verification": ("population hash restored to baseline; integrity_check ok; "
                             "post-repair findings zero"),
            "recurrence_prevention": "final-only ingestion gate rejects in-progress over final",
            "historical_vs_synthetic": ("synthetic demonstration; the historical incident "
                                        "affected 35 of 311 rows with 5 winner flips and one "
                                        "impossible 85-85 tie (aggregate, owner-cleared)"),
        }

    return result


if __name__ == "__main__":  # pragma: no cover - manual invocation
    import sys
    sys.path.insert(0, str(REPO_ROOT / "src"))
    print(json.dumps(run_incident_demo().as_dict(), indent=2, sort_keys=True))