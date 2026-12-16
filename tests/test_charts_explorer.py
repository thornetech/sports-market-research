"""Chart + explorer integrity tests.

Directive §10 lessons applied:
- every CSV export is tested with an actual parser (csv module), verifying
  column counts and values against the canonical inputs;
- plotted values are verified against canonical CSV data;
- negative plotting widths are prevented (asserted non-negative);
- provenance labels are present;
- generation is deterministic (byte-compare on regeneration).
"""

from __future__ import annotations

import csv
import io
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPLORER_DATA = REPO_ROOT / "results" / "explorer-data"
CHART_DIR = REPO_ROOT / "charts"
EXPLORER_HTML = REPO_ROOT / "explorer" / "index.html"
GEN_EXPLORER = REPO_ROOT / "explorer" / "generate_explorer.py"
GEN_CHARTS = REPO_ROOT / "charts" / "generate.py"


def _read_canonical(name: str) -> list[dict]:
    with (EXPLORER_DATA / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _extract_embedded_data() -> dict:
    """Pull the embedded DATA JSON object out of index.html."""
    html = EXPLORER_HTML.read_text(encoding="utf-8")
    m = re.search(r"const DATA = (\{.*?\});\n", html, re.DOTALL)
    assert m, "could not locate embedded DATA in index.html"
    import json
    return json.loads(m.group(1))


def _csv_escape(v) -> str:
    """Mirror of the explorer's JS csvEscape."""
    s = "" if v is None else str(v)
    if any(c in s for c in ',"\n'):
        return '"' + s.replace('"', '""') + '"'
    return s


def _replay_export(name: str, data: dict) -> str:
    """Reproduce the explorer's client-side CSV export exactly."""
    block = data[name]
    cols = block["columns"]
    lines = [",".join(_csv_escape(c) for c in cols)]
    for row in block["rows"]:
        lines.append(",".join(_csv_escape(row.get(c)) for c in cols))
    return "\n".join(lines) + "\n"


def test_embedded_data_matches_canonical_csvs():
    """The explorer's embedded data is byte-faithful to the canonical CSVs."""
    data = _extract_embedded_data()
    for csv_name, block in data.items():
        canonical = _read_canonical(csv_name)
        assert block["columns"] == (list(canonical[0].keys()) if canonical else []), csv_name
        assert len(block["rows"]) == len(canonical), csv_name
        # Value-by-value equality (order preserved: both are canonically sorted).
        for i, (emb, can) in enumerate(zip(block["rows"], canonical)):
            for col in block["columns"]:
                assert str(emb.get(col, "")) == str(can.get(col, "")), \
                    f"{csv_name} row {i} col {col}: {emb.get(col)!r} != {can.get(col)!r}"


@pytest.mark.parametrize("csv_name", [
    "overview.csv", "leakage.csv", "efficiency.csv", "screening.csv",
    "frozen.csv", "verdict_tally.csv", "retirement.csv", "collection.csv", "incident.csv",
])
def test_csv_export_roundtrip_with_actual_parser(csv_name):
    """Export reproduces the canonical rows; an actual parser reads them back
    with correct column counts and values."""
    data = _extract_embedded_data()
    exported = _replay_export(csv_name, data)
    parsed = list(csv.DictReader(io.StringIO(exported)))
    canonical = _read_canonical(csv_name)
    # Column count matches.
    assert len(parsed[0].keys()) == len(canonical[0].keys()), csv_name
    assert len(parsed) == len(canonical), csv_name
    # Values match.
    for p, c in zip(parsed, canonical):
        for col in canonical[0].keys():
            assert p[col] == str(c[col]), f"{csv_name}.{col}: {p[col]!r} != {c[col]!r}"


def test_no_negative_plot_widths():
    """No SVG rect has a negative width (directive §10 lesson)."""
    for svg_path in sorted(CHART_DIR.glob("*.svg")):
        text = svg_path.read_text(encoding="utf-8")
        for m in re.finditer(r'width="(-?[0-9.]+)"', text):
            assert float(m.group(1)) >= 0, f"{svg_path.name}: negative width {m.group(1)}"
        for m in re.finditer(r'<rect[^>]*width="([0-9.eE+-]+)"', text):
            assert float(m.group(1)) >= 0, f"{svg_path.name}: negative rect width"


def test_provenance_labels_present():
    """Every chart carries a provenance badge; every data CSV has a provenance
    column (except manifest)."""
    for svg_path in sorted(CHART_DIR.glob("*.svg")):
        text = svg_path.read_text(encoding="utf-8")
        assert ("SYNTHETIC" in text) or ("HISTORICAL" in text), svg_path.name
    for csv_path in sorted(EXPLORER_DATA.glob("*.csv")):
        if csv_path.name == "manifest.csv":
            continue
        with csv_path.open(encoding="utf-8", newline="") as fh:
            header = next(csv.reader(fh))
        assert "provenance" in header, csv_path.name


def test_negative_results_values_match_canonical():
    """The verdict-tally bar chart renders counts that match the canonical CSV."""
    svg = (CHART_DIR / "negative_results.svg").read_text(encoding="utf-8")
    tally = _read_canonical("verdict_tally.csv")
    # Each canonical count appears as a rendered value label in the chart.
    rendered_numbers = set(re.findall(r">(\d+)</text>", svg))
    for row in tally:
        assert str(row["count"]) in rendered_numbers or row["count"] == 0, \
            f"count {row['count']} for {row['verdict']} not rendered"


def test_retirement_values_match_verified_constants():
    """Historical negative-result/retirement aggregates match the verified
    evidence register (CLM-C05/C07/C10) and are labeled HISTORICAL_AGGREGATE;
    guards the published figures against drift."""
    rows = _read_canonical("retirement.csv")
    by_metric = {(r["study"], r["metric"]): r["value"] for r in rows}
    # PP1 placebo-controlled feasibility (CLM-C05).
    assert by_metric[("PP1_placebo_feasibility", "exposed_observations")] == "93105"
    assert by_metric[("PP1_placebo_feasibility", "evaluation_seasons")] == "7"
    assert by_metric[("PP1_placebo_feasibility", "decision")] == "FAIL_no_acquisition"
    # The FAIL trigger: the placebo met-or-exceeded the primary effect.
    assert float(by_metric[("PP1_placebo_feasibility", "placebo_effect")]) >= \
        float(by_metric[("PP1_placebo_feasibility", "primary_effect")])
    # Crossbook retirement (CLM-C07): attrition + RETIRE verdict.
    assert by_metric[("crossbook_retirement", "arb_instances_T0")] == "1299"
    assert by_metric[("crossbook_retirement", "arb_instances_T3f")] == "108"
    assert by_metric[("crossbook_retirement", "decision")] == "RETIRE"
    # M18 feasibility gating (CLM-C10): oracle-ceiling value EXCLUDED from
    # the public candidate (SPORTS-03.2 F-2); the decision row remains.
    assert ("M18_feasibility_gating", "oracle_ceiling") not in by_metric
    assert by_metric[("M18_feasibility_gating", "decision")] == "NOT_JUSTIFIED"
    # Every retirement row is a historical aggregate, never synthetic.
    for r in rows:
        assert r["provenance"] == "HISTORICAL_AGGREGATE"


def test_explorer_has_no_external_network_deps():
    """Runtime: no external dependencies. SPORTS-06: the only permitted
    http(s) references are the SVG xmlns namespace and the single
    navigational blob link to docs/data-provenance.md (public presentation
    policy: relative links break under Pages, where the explorer is
    deployed under /explorer/ of the site root; links are never runtime
    dependencies)."""
    html = EXPLORER_HTML.read_text(encoding="utf-8")
    refs = set(re.findall(r'https?://[^"\' )]+', html))
    allowed = {
        "http://www.w3.org/2000/svg",
        "https://github.com/thornetech/sports-market-research/blob/main/"
        "docs/data-provenance.md",
    }
    assert refs <= allowed, f"unexpected external refs: {refs - allowed}"
    # No <script src>, no <link href>, no <img src> to external resources.
    assert "<script src=" not in html
    assert "<link " not in html
    assert "<img " not in html
    # Pages-safe: no relative parent links in the generated explorer.
    assert not re.findall(r'href="\.\./', html)


def _run_generator(script: Path, *args):
    return subprocess.run([sys.executable, str(script), *args],
                          capture_output=True, text=True, cwd=REPO_ROOT)


def test_charts_deterministic():
    before = {p.name: p.read_text(encoding="utf-8") for p in CHART_DIR.glob("*.svg")}
    r = _run_generator(GEN_CHARTS)
    assert r.returncode == 0, r.stderr
    after = {p.name: p.read_text(encoding="utf-8") for p in CHART_DIR.glob("*.svg")}
    assert before == after, "chart regeneration changed bytes"


def test_explorer_deterministic():
    before = EXPLORER_HTML.read_text(encoding="utf-8")
    r = _run_generator(GEN_EXPLORER)
    assert r.returncode == 0, r.stderr
    assert EXPLORER_HTML.read_text(encoding="utf-8") == before, "explorer regeneration changed bytes"


def test_chart_check_modes_pass():
    assert _run_generator(GEN_CHARTS, "--check").returncode == 0
    assert _run_generator(GEN_EXPLORER, "--check").returncode == 0