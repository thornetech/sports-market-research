# CS-4 — Frozen-protocol research with economic floors and multiplicity math

**Evidence class:** historical aggregate (private data) + synthetic rerunnable
demonstration.

## Executive summary

A confirmatory study was run under a protocol whose **SHA-256 hash was frozen
before any holdout evaluation**. The verdict — **INCONCLUSIVE** — was assigned
by pre-set protocol logic, not by the desired outcome. All four pre-registered
leave-one-season-out hypotheses produced effects ≤ 0.0002 nats, **10–30× below
the 0.002-nat economic floor**. One negative finding was preserved: adding a
walk-forward Elo feature *significantly degraded* out-of-sample log loss. The
protocol hash was re-verified unchanged after execution.

## Original question

Is there any credible predictive signal for spreads/totals beyond the market
line? (Transferable framing: *preregistered testing where the null is the
deliverable.*)

## Why the problem matters

The easiest way to "find" an effect is to decide the hypothesis, the threshold,
and the holdout after seeing the data. A frozen protocol makes that impossible:
the analysis plan is hash-committed before execution, the economic floor is
declared in advance, and multiplicity is accounted for explicitly. The null
result is then credible.

## Relevant scale (historical aggregate)

- Protocol v1.0 SHA-256-frozen pre-holdout: `0108f722…acefb`
  (independently recomputed and matched during verification).
- 4 pre-registered LOSO hypotheses.
- Economic floor: 0.002 nats/game.
- Multiplicity: 44 within-fold CI tests at α = 0.05 → ~2.2 expected false
  positives; P(≥1 false positive) ≈ 89% — reported, not hidden.

## Experimental / engineering design

- Protocol (hypotheses, criteria, floor, multiplicity plan, holdout definition)
  serialized → SHA-256 → frozen **before** evaluation.
- Verdict assigned by pre-set decision rules.
- Hash re-verified **after** execution (protocol unaltered).
- Negative findings preserved as findings.

## Failure modes

- Post-hoc threshold/hypothesis selection (prevented by the freeze).
- Conflating statistical significance with economic significance (prevented by
  the economic floor, distinct from the CI).
- Ignoring multiplicity (prevented by explicit FP accounting).

## Validation methodology

- Protocol hash recomputed independently (main-agent `sha256sum` during
  verification matched the frozen hash exactly).
- Closeout checks re-verified computed == frozen.
- Advisor findings reconciled with zero verdict impact.

## Actual verified findings (historical aggregate)

- **Verdict: INCONCLUSIVE** (assigned by protocol logic).
- All 4 hypotheses ≤ 0.0002 nats vs the 0.002 floor.
- Elo-addition **significantly degraded** OOS log loss (negative finding kept).
- Descriptive: home cover 49.23%; big-favorite under-cover 47.40%; break-even
  52.381%.

## Decisions made

- The purchase/acquisition gate stays closed; hypotheses are not retested
  (retirement discipline).
- Publish the methodology and the null; the negative result is the deliverable.

## Limitations

- Historical prices only; no prospective validation.
- Agent-only independence.

## Transferable engineering lessons

- Hash-freeze the analysis plan before execution; re-verify after.
- Separate the economic floor from statistical significance.
- Account for multiplicity explicitly (expected FP, P(≥1 FP)).
- Preserve negative findings; INCONCLUSIVE is a valid, honest verdict.

## Relevant executable demonstration

`pipelines/research/frozen_protocol.py` reruns the pattern: build protocol →
SHA-256 freeze → verify → execute on a per-season holdout → assign verdicts by
pre-set bars → re-verify hash → multiplicity accounting. A **tamper negative
control** modifies the frozen protocol and asserts re-verification raises
`ProtocolFrozenError`.

```bash
PYTHONPATH=src python3 -m smresearch research frozen
```

See `results/sample_output/frozen_protocol.json`.

## Evidence references

- Historical aggregate: verified against the private research record (protocol
  hash independently recomputed). Classification: directly verified + hash
  re-derived.
- Synthetic demonstration: `pipelines/research/frozen_protocol.py`.
- Claim register: private SPORTS-02 evidence map (CLM-C06).