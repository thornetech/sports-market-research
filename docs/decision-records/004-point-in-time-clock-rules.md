# ADR-004 — Point-in-time clock rules

**Status:** Accepted (directive §7.C; CS-5 design evidence).

## Context

Temporal leakage is the silent killer of backtests and reports. An analysis
that uses a price, score, or label *after* the decision time — or that trusts a
provider timestamp that was re-stamped — produces results that look fine and
are wrong. The original program measured the cost of getting this wrong (a ±5 h
timezone-ambiguity defect swung pool-movement measurements ~11×; the
conservative +5 h safe-cutoff rule adopted to control it costs ~40% of
first-Out observations as a leakage-control expense — observation loss, not
signal destruction).

## Decision

Encode point-in-time correctness in one module (`smresearch.clock`) with
explicit rules:

1. **Capture clock only.** The pipeline's own capture time is the only
   admissible freshness clock. Provider stamps are recorded verbatim for
   provenance but never gate freshness (providers re-stamp on revision; quote
   age is then unmeasurable from the stamp).
2. **Known-at time.** An observation is knowable at
   `known_at = captured + publication_delay`. Analyses gate on
   `known_at <= cutoff`.
3. **Future data is rejected, not clamped.** Strict mode raises `LeakageError`
   so callers cannot mistake leakage for exclusion.
4. **Event-time boundaries.** Pre-event windows end at the event start; outcome
   fields are governed by `outcome_available_at`, never the event clock.
5. **Outcome leakage prevention.** An outcome is admissible only at/after its
   availability time; missing availability fails closed.
6. **Conservative safe-cutoff** for timezone-ambiguous stamps (the +5 h rule):
   push the availability boundary earlier so ambiguous records can never leak
   into a pre-event window.
7. **Temporal separation.** Train/test splits carry an explicit gap; no
   observation crosses the boundary in either direction.

## Consequences

- **Positive:** leakage is structurally prevented and *demonstrable* — the
  replay pipeline runs the same analysis naive vs correct and quantifies the
  inflation (CS-5: naive 100% vs correct 47.5% accuracy on bait events).
- **Positive:** the rules are unit-tested (including ±5 h ambiguity cases) and
  exercised by the artifact negative controls.
- **Cost:** every observation must carry its own availability time; ingestion
  is more disciplined. This is the price of trustworthy temporal data.