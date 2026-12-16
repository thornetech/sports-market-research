#!/usr/bin/env python3
"""Build the curated dashboard figure register (results/explorer-data/
research-figures.csv) — the single source of historical figures for
dashboard/generate.py.

Why this file exists: the dashboard presents historical aggregate figures
that the charts/explorer CSVs do not carry (M20 correction arc, coverage
counts, NFL governance/operations, CS-5/CS-6 measured costs). Every row is
an owner-cleared HISTORICAL_AGGREGATE traced to a claim ID in the private
evidence register (SPORTS-02 EVIDENCE-MAP, CLM-*). No raw records,
book-level financials, account balances, or provider data (owner decision
D-4). Sub-labels (design parameter / date-bound observation) live in the
note column; the provenance class itself is always HISTORICAL_AGGREGATE.

Deterministic: curated constants only, sorted rows, no wall-clock, no demo
dependency. Run: ``python3 scripts/build_dashboard_data.py`` from the repo
root, or ``--check`` to regenerate and byte-compare (quality gate).
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPLORER_DATA = REPO_ROOT / "results" / "explorer-data"

HIST = "HISTORICAL_AGGREGATE"

# (figure_id, section, metric, value, unit, claim_id, note)
# value is the registered figure as text; display formatting lives in the
# generator, never here. "~"/"≳" qualifiers are recorded in note.
FIGURES = [
    # --- M20 self-correction arc: MEASUREMENT VALUES excluded from the
    # public candidate (SPORTS-03.2 F-2 commercial posture: upstream
    # stats.nba.com-derived availability panels under NBA.com §9(ii)/(iv);
    # register CLM-C02/C03/C04). SPORTS-06.1 owner decision D1/D2: the
    # conditional population/audit counts are EXCLUDED as well (their rows
    # are removed from this register); the methodology lesson lives in
    # docs/case-studies/cs-2 (qualitative) and in the clearly-labeled
    # synthetic demonstration figures. Private register entries retain
    # the excluded values.
    # --- CLV vs vig (section: efficiency) ---
    ("clv_range_lo", "efficiency", "pooled_clv_range_lo",
     "0.14", "%", "CLM-B04",
     "pooled per-book closing-line-value vs consensus close; unnamed aggregate, no book attribution"),
    ("clv_range_hi", "efficiency", "pooled_clv_range_hi",
     "2.76", "%", "CLM-B04",
     "upper end of the unnamed aggregate range"),
    ("vig_reference", "efficiency", "vig_reference_level",
     "4.0", "%", "CLM-B04", "reference vig level (~4%); all pooled CLV stays below it"),
    # --- coverage (section: coverage) ---
    ("coverage_books_s1", "coverage", "books_season_2022_23",
     "22", "books", "CLM-A04", "distinct books in the paid price archive"),
    ("coverage_books_s2", "coverage", "books_season_2023_24",
     "16", "books", "CLM-A04", "distinct books; composition changes across seasons"),
    ("coverage_books_s3", "coverage", "books_season_2024_25",
     "11", "books", "CLM-A04", "distinct books"),
    ("coverage_books_s4", "coverage", "books_season_2025_26",
     "11", "books", "CLM-A04", "distinct books"),
    ("aligned_games_total", "coverage", "odds_aligned_games",
     "4929", "games", "CLM-A05", "odds-aligned efficiency-study universe"),
    ("aligned_games_s1", "coverage", "aligned_games_2022_23",
     "1231", "games", "CLM-A05", "per-season aligned universe"),
    ("aligned_games_s2", "coverage", "aligned_games_2023_24",
     "1231", "games", "CLM-A05", "per-season aligned universe"),
    ("aligned_games_s3", "coverage", "aligned_games_2024_25",
     "1234", "games", "CLM-A05", "per-season aligned universe"),
    ("aligned_games_s4", "coverage", "aligned_games_2025_26",
     "1233", "games", "CLM-A05", "per-season aligned universe"),
    # --- screening (section: screening) ---
    ("screen_family_first_order", "screening", "family_first_order",
     "38", "candidates", "CLM-C01", "preregistered candidate families (corrected counts)"),
    ("screen_family_second_order", "screening", "family_second_order",
     "91", "candidates", "CLM-C01", "preregistered candidate families"),
    ("screen_family_main_effect", "screening", "family_main_effect",
     "12", "candidates", "CLM-C01", "preregistered candidate families"),
    ("screen_family_asymmetric", "screening", "family_asymmetric",
     "16", "candidates", "CLM-C01", "preregistered candidate families"),
    ("screen_family_context", "screening", "family_context",
     "2", "candidates", "CLM-C01",
     "corrected registry count (G01, G02); an earlier internal summary said 10"),
    ("screen_family_positive_control", "screening", "family_positive_control",
     "1", "candidates", "CLM-C01", "planted positive control"),
    ("screen_outcome_rejected", "screening", "outcome_rejected",
     "140", "candidates", "CLM-C01", "registry outcome classes; every row preserved"),
    ("screen_outcome_degenerate", "screening", "outcome_degenerate",
     "12", "candidates", "CLM-C01", "zero-variance/constant candidates, rejected not scored"),
    ("screen_outcome_era_holdout", "screening", "outcome_era_positive_holdout",
     "4", "candidates", "CLM-C01", "era-positive holdout candidates"),
    ("screen_outcome_near_miss", "screening", "outcome_near_miss",
     "3", "candidates", "CLM-C01", "near-miss candidates"),
    ("screen_outcome_invalid_dup", "screening", "outcome_invalid_duplicate",
     "1", "candidates", "CLM-C01", "caught invalid duplicate (K01), pinned as executable test"),
    ("screen_outcome_shortlisted", "screening", "outcome_shortlisted",
     "0", "candidates", "CLM-C01", "the null is the deliverable"),
    ("screen_sensitivity_floor", "screening", "planted_leakage_detection_floor",
     "0.001", "nats/game", "CLM-C01",
     "planted-leakage sensitivity floor (>=~1e-3); proves the harness sees signal"),
    ("screen_bh_q", "screening", "bh_fdr_threshold",
     "0.10", "q", "CLM-C01", "Benjamini-Hochberg FDR control q<=0.10"),
    # --- frozen protocol / E1 (section: feasibility) ---
    ("e1_tests", "feasibility", "within_fold_ci_tests",
     "44", "tests", "CLM-C06", "alpha=0.05 CI-based verdicts, no p-values"),
    ("e1_hypotheses", "feasibility", "preregistered_loso_hypotheses",
     "4", "hypotheses", "CLM-C06",
     "pre-registered leave-one-season-out hypotheses"),
    ("e1_expected_fp", "feasibility", "expected_false_positives",
     "2.2", "tests", "CLM-C06", "~2.2 expected FP under the global null; reported, not hidden"),
    ("e1_prob_one_fp", "feasibility", "prob_at_least_one_fp",
     "0.89", "probability", "CLM-C06", "P(>=1 FP) ~= 89%"),
    ("e1_floor", "feasibility", "economic_floor",
     "0.002", "nats/game", "CLM-C06", "economic floor, declared before execution"),
    ("e1_max_effect", "feasibility", "max_loso_hypothesis_effect",
     "0.0002", "nats/game", "CLM-C06",
     "all 4 LOSO hypotheses <=0.0002 nats: 10-30x below the floor"),
    ("e1_protocol_prefix", "feasibility", "frozen_protocol_sha256_prefix",
     "0108f722...acefb", "sha256 prefix", "CLM-C06",
     "protocol SHA-256 frozen pre-holdout; independently recomputed and matched"),
    # --- NFL governance (section: integrity) ---
    ("nfl_validation_records", "integrity", "dual_arm_validation_records",
     "156", "records", "CLM-E02", "independent dual-arm validation battery"),
    ("nfl_validation_games", "integrity", "dual_arm_validation_games",
     "123", "games", "CLM-E02", "games behind the validation records"),
    ("nfl_validation_comparisons", "integrity", "dual_arm_comparisons",
     "164", "comparisons", "CLM-E02", "156 PASS of 164 comparisons"),
    ("nfl_prov_single_side_matches", "integrity", "single_side_ml_matches",
     "4", "of 15", "CLM-E03", "price-provenance mixture test of a public NFL odds dataset"),
    ("nfl_prov_full_pairs", "integrity", "full_pair_matches",
     "0", "of 15", "CLM-E03", "zero full-pair matches: odds columns are an undocumented mixture"),
    ("nfl_prov_median_diff", "integrity", "median_nearest_book_diff",
     "5.0", "ML points", "CLM-E03", "median nearest-book difference"),
    ("pulllog_claimed_rows", "integrity", "pull_log_claimed_rows",
     "572778", "rows", "CLM-A09", "paid price archive pull-log reconciliation"),
    ("pulllog_stored_rows", "integrity", "pull_log_stored_rows",
     "572638", "rows", "CLM-A09", "stored rows"),
    ("pulllog_delta_rows", "integrity", "reconciliation_delta",
     "140", "rows", "CLM-A09",
     "delta = primary-key-collision suppressions, accounted exactly"),
    ("nfl_baseline_ml_gap", "integrity", "descriptive_ml_gap",
     "0.93", "pp", "CLM-E05",
     "DESCRIPTIVE baseline, CI [0.12, 1.78] — NOT a research finding; NFL has zero research findings"),
    ("nfl_baseline_ml_gap_ci_lo", "integrity", "descriptive_ml_gap_ci_lo",
     "0.12", "pp", "CLM-E05", "descriptive CI lower bound"),
    ("nfl_baseline_ml_gap_ci_hi", "integrity", "descriptive_ml_gap_ci_hi",
     "1.78", "pp", "CLM-E05", "descriptive CI upper bound"),
    ("nfl_baseline_spread_cover", "integrity", "descriptive_spread_home_cover",
     "1.20", "pp", "CLM-E05",
     "DESCRIPTIVE baseline, CI [0.19, 2.32] — NOT a research finding"),
    ("nfl_baseline_spread_ci_lo", "integrity", "descriptive_spread_ci_lo",
     "0.19", "pp", "CLM-E05", "descriptive CI lower bound"),
    ("nfl_baseline_spread_ci_hi", "integrity", "descriptive_spread_ci_hi",
     "2.32", "pp", "CLM-E05", "descriptive CI upper bound"),
    # --- NFL operations / collection (section: collection) ---
    ("nfl_keynum_games_needed", "feasibility", "key_number_floor_games_needed",
     "8960", "games", "CLM-E04",
     "structurally unpassable prereg floor (~8,960 games); preregistration rejecting it worked"),
    ("nfl_keynum_seasons_equiv", "feasibility", "key_number_floor_seasons_equiv",
     "33", "seasons", "CLM-E04", "~33 seasons needed at available scale"),
    ("nfl_pilot_obs", "collection", "pilot_observations",
     "13688", "observations", "CLM-E11",
     "pilot observation population — SEPARATE population; never sum with production"),
    ("nfl_prod_obs", "collection", "production_observations",
     "72818", "observations", "CLM-E10",
     "date-bound aggregate as of the 2026-12-15 evidence cut"),
    ("nfl_prod_games", "collection", "production_games",
     "44", "games", "CLM-E10", "date-bound 2026-12-15"),
    ("nfl_prod_books", "collection", "production_books",
     "12", "books", "CLM-E10", "date-bound 2026-12-15"),
    ("nfl_prod_markets", "collection", "production_markets",
     "3", "markets", "CLM-E10", "date-bound 2026-12-15"),
    ("nfl_prod_close_covered", "collection", "close_covered_games",
     "27", "games", "CLM-E10", "date-bound 2026-12-15"),
    ("nfl_prod_captures", "collection", "raw_captures",
     "65", "captures", "CLM-E10",
     "raw content-addressed captures, all parsed (newest 2026-12-15T01:16:16Z)"),
    ("nfl_polls_done", "collection", "polls_completed_at_cut",
     "65", "polls", "CS-6",
     "completed polls at the 2026-12-15 evidence cut (source doc CS-6; not a CLM row)"),
    ("nfl_polls_planned", "collection", "polls_planned_at_cut",
     "184", "polls", "CS-6",
     "still planned (future) at the cut — the full window was NOT completed "
     "(source doc CS-6; not a CLM row)"),
    ("nfl_window_authorized_days", "collection", "authorized_window_days",
     "30", "days", "CLM-E08",
     "design parameter: immutable 30-day expiry, no renewal path"),
    ("nfl_window_observed_days", "collection", "observed_window_days",
     "7", "days", "CLM-E09",
     "date-bound: ~7 days elapsed at the cut; future days were not operated"),
    ("nfl_recon_match", "collection", "daily_reconciliation_match",
     "8", "of 8", "CLM-E09",
     "daily credit-reconciliation identity MATCH on every daily summary (12-08..12-15)"),
    ("nfl_softcap_alerts", "collection", "soft_cap_alerts",
     "5", "alerts", "CLM-E09", "cumulative by-design soft-cap alerts (alert-and-proceed)"),
    ("nfl_missed_polls", "collection", "missed_polls",
     "0", "polls", "CLM-E09", "date-bound observed window"),
    ("nfl_cap_breaches", "collection", "hard_cap_breaches",
     "0", "breaches", "CLM-E09", "date-bound observed window"),
    ("auth_credits", "collection", "authorization_credits",
     "1000", "credits", "CLM-E08",
     "design parameter: production authorization; no live burn figures published"),
    ("cs6_plan_games", "collection", "planned_games",
     "63", "games", "CS-6",
     "strategy-B plan for the full window (planned duration; source doc CS-6)"),
    ("cs6_plan_windows", "collection", "planned_windows",
     "25", "windows", "CS-6", "planned coverage (source doc CS-6)"),
    ("cs6_plan_polls", "collection", "planned_polls",
     "232", "polls", "CS-6",
     "~232 polls estimated (planned duration; source doc CS-6)"),
    ("cs6_plan_credits", "collection", "planned_credits",
     "696", "credits", "CS-6",
     "~696 credits estimated (design-parameter phrasing; a refuted ~200-300/mo "
     "claim; source doc CS-6)"),
    # --- CS-5 measured costs (section: correctness) ---
    ("cs5_stale_pct", "correctness", "stale_artifact_share",
     "31.6", "%", "CS-5", "~31.6% of odds rows were >12h stale artifacts"),
    ("cs5_anomalous_commence", "correctness", "anomalous_commence_values",
     "140", "values", "CS-5",
     "anomalous commence_time values found; provider stamp never trusted for freshness"),
    ("cs5_tz_swing", "correctness", "tz_ambiguity_swing",
     "11", "factor", "CLM-C08",
     "+/-5h batch-stamp ambiguity swung pool-movement measurements ~11x"),
    ("cs5_safe_cutoff_cost", "correctness", "safe_cutoff_observation_loss",
     "40", "%", "CS-5",
     "conservative +5h safe-cutoff costs ~40% of first-Out observations as leakage-control "
     "expense (observation loss, not signal destruction)"),
    # --- M16 reliability audit: EXCLUDED from the public candidate
    # (SPORTS-06.1 owner decision D1/D2: conditional stats.nba.com-lineage
    # sample count and underpowered/calibration findings; register CLM-C09).
    # The private register retains the values; the engineering lesson
    # (stated power limits; calibration failure modes) stays in methodology.
    # --- Scale / context rows added after review RD-M2/RS-m6: every
    #     displayed historical value now traces to a committed register row.
    ("scale_nba_span", "coverage", "nba_archive_span",
     "2010-11…2026-27", "season span", "CLM-A01",
     "17-season historical archive span"),
    ("scale_nfl_span", "coverage", "nfl_schedule_span",
     "1999–2026", "year span", "CLM-E01", "NFL schedule record span"),
    # --- stat-register scale (athletes): EXCLUDED (SPORTS-06.1 owner
    # decision D1/D2; register CLM-A02 conditional lineage).
    ("paid_books_total", "coverage", "paid_archive_books",
     "23", "books", "CLM-A03",
     "distinct books across the paid price archive"),
    ("paid_seasons_total", "coverage", "paid_archive_seasons",
     "4", "seasons", "CLM-A03",
     "seasons in the paid price archive (moneyline only)"),
    ("bootstrap_resamples", "efficiency", "bootstrap_resamples",
     "2000", "resamples", "CLM-B05",
     "convention committed in pipelines/research/efficiency_study.py and "
     "docs/methodology.md §3"),
    ("bootstrap_seed", "efficiency", "bootstrap_seed",
     "7", "seed", "CLM-B05",
     "convention committed in pipelines/research/efficiency_study.py and "
     "docs/methodology.md §3"),
    ("expected_fp_cells", "efficiency", "expected_false_positives_92cell",
     "1.5", "expected FP", "CLM-B06",
     "one-sided reading: 60 testable cells x 0.025; no formal FDR control in "
     "the historical study"),
    ("ratings_teams_wrong", "integrity", "ratings_wrong_teams",
     "30", "teams", "CS-7",
     "team ratings were wrong for all 30 teams during the corruption window"),
    ("ratings_mean_magnitude", "integrity", "ratings_mean_magnitude",
     "7.7", "mean magnitude", "CS-7",
     "mean magnitude of the wrong ratings during the corruption window"),
    ("regression_checks", "integrity", "regression_suite_checks",
     "29", "checks", "CLM-D05", "permanent regression suite check count"),
    ("regression_cases", "integrity", "regression_suite_cases",
     "20", "cases", "CLM-D05", "regression cases"),
    ("regression_runs", "integrity", "regression_suite_runs",
     "2", "runs per case", "CLM-D05", "20 cases x 2 runs, 0 fails"),
    ("impossible_tie_score", "integrity", "impossible_tie_score",
     "85–85", "tie score", "CLM-D01",
     "physically impossible final score found in the corruption window"),
    ("incident_repair_rows", "integrity", "exact_row_repair_rows",
     "35", "rows", "CLM-D02",
     "the exact-row repair plan changed exactly this many rows; a distinct "
     "claim (repair discipline, CLM-D02) from the corruption count above "
     "(CLM-D01) — same value because the repair touched exactly the "
     "corrupted rows"),
]

# manifest.csv is written by BOTH scripts/build_explorer_data.py and this
# script; both writers emit identical sorted content (determinism contract).
_MANIFEST_EXTRA = [
    ["research-figures.csv", "see rows", "HISTORICAL_AGGREGATE per row",
     "curated dashboard figure register (scripts/build_dashboard_data.py)"],
]


def _rows() -> list[list]:
    return [[fid, sec, metric, value, unit, claim, HIST, note]
            for fid, sec, metric, value, unit, claim, note in FIGURES]


def _header() -> list[str]:
    return ["figure_id", "section", "metric", "value", "unit",
            "claim_id", "provenance", "note"]


def build(write: bool = True) -> dict[str, str]:
    """Return {filename: content}; sorted rows, canonical CRLF CSV (repo convention)."""
    out: dict[str, str] = {}
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(_header())
    for r in sorted(_rows(), key=lambda x: x[0]):
        w.writerow(r)
    out["research-figures.csv"] = buf.getvalue()

    # manifest: the builder CSVs (including manifest.csv itself) +
    # research-figures.csv, sorted by name.
    names = sorted([
        "collection.csv", "efficiency.csv", "frozen.csv", "incident.csv",
        "leakage.csv", "manifest.csv", "overview.csv", "retirement.csv",
        "screening.csv", "verdict_tally.csv", "research-figures.csv",
    ])
    mbuf = io.StringIO()
    mw = csv.writer(mbuf)
    mw.writerow(["csv", "rows", "provenance_classes", "note"])
    for n in names:
        if n == "research-figures.csv":
            mw.writerow(_MANIFEST_EXTRA[0])
        elif n == "manifest.csv":
            mw.writerow([n, "see rows", "SYNTHETIC and/or HISTORICAL_AGGREGATE per row", ""])
        else:
            mw.writerow([n, "see rows",
                         "SYNTHETIC and/or HISTORICAL_AGGREGATE per row", ""])
    out["manifest.csv"] = mbuf.getvalue()

    if write:
        for name, content in out.items():
            path = EXPLORER_DATA / name
            path.write_text(content, encoding="utf-8", newline="")
    return out


def main() -> int:
    check = "--check" in sys.argv
    expected = build(write=not check)
    if check:
        bad = []
        for name, content in expected.items():
            path = EXPLORER_DATA / name
            if not path.exists() or path.read_bytes() != content.encode("utf-8"):
                bad.append(name)
        if bad:
            print(f"dashboard-data drift: {', '.join(bad)}", file=sys.stderr)
            return 1
        print("dashboard-data fidelity: clean")
        return 0
    build()
    print("wrote research-figures.csv + manifest.csv to", EXPLORER_DATA)
    return 0


if __name__ == "__main__":
    sys.exit(main())