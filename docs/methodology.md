# Methodology

The research-engineering conventions this repository implements and
demonstrates. Every convention is exercised by executable code and covered by
known-answer tests; none is decorative.

## 1. Preregistration and frozen protocols

A confirmatory study commits its analysis plan **before** execution:

- The protocol (hypotheses, decision criteria, economic floor, multiplicity
  plan, holdout definition, bootstrap settings) is serialized to canonical
  JSON and **SHA-256 frozen** before any holdout evaluation.
- Verdicts are assigned by **pre-set bars**, never by the desired outcome.
- The hash is **re-verified after execution** (the plan was not altered).
- A tamper negative-control proves modification is detectable
  (`ProtocolFrozenError`).

Implemented in `pipelines/research/frozen_protocol.py`; demonstrated in
[CS-4](case-studies/cs-4-frozen-protocol.md).

## 2. Multiplicity handling

Screening many hypotheses guarantees chance hits. Conventions:

- **Benjamini-Hochberg (BH)** false-discovery control at q ≤ 0.10 for large
  screens (`metrics.bh_qvalues`, `metrics.benjamini_hochberg`).
- **Holm-Bonferroni** step-down for family-wise control where appropriate
  (`metrics.holm_bonferroni`).
- **Explicit expected-false-positive accounting** under a global null:
  `E[FP] = n·α` and `P(≥1 FP) = 1 − (1−α)^n` are *reported*, not hidden
  (`metrics.expected_false_positives`, `metrics.prob_at_least_one_fp`).
- The historical 92-cell study applied per-cell pre-set bars **without** formal
  FDR control; that absence is disclosed in
  [CS-1](case-studies/cs-1-efficiency-testing.md), not papered over. Its
  ~1.5 expected false positives are the one-sided reading: each credible
  verdict is a one-sided 2.5% tail of a two-sided 95% CI, so 60 testable
  cells × 0.025 ≈ 1.5 (a two-sided 60 × 0.05 would read as 3.0 — the
  one-sided figure is the correct expectation for a credible verdict).

## 3. Bootstrap conventions

- **Game-level (row-level) resampling** with replacement; the resampling unit
  is the independent observation (a game), not a price row.
- **Seeded and documented**: the historical default was 2,000 resamples,
  seed 7; this repository's reruns use the same convention
  (`metrics.bootstrap_ci`, default `resamples=2000, seed=7`).
- Deterministic for a given (seed, resamples, sample); known-answer tested
  (a constant sample yields a collapsed CI).
- ISO-week **block** bootstrap is used where within-week correlation matters
  (noted in the historical programs; the synthetic reruns use the simpler
  game-level convention and say so).
- **Cells are not independent.** In the book×season design, cells within a
  season share the same game outcomes (books differ only in price), so the 60
  covered cells ≈ 4 season-level outcome streams, not 60 independent tests. The
  ~1.5 expected-FP figure remains valid as an *expectation* (linearity needs
  no independence), but false positives arrive in season-level clusters.

## 4. Economic floors vs statistical significance

Statistical significance and economic relevance are **distinct**:

- A CI excluding zero establishes *statistical* signal.
- An **economic floor** (e.g., 0.002 nats/game, or an ROI floor) establishes
  *actionable* signal.
- `metrics.classify_cell` applies pre-set bars that require **both** a minimum
  n and the floor; a cell can be statistically weak-yet-positive (WEAK+) and
  never credible without clearing the floor.
- The NFL key-number preregistration was **rejected** precisely because its
  floor was structurally unpassable (~8,960 games ≈ 33 seasons needed) — a
  two-proportion power analysis of the kind `metrics.min_sample_size`
  implements. A preregistration process that rejects an unpassable hypothesis
  is working, not failing.

## 5. Negative-result preservation

- **Nulls are deliverables.** "Zero credible positives" and "0/160 survivors"
  are published as results, not buried.
- **Registries preserve failures**: every candidate/cell is recorded with its
  verdict, including rejects (CS-3).
- **MISSION MISS is preserved**: a failed bounded pilot is closed honestly
  (`finished_utc = null`), never relabeled as success (CS-6).
- The framing constraint is stated wherever a null appears: *zero credible
  positives is **not** proof that no inefficiency exists* — per-cell power is
  bounded.

## 6. Sensitivity controls (planted signal)

A null result is only meaningful if the harness can *see* signal. Every screen
ships a **planted control**:

- The efficiency rerun's `run_sensitivity_control()` runs baseline-vs-planted
  and asserts the planted book shows the largest effect shift — establishing
  *perturbation response* (the null is not vacuous). Statistical detection,
  direction, and power are carried by the pre-set decision bars
  (`metrics.classify_cell`), known-answer tested for positive / negative /
  null / under-powered cases.
- The screening rerun plants a signal (must PASS) and a leakage probe (must be
  excluded by the knowability screen despite being significant).
- The historical M19 program used a planted-leakage sensitivity floor
  (≳1e-3 nats/game) for the same purpose.

## 7. Point-in-time correctness

See [CS-5](case-studies/cs-5-temporal-correctness.md). Core rules
(`src/smresearch/clock.py`):

- **Capture clock only** — the pipeline's own capture time governs freshness;
  provider stamps are recorded verbatim, never gating.
- **As-of joins** select the latest row *knowable* at the decision cutoff.
- **Future data is rejected**, not clamped (strict mode raises `LeakageError`).
- **Outcome leakage prevention** — an outcome is admissible only at/after its
  availability time; missing availability fails closed.
- **Conservative safe-cutoff** for timezone-ambiguous stamps (+5 h rule).

## 8. Synthetic vs historical separation

Every number carries a provenance class: **SYNTHETIC** (rerunnable from the
seeded generators here) or **HISTORICAL_AGGREGATE** (owner-cleared aggregate
findings; no raw records). The two registers are kept visually and structurally
separate; the labeling audit in the quality gate enforces it. Synthetic
demonstrations never impersonate historical results, and historical aggregates
are never presented as rerunnable.

## 9. Known-answer testing

Statistical machinery is tested against **analytically known** results, not
"ran without exception": log loss of a coin flip = ln 2; Brier of a perfect
forecast = 0; bootstrap CI of a constant = that constant; BH q-values
monotonic and reject-count-consistent; odds conversions exact. See
`tests/test_metrics.py`.

## 10. Placebo-controlled feasibility

Some "effects" are artifacts of how data was gathered, not signal. A
**placebo control** runs the same preregistered analysis against an arm where
the effect cannot exist, and trusts the primary result only if it *exceeds*
the placebo:

- Preregister a primary effect and a placebo effect under identical decision
  bars.
- If the placebo meets-or-exceeds the primary everywhere, the primary
  "significance" is **generic absence noise**: the study FAILs and nothing is
  acquired.
- Historical example (PP1 EXP-1; register CLM-C05): the primary points effect
  was +0.102 against a 0.30 floor, but the placebo NC1 was +0.137 — the
  placebo met-or-exceeded the primary across all 93,105 exposed observations
  (7 seasons) → **FAIL, no acquisition.** The placebo did its job: it stopped
  a false positive from being bought.
- This is the null-side counterpart to the planted-signal control (§6): a
  planted signal proves the harness can *see* an effect; a placebo proves it
  does not *hallucinate* one.

## 11. Feasibility gating and retirement

Not every testable hypothesis deserves an experiment. Two disciplines decide
what to stop — before or during:

- **Feasibility gating (oracle ceiling).** Estimate the best achievable
  outcome of a planned analysis *before* running it; if the ceiling cannot
  clear the bar, the experiment is unjustified. Historical example (M18/M18-F;
  register CLM-C10): the pregame estimator's oracle ceiling was below the
  pre-set floor (value withheld under the commercial publication posture), so
  the game-level experiment was **not justified** and was not run. This is the
  prospective companion to the economic floor (§4) and power analysis
  (`metrics.min_sample_size`).
- **Retirement discipline.** Retire a line of work when attrition shows the
  remaining candidates cannot clear the bar — even when the question is
  tempting. Historical example (crossbook RETIRE; register CLM-C07): a
  crossbook arbitrage screen attrited from 1,299 instances (924 events) at T0
  to 108 (84 events) at T3f, median edge 1.0% (sub-vig), overround never
  negative → **RETIRE**. The two artifact classes uncovered during attrition
  (re-stamped `last_update`; side-swaps) were folded into the integrity
  catalog (CS-5/CS-7).
- Retirement is a **preserved result**, not an abandoned one: the registry
  keeps retired candidates and the reason (§5), and "hypotheses are not
  retested after a frozen verdict" is itself a discipline (CS-4).