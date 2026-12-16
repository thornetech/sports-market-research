"""Efficiency-study pattern rerun on synthetic data (CS-1 pattern).

This is a *methodology* rerun, not a historical finding. It reproduces the
cell-level market-efficiency testing pattern used by the original program:

- partition into (bookmaker, season) cells;
- per game, compute the ROI of a simple always-back-home strategy at that
  bookmaker's latest **pre-event** price (point-in-time correct);
- game-level bootstrap confidence interval (seeded, documented resample
  count);
- classify each cell against **pre-set** bars (CREDIBLE+/CREDIBLE-/WEAK+/
  WEAK-/INCONCLUSIVE/NO_BETS) via ``metrics.classify_cell``;
- tally verdicts and report honestly, including that *zero credible
  positives is not proof of market efficiency* (per-cell power is bounded).

Sensitivity control: with ``planted_edge`` enabled, one bookmaker's prices are
biased and that bookmaker's cells must show the largest baseline-to-planted
effect shift — establishing *perturbation response* (the null is not vacuous:
the harness reacts to a planted price change). This responsiveness check does
not by itself certify statistical detection, direction, or power of a positive
edge; those ride on the pre-set decision bars (``metrics.classify_cell``,
known-answer tested in tests/test_research.py) and on the screening study's
planted-signal control.

Deterministic: seeded bootstrap, sorted iteration, no wall-clock. Every
output is labeled ``SYNTHETIC``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fixtures import generate_dataset
from smresearch import clock as clk
from smresearch.metrics import CellVerdict, bootstrap_ci, classify_cell, tally_verdicts

BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 7
MIN_N = 30
ECONOMIC_FLOOR = 0.0


@dataclass
class EfficiencyStudyResult:
    provenance: str = "SYNTHETIC"
    cells: list[dict] = field(default_factory=list)
    tally: dict = field(default_factory=dict)
    sensitivity: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "provenance": self.provenance,
            "n_cells": len(self.cells),
            "tally": self.tally,
            "sensitivity_control": self.sensitivity,
            "notes": self.notes,
            "cells": self.cells,
        }


def _latest_pre_event_prices(data) -> dict[str, dict[str, dict[str, float]]]:
    """Per event: book -> side -> latest pre-event decimal price.

    Point-in-time correct: only observations knowable at the event start
    (``known_at_utc <= actual_utc``) are considered, and the latest such
    snapshot per (book, side) wins. Settled post-event bait is excluded by
    the same knowability rule.
    """
    events = {ev["event_id"]: ev for ev in data.events}
    # latest[event_id][book][side] = (captured_at, price)
    latest: dict[str, dict[str, dict[str, tuple[datetime, float]]]] = {}
    for o in data.observations:
        ev = events.get(o["event_id"])
        if ev is None or not ev.get("actual_utc"):
            continue
        price = o.get("price_decimal")
        if not isinstance(price, (int, float)) or float(price) <= 1.0:
            continue
        cutoff = clk.parse_utc(ev["actual_utc"])
        if clk.parse_utc(o["known_at_utc"]) > cutoff:
            continue  # not knowable at decision time (incl. settled bait)
        book = o.get("book")
        side = o.get("side")
        if not book or not side:
            continue
        cap = clk.parse_utc(o["captured_at_utc"])
        per_book = latest.setdefault(o["event_id"], {}).setdefault(book, {})
        prev = per_book.get(side)
        if prev is None or cap > prev[0]:
            per_book[side] = (cap, float(price))
    out: dict[str, dict[str, dict[str, float]]] = {}
    for ev_id, books in latest.items():
        out[ev_id] = {book: {side: tp[1] for side, tp in sides.items()}
                      for book, sides in books.items()}
    return out


def _cell_games(data, prices_by_event: dict, book: str, season: str) -> list[tuple[float, int]]:
    """Per-game (always-back-home ROI, home-won) for one (book, season) cell.

    ROI per unit stake: win -> (decimal - 1), loss -> -1.
    """
    outcomes = {o["event_id"]: o for o in data.outcomes}
    games: list[tuple[float, int]] = []
    for ev in data.events:
        if ev.get("season") != season or ev.get("status") == "postponed":
            continue
        ev_id = ev["event_id"]
        out = outcomes.get(ev_id)
        if out is None:
            continue  # missing outcome: fail closed, never fabricate
        book_prices = prices_by_event.get(ev_id, {}).get(book, {})
        home_price = book_prices.get("home")
        if home_price is None:
            continue  # no pre-event home price: coverage shortfall, skipped not filled
        home_won = 1 if out["winner"] == "home" else 0
        roi = (home_price - 1.0) if home_won else -1.0
        games.append((roi, home_won))
    return games


def _mean_roi(games: list[tuple[float, int]]) -> float:
    if not games:
        return 0.0
    return sum(g[0] for g in games) / len(games)


def run_efficiency_study(dataset=None, *, planted_edge: bool | None = None) -> EfficiencyStudyResult:
    """Run the cell-level efficiency pattern on the synthetic dataset."""
    if dataset is None:
        from fixtures.generator import load_seeds
        cfg = load_seeds()
        if planted_edge is not None:
            cfg["planted_edge"] = dict(cfg.get("planted_edge", {}))
            cfg["planted_edge"]["enabled"] = bool(planted_edge)
        dataset = generate_dataset(cfg)

    prices = _latest_pre_event_prices(dataset)
    books = sorted({o["book"] for o in dataset.observations if o.get("book")})
    seasons = sorted({ev["season"] for ev in dataset.events if ev.get("season")})

    result = EfficiencyStudyResult()
    verdicts: list[CellVerdict] = []
    for book in books:
        for season in seasons:
            games = _cell_games(dataset, prices, book, season)
            n = len(games)
            cell_id = f"{book}|{season}"
            if n == 0:
                verdicts.append(CellVerdict(cell=cell_id, n=0, effect=0.0,
                                            ci_lo=0.0, ci_hi=0.0, verdict="NO_BETS"))
                continue
            effect = _mean_roi(games)
            ci_lo, ci_hi = bootstrap_ci(_mean_roi, games, resamples=BOOTSTRAP_RESAMPLES,
                                        seed=BOOTSTRAP_SEED, confidence=0.95)
            verdict = classify_cell(n, effect, ci_lo, ci_hi, min_n=MIN_N,
                                    economic_floor=ECONOMIC_FLOOR)
            verdicts.append(CellVerdict(cell=cell_id, n=n, effect=round(effect, 6),
                                        ci_lo=round(ci_lo, 6), ci_hi=round(ci_hi, 6),
                                        verdict=verdict))
    result.cells = [v.as_dict() for v in verdicts]
    result.tally = tally_verdicts(verdicts)

    # The planted-signal sensitivity control lives in run_sensitivity_control()
    # (it needs BOTH the baseline and planted runs to compare per-book effect
    # shifts). Here we only record which variant this run is.
    from fixtures.generator import load_seeds
    _cfg = load_seeds()
    result.sensitivity = {
        "planted_edge_enabled": bool(_cfg.get("planted_edge", {}).get("enabled", False))
        if planted_edge is None else bool(planted_edge),
        "planted_book": _cfg.get("planted_edge", {}).get("book"),
        "note": "see run_sensitivity_control() for the baseline-vs-planted comparison",
    }

    result.notes.append(
        "Zero credible-positive cells is NOT proof of market efficiency: "
        "per-cell power is bounded (min_n) and the close proxy is not a true "
        "closing line. See docs/methodology.md.")
    return result


def run_sensitivity_control() -> dict:
    """Establish perturbation response (M19 planted-leakage pattern).

    Runs the study twice — baseline (planted edge OFF) and planted (ON) — and
    compares each book's mean absolute effect shift. The planted book must show
    the largest shift; if it does not, the baseline null would be vacuous (the
    harness would not react to a planted price change) and the control fails.

    Scope: this proves *response to perturbation*, not statistical detection,
    direction, or power of a positive edge. Detection / direction / power live
    in the pre-set decision bars (``metrics.classify_cell``), known-answer
    tested (positive -> CREDIBLE+, negative -> CREDIBLE-, null -> non-credible,
    under-powered -> INCONCLUSIVE) in tests/test_research.py.
    """
    from fixtures.generator import load_seeds
    cfg = load_seeds()
    planted_book = cfg.get("planted_edge", {}).get("book")

    baseline = run_efficiency_study(planted_edge=False)
    planted = run_efficiency_study(planted_edge=True)

    def _book_shifts(res) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for c in res.cells:
            book, season = c["cell"].split("|")
            out.setdefault(book, {})[season] = c["effect"]
        return out

    b_shifts = _book_shifts(baseline)
    p_shifts = _book_shifts(planted)
    per_book: dict[str, float] = {}
    for book in sorted(b_shifts):
        seasons = sorted(set(b_shifts[book]) & set(p_shifts.get(book, {})))
        if not seasons:
            continue
        mean_abs = sum(abs(p_shifts[book][s] - b_shifts[book][s]) for s in seasons) / len(seasons)
        per_book[book] = round(mean_abs, 6)

    top_book = max(per_book, key=per_book.get) if per_book else None
    detects = (top_book == planted_book) and per_book.get(planted_book, 0.0) > 0.0
    return {
        "planted_book": planted_book,
        "per_book_mean_abs_effect_shift": per_book,
        "largest_shift_book": top_book,
        "planted_shift": per_book.get(planted_book),
        "runner_up_shift": max((v for k, v in per_book.items() if k != planted_book),
                               default=None),
        "detects_planted_signal": bool(detects),
        "note": "planted book must show the largest baseline->planted effect shift",
    }


if __name__ == "__main__":  # pragma: no cover - manual invocation
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
    print(json.dumps(run_efficiency_study().as_dict(), indent=2, sort_keys=True))