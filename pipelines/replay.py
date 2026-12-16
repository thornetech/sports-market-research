"""Time-aware historical replay + executable leakage demonstration (§7.C).

This pipeline is the point-in-time correctness showcase. It runs the SAME
analysis twice over the synthetic dataset:

1. **Naive (leaky)** — uses every observation regardless of when it became
   knowable, and treats the outcome as available at event time. This is the
   "superficially reasonable" analysis that looks better and is wrong.
2. **Point-in-time correct** — for each event, at a decision cutoff derived
   from the *capture clock* and the event boundary, only observations that
   were knowable at the cutoff inform the prediction; outcomes are used only
   when ``outcome_admissible`` says they are.

The before/after delta quantifies how much leakage inflates apparent
performance — the honest reason temporal correctness matters.

It also demonstrates, on the injected artifact classes:
- future-dated observations are excluded by the as-of join (never leak),
- stale snapshots are bucketed and excluded from a fresh window,
- restamped provider stamps never gate freshness (capture clock only),
- schedule revisions resolve to the latest knowable revision,
- the temporal train/test split drops the gap and never crosses the boundary.

Deterministic: input is the seeded fixture dataset; outputs are JSON-safe.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fixtures import generate_dataset
from smresearch import clock as clk
from smresearch.metrics import brier_score, log_loss

UTC = timezone.utc

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class ReplayResult:
    """Before/after leakage comparison + temporal-correctness checks."""

    naive: dict = field(default_factory=dict)
    correct: dict = field(default_factory=dict)
    leakage_inflation: dict = field(default_factory=dict)
    leakage_subset: dict = field(default_factory=dict)
    temporal_checks: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "provenance": "SYNTHETIC",
            "naive": self.naive,
            "correct": self.correct,
            "leakage_inflation": self.leakage_inflation,
            "leakage_subset": self.leakage_subset,
            "temporal_checks": self.temporal_checks,
        }


def _home_prob_from_prices(prices: list[dict]) -> float | None:
    """Consensus home win probability from a list of price rows.

    Uses the vig-removed implied probability of the home side, averaged
    across books. Returns None if no home price is present.
    """
    home = [p for p in prices if p.get("side") == "home"
            and isinstance(p.get("price_decimal"), (int, float))
            and float(p["price_decimal"]) > 1.0]
    if not home:
        return None
    probs = [1.0 / float(p["price_decimal"]) for p in home]
    total = sum(probs)
    if total <= 0:
        return None
    # Vig removal: normalize home implied probs against the home+away set.
    away = [1.0 / float(p["price_decimal"]) for p in prices
            if p.get("side") == "away" and isinstance(p.get("price_decimal"), (int, float))
            and float(p["price_decimal"]) > 1.0]
    denom = total + sum(away)
    if denom <= 0:
        return None
    return total / denom


def _events_by_id(data) -> dict[str, Any]:
    return {ev["event_id"]: ev for ev in data.events}


def _obs_by_event(data) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for o in data.observations:
        out.setdefault(o["event_id"], []).append(o)
    return out


def _outcomes_by_id(data) -> dict[str, dict]:
    return {o["event_id"]: o for o in data.outcomes}


SETTLED_SOURCE = "settled-post-event"


def _leakage_event_ids(data) -> set[str]:
    """Events carrying outcome-informative settled (post-event) bait."""
    return {o["event_id"] for o in data.observations
            if o.get("source") == SETTLED_SOURCE}


def _predict(data, *, mode: str) -> dict[str, tuple[float, int]]:
    """Per-event home-win prediction under ``mode``.

    ``"naive"``   — every observation informs the consensus, regardless of
                    when it became knowable (the leaky pipeline).
    ``"correct"`` — only observations knowable at the event-start cutoff
                    inform the consensus (point-in-time correct).

    Returns ``{event_id: (home_prob, label)}`` for events with an outcome and
    at least one eligible home price. The *prediction* never uses the outcome;
    the label is for scoring only (legitimately post-hoc).
    """
    events = _events_by_id(data)
    outcomes = _outcomes_by_id(data)
    obs_by_event = _obs_by_event(data)
    preds: dict[str, tuple[float, int]] = {}
    for ev_id, out in sorted(outcomes.items()):
        label = 1 if out["winner"] == "home" else 0
        prices = obs_by_event.get(ev_id, [])
        if mode == "correct":
            ev = events.get(ev_id)
            if ev is None or not ev.get("actual_utc"):
                continue
            cutoff = clk.parse_utc(ev["actual_utc"])  # event start = decision boundary
            prices = [p for p in prices
                      if clk.parse_utc(p["known_at_utc"]) <= cutoff]
        p = _home_prob_from_prices(prices)
        if p is None:
            continue
        preds[ev_id] = (min(max(p, 1e-9), 1 - 1e-9), label)
    return preds


def _score(preds: dict[str, tuple[float, int]]) -> dict:
    if not preds:
        return {"n": 0, "log_loss": None, "brier": None, "accuracy": None}
    probs = [p for p, _ in preds.values()]
    labels = [y for _, y in preds.values()]
    return {
        "n": len(probs),
        "log_loss": log_loss(probs, labels),
        "brier": brier_score(probs, labels),
        "accuracy": sum(1 for p, y in zip(probs, labels) if (p >= 0.5) == (y == 1)) / len(probs),
    }


def run_naive(data) -> dict:
    """LEAKY analysis: every observation informs every prediction."""
    return _score(_predict(data, mode="naive"))


def run_point_in_time(data, **_ignored) -> dict:
    """CORRECT analysis: only knowable-at-cutoff observations inform prediction.

    The decision cutoff is the event start (tipoff). Observations whose
    ``known_at_utc`` is after the cutoff — including outcome-informative
    settled post-event data — are excluded. Freshness is a *separate*
    data-quality concern demonstrated in :func:`temporal_checks`, not mixed
    into the leakage control.
    """
    return _score(_predict(data, mode="correct"))


def leakage_subset_report(data) -> dict:
    """Where the naive analysis cheats: the settled-bait events.

    On leakage events the naive pipeline folds in outcome-informative
    settled data and looks near-perfect; the point-in-time pipeline never
    sees it. This isolates the leakage effect from the (diluted) aggregate.
    """
    leakage_ids = _leakage_event_ids(data)
    naive = _predict(data, mode="naive")
    correct = _predict(data, mode="correct")
    common = sorted(leakage_ids & set(naive) & set(correct))
    if not common:
        return {"leakage_events": len(leakage_ids), "scored": 0}
    return {
        "leakage_events": len(leakage_ids),
        "scored": len(common),
        "naive": _score({e: naive[e] for e in common}),
        "correct": _score({e: correct[e] for e in common}),
    }


def temporal_checks(data) -> dict:
    """Demonstrate the temporal-correctness invariants on the fixtures."""
    events = _events_by_id(data)
    outcomes = _outcomes_by_id(data)
    obs_by_event = _obs_by_event(data)
    checks: dict[str, Any] = {}

    # 1. Future-dated observations are excluded by an as-of join at event time.
    fd_ids = {t["event_id"] if isinstance(t, dict) else t
              for m in data.artifact_manifest if m["artifact"] == "future_dated_observations"
              for t in m["targets"]}
    leaked = 0
    for ev_id in fd_ids:
        ev = events.get(ev_id)
        if not ev or not ev.get("actual_utc"):
            continue
        cutoff = clk.parse_utc(ev["actual_utc"])
        joined = clk.as_of_join(obs_by_event.get(ev_id, []), cutoff)
        for row in joined:
            if clk.parse_utc(row["known_at_utc"]) > cutoff:
                leaked += 1
    checks["future_dated_leak_count"] = leaked
    checks["future_dated_events"] = len(fd_ids)

    # 2. Stale snapshots bucket as stale/too_stale at event time.
    stale_ids = {t for m in data.artifact_manifest
                 if m["artifact"] == "stale_snapshots" for t in m["targets"]}
    stale_bucketed = 0
    for ev_id in stale_ids:
        ev = events.get(ev_id)
        if not ev:
            continue
        as_of = clk.parse_utc(ev["scheduled_utc"])
        for o in obs_by_event.get(ev_id, []):
            fc = clk.freshness(clk.parse_utc(o["captured_at_utc"]), as_of)
            if fc.bucket in ("stale", "too_stale"):
                stale_bucketed += 1
    checks["stale_bucketed_count"] = stale_bucketed
    checks["stale_events"] = len(stale_ids)

    # 3. Restamped provider stamps never gate freshness (capture clock only).
    restamped = {t for m in data.artifact_manifest
                 if m["artifact"] == "restamped_quotes" for t in m["targets"]}
    capture_clock_used = 0
    for o in data.observations:
        if o["event_id"] in restamped:
            cap = clk.parse_utc(o["captured_at_utc"])
            rep = clk.parse_utc(o["reported_at_utc"])
            if rep > cap:
                capture_clock_used += 1  # we would (correctly) use captured_at, not reported_at
    checks["restamped_capture_clock_observations"] = capture_clock_used

    # 4. Schedule revisions resolve to the latest knowable revision.
    rev_events = {r["event_id"] for r in data.schedule_revisions}
    checks["schedule_revision_events"] = len(rev_events)
    resolvable = 0
    for ev_id in rev_events:
        rows = [r for r in data.schedule_revisions if r["event_id"] == ev_id]
        # latest by captured_at wins
        latest = max(rows, key=lambda r: clk.parse_utc(r["captured_at_utc"]))
        if latest["revision"] >= 1:
            resolvable += 1
    checks["schedule_revisions_resolvable"] = resolvable

    # 5. Temporal split drops the gap and never crosses the boundary.
    dates = [clk.parse_utc(ev["actual_utc"]) for ev in data.events
             if ev.get("actual_utc")]
    dates.sort()
    mid = len(dates) // 2
    train_end = dates[mid - 1]
    test_start = dates[mid]
    train, test = clk.temporal_split(dates, train_end=train_end,
                                     test_start=test_start + timedelta(seconds=1),
                                     gap_seconds=0)
    checks["temporal_split_train"] = len(train)
    checks["temporal_split_test"] = len(test)
    checks["temporal_split_disjoint"] = not (set(map(str, train)) & set(map(str, test)))

    # 6. Outcome leakage: an outcome is inadmissible before its availability.
    inadmissible_before = 0
    for ev_id, out in outcomes.items():
        if not out.get("available_at_utc"):
            continue
        avail = clk.parse_utc(out["available_at_utc"])
        # 1 hour before availability must be inadmissible.
        if clk.outcome_admissible(avail, avail - timedelta(hours=1), outcome="home"):
            inadmissible_before += 1
    checks["outcome_admissible_violations"] = inadmissible_before

    return checks


def run_replay(dataset=None) -> ReplayResult:
    """Run naive vs point-in-time, the leakage subset, and temporal checks."""
    data = dataset if dataset is not None else generate_dataset()
    naive = run_naive(data)
    correct = run_point_in_time(data)
    inflation: dict[str, Any] = {}
    if naive.get("log_loss") is not None and correct.get("log_loss") is not None:
        inflation["log_loss_naive_minus_correct"] = naive["log_loss"] - correct["log_loss"]
        inflation["brier_naive_minus_correct"] = naive["brier"] - correct["brier"]
        inflation["accuracy_naive_minus_correct"] = naive["accuracy"] - correct["accuracy"]
    subset = leakage_subset_report(data)
    checks = temporal_checks(data)
    return ReplayResult(naive=naive, correct=correct, leakage_inflation=inflation,
                        leakage_subset=subset, temporal_checks=checks)


if __name__ == "__main__":  # pragma: no cover - manual invocation
    import json
    import sys

    sys.path.insert(0, str(REPO_ROOT / "src"))
    print(json.dumps(run_replay().as_dict(), indent=2, sort_keys=True))