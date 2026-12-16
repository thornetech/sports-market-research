#!/usr/bin/env python3
"""Deterministic stdlib generator for the interactive research dashboard.

Single self-contained ``dashboard/index.html``: native HTML/CSS/JS, native
SVG charts, offline-capable from ``file://``, no external runtime
dependencies, no tracking, no external fonts. Every rendered number is a
pure function of the committed canonical datasets:

- ``results/explorer-data/*.csv``  (charts/explorer register, per-row provenance)
- ``results/explorer-data/research-figures.csv``  (curated historical figure
  register, claim-ID traced; scripts/build_dashboard_data.py)

Derived presentation values (funnel stages, paired populations, timeline
scenario) are computed HERE from those rows — never hand-typed in templates.
Historical aggregates and synthetic demonstrations are rendered in separate
badged lanes and never merged onto a common axis.

Invariants are asserted before rendering (population accounting, family
sums, verdict ordering, definition compatibility). Regeneration is
byte-deterministic; ``--check`` byte-compares (quality gate).

Run: ``python3 dashboard/generate.py`` or ``--check``.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPLORER_DATA = REPO_ROOT / "results" / "explorer-data"
OUT = REPO_ROOT / "dashboard" / "index.html"

# SPORTS-06 public presentation policy: the generated HTML must behave
# identically in the repository view and on GitHub Pages, where the
# dashboard is the site root and the explorer is deployed under /explorer/
# (reference pattern: the local-ai-infrastructure Pages deployment,
# read-only). Relative "../" links break under Pages (the site root is not
# a filesystem root), so doc links use absolute GitHub blob URLs and the
# explorer cross-link uses the deployed Pages URL. Runtime stays fully
# offline: these are navigational links, never runtime dependencies.
REPO_BLOB_BASE = "https://github.com/thornetech/sports-market-research/blob/main/"
PAGES_BASE = "https://thornetech.github.io/sports-market-research/"

CSV_NAMES = [
    "collection.csv", "efficiency.csv", "frozen.csv", "incident.csv",
    "leakage.csv", "manifest.csv", "overview.csv", "research-figures.csv",
    "retirement.csv", "screening.csv", "verdict_tally.csv",
]


def _read_csv(name: str) -> list[dict]:
    path = EXPLORER_DATA / name
    if not path.exists():
        raise SystemExit(
            f"missing {path}; run scripts/build_dashboard_data.py and "
            f"scripts/build_explorer_data.py first")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


ROWS: dict[str, list[dict]] = {n: _read_csv(n) for n in CSV_NAMES}
FIG: dict[str, dict] = {r["figure_id"]: r for r in ROWS["research-figures.csv"]}


def num(fid: str) -> float:
    return float(FIG[fid]["value"])


def txt(fid: str) -> str:
    return FIG[fid]["value"]


def claim(fid: str) -> str:
    return FIG[fid]["claim_id"]


def esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


# --------------------------------------------------------------------------
# Invariant verification (inventory §5 / directive §8-§9). Runs before any
# rendering; a violation aborts generation (the gate then fails loudly).
# --------------------------------------------------------------------------

def validate() -> None:
    vt = {r["verdict"]: int(r["count"]) for r in ROWS["verdict_tally.csv"]
          if r["study"] == "historical_92cell"}
    assert set(vt) == {"CREDIBLE+", "CREDIBLE-", "WEAK+", "WEAK-",
                       "INCONCLUSIVE", "NO_BETS"}, vt
    covered = sum(vt[v] for v in vt if v != "NO_BETS")
    assert covered == 60, f"covered cells {covered} != 60"
    assert sum(vt.values()) == 92, "grid total != 92 (23 books x 4 seasons)"
    assert vt["CREDIBLE+"] == 0 and vt["NO_BETS"] == 32
    assert vt["CREDIBLE-"] == 3 and vt["WEAK+"] == 22 and vt["WEAK-"] == 34
    assert vt["INCONCLUSIVE"] == 1

    synth = {r["verdict"]: int(r["count"]) for r in ROWS["verdict_tally.csv"]
             if r["study"] == "synthetic_efficiency"}
    assert sum(synth.values()) == 24 == len(ROWS["efficiency.csv"])

    hist_screen = {r["candidate"]: r for r in ROWS["screening.csv"]
                   if r["provenance"] == "HISTORICAL_AGGREGATE"}
    assert hist_screen["historical_preregistered_candidates"]["verdict"] == "160"
    assert hist_screen["historical_survivors"]["verdict"] == "0"
    fam = sum(num(f"screen_family_{s}") for s in
              ("first_order", "second_order", "main_effect",
               "asymmetric", "context", "positive_control"))
    assert fam == 160, f"family sum {fam} != 160"
    out = sum(num(f"screen_outcome_{s}") for s in
              ("rejected", "degenerate", "era_holdout", "near_miss",
               "invalid_dup", "shortlisted"))
    assert out == 160, f"outcome sum {out} != 160"
    assert num("screen_outcome_shortlisted") == 0

    primary = float(next(r for r in ROWS["retirement.csv"]
                         if r["study"] == "PP1_placebo_feasibility"
                         and r["metric"] == "primary_effect")["value"])
    placebo = float(next(r for r in ROWS["retirement.csv"]
                         if r["study"] == "PP1_placebo_feasibility"
                         and r["metric"] == "placebo_effect")["value"])
    floor = float(next(r for r in ROWS["retirement.csv"]
                       if r["study"] == "PP1_placebo_feasibility"
                       and r["metric"] == "decision_floor")["value"])
    assert primary < placebo < floor, (primary, placebo, floor)

    # SPORTS-03.2 F-2: M20/M18 measurement values are EXCLUDED from the
    # public candidate (commercial-rights posture; NBA.com §9(ii)/(iv)
    # uncertainty on stats.nba.com-derived availability panels; register
    # CLM-C02/C03/C04 + CLM-C09/C10 disposition EXCLUDE — owner/legal
    # review required for any re-publication). SPORTS-06.1 owner decision
    # D1/D2 extends the exclusion to the conditional population/audit
    # counts and the M16 reliability-audit findings (register CLM-C02/
    # C03/C04, CLM-C09, CLM-A02).
    # Regression control: re-introduction of any excluded row fails the gate.
    for gone in ("m20_original_blind_spot", "m20_corrected_blind_spot",
                 "m20_star_diff_effect", "m20_star_diff_ci_lo",
                 "m20_star_diff_ci_hi", "m20_market_increment",
                 "m20_market_increment_ci_lo", "m20_market_increment_ci_hi",
                 "m20_near_tip_gain", "m20_population", "m20_bitexact_refit_n",
                 "m20_market_anchor_n", "m16_n", "scale_athletes"):
        assert gone not in FIG, f"excluded row re-introduced: {gone}"
    ret_by = {(r["study"], r["metric"]): r for r in ROWS["retirement.csv"]}
    assert ("M18_feasibility_gating", "oracle_ceiling") not in ret_by, \
        "excluded oracle_ceiling row re-introduced"
    # Dimensional audit (SPORTS-03.1 F-1): metric → authoritative unit.
    METRIC_UNIT = {
        "descriptive_ml_gap": "pp",
        "descriptive_spread_home_cover": "pp",
        "stale_artifact_share": "%",
        "safe_cutoff_observation_loss": "%",
        "tz_ambiguity_swing": "factor",
        "pooled_clv_range_lo": "%",
        "pooled_clv_range_hi": "%",
        "vig_reference_level": "%",
        "expected_false_positives_92cell": "expected FP",
        "expected_false_positives": "tests",
        "prob_at_least_one_fp": "probability",
        "economic_floor": "nats/game",
        "max_loso_hypothesis_effect": "nats/game",
        "planted_leakage_detection_floor": "nats/game",
    }
    by_metric = {r["metric"]: r for r in ROWS["research-figures.csv"]}
    for metric, unit in METRIC_UNIT.items():
        assert by_metric[metric]["unit"] == unit, \
            (metric, by_metric[metric]["unit"])
    assert ret_by[("crossbook_retirement", "median_edge")]["unit"] == "pct"

    # Crossbook: instances and events are separate populations; both pairs
    # attrite downward; never merge.
    inst0 = float(next(r for r in ROWS["retirement.csv"]
                       if r["study"] == "crossbook_retirement"
                       and r["metric"] == "arb_instances_T0")["value"])
    inst3 = float(next(r for r in ROWS["retirement.csv"]
                       if r["study"] == "crossbook_retirement"
                       and r["metric"] == "arb_instances_T3f")["value"])
    ev0 = float(next(r for r in ROWS["retirement.csv"]
                     if r["study"] == "crossbook_retirement"
                     and r["metric"] == "events_T0")["value"])
    ev3 = float(next(r for r in ROWS["retirement.csv"]
                     if r["study"] == "crossbook_retirement"
                     and r["metric"] == "events_T3f")["value"])
    assert inst0 == 1299 and inst3 == 108 and ev0 == 924 and ev3 == 84
    assert inst3 < inst0 and ev3 < ev0

    # Coverage composition must match the registered books-per-season counts.
    assert (num("coverage_books_s1"), num("coverage_books_s2"),
            num("coverage_books_s3"), num("coverage_books_s4")) == (22, 16, 11, 11)
    aligned = sum(num(f"aligned_games_s{i}") for i in (1, 2, 3, 4))
    assert aligned == num("aligned_games_total") == 4929

    # Pull-log reconciliation identity: claimed - stored == delta.
    assert num("pulllog_claimed_rows") - num("pulllog_stored_rows") == \
        num("pulllog_delta_rows") == 140

    # NFL: zero research findings must remain zero everywhere.
    ov = {(r["domain"], r["metric"]): r for r in ROWS["overview.csv"]}
    assert ov[("NFL research findings", "experiments")]["value"] == "0"

    # Every figure row is HISTORICAL_AGGREGATE (curated register).
    for r in ROWS["research-figures.csv"]:
        assert r["provenance"] == "HISTORICAL_AGGREGATE", r

    # Every synthetic efficiency cell carries a verdict from the canonical set.
    for c in ROWS["efficiency.csv"]:
        assert c["provenance"] == "SYNTHETIC"
        assert float(c["ci_lo"]) <= float(c["effect"]) <= float(c["ci_hi"])
    # Review-remediation gates: register-driven values stay consistent.
    med = float(next(r for r in ROWS["retirement.csv"]
                     if r["study"] == "crossbook_retirement"
                     and r["metric"] == "median_edge")["value"])
    assert med == 1.0
    assert num("e1_tests") == 44 and num("e1_hypotheses") == 4
    assert abs(num("e1_expected_fp") - 44 * 0.05) < 0.1
    budget = {r["outcome"].split("=")[0]: float(r["outcome"].split("=")[1])
              for r in ROWS["collection.csv"] if r["window_id"] == "__budget__"}
    spent = sum(float(r["charged"]) for r in ROWS["collection.csv"]
                if r["outcome"] == "done")
    assert spent == budget["spent"] and spent + budget["remaining"] == 30.0
    assert _lk("leakage_subset_naive", "accuracy") == 1.0
    assert _lk("leakage_subset_correct", "accuracy") == 0.475
    assert _lk("correct", "n") == 468
    kinds = {k: sum(1 for r in ROWS["screening.csv"]
                    if r["provenance"] == "SYNTHETIC" and r["kind"] == k)
             for k in ("noise", "signal", "leakage_probe")}
    assert kinds == {"noise": 39, "signal": 1, "leakage_probe": 1}
    for fid in ("bootstrap_resamples", "bootstrap_seed", "expected_fp_cells",
                "paid_books_total", "paid_seasons_total",
                "ratings_teams_wrong", "ratings_mean_magnitude",
                "regression_checks", "regression_cases", "regression_runs",
                "impossible_tie_score", "e1_hypotheses"):
        assert fid in FIG, fid


# --------------------------------------------------------------------------
# SVG helpers
# --------------------------------------------------------------------------

FONT = ("system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif")


def svg_open(w: int, h: int, title: str, desc: str, extra: str = "") -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'class="chart-svg" role="img" aria-label="{esc(title)}" '
        f'font-family="{FONT}"{extra}>',
        f'<title>{esc(title)}</title>',
        f'<desc>{esc(desc)}</desc>',
    ]


def svg_close() -> str:
    return "</svg>"


def _t(x, y, s, size=12, anchor="start", fill="var(--dim)", weight="400",
       cls="") -> str:
    clsattr = f' class="{cls}"' if cls else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" '
            f'font-size="{size}" font-weight="{weight}" fill="{fill}"'
            f'{clsattr}>{esc(s)}</text>')


def _rect(x, y, w, h, fill, rx=2, cls="", tip="") -> str:
    tipattr = f' data-tip="{esc(tip)}"' if tip else ""
    clsattr = f' class="{cls}"' if cls else ""
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0.0):.1f}" '
            f'height="{h:.1f}" rx="{rx}" fill="{fill}"{clsattr}{tipattr}/>')


def _line(x1, y1, x2, y2, stroke="var(--grid)", width=1, dash="") -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{width}"{d}/>')


VERDICT_VAR = {
    "CREDIBLE+": "var(--v-pos)", "CREDIBLE-": "var(--v-neg)",
    "WEAK+": "var(--v-weakpos)", "WEAK-": "var(--v-weakneg)",
    "INCONCLUSIVE": "var(--v-inconcl)", "NO_BETS": "var(--v-nobets)",
}
VERDICT_ORDER = ["CREDIBLE+", "CREDIBLE-", "WEAK+", "WEAK-",
                 "INCONCLUSIVE", "NO_BETS"]


def verdict_tally() -> dict:
    """FIG 01 — historical 92-cell verdict distribution (stacked + legend)."""
    vt = {r["verdict"]: int(r["count"]) for r in ROWS["verdict_tally.csv"]
          if r["study"] == "historical_92cell"}
    total = sum(vt.values())

    def build(compact: bool) -> str:
        # SPORTS-06.1 mobile refinement: the compact (mobile) variant uses
        # a narrow viewBox so the title/legend/note render at readable pixel
        # sizes at phone widths, and the vertical layout is computed from
        # the actual legend wrap (no reserved-but-unused rows, i.e. no dead
        # space between the legend and the closing note). The desktop
        # variant's geometry is unchanged.
        w = 340 if compact else 860
        lh = 26 if compact else 22
        bar_h = 40 if compact else 44
        y_bar = 34 if compact else 28
        t_size = 12
        l_size = 12 if compact else 11
        n_size = 11.5 if compact else 11
        cw = 7.2 if compact else 6.6
        wrap_at = w - (140 if compact else 150)
        # Legend layout first: positions depend only on label widths.
        ly = y_bar + bar_h + 18
        lx = 12
        placed = []
        for v in VERDICT_ORDER:
            if compact and lx > wrap_at:
                lx = 12
                ly += lh
            placed.append((v, lx, ly))
            lx += 15 + cw * (len(v) + 4) + 16
        note_lines = (["0 credible+ is not proof of market efficiency —",
                       "see limitations."] if compact else
                      ["0 credible+ is not proof of market efficiency — "
                       "see limitations."])
        if compact:
            h = ly + lh + 4 + len(note_lines) * 13 + 8
        else:
            h = 28 + bar_h + 14 + lh + 34
        p = svg_open(w, h, "Historical 92-cell verdict distribution",
                     "Stacked bar of the 92-cell efficiency-study verdict "
                     "tally: 0 credible positive, 3 credible negative, "
                     "22 weak positive, 34 weak negative, 1 inconclusive, "
                     "32 no-bets.")
        if compact:
            p.append(_t(12, 13, "92 grid cells = 23 books × 4 seasons",
                        size=t_size))
            p.append(_t(12, 25, "(60 covered + 32 no-bets)", size=t_size))
        else:
            p.append(_t(12, 18, "92 grid cells = 23 books × 4 seasons "
                                "(60 covered + 32 no-bets)", size=t_size))
        x, y = 12, y_bar
        plot_w = w - 24
        for v in VERDICT_ORDER:
            c = vt[v]
            seg = plot_w * c / total
            if seg > 0:
                p.append(_rect(x, y, seg, bar_h, VERDICT_VAR[v], rx=1,
                               tip=f"{v}: {c} cells"))
            x += seg
        for v, lx2, ly2 in placed:
            p.append(_rect(lx2, ly2 - 9, 10, 10, VERDICT_VAR[v], rx=2))
            p.append(_t(lx2 + 15, ly2, f"{v} ({vt[v]})", size=l_size))
        ny = ly + lh + 4
        for i, line in enumerate(note_lines):
            p.append(_t(12, ny + i * 13, line, size=n_size))
        p.append(svg_close())
        return "".join(p)

    return {"desktop": build(False), "mobile": build(True)}


def decision_cards() -> str:
    """FIG 02 — decision register cards (HTML, historical)."""
    vt = {r["verdict"]: int(r["count"]) for r in ROWS["verdict_tally.csv"]
          if r["study"] == "historical_92cell"}
    covered = sum(v for k, v in vt.items() if k != "NO_BETS")
    ret = {}
    for r in ROWS["retirement.csv"]:
        try:
            ret[(r["study"], r["metric"])] = float(r["value"])
        except ValueError:
            continue  # verdict rows carry text, not numbers
    pp = ret[("PP1_placebo_feasibility", "primary_effect")]
    pl = ret[("PP1_placebo_feasibility", "placebo_effect")]
    obs = ret[("PP1_placebo_feasibility", "exposed_observations")]
    sea = ret[("PP1_placebo_feasibility", "evaluation_seasons")]
    i0 = ret[("crossbook_retirement", "arb_instances_T0")]
    i3 = ret[("crossbook_retirement", "arb_instances_T3f")]
    e0 = ret[("crossbook_retirement", "events_T0")]
    e3 = ret[("crossbook_retirement", "events_T3f")]
    med = ret[("crossbook_retirement", "median_edge")]
    screen_n = next(r["verdict"] for r in ROWS["screening.csv"]
                    if r["candidate"] == "historical_preregistered_candidates")
    cards = [
        ("92-cell efficiency study", "0 credible positive edges",
         f"{covered} covered cells under pre-set bars; {vt['CREDIBLE-']} robust "
         f"negative edges (adverse-selection pattern; they rest on LOSO "
         f"sign-stability robustness checks, not FDR control); "
         f"{vt['INCONCLUSIVE']} inconclusive; {vt['NO_BETS']} no-bets."),
        ("Interaction screening (M19)", f"0 / {screen_n} survivors",
         "BH-FDR q≤0.10; planted-leakage control proves the harness sees "
         "signal; every failure row preserved."),
        ("PP1 placebo-controlled feasibility", "FAIL — no acquisition",
         f"Placebo +{pl:.3f} pts ≥ primary +{pp:.3f} pts everywhere across "
         f"{obs:,.0f} exposed observations ({sea:.0f} seasons), and the "
         f"primary never reached the pre-set floor → generic absence noise."),
        ("Crossbook arbitrage", "RETIRE",
         f"Attrition {i0:,.0f}→{i3:,.0f} instances ({e0:,.0f}→{e3:,.0f} "
         f"events); median surviving edge {med:.1f}% (sub-vig); overround "
         f"never negative."),
        ("Frozen-protocol confirmation (ST/E1)", "INCONCLUSIVE by protocol logic",
         f"{num('e1_tests'):,.0f} within-fold CI tests "
         f"(~{num('e1_expected_fp'):.1f} expected FP; "
         f"P(≥1 FP) ≈ {num('e1_prob_one_fp') * 100:.0f}%) reported, not "
         f"hidden; {num('e1_hypotheses'):,.0f} LOSO hypotheses "
         f"≤{num('e1_max_effect')} nats vs {num('e1_floor')} economic floor; "
         f"protocol SHA-256 frozen pre-holdout."),
    ]
    out = ['<div class="cards">']
    for title, verdict, detail in cards:
        out.append(
            f'<article class="card decision"><h3>{esc(title)}</h3>'
            f'<p class="verdict">{esc(verdict)}</p>'
            f'<p class="detail">{esc(detail)}</p></article>')
    out.append("</div>")
    return "".join(out)


def coverage_bars() -> dict:
    """FIG 03 — distinct books per season (historical)."""
    vals = [num(f"coverage_books_s{i}") for i in (1, 2, 3, 4)]
    seasons = ["2022-23", "2023-24", "2024-25", "2025-26"]

    def build(compact: bool) -> str:
        w = 400 if compact else 720
        h = 240 if compact else 230
        left, top = 44, 26
        plot_h = h - top - 56
        n = len(vals)
        gap = 18 if compact else 46
        bw = (w - left - 16 - gap * (n - 1)) / n
        p = svg_open(w, h, "Distinct books per season in the paid price archive",
                     "Bar chart: 22, 16, 11, 11 distinct books across seasons "
                     "2022-23 through 2025-26.")
        base = top + plot_h
        p.append(_line(left - 8, base, w - 8, base, "var(--grid)", 1.5))
        for gv in (0, 10, 20):
            gy = base - plot_h * gv / 22
            p.append(_line(left - 8, gy, w - 8, gy, "var(--grid)", 0.5))
            p.append(_t(left - 12, gy + 4, str(gv), size=10, anchor="end"))
        for i, (s, v) in enumerate(zip(seasons, vals)):
            x = left + i * (bw + gap)
            bh = plot_h * v / 22
            p.append(_rect(x, base - bh, bw, bh, "var(--hist)", rx=3,
                           tip=f"{s}: {v:.0f} books"))
            p.append(_t(x + bw / 2, base - bh - 6, f"{v:.0f}", size=12,
                        anchor="middle", fill="var(--ink)", weight="600"))
            p.append(_t(x + bw / 2, base + 16, s, size=10, anchor="middle"))
        p.append(_t(left - 36, top - 8, "books", size=10))
        p.append(svg_close())
        return "".join(p)

    return {"desktop": build(False), "mobile": build(True)}


def aligned_bars() -> dict:
    """FIG 04 — odds-aligned game universe per season (historical)."""
    vals = [num(f"aligned_games_s{i}") for i in (1, 2, 3, 4)]
    total = num("aligned_games_total")
    seasons = ["2022-23", "2023-24", "2024-25", "2025-26"]

    def build(compact: bool) -> str:
        w = 400 if compact else 720
        rh = 34 if compact else 30
        left = 96 if not compact else 84
        h = 30 + len(vals) * rh + 40
        plot_w = w - left - 96
        mv = max(vals)
        p = svg_open(w, h, "Odds-aligned game universe per season",
                     f"Horizontal bars: 1,231 / 1,231 / 1,234 / 1,233 aligned "
                     f"games per season; total {total:,.0f}.")
        p.append(_t(12, 18, f"odds-aligned universe · total {total:,.0f} games",
                    size=11))
        for i, (s, v) in enumerate(zip(seasons, vals)):
            y = 28 + i * rh
            bw = plot_w * v / mv
            p.append(_t(left - 8, y + 15, s, size=11, anchor="end"))
            p.append(_rect(left, y, bw, 18, "var(--hist)", rx=2,
                           tip=f"{s}: {v:,.0f} games"))
            p.append(_t(left + bw + 8, y + 14, f"{v:,.0f}", size=11,
                        fill="var(--ink)", weight="600"))
        p.append(_t(12, h - 10, "games with odds alignment; moneyline only.",
                    size=10))
        p.append(svg_close())
        return "".join(p)

    return {"desktop": build(False), "mobile": build(True)}


def forest_plot() -> dict:
    """FIG 06 — synthetic efficiency rerun interval plot."""
    cells = ROWS["efficiency.csv"]

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 860
        shown = cells
        left = 118 if not compact else 96
        right = w - 16
        top = 30
        row_h = 26 if not compact else 24
        h = top + len(shown) * row_h + 40
        lo = min(float(c["ci_lo"]) for c in cells) - 0.03
        hi = max(float(c["ci_hi"]) for c in cells) + 0.03
        plot_w = right - left

        def xs(v):
            return left + (v - lo) / (hi - lo) * plot_w

        p = svg_open(w, h, "Synthetic efficiency rerun: effect with 95% CI",
                     "Forest plot of 24 synthetic book-by-season cells: effect "
                     "estimate with 95% bootstrap interval and pre-set verdict "
                     "colors. Synthetic demonstration, not a historical result.")
        title = (f"Effect (ROI points) with 95% bootstrap CI — "
                 f"synthetic rerun ({num('bootstrap_resamples'):,.0f} "
                 f"resamples, seed {num('bootstrap_seed'):,.0f})")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 18, title, size=11))
        step = 0.1 if not compact else 0.2
        g = -0.3
        while g <= 0.301:
            gx = xs(g)
            p.append(_line(gx, top, gx, h - 32, "var(--grid)", 1))
            p.append(_t(gx, h - 16, f"{g:.1f}", size=10, anchor="middle"))
            g += step
        p.append(_line(xs(0.0), top, xs(0.0), h - 32, "var(--ink)", 1.5, "4 3"))
        for i, c in enumerate(shown):
            y = top + i * row_h + row_h / 2
            col = VERDICT_VAR[c["verdict"]]
            x1, x2, xe = xs(float(c["ci_lo"])), xs(float(c["ci_hi"])), \
                xs(float(c["effect"]))
            p.append(_t(left - 8, y + 4, c["cell"].replace("book-", "")
                        .replace("season-", "S"), size=10, anchor="end"))
            p.append(_line(x1, y, x2, y, col, 2))
            p.append(_line(x1, y - 4, x1, y + 4, col, 2))
            p.append(_line(x2, y - 4, x2, y + 4, col, 2))
            p.append(f'<circle cx="{xe:.1f}" cy="{y:.1f}" r="3.5" fill="{col}" '
                     f'data-tip="{esc(c["cell"])}: effect {c["effect"]}, '
                     f'CI [{c["ci_lo"]}, {c["ci_hi"]}], {c["verdict"]}"/>')
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def clv_range() -> dict:
    """FIG 07 — pooled CLV range vs vig reference (historical)."""
    lo, hi, vig = num("clv_range_lo"), num("clv_range_hi"), num("vig_reference")

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 720
        h = 150 if compact else 140
        left, top = 56, 40
        plot_w = w - left - 90
        maxv = 4.5
        p = svg_open(w, h, "Pooled per-book CLV range vs vig reference",
                     f"Range bar from +{lo}% to +{hi}% against a ~{vig:.0f}% "
                     "vig reference line; unnamed aggregate, no book attribution.")
        title = ("pooled per-book closing-line value vs consensus "
                 "close — unnamed aggregate range")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 18, title, size=11))

        def xs(v):
            return left + plot_w * v / maxv
        by = top + 14
        p.append(_rect(xs(lo), by, xs(hi) - xs(lo), 26, "var(--hist)", rx=3,
                       tip=f"pooled CLV range +{lo}% … +{hi}%"))
        p.append(_t(xs(lo) - 6, by + 17, f"+{lo}%", size=11, anchor="end",
                    fill="var(--ink)", weight="600"))
        p.append(_t(xs(hi) + 6, by + 17, f"+{hi}%", size=11,
                    fill="var(--ink)", weight="600"))
        vx = xs(vig)
        p.append(_line(vx, top - 6, vx, by + 34, "var(--neg)", 2, "5 3"))
        p.append(_t(vx, by + 48, f"~{vig:.0f}% vig reference", size=11,
                    anchor="middle", fill="var(--neg)", weight="600"))
        note = ("all pooled CLV stays below the vig reference; "
                "close proxy, not a true closing line.")
        if compact:
            mn.append(note)
        else:
            p.append(_t(12, h - 8, note, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def funnel() -> dict:
    """FIG 08 — historical screening attrition (160 → 0)."""
    fam = [(s.replace("_", " ").title(), num(f"screen_family_{s}")) for s in
           ("first_order", "second_order", "main_effect", "asymmetric",
            "context", "positive_control")]
    out = [(s.replace("_", " ").title(), num(f"screen_outcome_{s}")) for s in
           ("rejected", "degenerate", "era_holdout", "near_miss",
            "invalid_dup", "shortlisted")]

    def build(compact: bool) -> str:
        w = 400 if compact else 720
        left = 132 if not compact else 108
        rh = 20
        h = 34 + 6 * rh + 26 + 6 * rh + 44
        plot_w = w - left - 70
        p = svg_open(w, h, "Screening attrition: 160 preregistered candidates to zero survivors",
                     "Two-stage attrition: registration families then registry "
                     "outcomes; 0 shortlisted.")
        y = 30
        p.append(_t(12, y - 8, "160 preregistered candidates by family "
                               "(corrected counts)", size=11))
        mv = max(v for _, v in fam)
        for label, v in fam:
            p.append(_t(left - 8, y + 11, label, size=10, anchor="end"))
            p.append(_rect(left, y, plot_w * v / mv, 13, "var(--hist)", rx=2,
                           tip=f"{label}: {v:.0f} candidates"))
            p.append(_t(left + plot_w * v / mv + 6, y + 11, f"{v:.0f}", size=10))
            y += rh
        y += 18
        p.append(_t(12, y - 8, "registry outcomes (every row preserved)",
                    size=11))
        mv = max(v for _, v in out)
        for label, v in out:
            col = "var(--pos)" if label == "Shortlisted" else "var(--hist)"
            bw = plot_w * v / mv
            if v > 0:
                p.append(_rect(left, y, bw, 13, col, rx=2,
                               tip=f"{label}: {v:.0f} candidates"))
            p.append(_t(left + (bw if v > 0 else 0) + 6, y + 11,
                        f"{v:.0f}", size=10))
            y += rh
        y += 8
        p.append(_t(12, y + 12, "Survivors: 0 / 160 — the null is the deliverable.",
                    size=12, fill="var(--pos)", weight="700"))
        p.append(svg_close())
        return "".join(p)

    return {"desktop": build(False), "mobile": build(True)}


def scatter() -> dict:
    """FIG 09 — synthetic screening registry scatter (effect vs p-value)."""
    cand = [r for r in ROWS["screening.csv"]
            if r["provenance"] == "SYNTHETIC"]

    def build(compact: bool) -> str:
        w = 400 if compact else 760
        left, top = 52, 30
        plot_h = 200 if not compact else 180
        h = top + plot_h + (76 if compact else 56)
        plot_w = w - left - 20
        pmax = 1.0

        def xs(pv):
            return left + plot_w * min(pv, pmax) / pmax

        def ys(ev):
            return top + plot_h * (1 - (ev + 0.2) / 1.1)

        p = svg_open(w, h, "Synthetic screening registry: effect vs p-value",
                     "Scatter of 41 synthetic candidates: 39 noise (fail "
                     "multiplicity), 1 planted signal (pass), 1 leakage probe "
                     "(significant but excluded by knowability).")
        p.append(_t(12, 18, "effect (nats) vs raw p-value — synthetic registry "
                            "(41 candidates)", size=11))
        # BH threshold line at q<=0.10 is on q, not p; draw the raw-p axis and
        # annotate the q rule instead of inventing a p threshold.
        p.append(_line(left, top, left, top + plot_h, "var(--grid)", 1))
        p.append(_line(left, top + plot_h, left + plot_w, top + plot_h,
                       "var(--grid)", 1))
        for pv in (0.0, 0.25, 0.5, 0.75, 1.0):
            p.append(_t(xs(pv), top + plot_h + 16, f"{pv:.2f}", size=10,
                        anchor="middle"))
        for ev in (-0.2, 0.0, 0.2, 0.4, 0.6, 0.8):
            p.append(_t(left - 8, ys(ev) + 4, f"{ev:.1f}", size=10, anchor="end"))
        groups = {"noise": ("var(--synth)", "circle"),
                  "signal": ("var(--pos)", "rect"),
                  "leakage_probe": ("var(--neg)", "diamond")}
        for kind, (col, shape) in groups.items():
            pts = [r for r in cand if r["kind"] == kind]
            g = f'<g data-series="{kind}">'
            for r in pts:
                x, y = xs(float(r["p_value"])), ys(float(r["effect"]))
                tip = (f'{r["candidate"]}: effect {r["effect"]}, '
                       f'p={r["p_value"]}, q={r["q_value"]}, {r["verdict"]}')
                if shape == "circle":
                    g += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{col}" data-tip="{esc(tip)}"/>'
                elif shape == "rect":
                    g += f'<rect x="{x - 4:.1f}" y="{y - 4:.1f}" width="8" height="8" fill="{col}" data-tip="{esc(tip)}"/>'
                else:
                    if y < top + 2:
                        g += (f'<path d="M {x:.1f} {top + 22:.1f} '
                              f'L {x - 5:.1f} {top + 30:.1f} '
                              f'L {x + 5:.1f} {top + 30:.1f} Z" '
                              f'fill="{col}" data-tip="{esc(tip)}"/>')
                        g += _t(x + 9, top + 30,
                                f"off-scale: effect {float(r['effect']):.3f}",
                                size=9, fill=col)
                    else:
                        g += (f'<path d="M {x:.1f} {y - 5:.1f} '
                              f'L {x + 5:.1f} {y:.1f} '
                              f'L {x:.1f} {y + 5:.1f} L {x - 5:.1f} {y:.1f} Z" '
                              f'fill="{col}" data-tip="{esc(tip)}"/>')
            g += "</g>"
            p.append(g)
        counts = {k: sum(1 for r in cand if r["kind"] == k) for k in groups}
        legend = [
            ("noise", f"noise — FAIL_MULTIPLICITY ({counts['noise']})"),
            ("signal", f"planted signal — PASS ({counts['signal']})"),
            ("leakage_probe",
             f"leakage probe — excluded by knowability ({counts['leakage_probe']})"),
        ]
        ly = top + plot_h + 32
        lx = left
        for kind, label in legend:
            col = groups[kind][0]
            if compact and lx > left + 40:
                lx = left
                ly += 14
            p.append(_rect(lx, ly - 8, 9, 9, col, rx=2))
            p.append(_t(lx + 13, ly, label, size=10))
            lx += 13 + 6.2 * len(label) + 18
        p.append(svg_close())
        return "".join(p)

    return {"desktop": build(False), "mobile": build(True)}


def threshold_pp1() -> dict:
    """FIG 10 — PP1 placebo-controlled feasibility threshold comparison."""
    ret = {(r["study"], r["metric"]): r for r in ROWS["retirement.csv"]}
    primary = float(ret[("PP1_placebo_feasibility", "primary_effect")]["value"])
    placebo = float(ret[("PP1_placebo_feasibility", "placebo_effect")]["value"])
    floor = float(ret[("PP1_placebo_feasibility", "decision_floor")]["value"])
    obs = int(float(ret[("PP1_placebo_feasibility", "exposed_observations")]["value"]))
    seasons = int(float(ret[("PP1_placebo_feasibility", "evaluation_seasons")]["value"]))

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 720
        left = 118 if not compact else 96
        bh, gap = 30, 16
        top = 34
        h = top + 2 * bh + gap + 56
        plot_w = w - left - 108
        scale = plot_w / floor
        p = svg_open(w, h, "PP1 placebo-controlled feasibility threshold comparison",
                     f"Primary +{primary} pts vs placebo +{placebo} pts against a "
                     f"{floor} pt decision floor; {obs} exposed observations, "
                     f"{seasons} seasons.")
        p.append(_t(12, 18, f"player-points effect · {obs:,} exposed observations · "
                            f"{seasons} seasons", size=11))
        rows = [("Primary effect", primary, "var(--synth)"),
                ("Placebo (NC1)", placebo, "var(--hist)")]
        for i, (label, val, col) in enumerate(rows):
            y = top + i * (bh + gap)
            if compact:
                p.append(_t(left - 8, y - 5, label, size=10, anchor="end"))
            else:
                p.append(_t(left - 8, y + bh / 2 + 4, label, size=12, anchor="end"))
            p.append(_rect(left, y, val * scale, bh, col, rx=3,
                           tip=f"{label}: +{val} points"))
            p.append(_t(left + val * scale + 8, y + bh / 2 + 4, f"+{val:.3f} pts",
                        size=12, fill="var(--ink)", weight="600"))
        fx = left + floor * scale
        p.append(_line(fx, top - 8, fx, top + 2 * bh + gap + 6, "var(--neg)", 2, "5 3"))
        p.append(_t(fx, top + 2 * bh + gap + 22, f"decision floor {floor:.3f} pts",
                    size=11, anchor="middle", fill="var(--neg)", weight="600"))
        note = ("placebo met-or-exceeded the primary everywhere → "
                "generic absence noise → FAIL, no acquisition. "
                "No CIs are published for these figures.")
        if compact:
            mn.append(note)
        else:
            p.append(_t(12, h - 10, note, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def m20_diverging() -> dict:
    """FIG 11 — self-correction methodology demonstration (SYNTHETIC).

    SPORTS-03.2 F-2: the historical M20 measurements are excluded from the
    public candidate (commercial-rights posture; owner/legal review pending).
    This clearly-labeled synthetic demo preserves the self-correction lesson:
    a row-order defect can manufacture a plausible association; disjoint
    audit re-derivations catch it; the pre-fix artifact is archived.
    """
    # SYNTHETIC demonstration constants — not historical measurements.
    orig, corr = 0.41, -0.28

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 720
        left = 128 if not compact else 100
        bh, gap = 30, 18
        top = 34
        h = top + 2 * bh + gap + 40
        lo, hi = corr - 0.03, orig + 0.03
        plot_w = w - left - 96
        scale = plot_w / (hi - lo)
        zx = left + (0.0 - lo) * scale
        p = svg_open(w, h, "Self-correction methodology demonstration (synthetic)",
                     f"Synthetic replay: defect-manufactured association "
                     f"+{orig} corrected to {corr} after independent audit; "
                     f"dimensionless correlation, same definition both bars. "
                     f"Synthetic demonstration, not a historical result.")
        title = ("SYNTHETIC demo (dimensionless r scale) — the "
                 "historical diagnostic is excluded from the public "
                 "candidate; lesson preserved here")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 18, title, size=11))
        p.append(_line(zx, top - 6, zx, top + 2 * bh + gap + 6, "var(--ink)", 1.5))
        for i, (label, val, col, note) in enumerate([
                ("Defect-manufactured (synthetic)", orig, "var(--neg)",
                 "row-order mispair (bug analog)"),
                ("Audit-corrected (synthetic)", corr, "var(--pos)",
                 "independent audit analog")]):
            y = top + i * (bh + gap)
            x0, x1 = (zx, left + (val - lo) * scale) if val >= 0 else \
                     (left + (val - lo) * scale, zx)
            if compact:
                p.append(_t(left - 8, y - 5, label, size=10, anchor="end"))
            else:
                p.append(_t(left - 8, y + bh / 2 + 4, label, size=12, anchor="end"))
            p.append(_rect(x0, y, x1 - x0, bh, col, rx=3,
                           tip=f"{label}: {val:+.3f} r (synthetic, dimensionless) — {note}"))
            tx = x1 + 8 if val >= 0 else zx + 8
            anchor = "start"
            p.append(_t(tx, y + bh / 2 + 4, f"{val:+.3f} r", size=12,
                        anchor=anchor, fill="var(--ink)", weight="600"))
        p.append(_t(zx, h - 8, "0 = no association", size=10, anchor="middle"))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def m20_forest() -> dict:
    """FIG 12 — interval-reading discipline demonstration (SYNTHETIC).

    SPORTS-03.2 F-2: the historical M20 measurements are excluded from the
    public candidate (commercial-rights posture; owner/legal review pending).
    This clearly-labeled synthetic demo preserves the interval-reading
    discipline lesson: registered intervals only, zero-straddling reading,
    point-only markers where no interval exists.
    """
    # SYNTHETIC demonstration constants — not historical measurements.
    rows = [
        ("Robust synthetic effect", 0.0042, 0.0021, 0.0063, True,
         "synthetic interval excludes zero"),
        ("Synthetic anchor increment", 0.0002, -0.0001, 0.0005, True,
         "synthetic CI includes zero"),
        ("Synthetic point-only", 0.0061, None, None, False,
         "no interval in demo register — point only"),
    ]

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 760
        left = 170 if not compact else 120
        top = 32
        row_h = 44 if not compact else 52
        h = top + len(rows) * row_h + 40
        plot_w = w - left - 24
        lo = min(r[2] for r in rows if r[4]) - 0.0004
        hi = max(r[3] for r in rows if r[4]) + 0.0004
        hi = max(hi, rows[2][1] + 0.0004)
        lo = min(lo, rows[2][1] - 0.0004)

        def xs(v):
            return left + (v - lo) / (hi - lo) * plot_w

        p = svg_open(w, h, "Interval-reading discipline demonstration (synthetic)",
                     "Synthetic interval plot: registered intervals only, "
                     "zero-straddling reading, point-only marker where no "
                     "interval exists. Synthetic demonstration, not a "
                     "historical result.")
        title = ("SYNTHETIC demo units (nats/game scale) — each row "
                 "is a distinct contrast; no cross-row arithmetic")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 18, title, size=11))
        zx = xs(0.0)
        p.append(_line(zx, top, zx, h - 32, "var(--ink)", 1.5, "4 3"))
        for i, (label, eff, clo, chi, has_ci, note) in enumerate(rows):
            y = top + i * row_h + row_h / 2
            if compact:
                p.append(_t(left - 8, y - 12, label, size=9, anchor="end"))
                p.append(_t(left - 8, y + 2, note[:34] + "…", size=8, anchor="end"))
            else:
                p.append(_t(left - 8, y - 2, label, size=11, anchor="end"))
                p.append(_t(left - 8, y + 12, note, size=9, anchor="end"))
            col = "var(--pos)" if eff > 0 else "var(--neg)"
            if has_ci:
                x1, x2 = xs(clo), xs(chi)
                p.append(_line(x1, y, x2, y, col, 2))
                p.append(_line(x1, y - 5, x1, y + 5, col, 2))
                p.append(_line(x2, y - 5, x2, y + 5, col, 2))
                p.append(f'<circle cx="{xs(eff):.1f}" cy="{y:.1f}" r="4" '
                         f'fill="{col}" data-tip="{esc(label)}: {eff:+.5f} '
                         f'CI [{clo}, {chi}]"/>')
            else:
                xe = xs(eff)
                p.append(f'<path d="M {xe:.1f} {y - 6:.1f} L {xe + 6:.1f} {y:.1f} '
                         f'L {xe:.1f} {y + 6:.1f} L {xe - 6:.1f} {y:.1f} Z" '
                         f'fill="{col}" data-tip="{esc(label)}: {eff:+.5f} '
                         f'(no interval in demo register)"/>')
            p.append(_t(xs(eff), y - 10 if has_ci else y - 12, f"{eff:+.5f}",
                        size=9, anchor="middle", fill="var(--ink)"))
        note = ("historical M20 measurements excluded from the "
                "public candidate (commercial-rights posture)")
        if compact:
            mn.append(note)
        else:
            p.append(_t(12, h - 8, note, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def attrition() -> dict:
    """FIG 13 — crossbook retirement attrition (instances and events separate)."""
    ret = {(r["study"], r["metric"]): r for r in ROWS["retirement.csv"]}
    pairs = [
        ("Arb instances", "arb_instances_T0", "arb_instances_T3f", "instances"),
        ("Distinct events", "events_T0", "events_T3f", "events"),
    ]
    med = float(ret[("crossbook_retirement", "median_edge")]["value"])

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 720
        left = 118 if not compact else 96
        rh = 40
        top = 30
        h = top + len(pairs) * 2 * rh + 66
        plot_w = w - left - 96
        mv = _ret("crossbook_retirement", "arb_instances_T0")
        p = svg_open(w, h, "Crossbook retirement attrition",
                     "Paired attrition bars: 1,299 to 108 arb instances and "
                     "924 to 84 distinct events; separate populations, never summed.")
        p.append(_t(12, 18, "instances and events are separate populations — "
                            "never summed", size=11))
        y = top
        for label, m0, m3, unit in pairs:
            v0 = float(ret[("crossbook_retirement", m0)]["value"])
            v3 = float(ret[("crossbook_retirement", m3)]["value"])
            for tag, val, col in ((f"{label} T0", v0, "var(--hist)"),
                                  (f"{label} T3f", v3, "var(--neg)")):
                p.append(_t(left - 8, y + 14, tag, size=10, anchor="end"))
                bw = plot_w * val / mv
                p.append(_rect(left, y, bw, 18, col, rx=2,
                               tip=f"{tag}: {val:,.0f} {unit}"))
                p.append(_t(left + bw + 8, y + 14, f"{val:,.0f}", size=11,
                            fill="var(--ink)", weight="600"))
                y += rh
            y += 6
        note1 = (f"median surviving edge {med:.1f}% (sub-vig); "
                 "overround never negative → RETIRE verdict.")
        note2 = ("artifact classes uncovered during attrition "
                 "(re-stamped last_update; side-swaps) folded into "
                 "the integrity catalog.")
        if compact:
            mn.extend([note1, note2])
        else:
            p.append(_t(12, h - 26, note1, size=11))
            p.append(_t(12, h - 10, note2, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


# Synthetic point-in-time scenario (FIG 15). These offsets are demonstration
# parameters for the SYNTHETIC methodology rerun — not historical measurements.
PIT_SCENARIO = {
    "markers": [
        (-2.00, "Injury snapshot published (availability time)", "var(--synth)"),
        (-1.50, "Provider last_update re-stamp artifact (recorded, never gating)",
         "var(--hist)"),
        (-1.00, "Price snapshot captured 18:20 — admissible", "var(--synth)"),
        (-0.33, "Scheduled start 19:00 (provider commence_time: never trusted)",
         "var(--dim2)"),
        (-0.10, "In-play price captured 18:54 — post-cutoff", "var(--neg)"),
        (0.00, "Actual start 19:06 (pipeline capture clock governs)", "var(--ink)"),
        (0.42, "Final score published (outcome availability)", "var(--hist)"),
    ],
    "cutoffs": [
        ("correct", -0.25, "correct cutoff 18:45 (actual start − publication delay)"),
        ("naive", 0.00, "naive cutoff = scheduled start (trusts provider stamp)"),
    ],
}


def timeline() -> dict:
    """FIG 15 — interactive point-in-time timeline (synthetic)."""

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 860
        left, top = 16, 64
        plot_w = w - left - 16
        h = top + 150
        lo, hi = -2.4, 0.8

        def xs(v):
            return left + (v - lo) / (hi - lo) * plot_w

        p = svg_open(w, h, "Point-in-time timeline: information arrival vs eligibility",
                     "Synthetic event timeline: information arrival, publication "
                     "delay, scheduled vs actual start, decision cutoffs, and "
                     "observation eligibility before/after.")
        title = ("hours relative to actual start — synthetic scenario "
                 "(demonstration parameters)")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 18, title, size=11))
        axis_y = top + 40
        p.append(_line(left, axis_y, w - 16, axis_y, "var(--grid)", 1.5))
        for tick in range(-2, 1):
            tx = xs(tick)
            p.append(_line(tx, axis_y - 4, tx, axis_y + 4, "var(--dim2)", 1))
            p.append(_t(tx, axis_y + 18, f"{tick:+d}h", size=9, anchor="middle"))
        for cname, cv, clabel in PIT_SCENARIO["cutoffs"]:
            col = "var(--pos)" if cname == "correct" else "var(--neg)"
            dash = "" if cname == "correct" else "5 3"
            p.append(f'<g data-series="cutoff-{cname}">')
            cx = xs(cv)
            p.append(_line(cx, top, cx, axis_y + 30, col, 2, dash))
            if compact:
                mn.append(clabel)
            else:
                p.append(_t(cx + 4, top + 8, clabel, size=9, fill=col))
            p.append("</g>")
        for i, (tv, label, col) in enumerate(PIT_SCENARIO["markers"]):
            mx = xs(tv)
            y = axis_y - 26 - (i % 3) * 18
            p.append(_line(mx, y, mx, axis_y, "var(--grid)", 1, "2 2"))
            p.append(f'<circle cx="{mx:.1f}" cy="{y:.1f}" r="4" fill="{col}" '
                     f'data-tip="{esc(label)}"/>')
            p.append(_t(mx, y - 8, label.split(" (")[0][:38], size=8,
                        anchor="middle"))
        note1 = ("green dots admissible under the correct cutoff; "
                 "the in-play capture (red) is inadmissible: zero "
                 "post-cutoff observations.")
        note2 = ("historical measured costs: ±5h ambiguity swung "
                 "measurements ~11×; safe-cutoff rule costs ~40% of "
                 "first-Out observations (loss, not signal).")
        if compact:
            mn.extend([note1, note2])
        else:
            p.append(_t(12, h - 26, note1, size=10))
            p.append(_t(12, h - 10, note2, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def leakage() -> dict:
    """FIG 16 — leakage before/after (synthetic executable-demo figures)."""
    lk = {(r["analysis"], r["metric"]): r for r in ROWS["leakage.csv"]}
    metrics = [("accuracy", "accuracy"), ("brier", "Brier"), ("log_loss", "log loss")]

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 760
        left = 52
        top = 34
        plot_h = 170 if not compact else 150
        h = top + plot_h + 96
        plot_w = w - left - 20
        vmax = 1.0
        p = svg_open(w, h, "Leakage before and after: correct vs naive pipeline",
                     "Grouped bars of accuracy, Brier and log loss for the "
                     "point-in-time-correct pipeline vs the naive (leaky) one, "
                     "plus the leakage-subset accuracy inflation.")
        title = ("synthetic rerun (n = 468 outcomes) — methodology "
                 "demonstration, not historical data")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 18, title, size=11))
        base = top + plot_h
        p.append(_line(left, base, w - 20, base, "var(--grid)", 1.5))
        gw = plot_w / len(metrics)
        bw = min(gw * 0.32, 46)
        for mi, (key, label) in enumerate(metrics):
            cx = left + gw * mi + gw / 2
            for pi, (series, col) in enumerate((("correct", "var(--pos)"),
                                                ("naive", "var(--neg)"))):
                v = float(lk[(series, key)]["value"])
                bh = plot_h * v / vmax
                x = cx - bw - 3 + pi * (bw + 6)
                p.append(_rect(x, base - bh, bw, bh, col, rx=2,
                               tip=f"{series} {label}: {v}"))
                p.append(_t(x + bw / 2, base - bh - 5, f"{v:.3f}", size=9,
                            anchor="middle", fill="var(--ink)"))
            p.append(_t(cx, base + 16, label, size=10, anchor="middle"))
        sy = base + 34
        p.append(_t(left - 8, sy + 10, "leakage subset", size=10, anchor="end"))
        n_acc = float(lk[("leakage_subset_naive", "accuracy")]["value"])
        c_acc = float(lk[("leakage_subset_correct", "accuracy")]["value"])
        p.append(_rect(left, sy, plot_w * n_acc * 0.9, 12, "var(--neg)", rx=2,
                       tip=f"naive accuracy on injected post-event bait: {n_acc}"))
        p.append(_t(left + plot_w * n_acc * 0.9 + 6, sy + 11, f"{n_acc:.3f}",
                    size=10, fill="var(--ink)", weight="600"))
        p.append(_rect(left, sy + 18, plot_w * c_acc * 0.9, 12, "var(--pos)", rx=2,
                       tip=f"correct accuracy on the same bait: {c_acc}"))
        p.append(_t(left + plot_w * c_acc * 0.9 + 6, sy + 29, f"{c_acc:.3f}",
                    size=10, fill="var(--ink)", weight="600"))
        note = ("naive scores 1.000 on settled post-event bait vs "
                "0.475 point-in-time-correct: the leakage inflation, "
                "made concrete.")
        if compact:
            mn.append(note)
        else:
            p.append(_t(12, h - 24, note, size=10))
        p.append(_t(12, h - 8, "green = point-in-time correct; red = naive "
                               "(leaky).", size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def defect_bars() -> dict:
    """FIG 18 — synthetic defect-class counts + historical scale callout."""
    synth = [(r["item"], int(r["value"])) for r in ROWS["incident.csv"]
             if r["provenance"] == "SYNTHETIC" and not r["item"].startswith("__")]
    hist = {r["item"]: int(r["value"]) for r in ROWS["incident.csv"]
            if r["provenance"] == "HISTORICAL_AGGREGATE"}

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 720
        left = 150 if not compact else 110
        rh = 32
        top = 30
        h = top + len(synth) * rh + 74
        plot_w = w - left - 80
        mv = max(v for _, v in synth)
        p = svg_open(w, h, "Synthetic defect-catalog findings by class",
                     "Horizontal bars of injected defect classes caught by the "
                     "demonstration detectors; historical incident scale shown as "
                     "a separate callout lane.")
        p.append(_t(12, 18, "synthetic injected defects caught by the detectors "
                            "(negative controls)", size=11))
        for i, (label, v) in enumerate(synth):
            y = top + i * rh
            p.append(_t(left - 8, y + 14, label.replace("_", " "), size=10,
                        anchor="end"))
            bw = plot_w * v / mv
            p.append(_rect(left, y, bw, 18, "var(--synth)", rx=2,
                           tip=f"{label}: {v} findings"))
            p.append(_t(left + bw + 8, y + 14, str(v), size=11,
                        fill="var(--ink)", weight="600"))
        y = top + len(synth) * rh + 10
        p.append(_t(12, y, "historical incident scale (separate population):",
                    size=11, weight="600"))
        note_a = (f"{hist['historical_rows_corrupted']} of "
                  f"{hist['historical_rows_in_window']} season rows "
                  f"corrupted · {hist['historical_winner_flips']} "
                  "winner flips · one impossible 85–85 tie")
        note_b = ("repair changed exactly 35 rows; everything else "
                  "byte-identical; 29-check regression suite, "
                  "20 cases × 2 runs.")
        if compact:
            mn.extend([note_a, note_b])
        else:
            p.append(_t(12, y + 18, note_a, size=11))
            p.append(_t(12, y + 34, note_b, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def guard_chain() -> dict:
    """FIG 20 — bounded-collector guard chain (design pattern diagram)."""
    steps = [
        ("gates", "authorization gates"),
        ("lock", "single-writer lock"),
        ("halt", "durable halt"),
        ("expiry", "immutable expiry (fail-closed)"),
        ("free-sync", "free-sync (historical guard; omitted in reference impl)"),
        ("recovery", "crash recovery (over-charge, never under-count)"),
        ("cap", "cap-before-network (zero requests when capped)"),
    ]

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 900
        per_row = 2 if compact else 4
        bw = (w - 24 - 16 * (per_row - 1)) / per_row
        bh = 64
        rows_n = (len(steps) + per_row - 1) // per_row
        h = 40 + rows_n * (bh + 34)
        p = svg_open(w, h, "Bounded-collector guard chain",
                     "Ordered guard chain: gates, lock, halt, expiry, free-sync, "
                     "crash recovery, cap-before-network.")
        title = ("fixed guard order — a capped window makes ZERO "
                 "requests; expiry is immutable with no renewal path")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 20, title, size=11))
        for i, (sid, label) in enumerate(steps):
            r, c = divmod(i, per_row)
            x = 12 + c * (bw + 16)
            y = 34 + r * (bh + 34)
            col = "var(--hist)" if sid == "free-sync" else "var(--synth)"
            p.append(_rect(x, y, bw, bh, "var(--panel2)", rx=6))
            p.append(_rect(x, y, 4, bh, col, rx=2))
            words = label.split(" ")
            lines, cur = [], ""
            for wd in words:
                if len(cur) + len(wd) + 1 > max(8, int(bw / 6.2)):
                    lines.append(cur)
                    cur = wd
                else:
                    cur = f"{cur} {wd}".strip()
            lines.append(cur)
            for li, ln in enumerate(lines[:4]):
                p.append(_t(x + 10, y + 16 + li * 12, ln, size=9,
                            fill="var(--ink)"))
            if not compact and c < per_row - 1:
                p.append(_line(x + bw + 2, y + bh / 2, x + bw + 14, y + bh / 2,
                               "var(--dim2)", 1.5))
                p.append(f'<path d="M {x + bw + 14:.1f} {y + bh / 2 - 3:.1f} '
                         f'L {x + bw + 14:.1f} {y + bh / 2 + 3:.1f} '
                         f'L {x + bw + 18:.1f} {y + bh / 2:.1f} Z" '
                         f'fill="var(--dim2)"/>')
        for r in range(rows_n - 1):
            last_i = (r + 1) * per_row - 1
            if last_i >= len(steps):
                continue
            lr, lc = divmod(last_i, per_row)
            x_from = 12 + lc * (bw + 16) + bw / 2
            y_from = 34 + lr * (bh + 34) + bh
            x_to = 12 + bw / 2
            y_to = 34 + (r + 1) * (bh + 34)
            p.append(f'<path d="M {x_from:.1f} {y_from:.1f} '
                     f'V {y_from + 12:.1f} H {x_to:.1f} '
                     f'V {y_to - 6:.1f}" fill="none" stroke="var(--dim2)" '
                     f'stroke-width="1.5"/>')
            p.append(f'<path d="M {x_to:.1f} {y_to:.1f} L {x_to - 4:.1f} '
                     f'{y_to - 8:.1f} L {x_to + 4:.1f} {y_to - 8:.1f} Z" '
                     f'fill="var(--dim2)"/>')
        note = ("amber accent = historical guard (free-sync), "
                "omitted in the reference implementation")
        if compact:
            mn.append(note)
        else:
            p.append(_t(12, h - 8, note, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def windows_budget() -> dict:
    """FIG 21 — synthetic collector ledger demo: windows + budget."""
    wins = [r for r in ROWS["collection.csv"] if not r["window_id"].startswith("__")]
    budget = {r["outcome"].split("=")[0]: r["outcome"].split("=")[1]
              for r in ROWS["collection.csv"] if r["window_id"] == "__budget__"}
    spent = float(budget["spent"])
    remaining = float(budget["remaining"])

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 860
        left, top = 12, 40
        plot_w = w - left - 12
        h = top + 118
        sw = (plot_w - (len(wins) - 1) * 4) / len(wins)
        p = svg_open(w, h, "Synthetic collector window outcomes and budget",
                     "Twelve synthetic collection windows: nine completed (charged "
                     "3.0 credits, 36 observations each) and three honestly "
                     "recorded unavailable; budget spent 27 of 30 credits.")
        title = ("12 synthetic windows · green = done · amber = "
                 "unavailable (honest miss, never fabricated)")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 18, title, size=11))
        for i, r in enumerate(wins):
            x = left + i * (sw + 4)
            col = "var(--pos)" if r["outcome"] == "done" else "var(--hist)"
            tip = (f'{r["window_id"]}: {r["outcome"]}, attempts '
                   f'{r["attempts"]}, charged {r["charged"]}, '
                   f'observations {r["observations"]}')
            p.append(_rect(x, top, sw, 34, col, rx=3, tip=tip))
            p.append(_t(x + sw / 2, top + 46, r["window_id"].split("-")[-1],
                        size=9, anchor="middle", fill="var(--dim)"))
        by = top + 64
        total = spent + remaining
        ledger = (f"credit ledger: spent {spent:g} of {total:g} "
                  f"(remaining {remaining:g}) — restart-immune, "
                  "append-only")
        if compact:
            mn.append(ledger)
        else:
            p.append(_t(12, by - 6, ledger, size=11))
        p.append(_rect(left, by, plot_w * spent / total, 14, "var(--synth)", rx=2,
                       tip=f"spent {spent:g} credits"))
        p.append(_rect(left + plot_w * spent / total, by,
                       plot_w * remaining / total, 14, "var(--panel2)", rx=2,
                       tip=f"remaining {remaining:g} credits"))
        cap = ("cap-before-network: a capped window makes zero "
               "requests (CAPPED is a decision, not a failure); "
               "expiry fails closed with no renewal path.")
        if compact:
            mn.append(cap)
        else:
            p.append(_t(12, by + 34, cap, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


def pipeline_diagram() -> dict:
    """FIG 23 — reference data-flow diagram (design pattern)."""
    stages = [
        ("fixtures", "seeded synthetic generators (seeds.json)"),
        ("ingest", "schema validation · normalization · quarantine"),
        ("storage", "single-writer lock · audit hash chain · final-only gate"),
        ("clock / replay", "as-of joins · freshness · leakage rejection"),
        ("research", "efficiency · screening · frozen protocol"),
        ("presentation", "charts · explorer · dashboard"),
    ]

    def build(compact: bool) -> str:
        mn: list[str] = []
        w = 400 if compact else 900
        per_row = 2 if compact else 3
        bw = (w - 24 - 18 * (per_row - 1)) / per_row
        bh = 58
        rows_n = (len(stages) + per_row - 1) // per_row
        h = 34 + rows_n * (bh + 30) + 26
        p = svg_open(w, h, "Reference data-flow diagram",
                     "Pipeline: fixtures to ingest to storage to clock/replay to "
                     "research to presentation, with collector and integrity "
                     "lanes.")
        title = ("reference architecture (design pattern; reference "
                 "implementation is synthetic and offline)")
        if compact:
            mn.append(title)
        else:
            p.append(_t(12, 20, title, size=11))
        for i, (sid, label) in enumerate(stages):
            r, c = divmod(i, per_row)
            x = 12 + c * (bw + 18)
            y = 32 + r * (bh + 30)
            p.append(_rect(x, y, bw, bh, "var(--panel2)", rx=6))
            p.append(_t(x + 10, y + 18, sid, size=11, fill="var(--ink)",
                        weight="600"))
            words = label.split(" ")
            lines, cur = [], ""
            for wd in words:
                if len(cur) + len(wd) + 1 > max(10, int(bw / 6.0)):
                    lines.append(cur)
                    cur = wd
                else:
                    cur = f"{cur} {wd}".strip()
            lines.append(cur)
            for li, ln in enumerate(lines[:3]):
                p.append(_t(x + 10, y + 32 + li * 11, ln, size=8.5,
                            fill="var(--dim)"))
            if not compact and c < per_row - 1:
                p.append(_line(x + bw + 2, y + bh / 2, x + bw + 16, y + bh / 2,
                               "var(--dim2)", 1.5))
        note = ("side lanes: bounded collector (ledger · expiry · "
                "reconciliation) feeds observations; disjoint-source "
                "integrity monitor guards storage.")
        if compact:
            mn.append(note)
        else:
            p.append(_t(12, h - 18, note, size=10))
        p.append(svg_close())
        return "".join(p), " · ".join(mn)

    d_svg, _ = build(False)
    m_svg, m_note = build(True)
    return {"desktop": d_svg, "mobile": m_svg, "mobile_note": m_note or None}


# --------------------------------------------------------------------------
# Section + figure registry
# --------------------------------------------------------------------------

SECTIONS = [
    ("overview", "Research Overview"),
    ("coverage", "Dataset Coverage"),
    ("efficiency", "Market Efficiency Study"),
    ("screening", "Hypothesis Screening"),
    ("validation", "Experimental Validation"),
    ("correction", "Research Corrections"),
    ("feasibility", "Feasibility & Retirement"),
    ("correctness", "Point-in-Time Correctness"),
    ("integrity", "Data Integrity & Incidents"),
    ("collection", "Collection Engineering"),
    ("methodology", "Methodology & Limitations"),
    ("explorer", "Data Explorer"),
]

HIST_BADGE = '<span class="badge badge-hist">HISTORICAL AGGREGATE</span>'
SYNTH_BADGE = '<span class="badge badge-synth">SYNTHETIC</span>'
BOTH_BADGE = HIST_BADGE + SYNTH_BADGE


def _ov(domain: str, metric: str) -> str:
    for r in ROWS["overview.csv"]:
        if r["domain"] == domain and r["metric"] == metric:
            return r["value"]
    raise KeyError((domain, metric))


def scale_strip() -> str:
    """FIG 01 companion: scale register with distinct counting units."""
    items = [
        ("Historical NBA games", _ov("NBA research archive", "games"),
         f"games · {_ov('NBA research archive', 'seasons')} seasons "
         f"({txt('scale_nba_span')})"),
        ("Paid price observations", _ov("Paid price archive", "provider_rows"),
         f"provider rows · {num('paid_books_total'):,.0f} books · "
         f"{num('paid_seasons_total'):,.0f} seasons · moneyline"),
        ("NFL schedule records", _ov("NFL schedule records", "schedule_rows"),
         f"rows · {txt('scale_nfl_span')} · CC BY 4.0"),
        ("Screened hypotheses",
         next(r["verdict"] for r in ROWS["screening.csv"]
              if r["candidate"] == "historical_preregistered_candidates"),
         "preregistered candidates → 0 survivors"),
    ]
    out = ['<div class="kpis" role="list" aria-label="Research scale register">']
    for label, value, unit in items:
        shown = f"{int(value):,}" if str(value).isdigit() else str(value)
        out.append(
            f'<div class="kpi" role="listitem"><span class="kpi-v">{esc(shown)}</span>'
            f'<span class="kpi-l">{esc(label)}</span>'
            f'<span class="kpi-u">{esc(unit)}</span></div>')
    out.append("</div>")
    out.append('<p class="unit-note">Distinct counting units — games, provider '
               'rows and schedule rows are never summed into a single '
               'total. Every figure on this page carries a provenance class.</p>')
    return "".join(out)


def lifecycle_html() -> str:
    """FIG 17 — incident lifecycle, historical and synthetic lanes."""
    ih = {r["item"]: int(r["value"]) for r in ROWS["incident.csv"]
          if r["provenance"] == "HISTORICAL_AGGREGATE"}
    repair_syn = int(next(r["value"] for r in ROWS["incident.csv"]
                          if r["item"] == "__repair__"))
    hist = [
        ("Detect", "disjoint-source audit cross-checks stored finals against a "
         "source the ingestion path never reads"),
        ("Classify",
         f"{ih['historical_rows_corrupted']} of "
         f"{ih['historical_rows_in_window']} season rows carried live "
         f"in-progress scores; {ih['historical_winner_flips']} winner flips; "
         f"one impossible {txt('impossible_tie_score')} tie"),
        ("Contain", "affected rows quarantined and writes halted before repair"),
        ("Repair",
         f"exact-row plan: exactly {num('incident_repair_rows'):,.0f} rows "
         f"changed; everything else byte-identical; PRAGMA integrity_check ok"),
        ("Verify",
         f"root cause reproduced in isolation. Separate fact: team ratings had "
         f"been wrong for all {num('ratings_teams_wrong'):,.0f} teams during "
         f"the corruption window (mean magnitude ~{num('ratings_mean_magnitude')}); "
         f"they were rebuilt as part of the repair"),
        ("Prevent",
         f"final-only ingestion gate; hourly disjoint-source monitor; "
         f"{num('regression_checks'):,.0f}-check regression suite "
         f"({num('regression_cases'):,.0f} cases × {num('regression_runs'):,.0f} "
         f"runs, 0 fails)"),
    ]
    synth = [
        ("Inject", "injected corruption artifacts seeded into a synthetic store "
         "(impossible scores, restatement mismatches, winner flips)"),
        ("Detect", "detectors catch every injected class in the demonstration"),
        ("Contain", "quarantine + halt on the synthetic store"),
        ("Repair", f"exact-row repair plan applied ({repair_syn} rows)"),
        ("Verify", "byte identity restored; integrity_check ok; zero "
         "post-repair findings"),
        ("Prevent", "recurrence gate rejects in-progress-over-final writes"),
    ]

    def lane(title, badge, steps):
        rows = []
        for i, (step, detail) in enumerate(steps):
            rows.append(
                f'<li><span class="step-no">{i + 1}</span>'
                f'<div><strong>{esc(step)}</strong><br>{esc(detail)}</div></li>')
        return (f'<div class="lane"><h3>{esc(title)} {badge}</h3>'
                f'<ol class="steps">{"".join(rows)}</ol></div>')

    return (f'<div class="lanes">{lane("Historical incident", HIST_BADGE, hist)}'
            f'{lane("Synthetic demonstration", SYNTH_BADGE, synth)}</div>')


def ops_html() -> str:
    """FIG 22 — date-bound historical operating record."""
    cards = [
        ("Missed polls", txt("nfl_missed_polls"), "date-bound observed window"),
        ("Hard-cap breaches", txt("nfl_cap_breaches"), "date-bound observed window"),
        ("Reconciliation identity", f'{txt("nfl_recon_match")} MATCH',
         "daily summaries 2026-12-08…12-15"),
        ("By-design soft-cap alerts", txt("nfl_softcap_alerts"),
         "alert-and-proceed"),
        ("Production observations", f'{num("nfl_prod_obs"):,.0f}',
         f'{num("nfl_prod_games"):,.0f} games × {num("nfl_prod_books"):,.0f} books '
         f'× {num("nfl_prod_markets"):,.0f} markets · '
         f'{num("nfl_prod_close_covered"):,.0f} close-covered · '
         f'{num("nfl_prod_captures"):,.0f} captures'),
        ("Pilot population (separate)", f'{num("nfl_pilot_obs"):,.0f}',
         "never summed with production"),
        ("Authorization (design parameter)", f'{num("auth_credits"):,.0f} credits',
         f'{num("nfl_window_authorized_days"):,.0f}-day immutable expiry, no renewal'),
        ("Planned coverage (design parameter)", f'~{num("cs6_plan_polls"):,.0f} polls',
         f'~{num("cs6_plan_credits"):,.0f} credits estimated for the full window'),
    ]
    out = ['<div class="cards">']
    for label, value, note in cards:
        out.append(f'<div class="card"><h3>{esc(label)}</h3>'
                   f'<p class="verdict">{esc(value)}</p>'
                   f'<p class="detail">{esc(note)}</p></div>')
    out.append("</div>")
    done = num("nfl_polls_done")
    planned = num("nfl_polls_planned")
    total = done + planned
    days_obs = num("nfl_window_observed_days")
    days_auth = num("nfl_window_authorized_days")
    out.append(
        f'<div class="progress-wrap">'
        f'<p class="progress-label">Polls at the 2026-12-15 evidence cut: '
        f'{done:,.0f} completed of {total:,.0f} scheduled '
        f'({planned:,.0f} still future — the full window was NOT completed).</p>'
        f'<div class="progress" role="img" aria-label="{done:,.0f} of {total:,.0f} '
        f'polls completed at the evidence cut">'
        f'<span class="progress-done" style="width:{100 * done / total:.2f}%"></span>'
        f'<span class="progress-todo" style="width:{100 * planned / total:.2f}%"></span>'
        f'</div>'
        f'<p class="progress-label">Authorized window: ~{days_obs:,.0f} of '
        f'{days_auth:,.0f} days observed at the cut (approximate at the cut; '
        f'the remaining '
        f'{days_auth - days_obs:,.0f} days were future and were not operated).</p>'
        f'<div class="progress" role="img" aria-label="~{days_obs:,.0f} of '
        f'{days_auth:,.0f} authorized days observed (approximate)">'
        f'<span class="progress-done" style="width:{100 * days_obs / days_auth:.2f}%"></span>'
        f'<span class="progress-todo hatched" style="width:'
        f'{100 * (days_auth - days_obs) / days_auth:.2f}%"></span>'
        f'</div>'
        f'<p class="progress-label">Quantity note: the schedule roster at the '
        f'cut ({done:,.0f} completed + {planned:,.0f} still future = '
        f'{total:,.0f}) differs from the strategy-B plan estimate '
        f'(~{num("cs6_plan_polls"):,.0f} polls): an estimate versus a '
        f'scheduled roster are different quantities. The divergence is '
        f'disclosed here; the source record does not reconcile it.</p>'
        f'</div>')
    out.append('<p class="unit-note">NFL has ZERO research findings — this is '
               'infrastructure-and-governance evidence only. Crash-recovery '
               'ladder verified hermetically, never by a production incident '
               '(disclosed caveat). Also disclosed: no live reboot drill was '
               'performed, and no production-era independent verify re-run '
               'exists.</p>')
    return "".join(out)


def governance_html() -> str:
    """FIG 19 — independent validation & reconciliation cards."""
    cards = [
        ("Dual-arm validation battery",
         f'{txt("nfl_validation_records")} PASS of '
         f'{txt("nfl_validation_comparisons")} comparisons',
         f'{txt("nfl_validation_games")} games · {txt("nfl_validation_comparisons")} '
         "comparisons · independent audit procedures"),
        ("Price-provenance mixture test",
         f'{txt("nfl_prov_single_side_matches")}/15 single-side · '
         f'{txt("nfl_prov_full_pairs")}/15 full pairs',
         f'median nearest-book difference {txt("nfl_prov_median_diff")} ML points '
         "→ odds columns are an undocumented mixture; no single-book "
         "provenance claim is made"),
        ("Pull-log reconciliation",
         f'{num("pulllog_claimed_rows"):,.0f} claimed vs '
         f'{num("pulllog_stored_rows"):,.0f} stored',
         f'Δ {num("pulllog_delta_rows"):,.0f} rows = primary-key-collision '
         "suppressions, accounted exactly"),
        ("Descriptive baselines (NOT findings)",
         f'+{txt("nfl_baseline_ml_gap")} pp ML gap · '
         f'+{txt("nfl_baseline_spread_cover")} pp spread home-cover',
         f'CIs [{txt("nfl_baseline_ml_gap_ci_lo")}, '
         f'{txt("nfl_baseline_ml_gap_ci_hi")}] and '
         f'[{txt("nfl_baseline_spread_ci_lo")}, '
         f'{txt("nfl_baseline_spread_ci_hi")}]; labeled descriptive — the NFL '
         "environment has zero research findings"),
    ]
    out = ['<div class="cards">']
    for label, value, note in cards:
        out.append(f'<div class="card"><h3>{esc(label)}</h3>'
                   f'<p class="verdict">{esc(value)}</p>'
                   f'<p class="detail">{esc(note)}</p></div>')
    out.append("</div>")
    return "".join(out)


def timeline_table() -> str:
    rows = []
    for tv, label, _col in PIT_SCENARIO["markers"]:
        rows.append((f"{tv:+.2f}", label))
    for cname, cv, clabel in PIT_SCENARIO["cutoffs"]:
        rows.append((f"{cv:+.2f}", f"cutoff ({cname}): {clabel}"))
    body = "".join(f"<tr><td>{esc(a)}</td><td>{esc(b)}</td></tr>" for a, b in rows)
    return ('<table class="fig-table"><caption>Point-in-time scenario '
            '(synthetic demonstration parameters; hours relative to actual '
            'start)</caption><thead><tr><th scope="col">Offset (h)</th>'
            '<th scope="col">Event</th></tr></thead><tbody>' + body +
            "</tbody></table>")


def _ret(study: str, metric: str) -> float:
    for r in ROWS["retirement.csv"]:
        if r["study"] == study and r["metric"] == metric:
            return float(r["value"])
    raise KeyError((study, metric))


def _lk(analysis: str, metric: str) -> float:
    for r in ROWS["leakage.csv"]:
        if r["analysis"] == analysis and r["metric"] == metric:
            return float(r["value"])
    raise KeyError((analysis, metric))


def _coll_spent() -> float:
    for r in ROWS["collection.csv"]:
        if r["window_id"] == "__budget__" and r["outcome"].startswith("spent="):
            return float(r["outcome"].split("=")[1])
    raise KeyError("budget spent")


def _coll_total() -> float:
    spent = remaining = 0.0
    for r in ROWS["collection.csv"]:
        if r["window_id"] == "__budget__":
            k, v = r["outcome"].split("=")
            if k == "spent":
                spent = float(v)
            elif k == "remaining":
                remaining = float(v)
    return spent + remaining


def _kind_count(kind: str) -> int:
    return sum(1 for r in ROWS["screening.csv"]
               if r["provenance"] == "SYNTHETIC" and r["kind"] == kind)


def _screen_hist_n() -> str:
    for r in ROWS["screening.csv"]:
        if r["candidate"] == "historical_preregistered_candidates":
            return r["verdict"]
    raise KeyError("screening history")


FIGS = [
    dict(num="01", sec="overview", title="Historical verdict register",
         badges=HIST_BADGE, chart=verdict_tally,
         caption="The 92-cell efficiency-study verdict distribution: zero "
                 "credible positive edges under pre-set decision bars. This is "
                 "the flagship result — an honest negative, preserved as the "
                 "deliverable.",
         meth=f"Pre-set bars: CREDIBLE+ requires n≥30 ∧ CI lower bound > 0; "
              f"game-level bootstrap ({num('bootstrap_resamples'):,.0f} "
              f"resamples, seed {num('bootstrap_seed'):,.0f}). 0 credible+ is "
              f"NOT proof of efficiency: per-cell power is bounded, the close "
              f"proxy is not a true close, and no formal multiplicity control "
              f"was applied (~{num('expected_fp_cells')} expected FP, "
              f"one-sided reading). Cells are NOT independent: within a "
              f"season the books share game outcomes, so the 60 covered cells "
              f"behave like ~4 season-level outcome streams and false "
              f"positives would arrive in season-level clusters. The 3 "
              f"CREDIBLE− verdicts rest on LOSO sign-stability robustness "
              f"checks, not FDR control. See methodology §2–§3.",
         sources=[("verdict_tally.csv", lambda r: r["study"] == "historical_92cell")],
         csv="verdict_tally.csv"),
    dict(num="02", sec="overview", title="Decision register",
         badges=HIST_BADGE, chart=None, body=decision_cards,
         caption="Five research decisions, each by a pre-registered discipline: "
                 "efficiency null, screening null, placebo FAIL, retirement, "
                 "frozen-protocol INCONCLUSIVE.",
         meth="Retirement discipline: hypotheses are not retested after a "
              "frozen verdict; retired candidates stay in the registry with "
              "their reason.",
         sources=[("retirement.csv", None),
                  ("verdict_tally.csv", lambda r: r["study"] == "historical_92cell"),
                  ("screening.csv", lambda r: r["provenance"] == "HISTORICAL_AGGREGATE")],
         csv="retirement.csv"),
    dict(num="03", sec="coverage", title="Bookmaker coverage per season",
         badges=HIST_BADGE, chart=coverage_bars,
         caption="Distinct books per season in the paid price archive. Coverage "
                 "is not eligibility: 32 of 92 grid cells were no-bets because "
                 "the book did not operate that season.",
         meth="Re-derived from the retained coverage matrix (register CLM-A04). "
              "No annual distribution is manufactured from totals anywhere on "
              "this page.",
         sources=[("research-figures.csv", lambda r: r["metric"].startswith("books_season"))],
         csv="research-figures.csv"),
    dict(num="04", sec="coverage", title="Odds-aligned game universe",
         badges=HIST_BADGE, chart=aligned_bars,
         caption=(f"The efficiency study's evaluation population: "
                  f"{num('aligned_games_total'):,.0f} odds-aligned games "
                  f"(moneyline only), per season."),
         meth="Register CLM-A05. Aligned ≠ evaluated-with-edge; the grid "
              "accounting (92 = 60 + 32) is separate from this game population.",
         sources=[("research-figures.csv", lambda r: r["metric"].startswith(("aligned_games", "odds_aligned_games")))],
         csv="research-figures.csv"),
    dict(num="05", sec="coverage", title="Scale register",
         badges=HIST_BADGE, chart=None, body=None, special="scale_table",
         caption="Historical scale with counting units kept distinct.",
         meth="Owner-cleared aggregates (register CLM-A01…A05, E01). Changing "
              "production statistics are date-bound.",
         sources=[("overview.csv", lambda r: r["provenance"] == "HISTORICAL_AGGREGATE")],
         csv="overview.csv"),
    dict(num="06", sec="efficiency", title="Synthetic rerun interval plot",
         badges=SYNTH_BADGE, chart=forest_plot,
         caption="The rerunnable demonstration of the decision-bar pattern on a "
                 "synthetic market (6 books × 4 seasons). Synthetic baseline is "
                 "a true null by construction.",
         meth="Game-level bootstrap, seeded and documented; pre-set verdict "
              "bars; planted-edge sensitivity control proves perturbation "
              "response. See methodology §3, §6.",
         sources=[("efficiency.csv", None)], csv="efficiency.csv"),
    dict(num="07", sec="efficiency", title="Pooled CLV range vs vig",
         badges=HIST_BADGE, chart=clv_range,
         caption="Pooled per-book closing-line value stays below the vig "
                 f"reference across all {num('paid_books_total'):,.0f} books — "
                 "published as an unnamed aggregate range (no book attribution).",
         meth="Register CLM-B04. Book-level financials are excluded (owner "
              "decision D-4). Close proxy, not a true closing line.",
         sources=[("research-figures.csv", lambda r: r["metric"].startswith(("pooled_clv", "vig_")))],
         csv="research-figures.csv"),
    dict(num="08", sec="screening", title="Screening attrition (160 → 0)",
         badges=HIST_BADGE, chart=funnel,
         caption=(f"{_screen_hist_n()} preregistered interaction candidates by "
                  f"family, then by registry outcome. Zero survivors; every "
                  f"failure row preserved."),
         meth="Corrected family counts (2 context columns, not 10) re-derived "
              "from the retained registry; BH-FDR q≤0.10; planted-leakage "
              "sensitivity floor ≳1e-3 nats/game proves the harness sees "
              "signal.",
         sources=[("research-figures.csv", lambda r: r["metric"].startswith(("family_", "outcome_")))],
         csv="research-figures.csv"),
    dict(num="09", sec="screening", title="Synthetic screening registry",
         badges=SYNTH_BADGE, chart=scatter,
         caption="The two-screen design in the rerunnable demo: a knowability "
                 "screen runs first, then statistics. The leakage probe is "
                 "strongly significant yet excluded by provenance.",
         meth=(f"{_kind_count('noise')} noise candidates fail multiplicity; "
               f"{_kind_count('signal')} planted signal passes; "
               f"{_kind_count('leakage_probe')} leakage probe is strongly "
               f"significant yet excluded by knowability — significance alone "
               f"is not sufficient."),
         sources=[("screening.csv", lambda r: r["provenance"] == "SYNTHETIC")],
         csv="screening.csv"),
    dict(num="10", sec="validation", title="Placebo-controlled feasibility",
         badges=HIST_BADGE, chart=threshold_pp1,
         caption=(f"PP1 EXP-1 (player-prop feasibility study 1). Units: pts = "
                  f"points of effect per exposed observation. The placebo arm "
                  f"(+{_ret('PP1_placebo_feasibility', 'placebo_effect'):.3f} "
                  f"pts) met-or-exceeded the primary "
                  f"(+{_ret('PP1_placebo_feasibility', 'primary_effect'):.3f} "
                  f"pts) everywhere across "
                  f"{_ret('PP1_placebo_feasibility', 'exposed_observations'):,.0f} "
                  f"exposed observations "
                  f"({_ret('PP1_placebo_feasibility', 'evaluation_seasons'):.0f} "
                  f"seasons), and the primary never reached the pre-set floor "
                  f"({_ret('PP1_placebo_feasibility', 'decision_floor'):.3f} "
                  f"pts) → generic absence noise → FAIL: no acquisition "
                  f"(acquisition = buying the additional data needed to run "
                  f"the study)."),
         meth="Placebo control runs the same preregistered analysis against an "
              "arm where the effect cannot exist; trust the primary only if it "
              "exceeds the placebo. No CIs are published for these figures and "
              "none are drawn. Methodology §10.",
         sources=[("retirement.csv", lambda r: r["study"] == "PP1_placebo_feasibility")],
         csv="retirement.csv"),
    dict(num="11", sec="correction",
         title="Self-correction (synthetic demonstration)",
         badges=SYNTH_BADGE, chart=m20_diverging,
         caption=("The historical M20 self-correction arc, replayed as a "
                  "clearly labeled SYNTHETIC demonstration: a row-order "
                  "defect manufactured a plausible association; disjoint "
                  "audit re-derivations corrected it and archived the "
                  "pre-fix artifact. The historical measurements are "
                  "excluded from the public candidate under the "
                  "commercial-rights posture (register CLM-C02/C03/C04: "
                  "owner or legal review required); the methodology lesson "
                  "is preserved here and in CS-2."),
         meth=("Synthetic demonstration constants; not historical "
               "measurements. Lesson: preregistered gates, disjoint "
               "independent re-derivation, and archived pre-fix artifacts "
               "catch defect-manufactured discoveries. Audits in the "
               "historical program were agent-disjoint, not "
               "human-independent (disclosed)."),
         sources=[], csv=None),
    dict(num="12", sec="correction",
         title="Interval-reading discipline (synthetic demonstration)",
         badges=SYNTH_BADGE, chart=m20_forest,
         caption=("Clearly labeled SYNTHETIC demonstration of "
                  "interval-reading discipline: registered intervals only, "
                  "zero-straddling readings, point-only markers where no "
                  "interval exists. The historical M20 measurements are "
                  "excluded from the public candidate (commercial-rights "
                  "posture); the discipline lesson is preserved here."),
         meth=("Synthetic demonstration constants; not historical "
               "measurements. Each row is a distinct contrast; no "
               "cross-row arithmetic; no interval is invented for "
               "point-only markers."),
         sources=[], csv=None),
    dict(num="13", sec="feasibility", title="Crossbook retirement attrition",
         badges=HIST_BADGE, chart=attrition,
         caption="A tempting question, retired: arbitrage attrited 1,299→108 "
                 "instances (924→84 events); median surviving edge 1.0% "
                 "(sub-vig); overround never negative → RETIRE.",
         meth="Instances and events are separate populations, never summed or "
              "interchanged. Artifact classes uncovered during attrition were "
              "folded into the integrity catalog. Register CLM-C07.",
         sources=[("retirement.csv", lambda r: r["study"] == "crossbook_retirement")],
         csv="retirement.csv"),
    dict(num="14", sec="feasibility", title="Decision register: stopped & why",
         badges=HIST_BADGE, chart=None, body=None, special="decision_table",
         caption="Rejection, retirement, incompleteness and inconclusive are "
                 "different dispositions — rendered as different cards.",
         meth="NFL key-number prereg was rejected by mandatory advisor "
              "challenge because its floor was structurally unpassable.",
         sources=[("retirement.csv", lambda r: r["metric"] == "decision"),
                  ("research-figures.csv",
                   lambda r: r["metric"].startswith(("key_number",)))],
         csv="retirement.csv"),
    dict(num="15", sec="correctness", title="Point-in-time timeline",
         badges=SYNTH_BADGE, chart=timeline,
         caption="How incorrect time handling changes an analysis: information "
                 "arrival, publication delay, scheduled vs actual start, and "
                 "which observations are admissible at each cutoff. Toggle the "
                 "cutoffs below the chart.",
         meth="Capture-clock-only freshness; provider stamps recorded verbatim, "
              "never gating; +5h safe cutoff for timezone-ambiguous stamps. "
              "Historical measured costs: ±5h ambiguity swung measurements ~11×; "
              "safe-cutoff rule costs ~40% of first-Out observations (loss, not "
              "signal destruction).",
         sources=[], csv=None, table=timeline_table),
    dict(num="16", sec="correctness", title="Leakage before / after",
         badges=SYNTH_BADGE, chart=leakage,
         caption=(f"The executable leakage demo: naive scoring on injected "
                  f"settled post-event bait reaches {_lk('leakage_subset_naive', 'accuracy'):.3f} "
                  f"accuracy vs {_lk('leakage_subset_correct', 'accuracy'):.3f} for the "
                  f"point-in-time-correct pipeline — the leakage inflation, "
                  f"made concrete."),
         meth=(f"Synthetic rerun of the methodology "
               f"(n = {_lk('correct', 'n'):,.0f} outcomes), not historical "
               f"data. Strict mode raises LeakageError on future data; "
               f"outcomes are admissible only at/after availability time."),
         sources=[("leakage.csv", None)], csv="leakage.csv"),
    dict(num="17", sec="integrity", title="Incident lifecycle",
         badges=BOTH_BADGE, chart=None, body=lifecycle_html,
         caption="Full incident lifecycle with the incident register, "
                 "historical lane and synthetic demonstration lane kept "
                 "separate.",
         meth="Detect with a source independent of the writer; reproduce root "
              "cause in isolation; contain before cure; exact-row repair with "
              "byte-identity verification; ship a permanent control.",
         sources=[("incident.csv", None)], csv="incident.csv"),
    dict(num="18", sec="integrity", title="Defect-catalog findings",
         badges=BOTH_BADGE, chart=defect_bars,
         caption="Synthetic injected defect classes caught by the detectors "
                 "(negative controls); the historical incident scale is a "
                 "separate population, rendered as a text callout and never "
                 "plotted on the same axis.",
         meth="The fixture defect catalog defines 13 classes, each pinned by a "
              "per-class negative control (fixtures/artifacts.py; "
              "tests/test_artifacts.py); the incident demonstration injects "
              "the corruption classes — 3 detection classes are charted here, "
              "not all 13. Historical scale: 35 of 311 rows, 5 winner flips, "
              "one impossible tie (register CLM-D01/D05).",
         sources=[("incident.csv", None)], csv="incident.csv"),
    dict(num="19", sec="integrity", title="Independent validation & reconciliation",
         badges=HIST_BADGE, chart=None, body=governance_html,
         caption="External data was validated before being trusted: dual-arm "
                 "battery, price-provenance mixture test, pull-log "
                 "reconciliation, descriptive baselines.",
         meth="Descriptive baselines are NOT research findings; the NFL "
              "environment has zero research findings. No external dataset is "
              "redistributed here.",
         sources=[("research-figures.csv", lambda r: r["metric"].startswith(("dual_arm", "single_side", "full_pair", "median_nearest", "pull_log", "reconciliation_delta", "descriptive")))],
         csv="research-figures.csv"),
    dict(num="20", sec="collection", title="Bounded-collector guard chain",
         badges=HIST_BADGE, chart=guard_chain,
         caption="Fixed guard order that makes overspend structurally "
                 "impossible: gates → lock → halt → expiry → free-sync → crash "
                 "recovery → cap-before-network.",
         meth="Design pattern (register CLM-F01). The reference implementation "
              "omits the historical free-sync step — disclosed. Crash-recovery "
              "ladder verified hermetically, never by a production incident "
              "(CLM-F02 caveat).",
         sources=[], csv=None),
    dict(num="21", sec="collection", title="Synthetic collector ledger demo",
         badges=SYNTH_BADGE, chart=windows_budget,
         caption=(f"Ledger budgets, honest misses and hard expiry in the "
                  f"offline reference implementation: "
                  f"{sum(1 for r in ROWS['collection.csv'] if r['outcome'] == 'done')} "
                  f"done windows, "
                  f"{sum(1 for r in ROWS['collection.csv'] if r['outcome'] == 'unavailable')} "
                  f"honestly unavailable, "
                  f"{_coll_spent():g} of {_coll_total():g} credits spent."),
         meth="Cap-before-network (zero requests when capped); immutable "
              "fail-closed expiry with no renewal; over-charge-never-under-count "
              "recovery; append-only restart-immune ledger.",
         sources=[("collection.csv", None)], csv="collection.csv"),
    dict(num="22", sec="collection", title="Historical operating record",
         badges=HIST_BADGE, chart=None, body=ops_html,
         caption="Date-bound operational evidence at the 2026-12-15 cut: "
                 "planned vs observed durations kept distinct; zero-incident "
                 "figures; production scale; pilot population separate.",
         meth="Design parameters (1,000-credit authorization, 30-day immutable "
              "expiry) are not account balances; live burn figures are excluded "
              "(D-4). The full 30-day window was NOT completed by the evidence "
              "date.",
         sources=[("research-figures.csv", lambda r: r["metric"].startswith(("polls_", "production_", "pilot_", "authorized_", "observed_", "daily_", "soft_", "missed_", "hard_", "authorization_", "planned_", "close_covered_games", "raw_captures")))],
         csv="research-figures.csv"),
    dict(num="23", sec="methodology", title="Reference data flow",
         badges=SYNTH_BADGE, chart=pipeline_diagram,
         caption="How the components fit together: seeded fixtures → ingest → "
                 "storage → clock/replay → research → presentation, with "
                 "collector and integrity side lanes.",
         meth="Design pattern; the reference implementation is synthetic and "
              "offline (CPU-only, no credentials, no network at test time).",
         sources=[], csv=None),
    dict(num="24", sec="explorer", title="Data explorer",
         badges=BOTH_BADGE, chart=None, body=None, special="explorer",
         caption="Search, sort and filter the underlying public datasets; "
                 "human-readable field names with machine-readable exports.",
         meth="Every row carries its provenance class. CSV exports round-trip "
              "an independent parser (quality gate).",
         sources=[], csv=None),
]


def _src_table(sources) -> str:
    """Underlying numeric table(s) for a figure (accessibility + fidelity)."""
    if not sources:
        return ""
    parts = []
    for csv_name, pred in sources:
        rows = [r for r in ROWS[csv_name] if (pred(r) if pred else True)]
        if not rows:
            continue
        cols = list(rows[0].keys())
        head = "".join(f'<th scope="col">{esc(c)}</th>' for c in cols)
        body = "".join(
            "<tr>" + "".join(f"<td>{esc(r[c])}</td>" for c in cols) + "</tr>"
            for r in rows)
        parts.append(
            f'<details class="src"><summary>Underlying data — {esc(csv_name)} '
            f'({len(rows)} rows)</summary><div class="src-scroll">'
            f'<table class="fig-table"><caption>Source rows — '
            f'{esc(csv_name)}</caption><thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div></details>')
    return "".join(parts)


def _special_body(kind: str) -> str:
    if kind == "scale_table":
        rows = [r for r in ROWS["overview.csv"]
                if r["provenance"] == "HISTORICAL_AGGREGATE"]
        body = "".join(
            "<tr>" + "".join(f"<td>{esc(r[c])}</td>" for c in
                             ("domain", "metric", "value", "unit")) + "</tr>"
            for r in rows)
        return ('<table class="fig-table"><caption>Historical scale register '
                '(distinct counting units)</caption><thead><tr>'
                '<th scope="col">Domain</th><th scope="col">Metric</th>'
                '<th scope="col">Value</th><th scope="col">Unit</th></tr>'
                f'</thead><tbody>{body}</tbody></table>')
    if kind == "decision_table":
        ret = {(r["study"], r["metric"]): r for r in ROWS["retirement.csv"]}
        dec = [
            ("M18/M18-F feasibility gating", "NOT_JUSTIFIED",
             "oracle ceiling below the pre-set floor (value withheld — "
             "excluded under commercial-rights posture)",
             "feasibility gate: ceiling cannot clear the bar → experiment "
             "not run"),
            ("PP1 placebo feasibility", "FAIL — no acquisition",
             f'primary {ret[("PP1_placebo_feasibility", "primary_effect")]["value"]} vs placebo '
             f'{ret[("PP1_placebo_feasibility", "placebo_effect")]["value"]} pts vs floor '
             f'{ret[("PP1_placebo_feasibility", "decision_floor")]["value"]} pts',
             "placebo met-or-exceeded primary everywhere"),
            ("Crossbook arbitrage", "RETIRE",
             f'{ret[("crossbook_retirement", "arb_instances_T0")]["value"]}→'
             f'{ret[("crossbook_retirement", "arb_instances_T3f")]["value"]} instances; median edge '
             f'{ret[("crossbook_retirement", "median_edge")]["value"]}%',
             "attrition below vig; overround never negative"),
            ("ST/E1 frozen protocol", "INCONCLUSIVE",
             f'4 LOSO hypotheses ≤{num("e1_max_effect")} nats vs {num("e1_floor")} floor',
             "verdict assigned by pre-set protocol logic"),
            ("NFL key-number prereg", "REJECTED by advisor challenge",
             f'floor needs ~{num("nfl_keynum_games_needed"):,.0f} games '
             f'(≈{num("nfl_keynum_seasons_equiv"):,.0f} seasons)',
             "structurally unpassable floor; prereg process worked"),
        ]
        out = ['<div class="cards">']
        for title, verdict, figure, why in dec:
            out.append(f'<div class="card decision"><h3>{esc(title)}</h3>'
                       f'<p class="verdict">{esc(verdict)}</p>'
                       f'<p class="detail">{esc(figure)} — {esc(why)}</p></div>')
        out.append("</div>")
        return "".join(out)
    if kind == "explorer":
        return explorer_html()
    return ""


VERDICT_GLOSS = {
    "CREDIBLE+": "cleared the pre-set bar (n>=30 and CI lower bound > 0)",
    "CREDIBLE-": "robust negative edge; adverse-selection pattern",
    "WEAK+": "statistically weak positive; bar not cleared",
    "WEAK-": "statistically weak negative; bar not cleared",
    "INCONCLUSIVE": "insufficient evidence either way",
    "NO_BETS": "bookmaker absent that season; cell never evaluated",
}
RET_GLOSS = {
    "primary_effect": "points per exposed observation",
    "placebo_effect": "points per exposed observation (placebo arm)",
    "decision_floor": "pre-set floor in points",
    "exposed_observations": "observations exposed to the study",
    "evaluation_seasons": "seasons evaluated",
    "decision": "verdict",
    "arb_instances_T0": "arbitrage instances at T0",
    "arb_instances_T3f": "arbitrage instances at T3f",
    "events_T0": "distinct events at T0",
    "events_T3f": "distinct events at T3f",
    "median_edge": "median surviving edge, percent",
}
INC_UNIT = {
    "historical_rows_corrupted": "rows",
    "historical_rows_in_window": "rows",
    "historical_winner_flips": "flips",
    "__repair__": "rows",
    "__byte_identity_restored__": "flag",
}


def fig_export_payload(f: dict) -> dict:
    """Figure-specific export: exactly the rows the figure represents.

    Tidy schema carrying provenance, units, identifiers and interpretation,
    so a download states its own dimension/meaning instead of dragging in an
    unrelated dataset population. The same row-selection predicates feed the
    figure's underlying table (F-3).
    """
    cols = ["dataset", "identifier", "metric", "value", "unit",
            "provenance", "interpretation", "claim_id"]
    rows = []
    for csv_name, pred in f.get("sources") or []:
        for r in ROWS[csv_name]:
            if pred and not pred(r):
                continue
            if csv_name == "research-figures.csv":
                rows.append([csv_name, r["figure_id"], r["metric"], r["value"],
                             r["unit"], r["provenance"], r["note"],
                             r["claim_id"]])
            elif csv_name == "verdict_tally.csv":
                rows.append([csv_name, f'{r["study"]}:{r["verdict"]}',
                             "verdict_count", r["count"], "cells",
                             r["provenance"],
                             VERDICT_GLOSS.get(r["verdict"], ""), ""])
            elif csv_name == "retirement.csv":
                rows.append([csv_name, f'{r["study"]}:{r["metric"]}',
                             r["metric"], r["value"], r["unit"],
                             r["provenance"],
                             RET_GLOSS.get(r["metric"], ""), ""])
            elif csv_name == "screening.csv":
                if r["provenance"] == "HISTORICAL_AGGREGATE":
                    rows.append([csv_name, r["candidate"], "registry_count",
                                 r["verdict"], "candidates", r["provenance"],
                                 "historical register count", ""])
                else:
                    rows.append([csv_name, r["candidate"], r["kind"],
                                 r["effect"], "nats", r["provenance"],
                                 f'p={r["p_value"]}, q={r["q_value"]}, '
                                 f'{r["verdict"]}', ""])
            elif csv_name == "efficiency.csv":
                rows.append([csv_name, r["cell"], "effect_with_ci",
                             r["effect"], "ROI points", r["provenance"],
                             f'CI [{r["ci_lo"]}, {r["ci_hi"]}], '
                             f'{r["verdict"]}', ""])
            elif csv_name == "leakage.csv":
                unit = ("outcomes (count)" if r["metric"] == "n"
                        else "dimensionless")
                rows.append([csv_name, f'{r["analysis"]}:{r["metric"]}',
                             r["metric"], r["value"], unit,
                             r["provenance"], r["analysis"], ""])
            elif csv_name == "collection.csv":
                if r["window_id"].startswith("__"):
                    k, v = r["outcome"].split("=")
                    rows.append([csv_name, "__budget__", k, v, "credits",
                                 r["provenance"], "credit ledger total", ""])
                else:
                    rows.append([csv_name, r["window_id"], "credits_charged",
                                 r["charged"], "credits", r["provenance"],
                                 f'{r["outcome"]}; attempts {r["attempts"]}; '
                                 f'observations {r["observations"]}', ""])
            elif csv_name == "incident.csv":
                rows.append([csv_name, r["item"], r["item"], r["value"],
                             INC_UNIT.get(r["item"], "findings"),
                             r["provenance"], r["severity"], ""])
            elif csv_name == "overview.csv":
                rows.append([csv_name, f'{r["domain"]}:{r["metric"]}',
                             r["metric"], r["value"], r["unit"],
                             r["provenance"], r["unit"], ""])
            else:
                raise SystemExit(
                    f"unmapped dataset for figure export: {csv_name}")
    return {"columns": cols, "rows": rows}


def figure_html(f: dict) -> str:
    fid = f"fig-{f['num']}"
    actions = [
        f'<button type="button" data-expand="{fid}" '
        f'aria-label="Expand figure {f["num"]}">Expand</button>',
        f'<button type="button" data-copy="#{fid}" '
        f'aria-label="Copy link to figure {f["num"]}">Copy link</button>',
    ]
    if f.get("csv"):
        actions.append(f'<button type="button" '
                       f'data-figexport="fig-{f["num"]}" '
                       f'aria-label="Export figure {f["num"]} represented '
                       f'data as CSV">CSV</button>')
    if f.get("chart"):
        actions.append(f'<button type="button" data-svg="{fid}" '
                       f'aria-label="Download figure {f["num"]} as SVG">'
                       f'SVG</button>')
        actions.append(f'<button type="button" data-png="{fid}" '
                       f'aria-label="Download figure {f["num"]} as PNG">'
                       f'PNG</button>')
    body = ""
    if f.get("chart"):
        ch = f["chart"]()
        body = (f'<div class="chart-desktop">{ch["desktop"]}</div>'
                f'<div class="chart-mobile">{ch["mobile"]}</div>')
        if ch.get("mobile_note"):
            body += f'<p class="fig-note-m">{esc(ch["mobile_note"])}</p>'
    elif f.get("body"):
        body = f["body"]()
    elif f.get("special"):
        body = _special_body(f["special"])
    table = f.get("table", lambda: _src_table(f.get("sources") or []))()
    if table:
        table = '<div class="src-scroll">' + table + "</div>"
    legend = ""
    if f["num"] == "09":
        legend = ('<div class="legend"><span class="legend-label">Series:</span>'
                  '<button type="button" data-legend="fig-09" data-series="noise">noise</button>'
                  '<button type="button" data-legend="fig-09" data-series="signal">signal</button>'
                  '<button type="button" data-legend="fig-09" data-series="leakage_probe">leakage probe</button>'
                  '<button type="button" data-legend-reset="fig-09">Reset</button></div>')
    if f["num"] == "15":
        legend = ('<div class="legend"><span class="legend-label">Cutoff:</span>'
                  '<button type="button" data-legend="fig-15" data-series="cutoff-correct">correct</button>'
                  '<button type="button" data-legend="fig-15" data-series="cutoff-naive">naive</button>'
                  '<button type="button" data-legend-reset="fig-15">Reset</button></div>')
    return (
        f'<figure class="fig" id="{fid}" aria-labelledby="{fid}-cap">'
        f'<div class="fig-head"><span class="fig-no">FIG {f["num"]}</span>'
        f'{f["badges"]}<span class="fig-actions">{"".join(actions)}</span></div>'
        f'<div class="fig-body">{body}</div>'
        f'{legend}'
        f'<figcaption id="{fid}-cap"><strong>{esc(f["title"])}.</strong> '
        f'{esc(f["caption"])}'
        f'<details class="meth"><summary>Methodology &amp; limitations</summary>'
        f'<p>{esc(f["meth"])}</p></details>'
        f'{table}</figcaption></figure>')


def explorer_html() -> str:
    """FIG 24 — embedded searchable/sortable dataset explorer."""
    labels = {
        "collection.csv": "Collection windows (synthetic)",
        "efficiency.csv": "Efficiency cells (synthetic)",
        "frozen.csv": "Frozen-protocol hypotheses (synthetic)",
        "incident.csv": "Incident findings (mixed)",
        "leakage.csv": "Leakage demo metrics (synthetic)",
        "manifest.csv": "Dataset manifest",
        "overview.csv": "Scale register (mixed)",
        "research-figures.csv": "Curated figure register (historical)",
        "retirement.csv": "Negative-result studies (historical)",
        "screening.csv": "Screening registry (mixed)",
        "verdict_tally.csv": "Verdict tallies (mixed)",
    }
    out = [f'<div class="explorer-controls">'
           f'<label for="dash-search">Search all datasets</label>'
           f'<input id="dash-search" type="search" placeholder="filter rows…">'
           f'<label for="dash-prov">Provenance</label>'
           f'<select id="dash-prov"><option value="">all</option>'
           f'<option value="HISTORICAL_AGGREGATE">HISTORICAL_AGGREGATE</option>'
           f'<option value="SYNTHETIC">SYNTHETIC</option></select>'
           f'<button type="button" id="dash-reset">Reset filters</button>'
           f'</div>']
    for name in CSV_NAMES:
        if name == "manifest.csv":
            continue
        rows = ROWS[name]
        cols = list(rows[0].keys()) if rows else []
        head = "".join(f'<th scope="col"><button type="button" '
                       f'data-sort="{esc(c)}">{esc(c)}</button></th>' for c in cols)
        body = "".join(
            "<tr>" + "".join(f"<td>{esc(r[c])}</td>" for c in cols) + "</tr>"
            for r in rows)
        out.append(
            f'<details class="ds" open><summary>{esc(labels.get(name, name))} '
            f'· {esc(name)} ({len(rows)} rows)</summary>'
            f'<div class="src-scroll"><table class="fig-table ds-table" '
            f'data-dataset="{esc(name)}">'
            f'<caption>{esc(labels.get(name, name))} — machine-readable '
            f'column names preserved in exports</caption>'
            f'<thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>'
            f'<button type="button" data-csv="{esc(name)}">Download CSV</button>'
            f'</details>')
    out.append(f'<p class="unit-note">The full standalone explorer '
               f'(<a href="{PAGES_BASE}explorer/">open the explorer</a>) '
               f'remains available as a secondary resource. Human-readable '
               f'labels here; exports keep machine-readable column names.</p>')
    return "".join(out)


CSS = """
:root{--bg:#f5f6f7;--panel:#ffffff;--panel2:#eef1f3;--line:#d6dce2;--ink:#1f2328;
--dim:#57606a;--dim2:#6e7781;--pos:#1a7f37;--neg:#cf222e;--synth:#0f766e;
--hist:#9a6700;--hist-badge:#92400e;--synth-badge:#0c6b62;--grid:#e3e8ee;
--acc:#1a7f37;--acc2:#0f766e;
--v-pos:#1a7f37;--v-neg:#cf222e;--v-weakpos:#65a30d;--v-weakneg:#b45309;
--v-inconcl:#57606a;--v-nobets:#6e7781;--focus:#0f766e;}
[data-theme="dark"]{--bg:#0d1117;--panel:#161b22;--panel2:#1c2128;--line:#30363d;
--ink:#e6edf3;--dim:#9198a1;--dim2:#7d8590;--pos:#3fb959;--neg:#f85149;
--synth:#2dd4bf;--hist:#d29922;--hist-badge:#d29922;--synth-badge:#2dd4bf;
--grid:#21262d;--acc:#3fb959;--acc2:#2dd4bf;
--v-pos:#3fb959;--v-neg:#f85149;--v-weakpos:#84cc16;--v-weakneg:#d29922;
--v-inconcl:#9198a1;--v-nobets:#7d8590;--focus:#2dd4bf;}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
@media (prefers-reduced-motion: reduce){html{scroll-behavior:auto}
*{transition:none!important;animation:none!important}}
body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.55 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;
font-variant-numeric:tabular-nums}
a{color:var(--acc2)}
.skip{position:absolute;left:-9999px;top:0;background:var(--panel);color:var(--ink);
padding:8px 14px;z-index:60}
.skip:focus{left:8px;top:8px}
.sr-only{position:absolute;width:1px;height:1px;margin:-1px;padding:0;
overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
header.top{position:sticky;top:0;z-index:40;background:var(--panel);
border-bottom:1px solid var(--line);display:flex;align-items:center;gap:10px;
padding:10px 16px}
header.top .brand{font-weight:700;letter-spacing:.02em}
header.top .brand small{display:block;font-weight:400;color:var(--dim);
font-size:11.5px;letter-spacing:.06em}
@media (max-width:480px){header.top .brand small{display:none}}
header.top .spacer{flex:1}
button{background:var(--panel2);color:var(--ink);border:1px solid var(--line);
border-radius:6px;padding:6px 11px;font-size:12.5px;cursor:pointer;
font-variant-numeric:tabular-nums}
button:hover{border-color:var(--acc2)}
.shell{display:grid;grid-template-columns:216px minmax(0,1fr)}
nav.side{border-right:1px solid var(--line);padding:14px 10px;background:var(--panel);
position:sticky;top:57px;align-self:start;max-height:calc(100vh - 57px);
overflow:auto;display:flex;flex-direction:column;gap:2px}
nav.side a{color:var(--dim);text-decoration:none;padding:7px 10px;border-radius:6px;
font-size:13.5px}
nav.side a:hover{color:var(--ink);background:var(--panel2)}
nav.side a[aria-current="true"]{color:var(--acc);background:var(--panel2);
font-weight:600}
main{padding:22px 26px 70px;max-width:1080px;min-width:0}
.hero h1{font-size:30px;margin:0 0 8px;letter-spacing:-0.01em;line-height:1.15}
.hero p.standfirst{color:var(--dim);max-width:76ch;margin:0 0 14px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:10px;
margin:16px 0 8px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:8px;
padding:10px 12px;display:flex;flex-direction:column;gap:1px}
.kpi-v{font-size:21px;font-weight:700}
.kpi-l{font-size:12px;color:var(--dim)}
.kpi-u{font-size:11px;color:var(--dim2)}
.unit-note{font-size:12.5px;color:var(--dim);margin:8px 0 0}
section.block{margin:38px 0 0;scroll-margin-top:70px}
section.block>h2{font-size:20px;margin:0 0 4px}
section.block>.sec-note{color:var(--dim);font-size:13.5px;margin:0 0 12px;
max-width:88ch}
figure.fig{background:var(--panel);border:1px solid var(--line);border-radius:10px;
margin:16px 0;padding:14px 16px;scroll-margin-top:70px}
.fig-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}
.fig-no{font-size:11px;letter-spacing:.1em;color:var(--dim2);font-weight:700}
.badge{font-size:10px;letter-spacing:.07em;padding:2px 7px;border-radius:4px;
font-weight:700}
.badge-hist{color:var(--hist-badge);border:1px solid var(--hist);
background:color-mix(in srgb, var(--hist) 12%, transparent)}
.badge-synth{color:var(--synth-badge);border:1px solid var(--synth);
background:color-mix(in srgb, var(--synth) 12%, transparent)}
.fig-actions{margin-left:auto;display:flex;gap:6px;flex-wrap:wrap}
.fig-actions button{padding:4px 9px;font-size:11.5px}
.chart-svg{width:100%;height:auto;display:block}
.chart-mobile{display:none}
.fig-note-m{display:none}
@media (max-width:720px){.fig-note-m{display:block;font-size:12.5px;color:var(--dim);margin:8px 2px 0;line-height:1.45}}
@media (max-width:720px){.chart-desktop{display:none}.chart-mobile{display:block}}
.fig-body{overflow-x:auto}
figcaption{font-size:13px;color:var(--dim);margin-top:10px;line-height:1.5}
figcaption strong{color:var(--ink)}
details.meth{margin-top:8px}
details.meth summary{cursor:pointer;font-size:12.5px;color:var(--acc2)}
details.meth p{margin:6px 0 0;font-size:12.5px}
details.src{margin-top:8px}
details.src summary{cursor:pointer;font-size:12px;color:var(--dim)}
.src-scroll{overflow-x:auto;margin-top:6px}
table.fig-table{border-collapse:collapse;font-size:12px;width:100%}
table.fig-table th,table.fig-table td{border:1px solid var(--line);
padding:4px 8px;text-align:left;white-space:nowrap}
table.fig-table th{background:var(--panel2)}
table.fig-table caption{caption-side:top;text-align:left;font-size:11.5px;
color:var(--dim);padding:4px 0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));
gap:10px}
.card{border:1px solid var(--line);border-left:3px solid var(--acc);
border-radius:8px;padding:10px 12px;background:var(--bg)}
.card h3{margin:0 0 4px;font-size:12.5px;color:var(--dim);font-weight:600}
.card .verdict{font-weight:700;margin:0 0 4px;font-size:14px}
.card .detail{margin:0;font-size:12px;color:var(--dim)}
.lanes{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media (max-width:820px){.lanes{grid-template-columns:1fr}}
.lane h3{margin:0 0 6px;font-size:13px}
ol.steps{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;
gap:6px}
ol.steps li{display:flex;gap:8px;align-items:flex-start;border:1px solid var(--line);
border-radius:8px;padding:8px 10px;font-size:12.5px;background:var(--bg)}
.step-no{flex:0 0 20px;height:20px;border-radius:50%;background:var(--panel2);
display:flex;align-items:center;justify-content:center;font-weight:700;
font-size:11px}
.progress-wrap{margin-top:14px}
.progress-label{font-size:12.5px;color:var(--dim);margin:8px 0 4px}
.progress{height:14px;border-radius:7px;overflow:hidden;display:flex;
border:1px solid var(--line)}
.progress-done{background:var(--acc)}
.progress-todo{background:var(--panel2)}
.progress-todo.hatched{background:repeating-linear-gradient(45deg,
var(--panel2) 0 6px, var(--line) 6px 7px)}
.legend{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:8px}
.legend-label{font-size:11.5px;color:var(--dim)}
.legend button[aria-pressed="false"]{color:var(--dim2);text-decoration:
line-through;border-style:dashed}
g.series-off{display:none}
.explorer-controls{display:flex;gap:10px;align-items:center;flex-wrap:wrap;
margin:10px 0}
.explorer-controls input,.explorer-controls select{background:var(--panel);
color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:6px 9px;
font-size:12.5px}
details.ds{margin:10px 0}
details.ds summary{cursor:pointer;font-size:13px;font-weight:600}
tr.row-hidden{display:none}
.tip{position:fixed;z-index:80;background:var(--panel);color:var(--ink);
border:1px solid var(--line);border-radius:6px;padding:6px 9px;font-size:12px;
max-width:280px;pointer-events:none;opacity:0;box-shadow:0 4px 14px rgba(0,0,0,.25)}
dialog.modal{border:1px solid var(--line);border-radius:10px;background:var(--panel);
color:var(--ink);width:min(1100px,94vw);max-width:94vw;max-height:92vh;
padding:14px}
dialog.modal::backdrop{background:rgba(0,0,0,.55)}
dialog.modal .modal-inner{overflow:auto;max-height:80vh}
.modal-head{display:flex;gap:8px;align-items:center;margin-bottom:8px}
#dashStatus{position:fixed;bottom:10px;right:10px;background:var(--panel);
border:1px solid var(--line);border-radius:6px;padding:6px 10px;font-size:12px;
opacity:0;transition:opacity .2s;z-index:70}
#dashStatus.show{opacity:1}
footer.foot{border-top:1px solid var(--line);margin-top:46px;padding:18px 26px;
color:var(--dim);font-size:12.5px}
footer.foot p{margin:4px 0;max-width:110ch}
@media (max-width:900px){
.shell{grid-template-columns:1fr}
nav.side{position:static;max-height:none;flex-direction:row;flex-wrap:wrap;
border-right:none;border-bottom:1px solid var(--line);display:none}
nav.side.open{display:flex}
main{padding:16px 14px 60px}
.hero h1{font-size:23px}
.fig-actions{margin-left:0;width:100%}
.hero p.standfirst{font-size:14px;margin:0 0 10px}
.kpis{grid-template-columns:1fr 1fr;gap:8px;margin:10px 0 6px}
.kpi{padding:8px 10px}
.kpi-v{font-size:18px}
.unit-note{font-size:11.5px}
figure.fig{padding:10px 12px;margin:12px 0}
.fig-head{margin-bottom:6px}
.kpis .kpi:last-child{grid-column:1/-1}
}
@media (min-width:901px){#menuBtn{display:none}}
:root{color-scheme:light}
[data-theme="dark"]{color-scheme:dark}
.plain-question{font-size:15.5px;margin:0 0 12px;max-width:82ch}
.demonstrates{margin:0 0 12px;padding:0;list-style:none;display:grid;gap:5px}
.demonstrates li{font-size:13px;color:var(--dim);padding-left:18px;position:relative}
.demonstrates li::before{content:"✓";position:absolute;left:0;color:var(--acc2);font-weight:700}
@media (max-width:720px){
.hero{display:flex;flex-direction:column}
.hero>h1{order:0}
.hero>p.standfirst{order:1}
.hero>ul.demonstrates{order:2}
.hero>#fig-01{order:3}
.hero>.kpis{order:4}
.hero>p.unit-note{order:5}
.hero>p.plain-question{order:6}
.hero>details.gloss{order:6}
.hero>p.standfirst-2{display:none}
.hero>#fig-02{order:7}
}
details.gloss{margin:0 0 14px}
details.gloss summary{cursor:pointer;font-size:13px;color:var(--acc2)}
details.gloss p{font-size:13px;color:var(--dim);margin:8px 0 0;max-width:88ch}
.sec-links{font-size:12.5px;color:var(--dim);margin:10px 0 0}
.meth-prose{max-width:92ch}
.meth-prose h3{font-size:15px;margin:18px 0 6px}
.meth-prose ul{margin:0 0 10px;padding-left:20px}
.meth-prose li{font-size:13.5px;margin:0 0 6px;color:var(--dim)}
.meth-prose p{font-size:13.5px;color:var(--dim)}
.meth-prose code{font-size:12px}
.glossary{margin:0}
.glossary dt{font-weight:700;font-size:13px;margin:8px 0 2px}
.glossary dd{margin:0 0 4px 0;font-size:13px;color:var(--dim)}
"""

JS = """
(function(){
"use strict";
var root=document.documentElement;
function $(s,c){return (c||document).querySelector(s);}
function $$(s,c){return Array.prototype.slice.call((c||document).querySelectorAll(s));}
var store={get:function(k){try{return localStorage.getItem(k);}catch(e){return null;}},
set:function(k,v){try{localStorage.setItem(k,v);}catch(e){}}};
function sysTheme(){return (window.matchMedia&&window.matchMedia('(prefers-color-scheme: light)').matches)?'light':'dark';}
function applyTheme(t){root.setAttribute('data-theme',t);
var b=$('#themeToggle');if(b){b.textContent=(t==='dark')?'Light theme':'Dark theme';}}
applyTheme(store.get('smr-theme')||sysTheme());
var tb=$('#themeToggle');
if(tb){tb.addEventListener('click',function(){
var next=(root.getAttribute('data-theme')==='dark')?'light':'dark';
applyTheme(next);store.set('smr-theme',next);});}
var mb=$('#menuBtn'),nav=$('#sideNav');
if(mb&&nav){mb.addEventListener('click',function(){
var open=nav.classList.toggle('open');mb.setAttribute('aria-expanded',open?'true':'false');});
nav.addEventListener('click',function(e){if(e.target.closest('a')){
nav.classList.remove('open');mb.setAttribute('aria-expanded','false');}});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&nav.classList.contains('open')){
nav.classList.remove('open');mb.setAttribute('aria-expanded','false');mb.focus();}});}
function status(msg){var el=$('#dashStatus');if(!el)return;el.textContent=msg;
el.classList.add('show');clearTimeout(el._t);el._t=setTimeout(function(){el.classList.remove('show');},2600);}
/* scrollspy */
if('IntersectionObserver' in window){
var links={};$$('nav.side a').forEach(function(a){links[a.getAttribute('href').slice(1)]=a;});
var obs=new IntersectionObserver(function(entries){
entries.forEach(function(en){if(en.isIntersecting){
$$('nav.side a').forEach(function(a){a.removeAttribute('aria-current');});
var l=links[en.target.id];if(l){l.setAttribute('aria-current','true');}}});
},{rootMargin:'-20% 0px -70% 0px'});
$$('section.block').forEach(function(s){obs.observe(s);});
window.addEventListener('scroll',function(){
if(window.innerHeight+window.scrollY>=document.documentElement.scrollHeight-4){
var all=$$('nav.side a');var last=all[all.length-1];
if(last){all.forEach(function(a){a.removeAttribute('aria-current');});
last.setAttribute('aria-current','true');}}},{passive:true});}
/* tooltips (mouse + touch) */
var tip=document.createElement('div');tip.className='tip';tip.setAttribute('aria-hidden','true');
document.body.appendChild(tip);
function showTip(el,x,y){var t=el.getAttribute('data-tip');if(!t)return;
tip.textContent=t;tip.style.opacity='1';
var pad=12,w=tip.offsetWidth,h=tip.offsetHeight;
var lx=Math.min(x+pad,window.innerWidth-w-8),ly=Math.min(y+pad,window.innerHeight-h-8);
tip.style.left=lx+'px';tip.style.top=ly+'px';}
function hideTip(){tip.style.opacity='0';}
document.addEventListener('mouseover',function(e){
var el=e.target.closest?e.target.closest('[data-tip]'):null;if(el){showTip(el,e.clientX,e.clientY);}});
document.addEventListener('mouseout',function(e){
var el=e.target.closest?e.target.closest('[data-tip]'):null;if(el){hideTip();}});
document.addEventListener('click',function(e){
var el=e.target.closest?e.target.closest('[data-tip]'):null;
if(el){showTip(el,e.clientX,e.clientY);setTimeout(hideTip,2200);}});
/* legend toggles */
document.addEventListener('click',function(e){
var b=e.target.closest('[data-legend]');if(b){
var fig=document.getElementById(b.getAttribute('data-legend'));
var g=fig?fig.querySelector('g[data-series="'+b.getAttribute('data-series')+'"]'):null;
if(g){var off=g.classList.toggle('series-off');
b.setAttribute('aria-pressed',off?'false':'true');}
return;}
var rb=e.target.closest('[data-legend-reset]');if(rb){
var fig2=document.getElementById(rb.getAttribute('data-legend-reset'));
if(fig2){$$('g.series-off',fig2).forEach(function(g){g.classList.remove('series-off');});
$$('button[data-legend]',fig2).forEach(function(b){b.setAttribute('aria-pressed','true');});}}});
$$('button[data-legend]').forEach(function(b){b.setAttribute('aria-pressed','true');});
/* expand modal */
var modal=document.createElement('dialog');modal.className='modal';
modal.innerHTML='<div class="modal-head"><strong id="modalTitle"></strong>'
  +'<button type="button" id="modalClose">Close</button></div>'
  +'<div class="modal-inner"></div>';
modal.setAttribute('aria-labelledby','modalTitle');
document.body.appendChild(modal);
var modalInner=$('.modal-inner',modal),modalTitle=$('#modalTitle',modal);
document.addEventListener('click',function(e){
var b=e.target.closest('[data-expand]');if(!b)return;
var fig=document.getElementById(b.getAttribute('data-expand'));if(!fig)return;
modalTitle.textContent=($('figcaption strong',fig)||{textContent:fig.id}).textContent;
var src=fig.querySelector('.chart-desktop svg');
var vis=src;
if(!vis||!vis.getBoundingClientRect().width){
var svgs=$$('.chart-svg',fig);
svgs.forEach(function(s){if(s.getBoundingClientRect().width>0&&!vis)vis=s;});}
if(!vis){vis=fig.querySelector('.chart-svg');}
modalInner.innerHTML='';
if(vis){var clone=vis.cloneNode(true);clone.removeAttribute('class');
clone.style.width='100%';clone.style.height='auto';modalInner.appendChild(clone);}
else{modalInner.innerHTML='<p>'+escText(fig.textContent.slice(0,400))+'</p>';}
modal.showModal();});
$('#modalClose',modal).addEventListener('click',function(){modal.close();});
modal.addEventListener('click',function(e){if(e.target===modal){modal.close();}});
function escText(s){var d=document.createElement('div');d.textContent=s;return d.innerHTML;}
/* copy link */
document.addEventListener('click',function(e){
var b=e.target.closest('[data-copy]');if(!b)return;
var url=location.href.split('#')[0]+b.getAttribute('data-copy');
function done(ok){status(ok?'Link copied to clipboard':'Copy failed — link: '+url);}
if(navigator.clipboard&&navigator.clipboard.writeText){
navigator.clipboard.writeText(url).then(function(){done(true);},function(){done(false);});}
else{done(false);}});
/* CSV export */
function csvEscape(v){var s=(v===null||v===undefined)?'':String(v);
if(/[",\\n]/.test(s)){s='"'+s.replace(/"/g,'""')+'"';}return s;}
function dataset(name){return window.DASH_DATA?window.DASH_DATA[name]:null;}
/* figure-specific export: exactly the represented rows */
document.addEventListener('click',function(e){
var b=e.target.closest('[data-figexport]');if(!b)return;
var fid=b.getAttribute('data-figexport');
var d=(window.DASH_FIG_EXPORTS||{})[fid];
if(!d){status('no figure export for '+fid);return;}
var lines=[d.columns.map(csvEscape).join(',')];
d.rows.forEach(function(r){lines.push(d.columns.map(function(c,ci){
return csvEscape(r[ci]);}).join(','));});
var blob=new Blob([lines.join('\\n')+'\\n'],{type:'text/csv;charset=utf-8'});
var a=document.createElement('a');a.href=URL.createObjectURL(blob);
a.download=fid+'.csv';document.body.appendChild(a);a.click();
setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},400);
status('downloaded '+fid+'.csv ('+d.rows.length+' rows)');});
document.addEventListener('click',function(e){
var b=e.target.closest('[data-csv]');if(!b)return;
var name=b.getAttribute('data-csv');var d=dataset(name);
if(!d){status('dataset not embedded: '+name);return;}
var lines=[d.columns.map(csvEscape).join(',')];
d.rows.forEach(function(r){lines.push(d.columns.map(function(c){return csvEscape(r[c]);}).join(','));});
var blob=new Blob([lines.join('\\n')+'\\n'],{type:'text/csv;charset=utf-8'});
var a=document.createElement('a');a.href=URL.createObjectURL(blob);
a.download=name;document.body.appendChild(a);a.click();
setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},400);
status('downloaded '+name);});
/* SVG / PNG export with resolved styles */
function visibleSvg(figId){var fig=document.getElementById(figId);if(!fig)return null;
var svgs=$$('.chart-svg',fig),vis=null;
svgs.forEach(function(s){if(!vis&&s.getBoundingClientRect().width>0){vis=s;}});
return vis||svgs[0]||null;}
function resolvedSvg(figId){var vis=visibleSvg(figId);if(!vis)return null;
var clone=vis.cloneNode(true);
var all=[vis].concat(Array.prototype.slice.call(vis.querySelectorAll('*')));
var dst=[clone].concat(Array.prototype.slice.call(clone.querySelectorAll('*')));
var props=['fill','stroke','stroke-width','stroke-dasharray','font-family',
'font-size','font-weight','text-anchor','opacity'];
for(var i=0;i<all.length&&i<dst.length;i++){
var cs=window.getComputedStyle(all[i]);
for(var pi=0;pi<props.length;pi++){var v=cs.getPropertyValue(props[pi]);
if(v){dst[i].style.setProperty(props[pi],v);}}
if(dst[i].style.getPropertyValue('fill')){dst[i].removeAttribute('fill');}
if(dst[i].style.getPropertyValue('stroke')){dst[i].removeAttribute('stroke');}}
clone.setAttribute('xmlns','http://www.w3.org/2000/svg');
var vb=vis.viewBox&&vis.viewBox.baseVal;
clone.setAttribute('width',vb?vb.width:vis.clientWidth);
clone.setAttribute('height',vb?vb.height:vis.clientHeight);
var bg=document.createElementNS('http://www.w3.org/2000/svg','rect');
bg.setAttribute('x','0');bg.setAttribute('y','0');
bg.setAttribute('width','100%');bg.setAttribute('height','100%');
bg.setAttribute('fill',window.getComputedStyle(document.body).backgroundColor);
clone.insertBefore(bg,clone.firstChild);
return new XMLSerializer().serializeToString(clone);}
document.addEventListener('click',function(e){
var b=e.target.closest('[data-svg]');if(!b)return;
var svg=resolvedSvg(b.getAttribute('data-svg'));
if(!svg){status('no chart to export');return;}
var blob=new Blob([svg],{type:'image/svg+xml;charset=utf-8'});
var a=document.createElement('a');a.href=URL.createObjectURL(blob);
a.download=b.getAttribute('data-svg')+'.svg';document.body.appendChild(a);a.click();
setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},400);
status('exported '+b.getAttribute('data-svg')+'.svg (styles resolved)');});
document.addEventListener('click',function(e){
var b=e.target.closest('[data-png]');if(!b)return;
var figId=b.getAttribute('data-png');var svg=resolvedSvg(figId);
if(!svg){status('no chart to export');return;}
var img=new Image();
var url='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg);
img.onload=function(){
var vb=svg.match(/viewBox="0 0 (\\d+(?:\\.\\d+)?) (\\d+(?:\\.\\d+)?)"/);
var w=vb?parseFloat(vb[1]):img.width,h=vb?parseFloat(vb[2]):img.height;
var scale=2;var canvas=document.createElement('canvas');
canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
var ctx=canvas.getContext('2d');ctx.drawImage(img,0,0,canvas.width,canvas.height);
canvas.toBlob(function(blob){if(!blob){status('PNG encoding failed');return;}
var a=document.createElement('a');a.href=URL.createObjectURL(blob);
a.download=figId+'.png';document.body.appendChild(a);a.click();
setTimeout(function(){URL.revokeObjectURL(a.href);a.remove();},400);
status('exported '+figId+'.png ('+canvas.width+'x'+canvas.height+')');},'image/png');};
img.onerror=function(){status('PNG rasterization failed');};
img.src=url;});
/* explorer: search / sort / filter / reset */
var search=$('#dash-search'),prov=$('#dash-prov'),reset=$('#dash-reset');
function applyFilters(){
var q=(search&&search.value||'').trim().toLowerCase();
var pv=prov?prov.value:'';
var totalVis=0;
$$('table.ds-table').forEach(function(t){
var hasProv=false;
var head=$$('th button',t);head.forEach(function(h){if(h.getAttribute('data-sort')==='provenance'){hasProv=true;}});
$$('tbody tr',t).forEach(function(tr){
var show=true;
if(q){show=tr.textContent.toLowerCase().indexOf(q)>=0;}
if(show&&pv&&hasProv){var cells=$$('td',tr);
show=false;cells.forEach(function(td,i){
if(head[i]&&head[i].getAttribute('data-sort')==='provenance'){
show=(td.textContent.trim()===pv);}});}
tr.classList.toggle('row-hidden',!show);if(show){totalVis++;}});});
status(totalVis+' rows match the current filters');}
if(search){search.addEventListener('input',applyFilters);}
if(prov){prov.addEventListener('change',applyFilters);}
if(reset){reset.addEventListener('click',function(){
if(search){search.value='';}if(prov){prov.value='';}applyFilters();
status('filters reset');});}
$$('th button[data-sort]').forEach(function(btn){
btn.addEventListener('click',function(){
var t=btn.closest('table');var idx=$$('th button',t).indexOf(btn);
var tbody=$('tbody',t);var rows=$$('tr',tbody);
var dir=btn.getAttribute('data-dir')==='asc'?'desc':'asc';
$$('th button',t).forEach(function(h){h.removeAttribute('data-dir');});
btn.setAttribute('data-dir',dir);
var th=btn.closest('th');
$$('th',t).forEach(function(h){h.removeAttribute('aria-sort');});
if(th){th.setAttribute('aria-sort',dir==='asc'?'ascending':'descending');}
status('sorted by '+(th?th.textContent.trim():'?')+' ('+dir+')');
var sorted=rows.slice().sort(function(a,b){
var av=$$('td',a)[idx]?$$('td',a)[idx].textContent:'';
var bv=$$('td',b)[idx]?$$('td',b)[idx].textContent:'';
var anum=/^[+-]?\\d+(\\.\\d+)?$/.test(av)?parseFloat(av):NaN;
var bnum=/^[+-]?\\d+(\\.\\d+)?$/.test(bv)?parseFloat(bv):NaN;
var cmp=(!isNaN(anum)&&!isNaN(bnum))?anum-bnum:av.localeCompare(bv);
return dir==='asc'?cmp:-cmp;});
sorted.forEach(function(r){tbody.appendChild(r);});});});
/* deep-link focus */
function focusHash(){var h=location.hash;if(!h)return;
var el=document.querySelector(h);if(el){el.setAttribute('tabindex','-1');el.focus({preventScroll:false});}}
window.addEventListener('hashchange',focusHash);
})();
"""


def methodology_prose() -> str:
    """Methodology & limitations consolidated prose (review RH-4/RS-m5/RH-5)."""
    return (
        '<div class="meth-prose">'
        "<h3>Conventions that make these results trustworthy</h3>"
        "<ul>"
        "<li><strong>Preregistration and frozen protocols.</strong> Analysis "
        "plans are hash-committed (SHA-256) before holdout evaluation and "
        "re-verified after; verdicts come from pre-set bars.</li>"
        "<li><strong>Multiplicity.</strong> Large screens use Benjamini-Hochberg "
        "FDR control (q ≤ 0.10); Holm-Bonferroni where family-wise control "
        "applies; expected false positives are reported with their formulas, "
        "<code>E[FP] = n·α</code> and <code>P(≥1 FP) = 1 − (1−α)^n</code> — "
        "never hidden. The historical 92-cell study applied no formal FDR "
        "control; that absence is disclosed.</li>"
        "<li><strong>Bootstrap conventions.</strong> Game-level resampling "
        "(2,000 resamples, seed 7) as the default; ISO-week block bootstrap "
        "where within-week correlation matters — the synthetic reruns use the "
        "simpler convention and say so. Cells within a season are not "
        "independent; false positives would cluster by season.</li>"
        "<li><strong>Economic floors vs statistical significance.</strong> A "
        "CI excluding zero is not actionable; floors (e.g. 0.002 nats/game, "
        "ROI bars) are declared in advance.</li>"
        "<li><strong>Placebo and planted-signal controls.</strong> A placebo "
        "arm stops false positives from being bought; a planted signal "
        "proves the harness can see a real effect.</li>"
        "<li><strong>Retirement discipline.</strong> Nulls, misses and "
        "retirements are preserved as results; hypotheses are not retested "
        "after a frozen verdict.</li>"
        "</ul>"
        "<h3>What these results cannot establish</h3>"
        "<ul>"
        "<li>Per-cell power is bounded; a genuinely inefficient cell can "
        "still fail to clear the bar at its sample size.</li>"
        "<li>The close proxy is not a true closing line; the efficiency study "
        "is moneyline-only; historical prices only — no prospective "
        "validation.</li>"
        "<li>Audit independence was agent-level, not human-level; no finding "
        "here has been externally replicated.</li>"
        "<li>The NFL environment contributed infrastructure-and-governance "
        "maturity only — zero research findings, never conflated.</li>"
        "<li>Synthetic demonstrations are methodology reruns on a true null "
        "by construction; they do not re-derive historical results (whose "
        "data is not redistributable).</li>"
        "</ul>"
        "<h3>Engineering verification of this publication</h3>"
        "<p>This dashboard is regenerated deterministically by a standard-"
        "library generator from committed datasets; the quality gate "
        "byte-compares regeneration (dashboard, charts, explorer), parses "
        "every CSV export with an independent parser, enforces provenance "
        "labeling and disclosure audits, and pins negative controls per "
        "defect class. The test suite covers statistical machinery, "
        "pipelines, population accounting and the dashboard's numerical "
        "fidelity; the gate runs in CI on three Python versions.</p>"
        "<h3>Glossary</h3>"
        "<dl class=\"glossary\">"
        "<dt>LOSO</dt><dd>leave-one-source-out consensus: each market's price "
        "is compared against a consensus that excludes it.</dd>"
        "<dt>nats/game · Δlog-loss</dt><dd>natural-log units of log loss "
        "(prediction error per game; smaller is better); a delta compares two "
        "models' errors.</dd>"
        "<dt>Pearson r (correlation, dimensionless)</dt><dd>linear "
        "association coefficient in [−1, 1]; unitless. The M20 blind-spot "
        "diagnostic is a Pearson r, NOT a log-loss measurement.</dd>"
        "<dt>ECE</dt><dd>expected calibration error: mean gap between stated "
        "probabilities and observed frequencies.</dd>"
        "<dt>BH-FDR · Holm</dt><dd>false-discovery-rate control (Benjamini-"
        "Hochberg) and a step-down family-wise procedure (Holm-Bonferroni).</dd>"
        "<dt>CLV · vig · moneyline</dt><dd>closing-line value (beat-the-close "
        "measure); the bookmaker's built-in margin; win-only market.</dd>"
        "<dt>pts · pp</dt><dd>points of effect per exposed observation; "
        "percentage points.</dd>"
        "<dt>Program codes</dt><dd>M16/M18/M19/M20/M22 = historical research "
        "programs; PP1 = player-prop feasibility study 1; ST/E1 = frozen-"
        "protocol confirmation; 'm5' = an internal feature-join step name; "
        "G01/G02/K01 = registry candidate IDs.</dd>"
        "</dl>"
        "</div>")
def build_html() -> str:
    parts = []
    parts.append("<!DOCTYPE html>")
    parts.append('<html lang="en">')
    parts.append("<head>")
    parts.append('<meta charset="utf-8">')
    parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    parts.append("<title>Sports Market Research — interactive research dashboard</title>")
    parts.append('<meta name="description" content="Data engineering, '
                 "experimental validation and statistical research across "
                 "historical sports markets: preregistered testing, "
                 'point-in-time correctness, bounded metered-API operations.">')
    parts.append('<meta name="color-scheme" content="light dark">')
    parts.append("<style>" + CSS + "</style>")
    parts.append("<script>(function(){try{"
                 "var t=localStorage.getItem('smr-theme');"
                 "if(!t){t=(window.matchMedia&&window.matchMedia("
                 "'(prefers-color-scheme: light)').matches)?'light':'dark';}"
                 "document.documentElement.setAttribute('data-theme',t);"
                 "}catch(e){}})();</script>")
    parts.append("</head>")
    parts.append('<body>')
    parts.append('<a class="skip" href="#main">Skip to content</a>')
    parts.append('<header class="top">'
                 '<button type="button" id="menuBtn" aria-expanded="false" '
                 'aria-controls="sideNav">Menu</button>'
                 '<div class="brand">Sports Market Research'
                 "<small>INTERACTIVE RESEARCH DASHBOARD</small></div>"
                 '<div class="spacer"></div>'
                 '<button type="button" id="themeToggle" '
                 'aria-label="Toggle color theme">Light theme</button>'
                 "</header>")
    parts.append('<div class="shell">')
    nav = ['<nav class="side" id="sideNav" aria-label="Dashboard sections">']
    for sid, label in SECTIONS:
        nav.append(f'<a href="#{sid}">{esc(label)}</a>')
    nav.append("</nav>")
    parts.append("".join(nav))
    parts.append('<main id="main">')
    # hero
    parts.append('<section class="block hero" id="overview" aria-labelledby="h-overview" tabindex="-1">'
                 "<h1 id=\"h-overview\">Sports Market Research</h1>"
                 '<h2 class="sr-only">Research Overview</h2>'
                 '<p class="standfirst">An investigation into data quality, '
                 "statistical reliability and experimental validation across "
                 "17 seasons of historical sports data.</p>"
                 '<p class="standfirst standfirst-2">Through automated '
                 "collection, point-in-time analysis and independent "
                 "verification, this project examines how apparent patterns "
                 "survive increasingly rigorous testing — and reports "
                 "precisely where they do not.</p>"
                 '<p class="plain-question">What does it take for a pattern '
                 "to survive preregistration, multiplicity accounting, "
                 "placebo controls and frozen protocols — and what happens "
                 "when it does not? Every study below answers with pre-set "
                 "decision bars, preserved failures, and published limits.</p>")
    parts.append('<ul class="demonstrates" aria-label="What this portfolio demonstrates">'
                 '<li>Verified data engineering: deterministic, gated, '
                 'independently reproducible pipelines</li>'
                 '<li>Preregistered hypothesis screening — 160 candidates, '
                 '0 survivors, published</li>'
                 '<li>Data-integrity incident detection and exact-row recovery</li>'
                 '<li>Point-in-time correctness and leakage prevention</li>'
                 '<li>Bounded, metered collection with ledger enforcement</li>'
                 '</ul>')
    parts.append('<details class="gloss"><summary>How to read the verdicts '
                 "(plain language)</summary>"
                 "<p><strong>Credible</strong> = the estimate cleared a bar "
                 "fixed before any evaluation (enough games, and a confidence "
                 "interval excluding zero in the claimed direction). "
                 "<strong>Weak</strong> = suggestive but short of that bar — "
                 "the interval straddles zero. <strong>No-bets</strong> = the "
                 "bookmaker did not operate in that season, so the cell could "
                 "not be evaluated at all. An <strong>edge</strong> = "
                 "expected profit per unit staked against the market price; "
                 "an <strong>adverse</strong> edge means losing against the "
                 "market over time. Zero credible positives is a statement "
                 "about what this evidence can support — not proof the "
                 "markets are efficient.</p></details>")
    parts.append(scale_strip())
    for f in FIGS:
        if f["sec"] == "overview":
            parts.append(figure_html(f))
    parts.append("</section>")
    # sections
    sec_titles = dict(SECTIONS)
    intro = {
        "coverage": "Historical seasons, games, observations and provider "
                    "coverage — with the limitations exposed, not manufactured.",
        "efficiency": "23 books × 4 seasons = 92 possible combinations; 60 "
                      "populated/evaluated cells; 32 no-bets. Grid "
                      "accounting: 0+3+22+34+1 = 60 covered; 60+32 = 92 = "
                      "23×4 (FIG 01).",
        "screening": "The historical 160-to-zero screening result, with the "
                     "synthetic rerun visibly separate.",
        "validation": "The placebo-controlled feasibility study (PP1) and why "
                      "its result did not justify acquisition.",
        "correction": "The M20 self-correction incident as a substantive "
                      "engineering case study.",
        "feasibility": "Retirement, feasibility gating and frozen-protocol "
                       "confirmation — rejection, retirement and inconclusive "
                       "are different dispositions.",
        "correctness": "How incorrect time handling changes an analysis: "
                       "before/after demonstrations on synthetic data.",
        "integrity": "Detection, containment, repair, verification and "
                     "recurrence prevention — plus independent validation of "
                     "external data.",
        "collection": "Bounded metered-API operations: ledger budgets, hard "
                      "authorization limits, immutable expiry, honest misses.",
        "methodology": "Conventions, thresholds and the boundaries of what "
                       "these results can establish.",
        "explorer": "The datasets shipped with this repository, searchable "
                    "and exportable; provenance-labeled row by row.",
    }
    evidence = {
        "coverage": [("data provenance",
                      f"{REPO_BLOB_BASE}docs/data-provenance.md")],
        "efficiency": [("CS-1 efficiency testing",
                        f"{REPO_BLOB_BASE}docs/case-studies/"
                        f"cs-1-efficiency-testing.md"),
                       ("methodology §1–§3",
                        f"{REPO_BLOB_BASE}docs/methodology.md")],
        "screening": [("CS-3 screening",
                       f"{REPO_BLOB_BASE}docs/case-studies/"
                       f"cs-3-screening.md")],
        "validation": [("placebo control (methodology §10)",
                        f"{REPO_BLOB_BASE}docs/methodology.md")],
        "correction": [("CS-2 self-correction",
                        f"{REPO_BLOB_BASE}docs/case-studies/"
                        f"cs-2-self-correction.md")],
        "feasibility": [("CS-4 frozen protocol",
                         f"{REPO_BLOB_BASE}docs/case-studies/"
                         f"cs-4-frozen-protocol.md")],
        "correctness": [("CS-5 temporal correctness",
                         f"{REPO_BLOB_BASE}docs/case-studies/"
                         f"cs-5-temporal-correctness.md")],
        "integrity": [("CS-7 integrity incident",
                       f"{REPO_BLOB_BASE}docs/case-studies/"
                       f"cs-7-integrity-incident.md")],
        "collection": [("CS-6 bounded collection",
                        f"{REPO_BLOB_BASE}docs/case-studies/"
                        f"cs-6-bounded-collection.md")],
        "methodology": [("full methodology",
                         f"{REPO_BLOB_BASE}docs/methodology.md"),
                        ("research limitations",
                         f"{REPO_BLOB_BASE}docs/limitations.md"),
                        ("reproduction guide",
                         f"{REPO_BLOB_BASE}docs/reproduction.md")],
        "explorer": [("full standalone explorer",
                      f"{PAGES_BASE}explorer/")],
    }
    for sid, label in SECTIONS[1:]:
        parts.append(f'<section class="block" id="{sid}" aria-labelledby="h-{sid}" tabindex="-1">')
        parts.append(f'<h2 id="h-{sid}">{esc(label)}</h2>')
        if sid in intro:
            parts.append(f'<p class="sec-note">{esc(intro[sid])}</p>')
        if sid == "methodology":
            parts.append(methodology_prose())
        for f in FIGS:
            if f["sec"] == sid:
                parts.append(figure_html(f))
        if sid in evidence:
            links = " · ".join(f'<a href="{href}">{esc(lbl)}</a>'
                               for lbl, href in evidence[sid])
            parts.append(f'<p class="sec-links">Evidence: {links}</p>')
        parts.append("</section>")
    parts.append("</main></div>")
    # footer
    parts.append('<footer class="foot">'
                 "<p><strong>Provenance policy.</strong> Every figure carries "
                 "a class: <strong>SYNTHETIC</strong> (rerunnable from the "
                 "seeded generators) or <strong>HISTORICAL_AGGREGATE</strong> "
                 "(owner-cleared aggregate findings; no raw records). The two "
                 "registers are never merged onto a common axis. Claim IDs "
                 "(CLM-*) on figures reference the owner-retained private "
                 "evidence register; public traceability is the committed "
                 "figure register "
                 "(<code>results/explorer-data/research-figures.csv</code>) "
                 "plus the case-study evidence references — the private "
                 "register is not redistributed.</p>"
                 "<p><strong>Positioning.</strong> This is a research-engineering "
                 "portfolio. Sports markets are the application domain; it is "
                 "not a gambling product, betting service, picks platform or "
                 "profit-generating system. Technical terminology "
                 "(vig, bookmaker, closing line, moneyline, CLV) is preserved "
                 "where technically necessary.</p>"
                "<p><strong>Attribution.</strong> NFL schedule aggregates: "
                "Data: nflverse (nflverse.com), CC BY 4.0. SportsDataverse-"
                "derived aggregates: Data: SportsDataverse "
                "(sportsdataverse.org), CC BY 4.0. NBA-derived aggregates "
                "are derived measurements over public sports-statistics "
                "releases generated from stats.nba.com endpoints; "
                "attribution: NBA.com (nba.com). All other historical "
                "measurements on the sportsdataverse / stats.nba.com "
                "lineages (population and audit counts, stat-register "
                "scale, reliability-audit findings) are excluded from "
                "this publication (owner decision SPORTS-06.1); the "
                "private register retains them. No third-party data is "
                "redistributed here.</p>"
                 "<p><strong>License.</strong> MIT — original code and "
                 "documentation only. Static, offline, no tracking, no "
                 "analytics, no external fonts or CDNs.</p>"
                 "</footer>")
    parts.append('<div id="dashStatus" role="status" aria-live="polite"></div>')
    # embedded data
    data = {}
    for name in CSV_NAMES:
        rows = ROWS[name]
        cols = list(rows[0].keys()) if rows else []
        data[name] = {"columns": cols, "rows": rows}
    parts.append("<script>window.DASH_DATA = " +
                 json.dumps(data, ensure_ascii=False,
                            separators=(",", ":")).replace("</", "<\\/") +
                ";</script>")
    fig_exports = {f"fig-{f['num']}": fig_export_payload(f)
                   for f in FIGS if f.get("sources")}
    parts.append("<script>window.DASH_FIG_EXPORTS = " +
                 json.dumps(fig_exports, ensure_ascii=False,
                            separators=(",", ":")).replace("</", "<\\/") +
                ";</script>")
    parts.append("<script>" + JS + "</script>")
    parts.append("</body></html>")
    return "\n".join(parts)


def generate(check: bool = False) -> int:
    validate()
    html = build_html()
    if check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != html:
            print(f"dashboard drift: {OUT} differs from regeneration",
                  file=sys.stderr)
            return 1
        print("dashboard regeneration fidelity: clean")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({len(html):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(generate(check="--check" in sys.argv))