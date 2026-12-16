"""Synthetic-labeling audit (directive §10 hard rule).

Every committed result artifact must declare its provenance class:
- ``results/sample_output/*.json``  -> top-level ``provenance`` field;
- ``results/explorer-data/*.csv``   -> a ``provenance`` column (except manifest);
- ``charts/*.svg``                  -> a provenance badge (SYNTHETIC/HISTORICAL).

No number may render without its label. Exits non-zero on any unlabeled
artifact.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_OUTPUT = REPO_ROOT / "results" / "sample_output"
EXPLORER_DATA = REPO_ROOT / "results" / "explorer-data"
CHART_DIR = REPO_ROOT / "charts"

VALID_PROVENANCE = {"SYNTHETIC", "HISTORICAL_AGGREGATE"}

# chart filename -> the provenance classes its source data actually contains.
# Derived from which explorer-data CSVs feed each chart (see the explorer
# generator's CHART_SECTION / SECTION_CSVS). This guards the C-1 class of
# bug: a chart rendering HISTORICAL_AGGREGATE rows must carry a HISTORICAL
# badge, never a pure-SYNTHETIC one.
CHART_EXPECTED_PROVENANCE = {
    "leakage_demo.svg": {"SYNTHETIC"},
    "candidate_attrition.svg": {"SYNTHETIC", "HISTORICAL"},
    "statistical_uncertainty.svg": {"SYNTHETIC"},
    "negative_results.svg": {"SYNTHETIC", "HISTORICAL"},
    "collection_budget.svg": {"SYNTHETIC"},
    "incident_lifecycle.svg": {"SYNTHETIC", "HISTORICAL"},
}


def audit() -> list[str]:
    findings: list[str] = []

    # 1. sample_output JSONs: top-level provenance.
    if SAMPLE_OUTPUT.exists():
        for p in sorted(SAMPLE_OUTPUT.glob("*.json")):
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError as e:
                findings.append(f"{p.name}: invalid JSON ({e})")
                continue
            prov = obj.get("provenance") if isinstance(obj, dict) else None
            if prov not in VALID_PROVENANCE:
                findings.append(f"{p.name}: missing/invalid provenance (got {prov!r})")

    # 2. explorer-data CSVs: provenance column (except manifest).
    if EXPLORER_DATA.exists():
        for p in sorted(EXPLORER_DATA.glob("*.csv")):
            if p.name == "manifest.csv":
                continue
            with p.open(encoding="utf-8", newline="") as fh:
                header = next(csv.reader(fh), [])
            if "provenance" not in header:
                findings.append(f"{p.name}: missing 'provenance' column")
            else:
                idx = header.index("provenance")
                with p.open(encoding="utf-8", newline="") as fh:
                    for i, row in enumerate(csv.DictReader(fh), start=2):
                        if row.get("provenance") not in VALID_PROVENANCE:
                            findings.append(
                                f"{p.name} line {i}: bad provenance {row.get('provenance')!r}")

    # 3. charts: provenance badge present AND matching the data rendered.
    if CHART_DIR.exists():
        for p in sorted(CHART_DIR.glob("*.svg")):
            text = p.read_text(encoding="utf-8")
            has_synth = "SYNTHETIC" in text
            has_hist = "HISTORICAL" in text
            if not has_synth and not has_hist:
                findings.append(f"{p.name}: no provenance badge")
                continue
            expected = CHART_EXPECTED_PROVENANCE.get(p.name)
            if expected is None:
                continue  # unknown chart: the presence check above is the guard
            if "HISTORICAL" in expected and not has_hist:
                findings.append(
                    f"{p.name}: renders HISTORICAL_AGGREGATE data but carries no "
                    f"HISTORICAL badge (pure-SYNTHETIC mislabel)")
            if "SYNTHETIC" in expected and not has_synth:
                findings.append(
                    f"{p.name}: renders SYNTHETIC data but carries no SYNTHETIC badge")


    # 4. dashboard: every figure block carries a provenance badge, and the
    #    page carries BOTH classes (historical and synthetic lanes exist).
    dash = REPO_ROOT / "dashboard" / "index.html"
    if dash.exists():
        import re as _re
        text = dash.read_text(encoding="utf-8")
        blocks = _re.findall(r'<figure class="fig".*?</figcaption>', text,
                             _re.DOTALL)
        if not blocks:
            findings.append("dashboard/index.html: no figure blocks found")
        for b in blocks:
            fid = _re.search(r'id="(fig-\d+)"', b)
            if not fid or 'badge-' not in b:
                findings.append(
                    f"dashboard/index.html: figure {fid.group(1) if fid else '?'} "
                    "carries no provenance badge")
        if "badge-hist" not in text or "badge-synth" not in text:
            findings.append("dashboard/index.html: missing HISTORICAL and/or "
                            "SYNTHETIC badge class")
    else:
        findings.append("dashboard/index.html: missing (run dashboard/generate.py)")
    return findings


def main() -> int:
    findings = audit()
    if findings:
        print(f"LABELING AUDIT: {len(findings)} finding(s)", file=sys.stderr)
        for f in findings:
            print("  " + f, file=sys.stderr)
        return 1
    print("labeling audit: clean (all result artifacts labeled)")
    return 0


if __name__ == "__main__":
    sys.exit(main())