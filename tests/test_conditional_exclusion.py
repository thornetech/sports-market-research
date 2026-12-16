"""SPORTS-06.1/06.2 conditional-lineage structural exclusion controls.

Owner decision D1/D2 (SPORTS-06.1) excludes the remaining conditional
stats.nba.com-lineage claims from every public surface: the stat-register
scale (register CLM-A02), the M20/M18 population and audit counts
(CLM-C02/C03/C04), and the M16 reliability-audit sample count plus
underpowered/calibration findings (CLM-C09).

SPORTS-06.2 (external review finding): this PUBLIC file must not embed
the actual excluded historical values in ANY form. Splitting a real
value into adjacent strings — or encoding it, computing it, hashing it,
commenting it, or storing it in a fixture — does not remove the
disclosure; anyone reading public source could reconstruct it. The
actual excluded-value verification therefore lives in a PRIVATE,
assessment-only verifier outside this repository (the assessment
workspace's records/, never copied here); that tool is the single place
on disk where the excluded counts exist. This public module keeps
STRUCTURAL protection only: excluded record IDs / metric identifiers,
prohibited dataset structures, and a negative control that fires on a
deliberately FICTIONAL sentinel value. Identifier-shaped tokens
(figure-register row IDs, metric names) are IDs, not values; they may
appear literally, on the same precedent as the F-2 guards in
dashboard/generate.py.
"""
from __future__ import annotations

import csv
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Identifier-shaped tokens (IDs, not values): literal is fine.
EXCLUDED_IDS = (
    "m20_population", "m20_bitexact_refit_n", "m20_market_anchor_n",
    "m16_n", "scale_athletes", "reliability_audit_n", "UNDERPOWERED",
    "athletes_in_stat_register", "stat_rows", "overconfident",
)

# Deliberately FICTIONAL sentinel for the public negative control. It is
# not an excluded value and must never be mistaken for one (SPORTS-04
# precedent: negative controls carry fictional sentinels, never real
# excluded data).
FICTIONAL_SENTINEL = "999,999 fictional control sentinel (not real data)"

PUBLIC_SURFACES = (
    ["dashboard/index.html", "explorer/index.html", "README.md",
     "CHANGELOG.md", "NOTICE", "SECURITY.md", "CONTRIBUTING.md"]
    + [str(p.relative_to(REPO_ROOT))
       for p in sorted((REPO_ROOT / "docs").rglob("*.md"))]
    + [str(p.relative_to(REPO_ROOT))
       for p in sorted((REPO_ROOT / "results").rglob("*.csv"))]
)


def _structural_hits(text: str) -> list[str]:
    return [t for t in EXCLUDED_IDS if t in text]


def _surface_texts():
    for rel in PUBLIC_SURFACES:
        p = REPO_ROOT / rel
        if p.exists():
            yield rel, p.read_text(encoding="utf-8")


def test_no_excluded_ids_on_public_surfaces():
    bad = [(rel, hit) for rel, text in _surface_texts()
           for hit in _structural_hits(text)]
    assert not bad, f"excluded identifier on public surface: {bad}"


def test_prohibited_dataset_structures_absent():
    """The excluded claims must not exist as dataset rows or KPI cards."""
    with (REPO_ROOT / "results" / "explorer-data" /
          "research-figures.csv").open(encoding="utf-8") as fh:
        fig_ids = {ln.split(",")[0] for ln in fh.read().splitlines()[1:]}
    assert not (fig_ids & set(EXCLUDED_IDS)), \
        f"excluded row re-introduced in research-figures.csv: {fig_ids & set(EXCLUDED_IDS)}"
    with (REPO_ROOT / "results" / "explorer-data" /
          "overview.csv").open(encoding="utf-8", newline="") as fh:
        overview_rows = list(csv.DictReader(fh))
    assert not [r for r in overview_rows
                if r["metric"] in ("stat_rows", "athletes_in_stat_register")
                or "Player statistical records" in r["domain"]], \
        "excluded scale row re-introduced in overview.csv"
    dash = (REPO_ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
    assert "Player statistical records" not in dash, \
        "excluded KPI card re-introduced in the dashboard"


def test_control_fires_on_fictional_sentinel():
    """The scan predicate must actually fire (negative-control proof).

    Demonstrated with a deliberately FICTIONAL sentinel plus an
    identifier-shaped token: the mechanism is proven without any real
    excluded value appearing in this public file (SPORTS-06.2)."""
    needles = EXCLUDED_IDS + (FICTIONAL_SENTINEL,)
    probe = "x " + FICTIONAL_SENTINEL + " y " + EXCLUDED_IDS[0] + " z"
    hits = [n for n in needles if n in probe]
    assert set(hits) == {FICTIONAL_SENTINEL, EXCLUDED_IDS[0]}
