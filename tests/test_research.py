"""Research-pattern rerun tests: the efficiency, screening, and frozen-protocol
pipelines produce deterministic, honest, sensitivity-controlled output.

Known-answer aspects: the screening planted signal must PASS and the leakage
probe must be excluded; the efficiency sensitivity control must isolate the
planted book; the frozen protocol must freeze/verify/detect-tamper.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipelines.research.efficiency_study import run_efficiency_study, run_sensitivity_control
from pipelines.research.screening_study import run_screening_study
from pipelines.research.frozen_protocol import (
    build_protocol, freeze_protocol, verify_freeze, run_frozen_protocol,
)
from smresearch.errors import ProtocolFrozenError
from smresearch.metrics import classify_cell
from fixtures import Dataset


def test_efficiency_study_deterministic_and_labeled():
    a = run_efficiency_study().as_dict()
    b = run_efficiency_study().as_dict()
    assert a == b
    assert a["provenance"] == "SYNTHETIC"
    # Tally sums to the number of cells.
    assert sum(a["tally"].values()) == a["n_cells"]
    assert a["n_cells"] == 24  # 6 books x 4 seasons


def test_efficiency_baseline_has_no_credible_positive():
    """On the true-null baseline, no cell is a credible positive (honest null).
    This is the 'zero credible positives' result, reported honestly."""
    a = run_efficiency_study(planted_edge=False).as_dict()
    assert a["tally"].get("CREDIBLE+", 0) == 0


def test_efficiency_sensitivity_control_isolates_planted_book():
    ctrl = run_sensitivity_control()
    assert ctrl["detects_planted_signal"], ctrl
    assert ctrl["largest_shift_book"] == ctrl["planted_book"]
    # The planted book's shift exceeds every other book's.
    per_book = ctrl["per_book_mean_abs_effect_shift"]
    planted = per_book[ctrl["planted_book"]]
    others = [v for k, v in per_book.items() if k != ctrl["planted_book"]]
    assert planted > max(others)


def test_classifier_decision_bars_enforce_detection_direction_power():
    """Known-answer controls for the pre-set decision bars (F-3).

    The efficiency sensitivity control establishes perturbation *response*;
    these cases establish that the decision bars themselves enforce
    statistical detection, correct direction, and adequate power.
    """
    # Positive, significant, powered -> CREDIBLE+ (correct direction).
    assert classify_cell(100, 0.05, 0.02, 0.08) == "CREDIBLE+"
    # Negative, significant, powered -> CREDIBLE- (correct direction).
    assert classify_cell(100, -0.05, -0.08, -0.02) == "CREDIBLE-"
    # CI straddles the floor with a positive point estimate -> WEAK+, never
    # credible (direction seen, but not significant).
    assert classify_cell(100, 0.03, -0.01, 0.07) == "WEAK+"
    # Exact null point estimate -> INCONCLUSIVE.
    assert classify_cell(100, 0.0, -0.03, 0.03) == "INCONCLUSIVE"
    # Under-powered (n < min_n) -> INCONCLUSIVE despite a large effect.
    assert classify_cell(10, 0.20, 0.05, 0.35) == "INCONCLUSIVE"


def test_screening_planted_signal_passes():
    r = run_screening_study().as_dict()
    assert r["provenance"] == "SYNTHETIC"
    assert r["baseline_reproduced"] is True
    sig = next(x for x in r["registry"] if x["candidate_id"] == "C-signal")
    assert sig["verdict"] == "PASS", sig
    assert r["sensitivity_control"]["planted_signal_detected"] is True


def test_screening_leakage_probe_excluded_despite_significance():
    """The central lesson: a strongly significant post-event feature is
    excluded by the knowability screen, not celebrated."""
    r = run_screening_study().as_dict()
    leak = next(x for x in r["registry"] if x["candidate_id"] == "C-leakage-probe")
    assert leak["verdict"] == "LEAKAGE_EXCLUDED"
    assert r["sensitivity_control"]["leakage_probe_excluded"] is True
    # It WAS statistically significant (that's the point — significance alone
    # is not sufficient).
    assert r["sensitivity_control"]["leakage_probe_was_significant"] is True


def test_screening_registry_preserves_all_candidates():
    r = run_screening_study().as_dict()
    assert r["n_candidates"] == 41  # 1 signal + 39 noise + 1 leakage probe
    assert len(r["registry"]) == 41
    # Full registry preserved including failures.
    verdicts = {x["verdict"] for x in r["registry"]}
    # Every verdict is drawn from the pre-set label set; a novel label would
    # mean the screens changed semantics without a test update.
    expected_labels = {"PASS", "UNCONFIRMED", "FAIL_MULTIPLICITY",
                       "FAIL_EFFECT", "LEAKAGE_EXCLUDED"}
    assert verdicts <= expected_labels, \
        f"unexpected verdict labels: {verdicts - expected_labels}"
    # Noise candidates never pass (they are independent of the outcome).
    noise_passed = [x for x in r["registry"]
                    if x["kind"] == "noise" and x["verdict"] == "PASS"]
    assert len(noise_passed) == 0


def test_screening_deterministic():
    assert run_screening_study().as_dict() == run_screening_study().as_dict()


def test_frozen_protocol_freeze_verify_roundtrip():
    p = build_protocol()
    f = freeze_protocol(p)
    assert verify_freeze(p, f) is True
    # Deterministic hash.
    assert freeze_protocol(p)["sha256"] == f["sha256"]


def test_frozen_protocol_tamper_detected():
    p = build_protocol()
    f = freeze_protocol(p)
    tampered = dict(p)
    tampered["economic_floor"] = -999.0
    with pytest.raises(ProtocolFrozenError):
        verify_freeze(tampered, f)


def test_frozen_protocol_run_verifies_and_accounts_multiplicity():
    r = run_frozen_protocol().as_dict()
    assert r["provenance"] == "SYNTHETIC"
    assert r["freeze_verified_before_run"] is True
    assert r["freeze_verified_after_run"] is True
    assert r["tamper_negative_control_detected"] is False  # not in tamper mode
    # Multiplicity accounted.
    mult = r["multiplicity_accounting"]
    assert mult["n_hypotheses"] == 4
    # M-2: directional CREDIBLE+ verdicts use the one-sided 0.025 tail of the
    # two-sided 95% CI (methodology.md §2), so E[FP] = 4 x 0.025 = 0.1.
    assert mult["expected_false_positives_under_global_null"] == pytest.approx(0.1)
    assert mult["alpha_fp_accounting_one_sided"] == pytest.approx(0.025)
    # P(>=1 FP) = 1 - (1 - 0.025)^4 = 0.0963 (hand-computed, rounded to 4 dp).
    assert mult["prob_at_least_one_fp_under_global_null"] == \
        pytest.approx(0.0963, abs=5e-5)


def test_frozen_protocol_tamper_mode():
    r = run_frozen_protocol(tamper=True).as_dict()
    assert r["tamper_negative_control_detected"] is True


def test_frozen_protocol_deterministic():
    assert run_frozen_protocol().as_dict() == run_frozen_protocol().as_dict()


def test_frozen_protocol_verdicts_follow_pre_set_bars():
    r = run_frozen_protocol().as_dict()
    # Every verdict is one of the pre-set labels.
    allowed = {"CREDIBLE+", "CREDIBLE-", "NO_CREDIBLE_EDGE", "INCONCLUSIVE_MIN_N"}
    for v in r["verdict_tally"]:
        assert v in allowed
    assert sum(r["verdict_tally"].values()) == 4


def _fabricated_roi_dataset(winner_cycle):
    """Fabricate one season's holdout with deterministic always-back-home ROI.

    80 events in season-02 (holdout = late 40% -> 32 games >= min_n 30);
    every holdout game is backed at a 2.00 home price, so a home win pays
    +1.00 and a loss -1.00. ``winner_cycle(i)`` fixes outcome i. The other
    three protocol seasons have no games, so they fail closed on min_n.
    """
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    events, outcomes, observations = [], [], []
    for i in range(80):
        eid = f"SYN-FAB-{i:03d}"
        sched = base + timedelta(hours=48 * i)
        actual = sched + timedelta(minutes=30)
        events.append({"event_id": eid, "season": "season-02", "status": "final",
                       "scheduled_utc": sched.isoformat(),
                       "actual_utc": actual.isoformat()})
        outcomes.append({"event_id": eid, "winner": winner_cycle(i)})
        observations.append({
            "event_id": eid, "book": "book-alpha", "market": "moneyline",
            "side": "home", "price_decimal": 2.0,
            "captured_at_utc": (actual - timedelta(hours=2)).isoformat(),
            "reported_at_utc": (actual - timedelta(hours=2)).isoformat(),
            "known_at_utc": (actual - timedelta(hours=1)).isoformat(),
            "source": "src-alpha", "status": "final", "revision": 0,
            "synthetic": True})
    return Dataset(seeds={}, events=events, outcomes=outcomes,
                   observations=observations)


def test_frozen_protocol_verdict_branches_known_answers():
    """Known-answer controls for the pre-set CI verdict branches.

    The inline branch logic (ci_lo > floor -> CREDIBLE+, ci_hi < -floor ->
    CREDIBLE-, else NO_CREDIBLE_EDGE; n < min_n -> INCONCLUSIVE_MIN_N) is
    pinned end-to-end with fabricated game sets whose ROI is deterministic:
    inverted branch logic would assign the opposite label and fail here.
    """
    # All home wins at 2.00 -> ROI +1.00 every game -> CI collapses at +1.00,
    # clearly above the 0.0 economic floor.
    r = run_frozen_protocol(_fabricated_roi_dataset(lambda i: "home")).as_dict()
    h = [x for x in r["hypotheses"] if x["season"] == "season-02"][0]
    assert h["verdict"] == "CREDIBLE+"
    assert h["ci_lo"] > 0.0
    assert r["verdict_tally"]["CREDIBLE+"] == 1

    # All away wins -> ROI -1.00 every game -> clearly below -floor.
    r = run_frozen_protocol(_fabricated_roi_dataset(lambda i: "away")).as_dict()
    h = [x for x in r["hypotheses"] if x["season"] == "season-02"][0]
    assert h["verdict"] == "CREDIBLE-"
    assert h["ci_hi"] < 0.0
    assert r["verdict_tally"]["CREDIBLE-"] == 1

    # Alternating winners -> mean ROI 0.0 -> CI straddles the floor.
    r = run_frozen_protocol(
        _fabricated_roi_dataset(lambda i: "home" if i % 2 == 0 else "away")).as_dict()
    h = [x for x in r["hypotheses"] if x["season"] == "season-02"][0]
    assert h["verdict"] == "NO_CREDIBLE_EDGE"
    # Seasons with no games fail closed on min_n.
    assert r["verdict_tally"].get("INCONCLUSIVE_MIN_N") == 3