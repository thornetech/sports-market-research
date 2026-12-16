"""Dashboard integrity tests (SPORTS-03 directive §13).

Covers, against the ACTUAL generated artifact and canonical CSVs:
- regeneration fidelity (byte-compare);
- source-to-visualization numerical fidelity (tables + SVG labels);
- provenance classification (every figure badged; both classes present);
- required research limitations (mandatory disclosures present);
- historical vs synthetic separation (badges + separate lanes);
- population accounting (crossbook instances/events never merged);
- CSV schema consistency + export value correctness via an independent
  csv-module parser replaying the client-side export logic;
- chart geometry (positive widths, in-bounds markers, positive viewBox);
- source-link correctness (relative links resolve in-repo);
- invalid-data rejection (negative controls on the invariant validator);
- no external runtime dependencies;
- accessibility assertions that are reliable from static HTML.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DASH_HTML = REPO_ROOT / "dashboard" / "index.html"
EXPLORER_DATA = REPO_ROOT / "results" / "explorer-data"


def _load_gen():
    spec = importlib.util.spec_from_file_location(
        "dashboard_generate", REPO_ROOT / "dashboard" / "generate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def gen():
    return _load_gen()


@pytest.fixture(scope="module")
def html() -> str:
    return DASH_HTML.read_text(encoding="utf-8")


def _embedded_data(html_text: str) -> dict:
    m = re.search(r"window\.DASH_DATA = (\{.*?\});</script>", html_text,
                  re.DOTALL)
    assert m, "embedded DASH_DATA not found"
    return json.loads(m.group(1))


def _csv_escape(v) -> str:
    """Mirror of the dashboard JS csvEscape."""
    s = "" if v is None else str(v)
    if any(c in s for c in ',"\n'):
        return '"' + s.replace('"', '""') + '"'
    return s


def _replay_export(name: str, data: dict) -> str:
    block = data[name]
    cols = block["columns"]
    lines = [",".join(_csv_escape(c) for c in cols)]
    for row in block["rows"]:
        lines.append(",".join(_csv_escape(row.get(c)) for c in cols))
    return "\n".join(lines) + "\n"


def _figure_blocks(html_text: str) -> list[str]:
    return re.findall(r'<figure class="fig".*?</figure>', html_text, re.DOTALL)


# --------------------------------------------------------------------------
# Regeneration fidelity
# --------------------------------------------------------------------------

def test_regeneration_fidelity(gen, html):
    assert gen.build_html() == html, "dashboard/index.html is stale; " \
        "run python3 dashboard/generate.py"


def test_validate_passes_on_committed_data(gen):
    gen.validate()  # must not raise


# --------------------------------------------------------------------------
# No external runtime dependencies
# --------------------------------------------------------------------------

def test_no_external_runtime_dependencies(html):
    assert "<script src=" not in html
    assert "<link rel=\"stylesheet\"" not in html
    assert "@import" not in html
    assert "fetch(" not in html
    assert "XMLHttpRequest" not in html
    assert "cdn." not in html
    # no script/link/img resource URLs pointing off-document. SPORTS-06:
    # the only first-party external hrefs permitted are navigational links
    # to this repository's blob view and the deployed Pages explorer
    # (public presentation policy: relative "../" links break under Pages,
    # where the dashboard is the site root; links are never runtime
    # dependencies).
    allowed_prefixes = (
        "https://github.com/thornetech/sports-market-research/blob/main/",
        "https://thornetech.github.io/sports-market-research/",
    )
    for m in re.finditer(r'(?:src|href)="(https?://[^"]+)"', html):
        url = m.group(1)
        assert url.startswith(allowed_prefixes) \
            or "nflverse.com" in url or "sportsdataverse.org" in url, \
            f"unexpected external resource URL: {url}"


# --------------------------------------------------------------------------
# Provenance classification
# --------------------------------------------------------------------------

def test_every_figure_badged(html):
    blocks = _figure_blocks(html)
    assert len(blocks) == 24
    for b in blocks:
        fid = re.search(r'id="(fig-\d+)"', b).group(1)
        assert "badge-hist" in b or "badge-synth" in b, f"{fid} unbadged"


def test_both_provenance_classes_present(html):
    assert "badge-hist" in html and "badge-synth" in html
    # synthetic-only figures must not carry a HISTORICAL badge and vice versa
    for num, expect_hist in (("06", False), ("09", False), ("16", False),
                             ("21", False), ("15", False), ("23", False),
                             ("01", True), ("10", True), ("13", True),
                             ("22", True), ("17", True), ("18", True)):
        b = next(b for b in _figure_blocks(html)
                 if f'id="fig-{num}"' in b)
        has_hist = "badge-hist" in b
        assert has_hist == expect_hist, f"fig-{num} badge mismatch"


def test_research_figures_traceable():
    with (EXPLORER_DATA / "research-figures.csv").open(
            encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows
    for r in rows:
        assert r["provenance"] == "HISTORICAL_AGGREGATE"
        assert r["claim_id"].startswith("CLM-") or r["claim_id"] in \
            {"CS-5", "CS-6", "CS-7"}, r["figure_id"]


# --------------------------------------------------------------------------
# Source-to-visualization numerical fidelity
# --------------------------------------------------------------------------

def _fig_table_rows(html_text: str, fid: str, csv_name: str) -> list[list[str]]:
    b = next(b for b in _figure_blocks(html_text) if f'id="{fid}"' in b)
    m = re.search(
        r'Underlying data — ' + re.escape(csv_name) + r'.*?<tbody>(.*?)</tbody>',
        b, re.DOTALL)
    assert m, f"{fid}: no underlying table for {csv_name}"
    return [[td for td in re.findall(r"<td>(.*?)</td>", tr)]
            for tr in re.findall(r"<tr>(.*?)</tr>", m.group(1), re.DOTALL)]


def test_fig01_tally_table_matches_csv(html):
    with (EXPLORER_DATA / "verdict_tally.csv").open(
            encoding="utf-8", newline="") as fh:
        canon = [r for r in csv.DictReader(fh)
                 if r["study"] == "historical_92cell"]
    rows = _fig_table_rows(html, "fig-01", "verdict_tally.csv")
    assert len(rows) == len(canon) == 6
    for row, c in zip(sorted(rows, key=lambda r: r[1]),
                      sorted(canon, key=lambda r: r["verdict"])):
        assert row == [c["study"], c["verdict"], c["count"], c["provenance"]]


def test_fig01_svg_legend_counts(html):
    b = next(b for b in _figure_blocks(html) if 'id="fig-01"' in b)
    for token in ("CREDIBLE+ (0)", "CREDIBLE- (3)", "WEAK+ (22)",
                  "WEAK- (34)", "INCONCLUSIVE (1)", "NO_BETS (32)"):
        assert token in b, token


def test_fig10_pp1_values(html):
    b = next(b for b in _figure_blocks(html) if 'id="fig-10"' in b)
    assert "+0.102 pts" in b and "+0.137 pts" in b and "0.300 pts" in b
    assert "93,105 exposed observations" in b and "7 seasons" in b


def test_fig13_attrition_separate_populations(html):
    b = next(b for b in _figure_blocks(html) if 'id="fig-13"' in b)
    for token in ("1,299", "108", "924", "84"):
        assert token in b, token
    # instances and events never merged into a summed total
    assert "1,407" not in b and "2,223" not in b
    assert "never summed" in b

def test_fig12_no_invented_ci(html):
    b = next(b for b in _figure_blocks(html) if 'id="fig-12"' in b)
    assert "no interval in demo register" in b
    # point-only row drawn as a diamond marker (path), CI rows as lines
    assert "<path d=\"M" in b
    assert "SYNTHETIC" in b


def test_fig22_nfl_zero_findings_and_separation(html):
    b = next(b for b in _figure_blocks(html) if 'id="fig-22"' in b)
    assert "ZERO research findings" in b
    assert "never summed with production" in b
    assert "13,688" in b and "72,818" in b


def test_scale_kpis_formatted(html):
    assert '<span class="kpi-v">19,301</span>' in html
    assert '<span class="kpi-v">572,638</span>' in html
    assert '<span class="kpi-v">7,548</span>' in html
    assert '<span class="kpi-v">160</span>' in html

def test_explorer_section_populated(html):
    assert 'id="dash-search"' in html
    assert 'id="dash-prov"' in html
    assert 'id="dash-reset"' in html
    assert html.count('class="fig-table ds-table"') == 10
    assert 'href="https://thornetech.github.io/sports-market-research/explorer/"' in html


# --------------------------------------------------------------------------
# Required research limitations
# --------------------------------------------------------------------------

def test_mandatory_disclosures_present(html):
    fig01 = next(b for b in _figure_blocks(html) if 'id="fig-01"' in b)
    assert "NOT proof of efficiency" in fig01 or "not proof of market efficiency" in fig01
    assert "multiplicity control" in fig01
    meth = re.findall(r'<details class="meth">.*?</details>', html, re.DOTALL)
    assert len(meth) >= 24, "every figure must carry a methodology disclosure"
    joined = " ".join(meth)
    # "underpowered" (M16 reliability audit) is EXCLUDED content per owner
    # decision D1/D2 (SPORTS-06.1); the exclusion disclosure is pinned in
    # test_footer_attributions below instead.
    for token in ("bootstrap", "BH-FDR", "placebo", "agent-disjoint"):
        assert token.lower() in joined.lower(), token


def test_footer_attributions(html):
    assert "nflverse" in html and "CC BY 4.0" in html
    assert "SportsDataverse" in html
    assert "not a gambling product" in html
    # SPORTS-06.1 exclusion disclosure (owner decision D1/D2): the footer
    # must state that the remaining conditional stats.nba.com-lineage
    # measurements are excluded from the publication.
    assert "excluded from this publication (owner decision SPORTS-06.1)" in html


# --------------------------------------------------------------------------
# CSV export correctness (independent parser)
# --------------------------------------------------------------------------

def test_csv_export_roundtrip(html):
    data = _embedded_data(html)
    for name, block in data.items():
        if name == "manifest.csv":
            continue
        out = _replay_export(name, data)
        parsed = list(csv.reader(io.StringIO(out)))
        assert parsed[0] == block["columns"]
        assert len(parsed) == len(block["rows"]) + 1
        for prow, erow in zip(parsed[1:], block["rows"]):
            assert len(prow) == len(block["columns"])
            for c, v in zip(block["columns"], erow):
                idx = block["columns"].index(c)
                assert prow[idx] == ("" if erow[c] is None else str(erow[c]))
        if "provenance" in block["columns"]:
            idx = block["columns"].index("provenance")
            for prow in parsed[1:]:
                assert prow[idx] in {"SYNTHETIC", "HISTORICAL_AGGREGATE"}


def test_export_precision_matches_source(html):
    data = _embedded_data(html)
    with (EXPLORER_DATA / "retirement.csv").open(
            encoding="utf-8", newline="") as fh:
        canon = list(csv.DictReader(fh))
    out = _replay_export("retirement.csv", data)
    parsed = list(csv.reader(io.StringIO(out)))
    header = parsed[0]
    for c in canon:
        row = next(p for p in parsed[1:]
                   if p[header.index("study")] == c["study"]
                   and p[header.index("metric")] == c["metric"])
        assert row[header.index("value")] == c["value"]


# --------------------------------------------------------------------------
# Chart geometry
# --------------------------------------------------------------------------

def test_svg_geometry_positive(html):
    svgs = re.findall(r'<svg[^>]*viewBox="0 0 ([\d.]+) ([\d.]+)"[^>]*>(.*?)</svg>',
                      html, re.DOTALL)
    assert len(svgs) >= 30
    for vw, vh, body in svgs:
        w, h = float(vw), float(vh)
        assert w > 0 and h > 0
        for mw in re.findall(r'<rect[^>]*width="([-\d.]+)"', body):
            assert float(mw) >= 0, f"negative rect width in {w}x{h} svg"
        for cx, cy in re.findall(r'<circle cx="([-\d.]+)" cy="([-\d.]+)"', body):
            assert -1 <= float(cx) <= w + 1 and -1 <= float(cy) <= h + 1

def test_mobile_variants_pair_with_desktop(html):
    assert html.count('class="chart-desktop"') == html.count(
        'class="chart-mobile"')
    assert html.count('class="chart-desktop"') == 17


# --------------------------------------------------------------------------
# Source links
# --------------------------------------------------------------------------

def test_pages_safe_link_surface(html):
    """SPORTS-06 public presentation policy (Pages-safe link surface).

    The dashboard deploys as the GitHub Pages site root with the explorer
    under /explorer/; relative "../" links resolve outside the site there.
    Pin the policy: no relative parent links; every absolute blob link
    targets a file committed in this repository; every in-page anchor
    resolves to an id.
    """
    assert not re.findall(r'href="\.\./', html), \
        "relative '../' link in dashboard HTML breaks under Pages"
    base = "https://github.com/thornetech/sports-market-research/blob/main/"
    for path in re.findall(r'href="' + re.escape(base) + r'([^"]+)"', html):
        assert (REPO_ROOT / path).exists(), f"blob link target missing: {path}"
    ids = set(re.findall(r'id="([^"]+)"', html))
    for anchor in re.findall(r'href="#([^"]+)"', html):
        assert anchor in ids, f"broken anchor: #{anchor}"


# --------------------------------------------------------------------------
# Invalid-data rejection (negative controls)
# --------------------------------------------------------------------------

def test_validator_rejects_bad_tally(gen):
    orig = {k: v for k, v in gen.ROWS.items()}
    try:
        gen.ROWS["verdict_tally.csv"] = [
            dict(r) for r in gen.ROWS["verdict_tally.csv"]]
        for r in gen.ROWS["verdict_tally.csv"]:
            if r["study"] == "historical_92cell" and r["verdict"] == "CREDIBLE+":
                r["count"] = "5"
        with pytest.raises(AssertionError):
            gen.validate()
    finally:
        gen.ROWS = orig


def test_validator_rejects_bad_family_sum(gen):
    orig = {k: v for k, v in gen.ROWS.items()}
    try:
        gen.ROWS["research-figures.csv"] = [dict(r) for r in gen.ROWS[
            "research-figures.csv"]]
        gen.FIG = {r["figure_id"]: r for r in gen.ROWS["research-figures.csv"]}
        for r in gen.ROWS["research-figures.csv"]:
            if r["figure_id"] == "screen_family_second_order":
                r["value"] = "90"
        with pytest.raises(AssertionError):
            gen.validate()
    finally:
        gen.ROWS = orig
        gen.FIG = {r["figure_id"]: r for r in gen.ROWS["research-figures.csv"]}


def test_validator_rejects_pp1_ordering(gen):
    orig = {k: v for k, v in gen.ROWS.items()}
    try:
        gen.ROWS["retirement.csv"] = [dict(r) for r in gen.ROWS[
            "retirement.csv"]]
        for r in gen.ROWS["retirement.csv"]:
            if r["study"] == "PP1_placebo_feasibility" and \
                    r["metric"] == "placebo_effect":
                r["value"] = "0.05"
        with pytest.raises(AssertionError):
            gen.validate()
    finally:
        gen.ROWS = orig


# --------------------------------------------------------------------------
# Accessibility (static-HTML assertions only)
# --------------------------------------------------------------------------

def test_accessibility_basics(html):
    assert '<html lang="en">' in html
    assert 'class="skip"' in html
    assert '<nav class="side" id="sideNav" aria-label="Dashboard sections">' in html
    assert html.count("<h1") == 1
    # heading order: no level skipped between consecutive headings
    levels = [int(m) for m in re.findall(r"<h([1-6])", html)]
    prev = 0
    for lv in levels:
        assert lv <= prev + 1 or prev == 0, f"heading level jump {prev}->{lv}"
        prev = lv
    # figures labelled by their caption
    for b in _figure_blocks(html):
        fid = re.search(r'id="(fig-\d+)"', b).group(1)
        assert f'aria-labelledby="{fid}-cap"' in b
        assert f'id="{fid}-cap"' in b
    # tables carry captions or are inside labelled details
    for m in re.finditer(r'<table class="fig-table[^>]*>(.*?)</table>', html,
                         re.DOTALL):
        assert "<caption>" in m.group(1), "fig-table without caption"
    # every button declares a type
    for b in re.findall(r"<button(?! type=)", html):
        pytest.fail("button without type attribute found")
    assert 'role="status"' in html  # live region for export feedback


def test_fig17_lanes_separated(html):
    b = next(b for b in _figure_blocks(html) if 'id="fig-17"' in b)
    lanes = re.findall(r'<div class="lane"><h3>.*?</ol></div>', b, re.DOTALL)
    assert len(lanes) == 2
    hist_lane = next(l for l in lanes if "badge-hist" in l)
    synth_lane = next(l for l in lanes if "badge-synth" in l)
    assert "35 of 311" in hist_lane
    assert "rows)" in synth_lane
    # the synthetic lane must not claim the 13-class catalog attribution
    assert "13-class" not in synth_lane


def test_fig18_catalog_attribution_correct(html):
    b = next(b for b in _figure_blocks(html) if 'id="fig-18"' in b)
    assert "13 classes" in b and "3 detection classes" in b
    assert "fixtures/artifacts.py" in b


def test_review_remediation_content_present(html):
    assert "plain-question" in html
    assert "How to read the verdicts" in html
    assert "E[FP] = n·α" in html or "E[FP]" in html
    assert "Holm-Bonferroni" in html
    assert "ISO-week block bootstrap" in html
    assert "Glossary" in html and "LOSO" in html
    assert "https://github.com/thornetech/sports-market-research/blob/main/docs/methodology.md" in html
    assert "https://github.com/thornetech/sports-market-research/blob/main/docs/limitations.md" in html
    assert "https://github.com/thornetech/sports-market-research/blob/main/docs/case-studies/cs-2-self-correction.md" in html
    assert "off-scale: effect" in html  # FIG 09 probe visibility
    assert "amber accent = historical guard" in html  # FIG 20 legend cue
    assert "smr-theme" in html and "sports03-theme" not in html
    assert 'fill="#ffffff"' not in html  # FIG 21 labels moved outside rects


def test_explorer_tables_have_captions(html):
    tables = re.findall(r'<table class="fig-table ds-table"[^>]*>(.*?)</table>',
                        html, re.DOTALL)
    assert len(tables) == 10
    for t in tables:
        assert "<caption>" in t


def test_manifest_matches_directory_and_embed(html):
    """RD-m8: manifest.csv reconciles with the directory and the embed."""
    with (EXPLORER_DATA / "manifest.csv").open(encoding="utf-8",
                                               newline="") as fh:
        listed = {r["csv"] for r in csv.DictReader(fh)}
    on_disk = {p.name for p in EXPLORER_DATA.glob("*.csv")}
    assert listed == on_disk, "manifest.csv out of sync with results/explorer-data"
    embedded = set(_embedded_data(html).keys())
    assert embedded == on_disk, "embedded DASH_DATA out of sync with directory"


# --------------------------------------------------------------------------
# SPORTS-03.1 regression controls
# --------------------------------------------------------------------------

def _fig_export_payloads(html_text: str) -> dict:
    m = re.search(r"window\.DASH_FIG_EXPORTS = (\{.*?\});</script>",
                  html_text, re.DOTALL)
    assert m, "embedded DASH_FIG_EXPORTS not found"
    return json.loads(m.group(1))


def test_fig11_synthetic_demo_rendered(html):
    b = next(b for b in _figure_blocks(html) if 'id="fig-11"' in b)
    svg = re.search(r'<div class="chart-desktop">(.*?)</div>', b, re.DOTALL)
    assert svg and "nats" not in svg.group(1), \
        "FIG 11 chart must not carry log-loss units"
    assert "+0.410 r" in b and "-0.280 r" in b
    assert "0 = no association" in b
    assert "SYNTHETIC" in b and "synthetic" in b


def test_validator_rejects_wrong_metric_unit(gen):
    """Each mutation must trip the audit on its own (FIG assert vs map loop)."""
    orig = {k: v for k, v in gen.ROWS.items()}
    mutations = (
        ("clv_range_lo", "percent"),                # METRIC_UNIT map path
        ("cs5_tz_swing", "percentage"),             # METRIC_UNIT map path
        ("nfl_baseline_ml_gap", "percent"),        # METRIC_UNIT map path
    )
    try:
        for fid, bad_unit in mutations:
            gen.ROWS["research-figures.csv"] = [
                dict(r) for r in orig["research-figures.csv"]]
            gen.FIG = {r["figure_id"]: r
                       for r in gen.ROWS["research-figures.csv"]}
            for r in gen.ROWS["research-figures.csv"]:
                if r["figure_id"] == fid:
                    r["unit"] = bad_unit
            with pytest.raises(AssertionError):
                gen.validate()
    finally:
        gen.ROWS = orig
        gen.FIG = {r["figure_id"]: r for r in gen.ROWS["research-figures.csv"]}



def test_f2_exclusion_control_fires_on_reintroduction(gen):
    """R032S-01: prove the F-2 regression asserts actually fire.

    Re-introducing ANY excluded measurement row (M20 metrics or the M18
    oracle ceiling) must trip validate() — the control is only as good as
    its negative proof.
    """
    excluded_figs = (
        "m20_original_blind_spot", "m20_corrected_blind_spot",
        "m20_star_diff_effect", "m20_star_diff_ci_lo",
        "m20_star_diff_ci_hi", "m20_market_increment",
        "m20_market_increment_ci_lo", "m20_market_increment_ci_hi",
        "m20_near_tip_gain",
    )
    orig = {k: v for k, v in gen.ROWS.items()}
    try:
        for gone in excluded_figs:
            gen.ROWS["research-figures.csv"] = [
                dict(r) for r in orig["research-figures.csv"]]
            gen.ROWS["research-figures.csv"].append(
                {"figure_id": gone, "metric": gone, "value": "0",
                 "unit": "nats/game", "provenance": "HISTORICAL_AGGREGATE"})
            gen.FIG = {r["figure_id"]: r
                       for r in gen.ROWS["research-figures.csv"]}
            with pytest.raises(AssertionError):
                gen.validate()
        # oracle_ceiling re-introduction into retirement.csv
        gen.ROWS["research-figures.csv"] = [
            dict(r) for r in orig["research-figures.csv"]]
        gen.FIG = {r["figure_id"]: r
                   for r in gen.ROWS["research-figures.csv"]}
        gen.ROWS["retirement.csv"] = [
            dict(r) for r in orig["retirement.csv"]]
        gen.ROWS["retirement.csv"].append(
            # SPORTS-04: deliberately FICTIONAL sentinel value — the real
            # excluded M18 oracle-ceiling measurement is never committed,
            # not even inside a negative-control fixture. The guard fires
            # on row PRESENCE, so the value is irrelevant to the control.
            {"study": "M18_feasibility_gating", "metric": "oracle_ceiling",
             "value": "99999.0", "unit": "pp",
             "provenance": "HISTORICAL_AGGREGATE"})
        with pytest.raises(AssertionError):
            gen.validate()
    finally:
        gen.ROWS = orig
        gen.FIG = {r["figure_id"]: r for r in gen.ROWS["research-figures.csv"]}


def test_figure_exports_exact_population(gen, html):
    embedded = _fig_export_payloads(html)
    cols = ["dataset", "identifier", "metric", "value", "unit",
            "provenance", "interpretation", "claim_id"]
    checked = 0
    for f in gen.FIGS:
        if not f.get("sources"):
            continue
        payload = embedded[f"fig-{f['num']}"]
        assert payload["columns"] == cols
        expected_n = sum(
            len([r for r in gen.ROWS[cn] if (p(r) if p else True)])
            for cn, p in f["sources"])
        assert len(payload["rows"]) == expected_n, f["num"]
        assert payload == gen.fig_export_payload(f), f["num"]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        for row in payload["rows"]:
            w.writerow(row)
        parsed = list(csv.reader(io.StringIO(buf.getvalue())))
        assert len(parsed) == expected_n + 1
        for prow in parsed[1:]:
            assert len(prow) == 8
            assert prow[5] in {"SYNTHETIC", "HISTORICAL_AGGREGATE"}
            assert prow[4], "unit missing in figure export"
        checked += 1
    assert checked >= 15


def test_fig01_export_excludes_synthetic(gen, html):
    payload = _fig_export_payloads(html)["fig-01"]
    assert len(payload["rows"]) == 6
    joined = " ".join(str(row) for row in payload["rows"])
    assert "synthetic_efficiency" not in joined
    assert all(row[1].startswith("historical_92cell:") for row in payload["rows"])


def test_fig13_export_crossbook_only(gen, html):
    payload = _fig_export_payloads(html)["fig-13"]
    assert payload["rows"]
    assert all(row[1].startswith("crossbook_retirement:")
               for row in payload["rows"])


def test_fig11_synthetic_has_no_export(gen, html):
    """FIG 11/12 are synthetic demos: no historical export, no button."""
    exports = _fig_export_payloads(html)
    assert "fig-11" not in exports and "fig-12" not in exports
    b = next(b for b in _figure_blocks(html) if 'id="fig-11"' in b)
    assert "data-figexport" not in b


def test_landing_positioning(html):
    assert "An investigation into data quality" in html
    assert "how apparent patterns survive increasingly rigorous testing" in html
    assert "beat these historical sports markets" not in html
    assert "establishes, within bounded per-cell power" not in html
    assert "preregistration, multiplicity accounting" in html


def test_no_provider_reconstruction(html):
    """F-2 regression: no raw provider rows / book names / excluded sources."""
    low = html.lower()
    for name in ("fanatics", "draftkings", "bovada", "draftkers", "betmgm",
                 "pointsbet", "caesars", "sportsbookreview",
                 "injuries_2010_2020"):
        assert name not in low, f"provider/excluded-source token in HTML: {name}"
    assert '"american"' not in html and '"price"' not in html, \
        "raw odds-shaped columns leaked into embedded data"


def test_no_provider_reconstruction_explorer():
    """R031Rights-5: the absence pin covers the explorer surface too."""
    exp = (REPO_ROOT / "explorer" / "index.html").read_text(
        encoding="utf-8").lower()
    for name in ("fanatics", "draftkings", "bovada", "draftkers", "betmgm",
                 "pointsbet", "caesars", "sportsbookreview",
                 "injuries_2010_2020"):
        assert name not in exp, name


def test_explorer_attributions_rendered():
    """R031Rights-2: explorer footer carries the provider credit lines."""
    exp = (REPO_ROOT / "explorer" / "index.html").read_text(encoding="utf-8")
    for token in ("nflverse", "CC BY 4.0", "SportsDataverse", "NBA.com"):
        assert token in exp, token


def test_attributions_rendered(html):
    assert "nflverse" in html and "CC BY 4.0" in html
    assert "SportsDataverse" in html
    assert "NBA.com" in html and "stats.nba.com" in html


def test_shipped_js_newline_escapes(html):
    """Guard: CSV joins must ship backslash-n, not a raw newline (JS parse)."""
    assert html.count("join('\\n')") >= 2, \
        "JS string literal lost its backslash escape in shipped HTML"


def test_fig_export_rows_carry_values(html):
    """Replay the client-side export (index-based) and parse it."""
    exports = _fig_export_payloads(html)
    for fid in ("fig-01", "fig-06"):
        payload = exports[fid]
        cols = payload["columns"]
        lines = [",".join(cols)]
        for row in payload["rows"]:
            assert isinstance(row, list) and len(row) == len(cols)
            lines.append(",".join(str(v) for v in row))
        parsed = list(csv.reader(io.StringIO("\n".join(lines) + "\n")))
        assert len(parsed) == len(payload["rows"]) + 1
        vi = cols.index("value")
        pi = cols.index("provenance")
        for prow in parsed[1:]:
            assert prow[vi] != "", "empty value cell in figure export"
            assert prow[pi] in {"SYNTHETIC", "HISTORICAL_AGGREGATE"}
    assert len(exports["fig-01"]["rows"]) == 6


def test_figexport_buttons_bound_to_payloads(html, gen):
    """M-5: every csv-bearing figure has a payload and a button, and vice versa."""
    exports = _fig_export_payloads(html)
    figs_with_csv = {f"fig-{f['num']}" for f in gen.FIGS if f.get("csv")}
    assert set(exports.keys()) == figs_with_csv
    for fid in exports:
        assert f'data-figexport="{fid}"' in html