"""Deterministic generator for the self-contained research explorer.

Emits a single ``explorer/index.html`` with NO external runtime dependencies,
NO network, NO tracking — it opens from ``file://`` and works offline. Data is
embedded inline from the canonical ``results/explorer-data/*.csv``; charts are
inlined from ``charts/*.svg``.

Features (directive §10):
- responsive desktop + mobile layout;
- accessible color palette + redundant text/shape encoding (never color alone);
- readable labels;
- keyboard navigation (tab list: arrow keys / Home / End; Enter/Space activate);
- underlying data tables for every section;
- accurate client-side CSV export (round-trips the embedded canonical rows);
- clear provenance on every number (SYNTHETIC / HISTORICAL_AGGREGATE);
- honest uncertainty (CIs shown; negative results preserved);
- stable navigation; deterministic generation with ``--check`` byte-compare.

Run: ``python3 explorer/generate_explorer.py`` or ``--check``.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPLORER_DATA = REPO_ROOT / "results" / "explorer-data"
CHART_DIR = REPO_ROOT / "charts"
OUT = REPO_ROOT / "explorer" / "index.html"

# SPORTS-06 public presentation policy (see dashboard/generate.py): relative
# "../" links break under GitHub Pages, where the explorer is deployed under
# /explorer/ of the site root. Doc links use absolute GitHub blob URLs;
# runtime stays fully offline (navigational links only).
REPO_BLOB_BASE = "https://github.com/thornetech/sports-market-research/blob/main/"

SECTIONS = [
    ("overview", "Overview"),
    ("leakage", "Leakage Demo"),
    ("research", "Research Lab"),
    ("collection", "Collection Ops"),
    ("incident", "Incident Response"),
    ("data", "Data Tables"),
]

# Which CSVs feed which section (for tables + export).
SECTION_CSVS = {
    "overview": ["overview.csv"],
    "leakage": ["leakage.csv"],
    "research": ["efficiency.csv", "screening.csv", "frozen.csv", "verdict_tally.csv", "retirement.csv"],
    "collection": ["collection.csv"],
    "incident": ["incident.csv"],
    "data": ["overview.csv", "leakage.csv", "efficiency.csv", "screening.csv",
             "frozen.csv", "verdict_tally.csv", "retirement.csv", "collection.csv",
             "incident.csv", "manifest.csv"],
}

CHART_SECTION = {
    "leakage_demo.svg": "leakage",
    "candidate_attrition.svg": "research",
    "statistical_uncertainty.svg": "research",
    "negative_results.svg": "research",
    "collection_budget.svg": "collection",
    "incident_lifecycle.svg": "incident",
}


def _read_csv(name: str) -> list[dict]:
    path = EXPLORER_DATA / name
    if not path.exists():
        raise SystemExit(f"missing {path}; run scripts/build_explorer_data.py")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _read_chart(name: str) -> str:
    path = CHART_DIR / name
    if not path.exists():
        raise SystemExit(f"missing {path}; run charts/generate.py")
    return path.read_text(encoding="utf-8")


def _embed_data() -> dict:
    """All CSVs as {name: {columns, rows}} for inline embedding."""
    data = {}
    for csv_name in sorted({c for names in SECTION_CSVS.values() for c in names}):
        rows = _read_csv(csv_name)
        columns = list(rows[0].keys()) if rows else []
        data[csv_name] = {"columns": columns, "rows": rows}
    return data


def _provenance_class(prov: str) -> str:
    return "prov-synth" if prov.startswith("SYNTH") else "prov-hist"


def _esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def build_html() -> str:
    data = _embed_data()
    data_json = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

    # Chart SVGs grouped by section.
    charts_by_section: dict[str, list[str]] = {sid: [] for sid, _ in SECTIONS}
    for chart_name, section in CHART_SECTION.items():
        charts_by_section[section].append(_read_chart(chart_name))

    css = _css()
    sections_html = _sections_html(charts_by_section, data)
    nav_html = _nav_html()
    script = _script(data_json)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="sports-market-research explorer: synthetic demonstrations and owner-cleared historical aggregates. Offline, no tracking.">
<title>sports-market-research — Research Explorer</title>
<style>
{css}
</style>
</head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
<header>
  <h1>Sports Market Research</h1>
  <p class="subtitle">Research explorer — <span class="prov-synth">synthetic demonstrations</span> + <span class="prov-hist">owner-cleared historical aggregates</span>. Offline, no tracking, no external dependencies.</p>
  <nav role="tablist" aria-label="Explorer sections">
{nav_html}
  </nav>
</header>
<main id="main">
{sections_html}
</main>
<footer>
  <p><strong>Provenance.</strong> Every number is labeled <span class="prov-synth">SYNTHETIC</span> (rerunnable from this repository's seeded generators) or <span class="prov-hist">HISTORICAL_AGGREGATE</span> (owner-cleared aggregate findings; no raw records, book-level financials, account balances, or provider data).</p>
  <p><strong>Attribution.</strong> NFL schedule aggregates: Data: nflverse (nflverse.com), CC BY 4.0. SportsDataverse-derived aggregates: Data: SportsDataverse (sportsdataverse.org), CC BY 4.0. NBA-derived aggregates are derived measurements over public sports-statistics releases generated from stats.nba.com endpoints; attribution: NBA.com (nba.com). Conditions and the §9 posture: <a href="{REPO_BLOB_BASE}docs/data-provenance.md">docs/data-provenance.md</a>. All other historical measurements on the sportsdataverse / stats.nba.com lineages (population and audit counts, stat-register scale, reliability-audit findings) are excluded from this publication (owner decision SPORTS-06.1); the private register retains them. No third-party data is redistributed here.</p>
  <p><strong>Honesty.</strong> Zero credible-positive cells is not proof of market efficiency. Negative results are preserved. The NFL environment contributed infrastructure-and-governance maturity only — no research findings.</p>
  <p><strong>Positioning.</strong> This is a research-engineering portfolio. Sports markets are the application domain; it is not a gambling product, betting service, picks platform or profit-generating system. Technical terminology (vig, bookmaker, closing line, moneyline, CLV) is preserved where technically necessary.</p>
  <p class="fineprint">Generated deterministically from results/explorer-data/*.csv and charts/*.svg. No wall-clock, no randomness, no network.</p>
</footer>
<script>
{script}
</script>
</body>
</html>
"""


def _css() -> str:
    return """
:root {
  --synth: #2563eb; --hist: #b45309; --pos: #15803d; --neg: #b91c1c;
  --text: #0f172a; --muted: #475569; --grid: #cbd5e1; --bg: #ffffff; --panel: #f8fafc;
}
* { box-sizing: border-box; }
body { margin: 0; font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
       color: var(--text); background: var(--bg); line-height: 1.5; }
.skip-link { position: absolute; left: -9999px; }
.skip-link:focus { left: 8px; top: 8px; background: var(--bg); padding: 8px; z-index: 10; }
header { padding: 20px 24px 0; border-bottom: 1px solid var(--grid); background: var(--panel); }
h1 { margin: 0 0 4px; font-size: 1.5rem; }
.subtitle { margin: 0 0 16px; color: var(--muted); font-size: 0.9rem; }
nav[role=tablist] { display: flex; flex-wrap: wrap; gap: 4px; }
nav[role=tablist] button {
  font: inherit; padding: 8px 14px; border: 1px solid var(--grid); border-bottom: none;
  background: var(--bg); color: var(--muted); cursor: pointer; border-radius: 6px 6px 0 0;
}
nav[role=tablist] button[aria-selected=true] { background: var(--synth); color: #fff; border-color: var(--synth); font-weight: 600; }
nav[role=tablist] button:focus-visible { outline: 3px solid var(--synth); outline-offset: 2px; }
main { padding: 20px 24px; max-width: 1100px; margin: 0 auto; }
section[role=tabpanel][hidden] { display: none; }
section h2 { font-size: 1.2rem; margin: 0 0 8px; }
section p { color: var(--muted); }
.chart-wrap { margin: 16px 0; overflow-x: auto; }
.chart-wrap svg { max-width: 100%; height: auto; }
.table-wrap { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; min-width: 420px; margin: 12px 0; font-size: 0.85rem; }
caption { text-align: left; font-weight: 600; padding: 6px 0; }
th, td { border: 1px solid var(--grid); padding: 5px 8px; text-align: left; }
th { background: var(--panel); }
tbody tr:nth-child(even) { background: var(--panel); }
.prov-synth { color: var(--synth); font-weight: 600; }
.prov-hist { color: var(--hist); font-weight: 600; }
.export-btn { font: inherit; padding: 6px 12px; border: 1px solid var(--synth); background: var(--bg);
  color: var(--synth); border-radius: 6px; cursor: pointer; margin: 4px 0 12px; }
.export-btn:hover { background: var(--synth); color: #fff; }
.export-btn:focus-visible { outline: 3px solid var(--synth); outline-offset: 2px; }
footer { padding: 20px 24px; border-top: 1px solid var(--grid); background: var(--panel); color: var(--muted); font-size: 0.85rem; }
.fineprint { font-size: 0.75rem; }
@media (max-width: 640px) {
  header, main, footer { padding-left: 12px; padding-right: 12px; }
  nav[role=tablist] button { flex: 1 1 auto; text-align: center; }
  table { font-size: 0.75rem; }
  th, td { padding: 3px 5px; }
}
"""


def _nav_html() -> str:
    btns = []
    for i, (sid, label) in enumerate(SECTIONS):
        selected = "true" if i == 0 else "false"
        btns.append(
            f'    <button role="tab" id="tab-{sid}" aria-controls="panel-{sid}" '
            f'aria-selected="{selected}" tabindex="{"0" if i == 0 else "-1"}" '
            f'data-section="{sid}">{label}</button>')
    return "\n".join(btns)


def _sections_html(charts_by_section: dict, data: dict) -> str:
    out = []
    for i, (sid, label) in enumerate(SECTIONS):
        hidden = "" if i == 0 else " hidden"
        body = [f'<section id="panel-{sid}" role="tabpanel" aria-labelledby="tab-{sid}"{hidden} tabindex="0">']
        body.append(f"<h2>{label}</h2>")
        body.append(f'<p>{_section_blurb(sid)}</p>')
        # charts
        for svg in charts_by_section.get(sid, []):
            body.append(f'<div class="chart-wrap">{svg}</div>')
        # tables + export
        for csv_name in SECTION_CSVS.get(sid, []):
            body.append(_table_html(csv_name, data, sid))
        body.append("</section>")
        out.append("\n".join(body))
    return "\n".join(out)


def _section_blurb(sid: str) -> str:
    return {
        "overview": "Research scope and coverage. Synthetic dataset scale plus owner-cleared historical aggregate scale. Provenance is labeled per row.",
        "leakage": "Executable before/after leakage demonstration. The naive pipeline folds in post-event settled data and looks far better; the point-in-time pipeline never sees it. Significance alone is not sufficient.",
        "research": "Research-pattern reruns on synthetic data: cell-level efficiency (CIs + pre-set bars), candidate screening attrition (knowability + multiplicity screens), and the frozen-protocol pattern. Historical negative-result studies (placebo feasibility, crossbook retirement, feasibility gating) appear as labeled HISTORICAL_AGGREGATE rows. Negative results preserved.",
        "collection": "Bounded metered-collection operations: window outcomes and budget consumption with the retry reserve protected. Cap-before-network; missed windows recorded, never fabricated.",
        "incident": "Data-integrity incident lifecycle: detection via disjoint-source audit, containment, exact-row repair, byte-identity verification, and recurrence prevention.",
        "data": "Underlying canonical data tables with CSV export. Every export round-trips the embedded canonical rows (column counts and values verified by the test suite).",
    }.get(sid, "")


def _table_html(csv_name: str, data: dict, sid: str = "") -> str:
    block = data.get(csv_name)
    if not block:
        return ""
    columns = block["columns"]
    rows = block["rows"]
    slug = csv_name.replace('.csv', '').replace('_', '-')
    # Unique per panel instance: the same CSV can appear in its topic section
    # AND in the "data" section, so the id must carry the section to stay a
    # valid (unique) HTML id.
    tid = f"tbl-{slug}--{sid}" if sid else f"tbl-{slug}"
    head = "".join(f"<th scope=\"col\">{_esc(c)}</th>" for c in columns)
    body_rows = []
    for r in rows:
        cells = []
        for c in columns:
            v = r.get(c, "")
            if c == "provenance":
                cells.append(f'<td><span class="{_provenance_class(v)}">{_esc(v)}</span></td>')
            else:
                cells.append(f"<td>{_esc(v)}</td>")
        body_rows.append("<tr>" + "".join(cells) + "</tr>")
    return (
        f'<div class="table-wrap">'
        f'<table id="{tid}" data-csv="{csv_name}">'
        f"<caption>{_esc(csv_name)} "
        f'<button class="export-btn" data-export="{csv_name}" '
        f'aria-label="Export {csv_name} as CSV">Export CSV</button></caption>'
        f"<thead><tr>{head}</tr></thead><tbody>{''.join(body_rows)}</tbody></table>"
        f"</div>"
    )


def _script(data_json: str) -> str:
    return """
'use strict';
const DATA = """ + data_json + """;

// ---- Tab navigation (keyboard: arrows, Home, End) ----
const tabs = Array.from(document.querySelectorAll('nav[role=tablist] button[role=tab]'));
const panels = tabs.map(t => document.getElementById(t.getAttribute('aria-controls')));
function selectTab(idx, focus) {
  tabs.forEach((t, i) => {
    const sel = i === idx;
    t.setAttribute('aria-selected', sel ? 'true' : 'false');
    t.tabIndex = sel ? 0 : -1;
    panels[i].hidden = !sel;
  });
  if (focus) tabs[idx].focus();
}
tabs.forEach((t, i) => {
  t.addEventListener('click', () => selectTab(i, false));
  t.addEventListener('keydown', (e) => {
    let n = null;
    if (e.key === 'ArrowRight') n = (i + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') n = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') n = 0;
    else if (e.key === 'End') n = tabs.length - 1;
    if (n !== null) { e.preventDefault(); selectTab(n, true); }
  });
});

// ---- CSV export (accurate: round-trips embedded canonical rows) ----
function csvEscape(v) {
  const s = String(v == null ? '' : v);
  return /[",\\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
function exportCsv(name) {
  const block = DATA[name];
  if (!block) return;
  const cols = block.columns;
  const lines = [cols.map(csvEscape).join(',')];
  for (const row of block.rows) lines.push(cols.map(c => csvEscape(row[c])).join(','));
  const blob = new Blob([lines.join('\\n') + '\\n'], {type: 'text/csv;charset=utf-8'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
document.querySelectorAll('button[data-export]').forEach(btn => {
  btn.addEventListener('click', () => exportCsv(btn.getAttribute('data-export')));
});

// Expose for testing (headless): reconstruct a CSV exactly as export would.
window.__smr_export_csv = function(name) {
  const block = DATA[name];
  if (!block) return null;
  const cols = block.columns;
  const lines = [cols.map(csvEscape).join(',')];
  for (const row of block.rows) lines.push(cols.map(c => csvEscape(row[c])).join(','));
  return lines.join('\\n') + '\\n';
};
window.__smr_data = DATA;
"""


def generate(check: bool = False) -> int:
    html = build_html()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if check:
        if not OUT.exists():
            print(f"explorer missing: {OUT}", file=sys.stderr)
            return 1
        if OUT.read_text(encoding="utf-8") != html:
            print("EXPLORER DRIFT: index.html does not match regenerated bytes", file=sys.stderr)
            return 1
        print("explorer: index.html matches committed bytes")
        return 0
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({len(html)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(generate(check="--check" in sys.argv))