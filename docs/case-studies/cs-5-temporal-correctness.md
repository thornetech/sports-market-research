# CS-5 — Temporally correct multi-source dataset construction

**Evidence class:** historical aggregate (private data) + synthetic rerunnable
demonstration.

## Executive summary

Building a dataset where **every observation knows when it was knowable** is
the foundation of trustworthy research. The original program enforced a
capture-clock-only freshness rule, as-of joins, zero post-tip observations, and
documented provider-stamp artifact classes (re-stamping, side-swaps), and
measured the cost of timezone ambiguity. A timezone-ambiguity defect was shown
to destroy a large fraction of first-observation signal and swing pool-movement
measurements by an order of magnitude — quantified, not hand-waved.

## Original question

How do you build a dataset where every observation knows when it was knowable?
(Transferable framing: *point-in-time correctness for reporting/BI/inventory/
pricing pipelines.*)

## Why the problem matters

Temporal leakage is the silent killer of backtests and reports. An analysis
that uses a price, score, or label *after* the decision time — or that trusts a
provider timestamp that was re-stamped — produces results that look fine and
are wrong. Point-in-time discipline is what makes a dataset trustworthy.

## Relevant content (historical, aggregate)

- **API-clock rule:** the provider `commence_time` was never trusted (140
  anomalous values found); the pipeline's own capture clock governs.
- **Zero post-tip observations** enforced in the study joins.
- **Provider-stamp artifact classes documented:** `last_update` proven
  provider-re-stamped (quote age unmeasurable from the stamp; median ~36 s);
  a verified side-swap class (one retail book quoted inverted against a board
  — generalized here, no named book).
- **Stale-artifact quantification:** ~31.6% of odds rows were >12 h stale
  artifacts.
- **Timezone ambiguity cost measured:** a ±5 h batch-stamp ambiguity swung
  pool-movement measurements ~11×; the conservative +5 h safe-cutoff rule
  adopted to control it costs ~40% of first-Out observations as a
  leakage-control expense — observation loss (records become unknowable at
  cutoff), not signal destruction.

## Cross-provider identity reconciliation

- Strict event-ID joins across providers; an unresolved-pair taxonomy with
  counts (recoverable via a unique-identity patch, unresolvable, and
  collision-suppressed classes).
- The unique-or-reject ladder: a mapping is accepted only if unique on both
  sides; ties are rejected, never broken by heuristic preference.
- A recovery patch is explicit, tested, and reports its recovered-row count —
  never implicitly re-attempted.

## Failure modes

- Trusting provider timestamps for freshness (re-stamping defeats it).
- As-of joins that admit post-decision observations.
- Naive timezone handling of batch stamps (the ±5 h ambiguity).
- Identity joins that merge non-unique matches.

## Validation methodology

- The leakage demonstration is **executable**: the same consensus analysis runs
  naive (leaky) vs point-in-time correct, and the before/after delta quantifies
  the leakage inflation.
- Injected artifact classes (future-dated, stale, restamped, side-swapped) are
  caught by named detectors (negative controls).

## Actual verified findings

- The historical program's temporal rules and measured costs (above).
- Synthetic demonstration: on injected settled post-event bait, the naive
  pipeline scores **100% accuracy** vs the point-in-time pipeline's **47.5%**
  — the leakage inflation, made concrete.

## Decisions made

- Capture clock only; provider stamps recorded verbatim, never gating.
- Conservative +5 h safe-cutoff for ambiguous stamps.
- Unique-or-reject identity ladder; explicit tested patches.

## Limitations

- The synthetic demonstration is a methodology rerun, not the historical data
  (which is not redistributable).
- Historical findings interleave several projects; the public version is
  reframed as a methodology case study over synthetic fixtures.

## Transferable engineering lessons

- An observation must carry its own availability time; gate on it.
- Never trust a provider stamp for freshness; record it, don't gate on it.
- Resolve timezone ambiguity conservatively; measure the cost of getting it
  wrong.
- Identity joins must be unique-or-reject, with explicit patches.

## Relevant executable demonstration

`src/smresearch/clock.py` (as-of joins, freshness, safe-cutoff, temporal split,
outcome admissibility) and `pipelines/replay.py` (the executable before/after
leakage demo).

```bash
PYTHONPATH=src python3 -m smresearch replay
```

See `results/sample_output/replay.json`, `charts/leakage_demo.svg`, and
`tests/test_clock.py` / `tests/test_artifacts.py` (negative controls).

## Evidence references

- Historical aggregate: verified against the private research record (audit +
  contract documents). Classification: historically documented / directly
  verified per item.
- Synthetic demonstration: `src/smresearch/clock.py`, `pipelines/replay.py`,
  `src/smresearch/identity.py`.
- Claim register: private SPORTS-02 evidence map (CS-5 material).