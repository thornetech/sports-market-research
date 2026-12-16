"""Candidate-screening pattern rerun on synthetic data (CS-3 / M19 pattern).

This reproduces the large-scale hypothesis-screening methodology:

- a fixed registry of preregistered candidate features, generated
  deterministically: one planted **signal** (a real pre-event effect), many
  **noise** candidates, and one **leakage probe** (a post-event-derived
  feature that is strongly predictive but NOT knowable at decision time);
- a frozen baseline (constant base-rate predictor) whose log loss is
  reproduced exactly as the reference point;
- discovery on an early window, confirmation on a held-out late window
  (walk-forward temporal split — no candidate is judged on the window that
  selected it);
- permutation p-values per candidate, Benjamini-Hochberg q-values across the
  whole registry, and a practical floor distinct from statistical
  significance;
- **two screens**, in order:
    1. a *knowability* screen — candidates whose provenance is post-event
       (not knowable at the decision cutoff) are excluded regardless of how
       significant they look. This is the central lesson: statistical
       significance alone is NOT sufficient; a feature must also have been
       available when the decision was made.
    2. a *statistical* screen — permutation p, BH q, practical floor, and
       holdout confirmation.
- **full registry preservation**: every candidate is recorded with its effect,
  CI, p, q, provenance, and verdict, including all failures.

Sensitivity controls: the planted signal must PASS (proves the harness sees a
real pre-event effect rather than reporting a vacuous null), and the leakage
probe must be excluded by the knowability screen *despite* being strongly
significant (proves the screen fires and that significance alone is not
enough).

Deterministic: seeded feature generation and seeded permutation; sorted
iteration; no wall-clock. Output labeled ``SYNTHETIC``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from fixtures import generate_dataset
from smresearch.clock import parse_utc
from smresearch.metrics import bh_qvalues, log_loss

N_NOISE = 39             # noise candidates (plus 1 signal + 1 leakage probe = 41)
PERMUTATIONS = 1000
PERM_SEED = 7
BH_Q = 0.10
PRACTICAL_FLOOR = 0.05   # minimum |standardized effect| to be considered real
DISCOVERY_FRACTION = 0.6 # early window used for discovery; the rest is holdout
SIGNAL_ALPHA = 0.30      # planted signal strength (pre-event, legitimate)
SIGNAL_NOISE_SD = 0.30

# Provenance tags. Only PRE_EVENT candidates are eligible for discovery;
# POST_EVENT_DERIVED candidates are knowability-excluded by design.
PROV_PRE_EVENT = "pre_event_feature"
PROV_POST_EVENT = "post_event_outcome_derived"


@dataclass
class Candidate:
    candidate_id: str
    kind: str            # signal | noise | leakage_probe
    provenance: str      # PROV_PRE_EVENT | PROV_POST_EVENT
    values: dict[str, float]


@dataclass
class CandidateRow:
    candidate_id: str
    kind: str
    provenance: str
    effect: float
    ci_lo: float
    ci_hi: float
    p_value: float
    q_value: float
    confirmed_holdout: bool
    verdict: str
    n_discovery: int
    n_holdout: int

    def as_dict(self) -> dict:
        return {
            "candidate_id": self.candidate_id, "kind": self.kind,
            "provenance": self.provenance,
            "effect": round(self.effect, 6), "ci_lo": round(self.ci_lo, 6),
            "ci_hi": round(self.ci_hi, 6), "p_value": round(self.p_value, 6),
            "q_value": round(self.q_value, 6),
            "confirmed_holdout": self.confirmed_holdout, "verdict": self.verdict,
            "n_discovery": self.n_discovery, "n_holdout": self.n_holdout,
        }


@dataclass
class ScreeningResult:
    provenance: str = "SYNTHETIC"
    baseline_log_loss: float = 0.0
    baseline_reproduced: bool = False
    n_candidates: int = 0
    registry: list[dict] = field(default_factory=list)
    tally: dict = field(default_factory=dict)
    sensitivity: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "provenance": self.provenance,
            "baseline_log_loss": round(self.baseline_log_loss, 6),
            "baseline_reproduced": self.baseline_reproduced,
            "n_candidates": self.n_candidates,
            "bh_q": BH_Q, "practical_floor": PRACTICAL_FLOOR,
            "permutations": PERMUTATIONS,
            "tally": self.tally,
            "sensitivity_control": self.sensitivity,
            "notes": self.notes,
            "registry": self.registry,
        }


def _events_with_outcomes(data):
    """Sorted (event_id, scheduled, label) for events with a known outcome."""
    outcomes = {o["event_id"]: o for o in data.outcomes}
    rows = []
    for ev in data.events:
        out = outcomes.get(ev["event_id"])
        if out is None or ev.get("status") == "postponed":
            continue
        rows.append((ev["event_id"], ev["scheduled_utc"],
                     1 if out["winner"] == "home" else 0))
    rows.sort(key=lambda r: (r[1], r[0]))  # temporal order by scheduled time
    return rows


def _generate_candidates(ev_ids: list[str], labels: dict[str, int],
                        seed: int) -> list[Candidate]:
    """Deterministic candidate registry: signal + noise + leakage probe."""
    rng = random.Random(seed)
    cands: list[Candidate] = []

    # Planted signal: a real pre-event feature correlated with the outcome.
    cands.append(Candidate(
        candidate_id="C-signal", kind="signal", provenance=PROV_PRE_EVENT,
        values={ev: SIGNAL_ALPHA * labels[ev] + rng.gauss(0.0, SIGNAL_NOISE_SD)
                for ev in ev_ids}))
    # Noise candidates: independent of the outcome, pre-event provenance.
    for k in range(N_NOISE):
        cands.append(Candidate(
            candidate_id=f"C-noise-{k:02d}", kind="noise",
            provenance=PROV_PRE_EVENT,
            values={ev: rng.random() for ev in ev_ids}))
    # Leakage probe: derived from the outcome itself. Strongly predictive but
    # NOT knowable at decision time — the knowability screen must exclude it.
    cands.append(Candidate(
        candidate_id="C-leakage-probe", kind="leakage_probe",
        provenance=PROV_POST_EVENT,
        values={ev: float(labels[ev]) for ev in ev_ids}))
    return cands


def _standardized_effect(values: list[float], lab: list[int]) -> float:
    pos = [v for v, l in zip(values, lab) if l == 1]
    neg = [v for v, l in zip(values, lab) if l == 0]
    if not pos or not neg:
        return 0.0
    md = (sum(pos) / len(pos)) - (sum(neg) / len(neg))
    allv = pos + neg
    m = sum(allv) / len(allv)
    var = sum((v - m) ** 2 for v in allv) / max(1, len(allv) - 1)
    sd = var ** 0.5
    return md / sd if sd > 0 else 0.0


def _effect(values: dict[str, float], labels: dict[str, int], ev_ids: list[str]) -> float:
    return _standardized_effect([values[e] for e in ev_ids], [labels[e] for e in ev_ids])


def _permutation_p(values: list[float], lab: list[int], observed: float,
                   B: int = PERMUTATIONS, seed: int = PERM_SEED) -> float:
    """Two-sided permutation p-value for the standardized effect.

    Values stay fixed; labels are shuffled B times to build the null
    distribution of |effect|. Deterministic for a given seed.
    """
    rng = random.Random(seed)
    count = 0
    work = list(lab)
    for _ in range(B):
        rng.shuffle(work)
        pe = _standardized_effect(values, work)
        if abs(pe) >= abs(observed):
            count += 1
    return (count + 1) / (B + 1)


def _bootstrap_effect_ci(values: dict[str, float], labels: dict[str, int],
                         ev_ids: list[str], B: int = 500, seed: int = 11) -> tuple[float, float]:
    rng = random.Random(seed)
    n = len(ev_ids)
    ests = []
    for _ in range(B):
        sample = [ev_ids[rng.randrange(n)] for _ in range(n)]
        ests.append(_effect(values, labels, sample))
    ests.sort()
    return ests[int(0.025 * len(ests))], ests[int(0.975 * len(ests))]


def run_screening_study(dataset=None, seed: int = 20261216) -> ScreeningResult:
    """Run the preregistered screening pattern on the synthetic dataset."""
    data = dataset if dataset is not None else generate_dataset()
    rows = _events_with_outcomes(data)
    ev_ids = [r[0] for r in rows]
    labels = {r[0]: r[2] for r in rows}
    scheduled = {r[0]: parse_utc(r[1]) for r in rows}

    # Frozen baseline: constant base-rate predictor. Known-answer reference
    # (not a re-evaluation of the same call): the log loss of a constant
    # predictor equals the binary entropy of its rate, so the independent
    # entropy computation is the frozen reference the rerun must reproduce.
    base_rate = sum(labels.values()) / len(labels) if labels else 0.5
    baseline_ll = log_loss([base_rate] * len(ev_ids), [labels[e] for e in ev_ids])
    _h = min(max(base_rate, 0.0), 1.0)
    ref_ll = 0.0 if _h <= 0.0 or _h >= 1.0 else -(
        _h * math.log(_h) + (1.0 - _h) * math.log(1.0 - _h))
    baseline_reproduced = abs(baseline_ll - ref_ll) < 1e-12

    # Walk-forward temporal split: discovery (early) vs holdout (late).
    ordered = sorted(ev_ids, key=lambda e: scheduled[e])
    cut = int(len(ordered) * DISCOVERY_FRACTION)
    discovery_ids = ordered[:cut]
    holdout_ids = ordered[cut:]

    cands = _generate_candidates(ev_ids, labels, seed)

    result = ScreeningResult(baseline_log_loss=baseline_ll,
                             baseline_reproduced=baseline_reproduced,
                             n_candidates=len(cands))

    # Discovery-phase effects, CIs, permutation p-values.
    cand_ids = [c.candidate_id for c in cands]  # generation order (deterministic)
    by_id = {c.candidate_id: c for c in cands}
    effects: dict[str, float] = {}
    pvals: dict[str, float] = {}
    cis: dict[str, tuple[float, float]] = {}
    for cid in cand_ids:
        values = by_id[cid].values
        disc_ev = [e for e in discovery_ids if e in values]
        eff = _effect(values, labels, disc_ev)
        effects[cid] = eff
        cis[cid] = _bootstrap_effect_ci(values, labels, disc_ev)
        pvals[cid] = _permutation_p([values[e] for e in disc_ev],
                                    [labels[e] for e in disc_ev], eff)

    # BH multiplicity across the whole registry (adjusted q-values).
    qvals = bh_qvalues([pvals[c] for c in cand_ids])
    q_by_cand = {c: q for c, q in zip(cand_ids, qvals)}

    # Verdicts: knowability screen FIRST, then statistical screen.
    registry: list[CandidateRow] = []
    for cid in cand_ids:
        cand = by_id[cid]
        eff = effects[cid]
        lo, hi = cis[cid]
        p = pvals[cid]
        q = q_by_cand[cid]
        hold_ev = [e for e in holdout_ids if e in cand.values]
        hold_eff = _effect(cand.values, labels, hold_ev) if hold_ev else 0.0
        n_disc = len([e for e in discovery_ids if e in cand.values])

        # Screen 1: knowability. Post-event-derived candidates are excluded
        # regardless of statistical significance.
        if cand.provenance != PROV_PRE_EVENT:
            registry.append(CandidateRow(
                candidate_id=cid, kind=cand.kind, provenance=cand.provenance,
                effect=eff, ci_lo=lo, ci_hi=hi, p_value=p, q_value=q,
                confirmed_holdout=False, verdict="LEAKAGE_EXCLUDED",
                n_discovery=n_disc, n_holdout=len(hold_ev)))
            continue

        # Screen 2: statistics + holdout confirmation.
        if p > BH_Q or q > BH_Q:
            verdict, confirmed = "FAIL_MULTIPLICITY", False
        elif abs(eff) < PRACTICAL_FLOOR:
            verdict, confirmed = "FAIL_EFFECT", False
        else:
            confirmed = (hold_eff * eff) > 0  # same-direction holdout effect
            verdict = "PASS" if confirmed else "UNCONFIRMED"
        registry.append(CandidateRow(
            candidate_id=cid, kind=cand.kind, provenance=cand.provenance,
            effect=eff, ci_lo=lo, ci_hi=hi, p_value=p, q_value=q,
            confirmed_holdout=confirmed, verdict=verdict,
            n_discovery=n_disc, n_holdout=len(hold_ev)))

    result.registry = [r.as_dict() for r in registry]
    tally: dict[str, int] = {}
    for r in registry:
        tally[r.verdict] = tally.get(r.verdict, 0) + 1
    result.tally = tally

    # Sensitivity controls.
    sig = next(r for r in registry if r.candidate_id == "C-signal")
    leak = next(r for r in registry if r.candidate_id == "C-leakage-probe")
    result.sensitivity = {
        "planted_signal_verdict": sig.verdict,
        "planted_signal_detected": sig.verdict == "PASS",
        "leakage_probe_verdict": leak.verdict,
        "leakage_probe_excluded": leak.verdict == "LEAKAGE_EXCLUDED",
        "leakage_probe_was_significant": leak.p_value <= BH_Q and leak.q_value <= BH_Q,
        "noise_passed": sum(1 for r in registry
                            if r.kind == "noise" and r.verdict == "PASS"),
    }
    result.notes.append(
        "Full registry preserved including all failures. Two screens apply in "
        "order: knowability (provenance) first, then statistics. The leakage "
        "probe is strongly significant yet excluded by knowability — "
        f"significance alone is not sufficient (BH q<={BH_Q} across "
        f"{len(cand_ids)} candidates; practical floor {PRACTICAL_FLOOR}).")
    return result


if __name__ == "__main__":  # pragma: no cover - manual invocation
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    print(json.dumps(run_screening_study().as_dict(), indent=2, sort_keys=True))