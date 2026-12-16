"""Build the canonical results/explorer-data CSVs (single source of truth for
charts + explorer).

Two provenance classes, kept strictly separate (directive §10/§11):
- ``SYNTHETIC``          — derived from this repository's deterministic demo
                           outputs (results/sample_output/*.json) and the
                           seeded fixture dataset. Rerunnable.
- ``HISTORICAL_AGGREGATE`` — owner-cleared aggregate findings only (D-4):
                           counts, tallies, effect sizes. NO raw records,
                           book-level financials, account balances, or
                           provider data. Curated constants traced to the
                           private evidence register.

Deterministic: reads committed JSON, writes sorted CSV rows, no wall-clock.
Run: ``python3 scripts/build_explorer_data.py`` (from the repo root).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_OUTPUT = REPO_ROOT / "results" / "sample_output"
EXPLORER_DATA = REPO_ROOT / "results" / "explorer-data"

SYNTH = "SYNTHETIC"
HIST = "HISTORICAL_AGGREGATE"


def _read(name: str):
    p = SAMPLE_OUTPUT / name
    if not p.exists():
        raise SystemExit(f"missing demo output {p}; run `python -m smresearch demo` first")
    return json.loads(p.read_text(encoding="utf-8"))


def _write_csv(name: str, header: list[str], rows: list[list]) -> Path:
    EXPLORER_DATA.mkdir(parents=True, exist_ok=True)
    path = EXPLORER_DATA / name
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in sorted(rows, key=lambda x: tuple(str(c) for c in x)):
            w.writerow(r)
    return path


# --------------------------------------------------------------------------
# Curated historical aggregates (owner-cleared, D-4; aggregate-only).
# Traced to the private evidence register (SPORTS-02 EVIDENCE-MAP).
# --------------------------------------------------------------------------
HISTORICAL_SCALE = [
    ("NBA research archive", "games", 19301, "games", "17 seasons, 2010-11..2026-27"),
    ("NBA research archive", "seasons", 17, "seasons", "stored span"),
    ("Paid price archive", "provider_rows", 572638, "provider rows", "23 books, 4 seasons, moneyline only"),
    # Player-statistical-records scale: EXCLUDED (SPORTS-06.1 owner
    # decision D1/D2; register CLM-A02 conditional stats.nba.com lineage).
    ("NFL schedule records", "schedule_rows", 7548, "schedule rows", "1999-2026"),
    ("NFL research findings", "experiments", 0, "experiments", "infrastructure/governance maturity only"),
]

HISTORICAL_92CELL = [
    ("CREDIBLE+", 0), ("CREDIBLE-", 3), ("WEAK+", 22),
    ("WEAK-", 34), ("INCONCLUSIVE", 1), ("NO_BETS", 32),
]

HISTORICAL_M19 = [("preregistered_candidates", 160), ("survivors", 0)]

HISTORICAL_INCIDENT = [
    ("rows_corrupted", 35), ("rows_in_window", 311), ("winner_flips", 5),
]

HISTORICAL_RETIREMENT = [
    ("PP1_placebo_feasibility", "exposed_observations", 93105, "observations"),
    ("PP1_placebo_feasibility", "evaluation_seasons", 7, "seasons"),
    ("PP1_placebo_feasibility", "primary_effect", 0.102, "pts"),
    ("PP1_placebo_feasibility", "placebo_effect", 0.137, "pts"),
    ("PP1_placebo_feasibility", "decision_floor", 0.30, "pts"),
    ("PP1_placebo_feasibility", "decision", "FAIL_no_acquisition", "verdict"),
    ("crossbook_retirement", "arb_instances_T0", 1299, "instances"),
    ("crossbook_retirement", "events_T0", 924, "events"),
    ("crossbook_retirement", "arb_instances_T3f", 108, "instances"),
    ("crossbook_retirement", "events_T3f", 84, "events"),
    ("crossbook_retirement", "median_edge", 1.0, "pct"),
    ("crossbook_retirement", "decision", "RETIRE", "verdict"),
    ("M18_feasibility_gating", "decision", "NOT_JUSTIFIED", "verdict"),
]


def build() -> dict[str, Path]:
    written: dict[str, Path] = {}

    ingest = _read("ingest.json")
    collector = _read("collector.json")
    replay = _read("replay.json")
    efficiency = _read("efficiency_study.json")
    screening = _read("screening_study.json")
    frozen = _read("frozen_protocol.json")
    incident = _read("incident_demo.json")

    # 1. overview.csv — scope metrics (synthetic dataset + historical scale).
    rows = []
    summary = ingest.get("tables", {})
    rows.append(["synthetic_dataset", "events", _count_events(), "events", SYNTH])
    for tname in sorted(summary):
        rows.append(["synthetic_dataset", f"{tname}_rows", summary[tname]["inserted"], "rows", SYNTH])
    for domain, metric, value, unit, note in HISTORICAL_SCALE:
        rows.append([domain, metric, value, unit, HIST])
    written["overview.csv"] = _write_csv(
        "overview.csv", ["domain", "metric", "value", "unit", "provenance"], rows)

    # 2. leakage.csv — naive vs point-in-time (synthetic demo).
    lrows = []
    for analysis in ("naive", "correct"):
        block = replay[analysis]
        for metric in ("accuracy", "log_loss", "brier", "n"):
            v = block.get(metric)
            if v is not None:
                lrows.append([analysis, metric, round(v, 6) if isinstance(v, float) else v, SYNTH])
    subset = replay.get("leakage_subset", {})
    if subset.get("scored"):
        for metric in ("accuracy", "log_loss"):
            lrows.append(["leakage_subset_naive", metric, round(subset["naive"][metric], 6), SYNTH])
            lrows.append(["leakage_subset_correct", metric, round(subset["correct"][metric], 6), SYNTH])
    written["leakage.csv"] = _write_csv(
        "leakage.csv", ["analysis", "metric", "value", "provenance"], lrows)

    # 3. efficiency.csv — cell effects + CIs (synthetic).
    erows = []
    for c in efficiency.get("cells", []):
        erows.append([c["cell"], c["n"], c["effect"], c["ci_lo"], c["ci_hi"], c["verdict"], SYNTH])
    written["efficiency.csv"] = _write_csv(
        "efficiency.csv", ["cell", "n", "effect", "ci_lo", "ci_hi", "verdict", "provenance"], erows)

    # 4. screening.csv — candidate attrition (synthetic) + historical M19.
    srows = []
    for c in screening.get("registry", []):
        srows.append([c["candidate_id"], c["kind"], c["effect"], c["p_value"],
                      c["q_value"], c["verdict"], SYNTH])
    for metric, value in HISTORICAL_M19:
        srows.append([f"historical_{metric}", "historical", "", "", "", str(value), HIST])
    written["screening.csv"] = _write_csv(
        "screening.csv", ["candidate", "kind", "effect", "p_value", "q_value", "verdict", "provenance"], srows)

    # 5. frozen.csv — frozen-protocol hypotheses (synthetic).
    frows = []
    for h in frozen.get("hypotheses", []):
        frows.append([h["id"], h["season"], h["n"], h["effect"], h["ci_lo"], h["ci_hi"],
                      h["verdict"], SYNTH])
    written["frozen.csv"] = _write_csv(
        "frozen.csv", ["id", "season", "n", "effect", "ci_lo", "ci_hi", "verdict", "provenance"], frows)

    # 6. collection.csv — collector window outcomes + budget (synthetic).
    crows = []
    rep = collector.get("report", {})
    for w in rep.get("per_window", []):
        crows.append([w["window_id"], w["outcome"], w.get("attempts", 0),
                      w.get("charged", 0.0), w.get("observations", 0), SYNTH])
    crows.append(["__budget__", f"spent={rep.get('credits_spent')}", "", "", "", SYNTH])
    crows.append(["__budget__", f"remaining={rep.get('credits_remaining')}", "", "", "", SYNTH])
    written["collection.csv"] = _write_csv(
        "collection.csv", ["window_id", "outcome", "attempts", "charged", "observations", "provenance"], crows)

    # 7. incident.csv — findings by defect class (synthetic) + historical scale.
    irows = []
    for cls, count in sorted(incident.get("findings_by_class", {}).items()):
        irows.append([cls, count, "critical", SYNTH])
    irows.append(["__repair__", incident.get("repair_applied_rows", 0), "info", SYNTH])
    irows.append(["__byte_identity_restored__", int(incident.get("byte_identity_restored", False)), "info", SYNTH])
    for metric, value in HISTORICAL_INCIDENT:
        irows.append([f"historical_{metric}", value, "info", HIST])
    written["incident.csv"] = _write_csv(
        "incident.csv", ["item", "value", "severity", "provenance"], irows)

    # 8. verdict_tally.csv — synthetic efficiency tally + historical 92-cell.
    vrows = []
    for verdict, count in sorted(efficiency.get("tally", {}).items()):
        vrows.append(["synthetic_efficiency", verdict, count, SYNTH])
    for verdict, count in HISTORICAL_92CELL:
        vrows.append(["historical_92cell", verdict, count, HIST])
    written["verdict_tally.csv"] = _write_csv(
        "verdict_tally.csv", ["study", "verdict", "count", "provenance"], vrows)

    # 9. retirement.csv — historical negative-result/retirement studies
    # (PP1 placebo-controlled feasibility, crossbook retirement, M18 feasibility
    # gating). Aggregate findings only; register CLM-C05/C07/C10.
    rrows = []
    for study, metric, value, unit in HISTORICAL_RETIREMENT:
        rrows.append([study, metric, value, unit, HIST])
    written["retirement.csv"] = _write_csv(
        "retirement.csv", ["study", "metric", "value", "unit", "provenance"], rrows)

    # 10. manifest.csv — provenance map for every CSV. Both writers of this
    # file (here and scripts/build_dashboard_data.py) emit IDENTICAL sorted
    # content, including research-figures.csv and manifest.csv itself, so
    # regeneration is drift-free regardless of which writer runs last.
    _MANIFEST_NAMES = [
        "collection.csv", "efficiency.csv", "frozen.csv", "incident.csv",
        "leakage.csv", "manifest.csv", "overview.csv", "research-figures.csv",
        "retirement.csv", "screening.csv", "verdict_tally.csv",
    ]
    mrows = []
    for name in _MANIFEST_NAMES:
        if name == "research-figures.csv":
            mrows.append([name, "see rows", "HISTORICAL_AGGREGATE per row",
                          "curated dashboard figure register (scripts/build_dashboard_data.py)"])
        else:
            mrows.append([name, "see rows",
                          "SYNTHETIC and/or HISTORICAL_AGGREGATE per row", ""])
    written["manifest.csv"] = _write_csv(
        "manifest.csv", ["csv", "rows", "provenance_classes", "note"], mrows)

    return written


def _count_events() -> int:
    """Event count from the ingest demo output (synthetic dataset scope)."""
    ingest = _read("ingest.json")
    return ingest.get("tables", {}).get("events", {}).get("inserted", 0)


if __name__ == "__main__":
    written = build()
    print("wrote", len(written), "CSVs to", EXPLORER_DATA)
    for name, path in sorted(written.items()):
        print(" ", name, path.stat().st_size, "bytes")