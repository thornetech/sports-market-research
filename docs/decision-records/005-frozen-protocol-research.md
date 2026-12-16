# ADR-005 — Frozen-protocol research pattern

**Status:** Accepted (directive §7.E; CS-3/CS-4 design evidence).

## Context

The easiest way to "find" an effect is to decide the hypothesis, threshold, and
holdout after seeing the data. A research program that can move its goalposts
produces results nobody can trust — including the program's own authors.

## Decision

Confirmatory research runs under a **frozen protocol**:

- The analysis plan (hypotheses, decision criteria, **economic floor**,
  multiplicity plan, holdout definition, bootstrap settings) is serialized to
  canonical JSON and **SHA-256 frozen before any holdout evaluation**.
- Verdicts are assigned by **pre-set bars**, never by the desired outcome.
  INCONCLUSIVE is a valid verdict.
- The hash is **re-verified after execution** (the plan was not altered); a
  tamper negative-control proves modification is detectable
  (`ProtocolFrozenError`).
- **Statistical significance is separated from economic significance**: an
  effect must clear the economic floor *and* the CI bar to be credible
  (`metrics.classify_cell`).
- **Multiplicity is accounted explicitly** (expected false positives,
  P(≥1 FP)) — reported, not hidden.
- **Negative results are preserved**: registries keep every failure row;
  MISSION-MISS closeouts keep `finished_utc = null`.
- **Sensitivity controls** prove the harness detects planted signal before a
  null is trusted.

## Consequences

- **Positive:** a null result is credible because the goalposts could not move
  after the fact; the hash freeze is independently verifiable.
- **Positive:** the pattern is rerunnable on synthetic data
  (`pipelines/research/frozen_protocol.py`) with a tamper control.
- **Cost:** preregistration discipline is slower than ad-hoc analysis. That is
  the point — the discipline is what makes the result trustworthy.
- **Honesty constraint:** the historical 92-cell study predates formal FDR
  control in this program; that absence is disclosed (CS-1), not retrofitted
  into a claim.