"""Deterministic stdlib SVG charts from the canonical results/explorer-data CSVs.

Every chart:
- is a pure function of the committed CSVs (no wall-clock, no randomness);
- carries a provenance label (SYNTHETIC / HISTORICAL_AGGREGATE) — the hard
  rule from directive §10: no number renders without its provenance;
- uses an accessible, color-vision-diversity-aware palette with redundant
  text/shape encoding (never color alone);
- supports ``--check`` byte-compare mode for the quality gate.

Run: ``python3 charts/generate.py`` (writes charts/*.svg) or
``python3 charts/generate.py --check`` (regenerate and byte-compare; exit 1
on drift).
"""

from __future__ import annotations

import csv
import hashlib
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPLORER_DATA = REPO_ROOT / "results" / "explorer-data"
CHART_DIR = REPO_ROOT / "charts"

# Accessible palette (color-vision-diversity aware; paired with text labels).
C_SYNTH = "#2563eb"        # blue — synthetic
C_HIST = "#b45309"         # amber-700 — historical aggregate (>=4.5:1 as text)
C_POS = "#15803d"          # green — positive/credible
C_NEG = "#b91c1c"          # red — negative/adverse
C_NEUTRAL = "#475569"      # slate
C_GRID = "#cbd5e1"
C_TEXT = "#0f172a"
C_BG = "#ffffff"
# Badge text sits on a 12% wash of its own color; these darker shades clear
# WCAG AA (>=4.5:1) on that wash (blue 5.56, amber 5.88). Bars and value
# labels keep the lighter palette colors above.
C_SYNTH_BADGE = "#1d4ed8"
C_HIST_BADGE = "#92400e"

FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif"


def _read_csv(name: str) -> list[dict]:
    path = EXPLORER_DATA / name
    if not path.exists():
        raise SystemExit(f"missing {path}; run scripts/build_explorer_data.py")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _svg_open(w: int, h: int, title: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" role="img" aria-label="{_esc(title)}" font-family="{FONT}">',
        f'<rect width="{w}" height="{h}" fill="{C_BG}"/>',
        f'<text x="{w/2}" y="24" text-anchor="middle" font-size="16" font-weight="600" '
        f'fill="{C_TEXT}">{_esc(title)}</text>',
    ]


def _provenance_badge(x: int, y: int, prov: str) -> str:
    """Render provenance badge(s) for a chart.

    A chart rendering HISTORICAL_AGGREGATE rows must never carry a pure
    SYNTHETIC label: mixed provenance renders BOTH badges (blue synthetic +
    amber historical) so the label reflects every class actually plotted.
    """
    parts: list[tuple[str, str]] = []
    if "SYNTH" in prov:
        parts.append(("SYNTHETIC", C_SYNTH_BADGE))
    if "HIST" in prov:
        parts.append(("HISTORICAL (aggregate)", C_HIST_BADGE))
    if not parts:
        parts.append((prov, C_NEUTRAL))
    out: list[str] = []
    cx = x
    for label, color in parts:
        w = 12 * len(label) + 16
        out.append(f'<g><rect x="{cx}" y="{y}" width="{w}" height="16" rx="3" '
                   f'fill="{color}" opacity="0.12"/>'
                   f'<text x="{cx+8}" y="{y+12}" font-size="10" fill="{color}" '
                   f'font-weight="600">{_esc(label)}</text></g>')
        cx += w + 6
    return "".join(out)


def _bar_chart(rows: list[tuple[str, float, str]], *, title: str, width=720,
               height=380, prov_mixed=False, value_fmt="{:.3f}") -> str:
    """Horizontal bar chart. rows = (label, value, color)."""
    margin_l, margin_r, margin_t, margin_b = 180, 60, 50, 40
    plot_w = width - margin_l - margin_r
    plot_h = height - margin_t - margin_b
    n = max(1, len(rows))
    bar_h = plot_h / n * 0.7
    gap = plot_h / n * 0.3
    if any(v < 0 for _, v, _ in rows):
        raise ValueError("bar chart expects non-negative values; a negative "
                         "would plot right against a positive-only axis")
    max_v = max((abs(v) for _, v, _ in rows), default=1.0) or 1.0
    out = _svg_open(width, height, title)
    # gridlines + axis
    for i in range(5):
        gx = margin_l + plot_w * i / 4
        out.append(f'<line x1="{gx:.1f}" y1="{margin_t}" x2="{gx:.1f}" '
                   f'y2="{margin_t+plot_h:.1f}" stroke="{C_GRID}" stroke-width="0.5"/>')
        out.append(f'<text x="{gx:.1f}" y="{margin_t+plot_h+16:.1f}" text-anchor="middle" '
                   f'font-size="10" fill="{C_NEUTRAL}">{value_fmt.format(max_v*i/4)}</text>')
    for i, (label, val, color) in enumerate(rows):
        y = margin_t + i * (bar_h + gap) + gap / 2
        bw = plot_w * abs(val) / max_v
        out.append(f'<text x="{margin_l-8}" y="{y+bar_h/2+4:.1f}" text-anchor="end" '
                   f'font-size="11" fill="{C_TEXT}">{_esc(label)}</text>')
        out.append(f'<rect x="{margin_l}" y="{y:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" '
                   f'fill="{color}" rx="2"/>')
        out.append(f'<text x="{margin_l+bw+6:.1f}" y="{y+bar_h/2+4:.1f}" font-size="10" '
                   f'fill="{C_TEXT}">{value_fmt.format(val)}</text>')
    out.append(_provenance_badge(margin_l, height - 18, "SYNTHETIC/HISTORICAL mixed" if prov_mixed else "SYNTHETIC"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _forest_chart(rows: list[tuple[str, float, float, float, str]], *, title: str,
                  width=760, height=420) -> str:
    """Forest plot: (label, effect, ci_lo, ci_hi, verdict). Vertical CI lines.

    Verdict is encoded redundantly — color AND per-row text — never by color
    alone (accessibility). The effect axis carries ticks + a title so values
    are readable, not just positions.
    """
    margin_l, margin_r, margin_t, margin_b = 200, 132, 50, 58
    plot_w = width - margin_l - margin_r
    plot_h = height - margin_t - margin_b
    n = max(1, len(rows))
    row_h = plot_h / n
    all_vals = [v for _, e, lo, hi, _ in rows for v in (e, lo, hi)]
    vmin, vmax = min(all_vals + [0.0]), max(all_vals + [0.0])
    span = (vmax - vmin) or 1.0
    def x_of(v): return margin_l + plot_w * (v - vmin) / span
    out = _svg_open(width, height, title)
    # zero/floor line
    zx = x_of(0.0)
    out.append(f'<line x1="{zx:.1f}" y1="{margin_t}" x2="{zx:.1f}" y2="{margin_t+plot_h:.1f}" '
               f'stroke="{C_NEG}" stroke-width="1" stroke-dasharray="4 3"/>')
    out.append(f'<text x="{zx:.1f}" y="{margin_t-6}" text-anchor="middle" font-size="9" '
               f'fill="{C_NEG}">floor 0</text>')
    # x-axis ticks + title (effect values readable, not just positions)
    for i in range(5):
        tv = vmin + span * i / 4
        out.append(f'<text x="{x_of(tv):.1f}" y="{margin_t+plot_h+15:.1f}" text-anchor="middle" '
                   f'font-size="9" fill="{C_NEUTRAL}">{tv:.3f}</text>')
    out.append(f'<text x="{margin_l+plot_w/2:.1f}" y="{margin_t+plot_h+30:.1f}" '
               f'text-anchor="middle" font-size="10" fill="{C_NEUTRAL}">'
               f'effect size (always-back-home ROI, unitless) with 95% CI</text>')
    for i, (label, eff, lo, hi, verdict) in enumerate(rows):
        y = margin_t + i * row_h + row_h / 2
        color = C_POS if verdict.startswith("CREDIBLE+") else (C_NEG if verdict.startswith("CREDIBLE-") else C_NEUTRAL)
        out.append(f'<text x="{margin_l-8}" y="{y+4:.1f}" text-anchor="end" font-size="10" '
                   f'fill="{C_TEXT}">{_esc(label)}</text>')
        out.append(f'<line x1="{x_of(lo):.1f}" y1="{y:.1f}" x2="{x_of(hi):.1f}" y2="{y:.1f}" '
                   f'stroke="{color}" stroke-width="1.5"/>')
        out.append(f'<circle cx="{x_of(eff):.1f}" cy="{y:.1f}" r="3.5" fill="{color}"/>')
        # per-row verdict text (redundant with color — never color alone)
        out.append(f'<text x="{width-margin_r+6:.1f}" y="{y+4:.1f}" font-size="8" '
                   f'fill="{color}">{_esc(verdict)}</text>')
    out.append(_provenance_badge(margin_l, height - 16, "SYNTHETIC"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# Chart builders
# --------------------------------------------------------------------------

def chart_leakage() -> str:
    rows = _read_csv("leakage.csv")
    data = []
    for metric in ("accuracy", "log_loss", "brier"):
        for analysis in ("naive", "correct"):
            v = next((float(r["value"]) for r in rows
                      if r["analysis"] == analysis and r["metric"] == metric), None)
            if v is not None:
                data.append((f"{analysis} {metric}", v,
                             C_NEG if analysis == "naive" else C_SYNTH))
    return _bar_chart(data, title="Leakage demo: naive vs point-in-time (synthetic)")


def chart_attrition() -> str:
    rows = _read_csv("screening.csv")
    syn = [r for r in rows if r["provenance"].startswith("SYNTH")]
    hist = [r for r in rows if r["provenance"].startswith("HIST")]
    verdict_counts: dict[str, int] = {}
    for r in syn:
        verdict_counts[r["verdict"]] = verdict_counts.get(r["verdict"], 0) + 1
    # Synthetic screening, in PIPELINE order: the knowability/provenance
    # screen (LEAKAGE_EXCLUDED) runs first, then the statistical screens,
    # then PASS (matches docs/case-studies/cs-3-screening.md).
    syn_rows = [("Preregistered", len(syn))]
    for v in ("LEAKAGE_EXCLUDED", "FAIL_MULTIPLICITY", "FAIL_EFFECT", "UNCONFIRMED", "PASS"):
        if verdict_counts.get(v):
            syn_rows.append((v, verdict_counts[v]))
    # Historical M19 is a SEPARATE population (private aggregate) with its own
    # scale — never merged into the synthetic funnel (counting-unit discipline).
    hist_rows = []
    for r in hist:
        if "preregistered" in r["candidate"]:
            hist_rows.append(("Preregistered", int(r["verdict"])))
        elif "survivors" in r["candidate"]:
            hist_rows.append(("Survivors", int(r["verdict"])))

    width, height = 620, 520
    margin = 40
    plot_w = width - 2 * margin
    out = _svg_open(width, height,
                    "Candidate screening: synthetic (this repo) vs historical M19 (separate populations)")

    def section(y0, plot_h, sec_rows, color, label):
        out.append(f'<text x="{margin}" y="{y0-8}" font-size="12" font-weight="600" '
                   f'fill="{color}">{_esc(label)}</text>')
        n = max(1, len(sec_rows))
        bar_h = plot_h / n * 0.72
        gap = plot_h / n * 0.28
        max_v = max((v for _, v in sec_rows), default=1) or 1
        for i, (stage, count) in enumerate(sec_rows):
            ry = y0 + i * (bar_h + gap) + gap / 2
            bw = plot_w * count / max_v
            rx = margin + (plot_w - bw) / 2
            out.append(f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" '
                       f'fill="{color}" rx="3" opacity="{min(0.80, 0.5 + 0.5*(i+1)/n):.2f}"/>')
            out.append(f'<text x="{width/2:.1f}" y="{ry+bar_h/2+4:.1f}" text-anchor="middle" '
                       f'font-size="11" fill="{C_TEXT}">{_esc(stage)}: {count}</text>')

    section(64, 200, syn_rows, C_SYNTH,
            "Synthetic screening — verdict distribution, this repository (pipeline order)")
    sep_y = 64 + 200 + 24
    out.append(f'<line x1="{margin}" y1="{sep_y:.1f}" x2="{width-margin}" y2="{sep_y:.1f}" '
               f'stroke="{C_GRID}" stroke-width="1"/>')
    section(sep_y + 40, 120, hist_rows, C_HIST,
            "Historical M19 — private aggregate, separate population (own scale)")
    out.append(_provenance_badge(margin, height - 18, "SYNTHETIC/HISTORICAL"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def chart_uncertainty() -> str:
    rows = _read_csv("efficiency.csv")
    data = [(r["cell"], float(r["effect"]), float(r["ci_lo"]), float(r["ci_hi"]), r["verdict"])
            for r in rows]
    return _forest_chart(data, title="Efficiency study: per-cell effect + 95% CI (synthetic)")


def chart_negative_results() -> str:
    rows = _read_csv("verdict_tally.csv")
    data = []
    for r in rows:
        color = C_HIST if r["provenance"].startswith("HIST") else C_SYNTH
        if r["verdict"].startswith("CREDIBLE-"):
            color = C_NEG
        elif r["verdict"].startswith("CREDIBLE+"):
            color = C_POS
        data.append((f'{r["study"]} {r["verdict"]}', float(r["count"]), color))
    return _bar_chart(data, title="Verdict tallies: synthetic efficiency + historical 92-cell grid (60 covered)",
                      width=760, height=460, prov_mixed=True, value_fmt="{:.0f}")


def chart_budget() -> str:
    rows = _read_csv("collection.csv")
    spent = remaining = 0.0
    for r in rows:
        if r["window_id"] != "__budget__":
            continue
        if r["outcome"].startswith("spent="):
            spent = float(r["outcome"].split("=")[1])
        elif r["outcome"].startswith("remaining="):
            remaining = float(r["outcome"].split("=")[1])
    # "remaining" IS the protected reserve in this run; no separate hardcoded
    # reserve bar (it duplicated the remaining quantity and could drift from
    # the data if the budget parameters changed).
    data = [("spent", spent, C_SYNTH), ("remaining (reserve intact)", remaining, C_POS)]
    return _bar_chart(data, title="Collector budget: spend vs protected reserve (synthetic)",
                      width=640, height=300)


def chart_incident() -> str:
    rows = _read_csv("incident.csv")
    syn: list[tuple[str, float]] = []
    hist: list[tuple[str, float]] = []
    for r in rows:
        item, val = r["item"], float(r["value"])
        if item.startswith("__"):
            continue
        if item.startswith("historical_"):
            hist.append((item[len("historical_"):].replace("_", " "), val))
        else:
            syn.append((item.replace("_", " "), val))
    # Synthetic detections-by-class and historical incident-scale measures are
    # INCOMMENSURABLE (a count of findings vs rows-exposed/rows-corrupted);
    # they are rendered as separate labeled groups with independent scales so
    # 311 (window exposure) is never misread as a defect-class count.
    width, height = 700, 360
    margin, label_w = 40, 200
    bar_area = width - margin - label_w - 56
    out = _svg_open(width, height,
                    "Incident response: synthetic detections by class vs historical incident scale")

    def group(y0, title, items, color):
        out.append(f'<text x="{margin}" y="{y0}" font-size="12" font-weight="600" '
                   f'fill="{color}">{_esc(title)}</text>')
        max_v = max((v for _, v in items), default=1) or 1
        cy = y0 + 12
        bar_h, gap = 16, 10
        for label, val in items:
            bw = bar_area * val / max_v
            out.append(f'<text x="{margin}" y="{cy+12:.1f}" font-size="10" '
                       f'fill="{C_TEXT}">{_esc(label)}</text>')
            out.append(f'<rect x="{margin+label_w}" y="{cy:.1f}" width="{bw:.1f}" '
                       f'height="{bar_h}" fill="{color}" rx="2" opacity="0.85"/>')
            out.append(f'<text x="{margin+label_w+bw+6:.1f}" y="{cy+12:.1f}" font-size="10" '
                       f'fill="{C_TEXT}">{val:.0f}</text>')
            cy += bar_h + gap
        return cy

    end1 = group(52, "Synthetic incident response — detections by defect class", syn, C_NEG)
    out.append(f'<line x1="{margin}" y1="{end1+6:.1f}" x2="{width-margin}" y2="{end1+6:.1f}" '
               f'stroke="{C_GRID}" stroke-width="1"/>')
    group(end1 + 36, "Historical incident scale — 2026-12 integrity incident (units differ from counts)",
          hist, C_HIST)
    out.append(_provenance_badge(margin, height - 18, "SYNTHETIC/HISTORICAL"))
    out.append("</svg>")
    return "\n".join(out) + "\n"


CHARTS = {
    "leakage_demo.svg": chart_leakage,
    "candidate_attrition.svg": chart_attrition,
    "statistical_uncertainty.svg": chart_uncertainty,
    "negative_results.svg": chart_negative_results,
    "collection_budget.svg": chart_budget,
    "incident_lifecycle.svg": chart_incident,
}


def generate_all(check: bool = False) -> int:
    CHART_DIR.mkdir(parents=True, exist_ok=True)
    drift = []
    for name, fn in sorted(CHARTS.items()):
        svg = fn()
        path = CHART_DIR / name
        if check:
            if not path.exists():
                drift.append(f"{name}: missing")
                continue
            if path.read_text(encoding="utf-8") != svg:
                drift.append(f"{name}: byte drift")
        else:
            path.write_text(svg, encoding="utf-8")
    if check:
        if drift:
            print("CHART DRIFT DETECTED:", file=sys.stderr)
            for d in drift:
                print("  " + d, file=sys.stderr)
            return 1
        print(f"charts: all {len(CHARTS)} match committed bytes")
        return 0
    print(f"wrote {len(CHARTS)} charts to {CHART_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(generate_all(check="--check" in sys.argv))