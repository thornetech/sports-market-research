"""F-2 regression controls — historical efficiency-study population accounting.

The historical study's populations are distinct and must never be conflated:
the **92-cell study grid** (23 books x 4 seasons), the **60 covered cells**
that were populated and evaluated (22+16+11+11 books per season), and the
**32 no-bets grid cells** (book absent that season; never evaluated). Verified
against the retained historical results (verdict tally + per-season
book counts). These controls fail if a
future edit desyncs the published verdict tally from the verified arithmetic.
"""

from __future__ import annotations

import csv
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TALLY_CSV = REPO / "results" / "explorer-data" / "verdict_tally.csv"

# Verified constants from the retained results.
BOOKS = 23
SEASONS = 4
BOOKS_PER_SEASON = (22, 16, 11, 11)  # -> 60 covered cells


def _historical_rows():
    with TALLY_CSV.open(newline="", encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if r["study"] == "historical_92cell"]


def test_grid_covered_nobets_arithmetic():
    # The verified population relationships (grid, covered, no-bets).
    assert BOOKS * SEASONS == 92                          # study grid
    assert sum(BOOKS_PER_SEASON) == 60                    # covered cells
    assert BOOKS * SEASONS - sum(BOOKS_PER_SEASON) == 32  # no-bets grid cells


def test_published_verdict_tally_matches_population():
    rows = _historical_rows()
    t = {r["verdict"]: int(r["count"]) for r in rows}
    covered = (t.get("CREDIBLE+", 0) + t.get("CREDIBLE-", 0)
               + t.get("WEAK+", 0) + t.get("WEAK-", 0)
               + t.get("INCONCLUSIVE", 0))
    no_bets = t.get("NO_BETS", 0)
    # Covered cells carry the verdicts; no-bets are empty grid cells.
    assert covered == sum(BOOKS_PER_SEASON) == 60
    assert no_bets == 32
    assert covered + no_bets == 92 == BOOKS * SEASONS
    # The headline negative result: zero credible positives.
    assert t.get("CREDIBLE+", 0) == 0
    # Every historical row is labeled as a historical aggregate.
    assert all(r["provenance"] == "HISTORICAL_AGGREGATE" for r in rows)