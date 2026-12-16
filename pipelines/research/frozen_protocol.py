"""Frozen-protocol pattern rerun on synthetic data (CS-4 / ST-E1 pattern).

This reproduces the preregistration discipline where **the null is the
deliverable**:

- a protocol (hypotheses, economic floor, decision rules, multiplicity plan,
  holdout definition, bootstrap settings) is built and **SHA-256 frozen
  BEFORE any holdout evaluation**;
- the protocol is executed on the held-out window; verdicts are assigned by
  the *pre-set* rules, never by the desired outcome;
- the hash is **re-verified after execution** (the protocol was not altered);
- multiplicity is accounted for explicitly via expected-false-positive
  arithmetic (verdicts are CI-based; this demo applies no formal FWER/FDR
  control — see the output's multiplicity block);
- a **tamper negative-control**: modifying the frozen protocol and re-verifying
  raises ``ProtocolFrozenError`` — the freeze is provably detectable.

The baseline dataset is a true null (the planted edge is off), so any
hypothesis that clears the pre-set bars is a false positive *by construction*.
The demo reports whatever the bars produce — false positives included —
alongside the expected-FP accounting: a bar that fires on a true null is not
proof of an edge, and "zero credible positives" would not be proof of
efficiency either.

Deterministic: seeded bootstrap, sorted iteration, no wall-clock. Output
labeled ``SYNTHETIC``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from fixtures import generate_dataset
from smresearch import clock as clk
from smresearch.errors import ProtocolFrozenError
from smresearch.metrics import (
    bootstrap_ci,
    expected_false_positives,
    prob_at_least_one_fp,
)

BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 7
HOLDOUT_FRACTION = 0.4   # late window reserved for confirmatory evaluation
ALPHA = 0.05


@dataclass
class FrozenProtocolResult:
    provenance: str = "SYNTHETIC"
    protocol_id: str = ""
    protocol_sha256: str = ""
    freeze_verified_before: bool = False
    freeze_verified_after: bool = False
    tamper_detected: bool = False
    hypotheses: list[dict] = field(default_factory=list)
    multiplicity: dict = field(default_factory=dict)
    verdict_tally: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "provenance": self.provenance,
            "protocol_id": self.protocol_id,
            "protocol_sha256": self.protocol_sha256,
            "freeze_verified_before_run": self.freeze_verified_before,
            "freeze_verified_after_run": self.freeze_verified_after,
            "tamper_negative_control_detected": self.tamper_detected,
            "hypotheses": self.hypotheses,
            "multiplicity_accounting": self.multiplicity,
            "verdict_tally": self.verdict_tally,
            "notes": self.notes,
        }


def build_protocol() -> dict:
    """Build the preregistration protocol (deterministic, no data peeking)."""
    return {
        "protocol_id": "SMR-FROZEN-DEMO-001",
        "version": "1.0",
        "description": (
            "Confirmatory test of a simple always-back-home strategy per "
            "season on a held-out late window, with a pre-set economic floor "
            "and explicit expected-false-positive accounting (verdicts are "
            "CI-based; no formal FWER/FDR control). Synthetic demonstration "
            "of the frozen-protocol pattern; not a historical finding."
        ),
        "economic_floor": 0.0,          # ROI floor: an effect must clear this to be credible
        "holdout": {"definition": "late 40% of EACH season's events by scheduled time",
                    "fraction": HOLDOUT_FRACTION},
        "bootstrap": {"resamples": BOOTSTRAP_RESAMPLES, "seed": BOOTSTRAP_SEED},
        "multiplicity": {"method": "expected_false_positive_accounting",
                         "alpha": ALPHA,
                         "formal_control": "none (CI-based verdicts; no p-values)"},
        "decision_rules": {
            "credible_positive": "ci_lo > economic_floor",
            "credible_negative": "ci_hi < -economic_floor",
            "min_n": 30,
        },
        "hypotheses": [
            {"id": f"H{ i+1}", "season": s,
             "statement": f"always-back-home ROI in {s} holdout exceeds the floor",
             "effect": "always_back_home_roi"}
            for i, s in enumerate(["season-01", "season-02", "season-03", "season-04"])
        ],
    }


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def freeze_protocol(protocol: dict) -> dict:
    """SHA-256 freeze the canonical protocol JSON (before any evaluation)."""
    canonical = _canonical_json(protocol)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return {
        "protocol_id": protocol["protocol_id"],
        "version": protocol["version"],
        "sha256": digest,
        "frozen_before_evaluation": True,
        "canonical_bytes": len(canonical.encode("utf-8")),
    }


def verify_freeze(protocol: dict, freeze_record: dict) -> bool:
    """Re-verify the protocol hash; raise ProtocolFrozenError on mismatch."""
    canonical = _canonical_json(protocol)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if digest != freeze_record["sha256"]:
        raise ProtocolFrozenError(
            f"protocol hash mismatch: computed {digest[:16]}... != frozen "
            f"{freeze_record['sha256'][:16]}... — the protocol was altered after freeze"
        )
    return True


def _latest_pre_event_prices(data) -> dict[str, dict[str, dict[str, float]]]:
    """Self-contained point-in-time price extraction (event -> book -> side -> price).

    Only observations knowable at the event start are used; settled post-event
    bait is excluded by the same knowability rule. (Duplicated from the
    efficiency study deliberately so this module runs standalone.)
    """
    events = {ev["event_id"]: ev for ev in data.events}
    latest: dict[str, dict[str, dict[str, tuple[datetime, float]]]] = {}
    for o in data.observations:
        ev = events.get(o["event_id"])
        if ev is None or not ev.get("actual_utc"):
            continue
        price = o.get("price_decimal")
        if not isinstance(price, (int, float)) or float(price) <= 1.0:
            continue
        if clk.parse_utc(o["known_at_utc"]) > clk.parse_utc(ev["actual_utc"]):
            continue
        book, side = o.get("book"), o.get("side")
        if not book or not side:
            continue
        cap = clk.parse_utc(o["captured_at_utc"])
        per_book = latest.setdefault(o["event_id"], {}).setdefault(book, {})
        prev = per_book.get(side)
        if prev is None or cap > prev[0]:
            per_book[side] = (cap, float(price))
    return {ev: {b: {s: tp[1] for s, tp in sides.items()} for b, sides in books.items()}
            for ev, books in latest.items()}


def _roi_games(data, prices_by_event: dict, season: str, holdout_fraction: float):
    """Always-back-home ROI games for one season's own late-window holdout.

    The holdout is the late ``holdout_fraction`` of THIS season's events by
    scheduled time, so every season hypothesis is confirmatorily tested on
    data its own discovery window could not have used. Missing outcomes fail
    closed (never fabricated); events without a pre-event home price are
    skipped (coverage shortfall, reported by absence).
    """
    outcomes = {o["event_id"]: o for o in data.outcomes}
    season_events = [ev for ev in data.events
                     if ev.get("season") == season and ev.get("status") != "postponed"
                     and ev.get("actual_utc")]
    season_events.sort(key=lambda e: (e["scheduled_utc"], e["event_id"]))
    cut = int(len(season_events) * (1.0 - holdout_fraction))
    holdout = season_events[cut:]
    games = []
    for ev in holdout:
        out = outcomes.get(ev["event_id"])
        if out is None:
            continue  # missing outcome: fail closed
        home_prices = [prices_by_event.get(ev["event_id"], {}).get(b, {}).get("home")
                       for b in prices_by_event.get(ev["event_id"], {})]
        home_prices = [p for p in home_prices if p is not None]
        if not home_prices:
            continue
        avg_price = sum(home_prices) / len(home_prices)
        home_won = 1 if out["winner"] == "home" else 0
        roi = (avg_price - 1.0) if home_won else -1.0
        games.append((roi, home_won))
    return games


def _mean_roi(games) -> float:
    return sum(g[0] for g in games) / len(games) if games else 0.0


def run_frozen_protocol(dataset=None, *, tamper: bool = False) -> FrozenProtocolResult:
    """Build -> freeze -> verify -> execute on holdout -> re-verify.

    ``tamper=True`` mutates the protocol after freeze to demonstrate the
    negative control (the re-verification must raise).
    """
    data = dataset if dataset is not None else generate_dataset()
    protocol = build_protocol()
    freeze = freeze_protocol(protocol)
    result = FrozenProtocolResult(protocol_id=protocol["protocol_id"],
                                  protocol_sha256=freeze["sha256"])

    # Verify the freeze BEFORE evaluation.
    result.freeze_verified_before = verify_freeze(protocol, freeze)

    # Negative control: tamper after freeze, then re-verify must raise.
    if tamper:
        tampered = json.loads(_canonical_json(protocol))
        tampered["economic_floor"] = -999.0   # a post-hoc, outcome-favoring edit
        try:
            verify_freeze(tampered, freeze)
            result.tamper_detected = False    # would be a failure
        except ProtocolFrozenError:
            result.tamper_detected = True
        return result

    # Execute on each season's own late-window holdout.
    prices = _latest_pre_event_prices(data)
    holdout_fraction = protocol["holdout"]["fraction"]
    floor = protocol["economic_floor"]
    min_n = protocol["decision_rules"]["min_n"]
    resamples = protocol["bootstrap"]["resamples"]
    seed = protocol["bootstrap"]["seed"]

    hyp_results = []
    effects = []
    for h in protocol["hypotheses"]:
        games = _roi_games(data, prices, h["season"], holdout_fraction)
        n = len(games)
        if n < min_n:
            hyp_results.append({"id": h["id"], "season": h["season"], "n": n,
                                "effect": 0.0, "ci_lo": 0.0, "ci_hi": 0.0,
                                "verdict": "INCONCLUSIVE_MIN_N"})
            effects.append(0.0)
            continue
        eff = _mean_roi(games)
        ci_lo, ci_hi = bootstrap_ci(_mean_roi, games, resamples=resamples,
                                    seed=seed, confidence=1 - ALPHA)
        effects.append(eff)
        hyp_results.append({"id": h["id"], "season": h["season"], "n": n,
                            "effect": round(eff, 6), "ci_lo": round(ci_lo, 6),
                            "ci_hi": round(ci_hi, 6), "_raw": (eff, ci_lo, ci_hi)})

    # Verdicts are assigned by the pre-set CI bars. This pipeline produces no
    # p-values, so no formal FWER/FDR procedure is applied; multiplicity is
    # handled by the expected-FP accounting below, which is reported, not hidden.
    verdicts = []
    for hr in hyp_results:
        if "verdict" in hr:
            verdicts.append(hr["verdict"])
            continue
        eff, ci_lo, ci_hi = hr.pop("_raw")
        if ci_lo > floor:
            verdicts.append("CREDIBLE+")
        elif ci_hi < -floor:
            verdicts.append("CREDIBLE-")
        else:
            verdicts.append("NO_CREDIBLE_EDGE")
        hr["verdict"] = verdicts[-1]

    # Multiplicity accounting (the original program reported this explicitly).
    # The bootstrap CI is two-sided 95% (confidence = 1 - ALPHA). A credible
    # verdict (ci_lo > floor) is the one-sided 2.5% tail of that CI, so the
    # expected-false-positive accounting for directional verdicts uses the
    # one-sided ALPHA/2, not ALPHA (methodology.md §2: the one-sided reading
    # is the correct expectation for a credible verdict). ALPHA stays the CI
    # level; the FP-accounting alpha is reported alongside it.
    n_tests = len(protocol["hypotheses"])
    fp_alpha_one_sided = ALPHA / 2
    result.multiplicity = {
        "n_hypotheses": n_tests,
        "method": protocol["multiplicity"]["method"],
        "formal_control": protocol["multiplicity"].get("formal_control"),
        "alpha_ci_level_two_sided": ALPHA,
        "alpha_fp_accounting_one_sided": fp_alpha_one_sided,
        "expected_false_positives_under_global_null": round(
            expected_false_positives(n_tests, fp_alpha_one_sided), 4),
        "prob_at_least_one_fp_under_global_null": round(
            prob_at_least_one_fp(n_tests, fp_alpha_one_sided), 4),
        "note": ("Under a global null, the pre-set directional bars still admit "
                 "false positives; a credible verdict is the one-sided 2.5% tail "
                 "of the two-sided 95% CI, so FP accounting uses 0.025/test "
                 "(E[FP]=0.1, P(>=1)=0.096 for 4 tests). Reported, not hidden."),
    }

    # Re-verify the freeze AFTER execution (protocol unchanged).
    result.freeze_verified_after = verify_freeze(protocol, freeze)

    result.hypotheses = hyp_results
    tally: dict[str, int] = {}
    for v in verdicts:
        tally[v] = tally.get(v, 0) + 1
    result.verdict_tally = tally
    credible_pos = tally.get("CREDIBLE+", 0)
    efp = result.multiplicity["expected_false_positives_under_global_null"]
    p_at_least_one = result.multiplicity["prob_at_least_one_fp_under_global_null"]
    if credible_pos:
        result.notes.append(
            f"Protocol SHA-256 frozen before evaluation and re-verified after; "
            f"the tamper negative-control detects post-hoc modification. On this "
            f"true-null dataset (planted edge off), {credible_pos} of {n_tests} "
            f"hypotheses cleared the pre-set bars — a false positive of the "
            f"procedure, exactly as the expected-FP accounting predicts "
            f"(E[FP]={efp}, P(>=1 FP)={p_at_least_one}). A bar that fires on a "
            f"true null is not proof of an edge; 'zero credible positives' would "
            f"not be proof of efficiency either.")
    else:
        result.notes.append(
            "Protocol SHA-256 frozen before evaluation and re-verified after; "
            "the tamper negative-control detects post-hoc modification. Verdicts "
            "follow pre-set bars; on this true-null dataset no hypothesis cleared "
            "the bars, and that negative result is preserved, not discarded. Zero "
            "credible positives is not proof of efficiency (per-cell power is "
            "bounded).")
    return result


if __name__ == "__main__":  # pragma: no cover - manual invocation
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    print(json.dumps(run_frozen_protocol().as_dict(), indent=2, sort_keys=True))
    print("\ntamper control:", json.dumps(
        run_frozen_protocol(tamper=True).as_dict()["tamper_negative_control_detected"]))