# sports-market-research

**Research engineering in sports markets: preregistered testing, point-in-time
data correctness, and bounded metered-API operations — demonstrated on
synthetic data, with owner-cleared historical aggregates.**

---

## What was studied

Seventeen seasons of NBA research engineering, plus the NFL
infrastructure-and-governance program, and the operational machinery built to
support it:

| Scale | Figure | Counting unit |
|---|---|---|
| Historical research archive | 19,301 (2010-11 … 2026-27) | games |
| Paid price observations | 572,638 across 23 books, 4 seasons (moneyline) | provider rows |
| NFL schedule records (public; CC BY 4.0) | 7,548 (1999–2026) | rows |
| Odds-aligned efficiency-study universe | 4,929 | games |
| Bounded-collection authorization | 1,000, immutable 30-day expiry | credits (design parameter) |

NFL schedule aggregates: Data: nflverse (nflverse.com), CC BY 4.0.
SportsDataverse-derived aggregates: Data: SportsDataverse (sportsdataverse.org),
CC BY 4.0. NBA-derived aggregates carry NBA.com attribution and the §9
conditions documented in [Data provenance](docs/data-provenance.md). All
other historical measurements on the sportsdataverse / stats.nba.com
lineages (population and audit counts, stat-register scale,
reliability-audit findings) are excluded from this publication (owner
decision SPORTS-06.1); the private register retains them.

These are **distinct counting units** — games, provider rows,
schedule rows, and credits are never summed into a single inflated total. Every figure carries a
provenance class; see [Data provenance](docs/data-provenance.md).

## What the research established

The work is honest about what it did **not** find, because that is the
transferable result:

- Across a **92-cell grid (23 books × 4 seasons)** — 60 bookmaker-season cells
  populated and evaluated, 32 no-bets — **zero cells showed a statistically
  robust exploitable positive edge** under pre-set decision bars. Three cells
  showed robust *negative* edges (an adverse-selection pattern); one was
  inconclusive.
- A screen of **160 preregistered interaction hypotheses produced zero
  survivors.**
- A **frozen-protocol** confirmatory test (protocol SHA-256 frozen before
  holdout) returned **INCONCLUSIVE by protocol logic** — not by desired outcome.
- A **placebo-controlled feasibility study (PP1)** found the placebo effect
  met-or-exceeded the primary effect everywhere, reclassifying a "significant"
  result as generic absence noise → **FAIL, no acquisition.**
- A **crossbook arbitrage retirement** attrited from 1,299 instances to 108
  sub-vig fragments with overround never negative → **RETIRE**, despite a
  tempting question.

> **Honesty note.** "Zero credible positives" is **not** proof that market
> inefficiency does not exist — per-cell power is bounded and the close proxy
> is not a true closing line. The absence of formal multiplicity control in the
> historical 92-cell study is disclosed in
> [CS-1](docs/case-studies/cs-1-efficiency-testing.md). The NFL environment
> contributed **infrastructure-and-governance maturity only** — it has **zero
> research findings** and is never presented as having any.

**These are negative results, and they are the deliverable.** The engineering
value is not "we found an edge" — it is the disciplined machinery that
*reliably establishes when there isn't one*: preregistration with frozen
protocols, point-in-time correctness that prevents temporal leakage,
multiplicity accounting, placebo and planted-signal controls, feasibility
gating, and honest preservation of null results and retirements.

## What is in this repository

| Area | What it demonstrates | Where |
|---|---|---|
| **Synthetic data foundation** | Deterministic, seeded, clearly-labeled datasets modeling events, participants, multi-source observations, scheduled vs actual times, revisions, duplicates, outages, and a 13-class defect catalog | `fixtures/` |
| **Data ingestion & storage** | Schema validation, typed normalization, idempotent ingest, duplicate/conflict quarantine, final-only gate, single-writer lock, audit hash chain, interruption recovery | `src/smresearch/storage.py`, `pipelines/ingest.py` |
| **Point-in-time correctness** | Capture-clock-only freshness, as-of joins, publication delays, TZ normalization, leakage prevention, future-data rejection, temporal train/test separation — with an **executable before/after leakage demo** | `src/smresearch/clock.py`, `pipelines/replay.py` |
| **Metered-API operations** | Offline simulated provider + bounded collector: request-cost accounting, credit ledger, cap-before-network, hard ceiling, immutable fail-closed expiry, restart-safe accounting, retry classification, crash-recovery ladder, reconciliation | `src/smresearch/ledger.py`, `src/smresearch/expiry.py`, `pipelines/collect_demo.py` |
| **Research & statistical utilities** | Log loss, Brier, calibration/ECE, seeded bootstrap CIs, LOSO consensus, CLV, BH/Holm multiplicity, power analysis, pre-set verdict bars — all known-answer tested | `src/smresearch/metrics.py`, `pipelines/research/` |
| **Data quality & incident response** | Synthetic defect catalog + full incident lifecycle: detection (disjoint-source audit), classification, containment, exact-row repair, byte-identity verification, root cause, recurrence prevention | `src/smresearch/integrity.py`, `pipelines/incident_demo.py` |
| **Charts & explorer** | Deterministic stdlib SVG charts + a single self-contained offline research explorer (no external deps, no tracking) | `charts/`, `explorer/` |
| **Interactive research dashboard** | Deterministic stdlib generator producing one self-contained chart-first publication: 24 provenance-badged figures across 12 sections, light/dark themes, offline `file://` operation, embedded data explorer with CSV/SVG/PNG export | `dashboard/` |

## Quick start

```bash
# Python 3.12+ ; runtime is standard-library only.
python3 -m pip install -r requirements-dev.txt   # pytest (dev only)

./scripts/check        # ONE-COMMAND QUALITY GATE (tests + determinism + audits)
./scripts/demo.sh      # end-to-end demonstration (synth -> ingest -> collect -> replay -> research -> incident)
python3 dashboard/generate.py   # regenerate the dashboard (byte-deterministic)

# or step by step:
PYTHONPATH=src python3 -m smresearch demo        # run everything, write results/sample_output/
PYTHONPATH=src python3 -m smresearch verify      # internal self-checks
```

Open `dashboard/index.html` — the interactive research publication — or
`explorer/index.html` (secondary data explorer) in a browser; both work from
`file://`, fully offline, no server required.

CPU-only, no credentials, no network at test/demo time (after the one-time
dependency install), no services.

## Research findings & case studies

The historical research is represented as **aggregate findings only**
(owner-cleared; no raw records, book-level financials, account balances, or
provider data). Each case study separates the **historical aggregate result**
from the **synthetic rerunnable demonstration**:

1. [CS-1 — Efficiency testing across 92 bookmaker-season cells](docs/case-studies/cs-1-efficiency-testing.md)
2. [CS-2 — A headline result that was wrong, caught by audit (the M20 arc)](docs/case-studies/cs-2-self-correction.md)
3. [CS-3 — 160 preregistered hypotheses, zero survivors](docs/case-studies/cs-3-screening.md)
4. [CS-4 — Frozen-protocol research with economic floors](docs/case-studies/cs-4-frozen-protocol.md)
5. [CS-5 — Temporally correct multi-source dataset construction](docs/case-studies/cs-5-temporal-correctness.md)
6. [CS-6 — Operating a bounded collector under a hard API budget](docs/case-studies/cs-6-bounded-collection.md)
7. [CS-7 — A production data-corruption incident, end to end](docs/case-studies/cs-7-integrity-incident.md)

### Further negative-result studies (aggregate findings)

The same discipline retired work that did not clear its bars — surfaced here
because "what we stopped, and why" is as transferable as "what we found":

- **Placebo-controlled feasibility (PP1).** The placebo arm met-or-exceeded the
  primary effect everywhere (93,105 exposed observations, 7 seasons), so a
  "significant" primary result was reclassified as generic absence noise →
  **FAIL, no acquisition.** [Methodology §10](docs/methodology.md).
- **Crossbook retirement.** Arbitrage attrited 1,299 → 108 sub-vig fragments;
  overround never negative → **RETIRE** a tempting question.
  [Methodology §11](docs/methodology.md).
- **Feasibility gating (M18/M18-F).** A pregame estimator's oracle ceiling
  was below the pre-set floor (value withheld under the commercial
  publication posture), so a game-level experiment was **not justified** —
  decided before running it. [Methodology §11](docs/methodology.md).

## Methodology, architecture, integrity, reproducibility

- [Methodology](docs/methodology.md) — preregistration, multiplicity, bootstrap conventions, economic floors, placebo controls, retirement discipline, negative-result preservation.
- [Architecture](docs/architecture.md) — component boundaries and data flow (+ diagrams).
- [Data provenance](docs/data-provenance.md) — what is and is not distributed, and why.
- [Reproduction guide](docs/reproduction.md) — reviewer reproduction steps and the determinism contract.
- [Research limitations](docs/limitations.md) — what these results cannot establish.
- [Decision records](docs/decision-records/) — ADR-style rationale (synthetic-first, ledger budgets, clock rules, frozen protocols, what we deliberately don't ship).
- [Runbooks](docs/runbooks/) — operational runbooks for the demo collector.

## What this repository is NOT

- **Not a gambling product, betting service, picks platform, prediction-selling
  service, or profit-generating system.** It is a research-engineering
  portfolio. Sports markets are the application domain; the legitimate
  statistical and financial terminology (vig, bookmaker, closing line, moneyline,
  CLV) is preserved where technically necessary for accuracy.
- **No restricted data is redistributed.** Every dataset is synthetic. Historical
  figures are aggregate findings only. See [docs/data-provenance.md](docs/data-provenance.md).
- **No production system is represented as public.** The original research
  repositories remain private; this is a sanitized, independently constructed
  reference implementation.
- **No claims of production readiness, predictive success, or commercial
  relevance are made.** The NFL environment contributed infrastructure-and-
  governance maturity only — it has **zero research findings**, and is never
  presented as having any.

## License

MIT — see [LICENSE](LICENSE). Original code and documentation only; no
third-party data or material is relicensed.

## Provenance of every number

Every figure in this repository carries a provenance class:
**SYNTHETIC** (rerunnable from the seeded generators here) or
**HISTORICAL_AGGREGATE** (owner-cleared aggregate findings; no raw records).
The quality gate enforces this labeling. See [docs/data-provenance.md](docs/data-provenance.md).

## Internal code families

Some documents, comments and changelog headers use short internal codes.
They are delivery-traceability labels, not product features:
**SPORTS-0X** — internal delivery milestones (the phases this sanitized
reference implementation was built through); **M16/M18/M19/M20/M22,
PP1, ST/E1** — research-study codenames (the dashboard glossary defines
each; 'm5', G01/G02/K01 are internal step/candidate IDs);
**CLM-*** — claim-register identifiers in a privately retained evidence
register (public traceability is the committed figure register,
`results/explorer-data/research-figures.csv`, plus the case-study evidence
references; the private register is never redistributed); **D-*** — owner
decisions recorded in the private delivery records; **ADR / decision-record
numbers** — the public decision records in `docs/decision-records/`.