# CS-3 — 160 preregistered interaction hypotheses, zero survivors

**Evidence class:** historical aggregate (private data) + synthetic rerunnable
demonstration.

## Executive summary

A large-scale hypothesis screen registered **160 preregistered interaction
candidates** against a frozen baseline and an untouched holdout. **Zero
survived** the gate criteria. Every failure row was preserved in the registry.
A planted-leakage sensitivity control proved the harness *could* detect a real
signal — so the null is meaningful, not a broken instrument.

## Original question

Do unconventional pregame interactions predict outcomes beyond a frozen
baseline? (Transferable framing: *large-scale hypothesis screening without
p-hacking.*)

## Why the problem matters

Screening many hypotheses guarantees false positives by chance. Without
preregistration, frozen baselines, multiplicity control, and sensitivity
proofs, a "screen" either drowns in noise or manufactures discoveries. The
discipline here — register everything, control multiplicity, prove the harness
sees signal — is what makes a zero-survivor result trustworthy.

## Relevant scale (historical aggregate)

- 160 preregistered candidates (corrected family breakdown: 38 first-order /
  91 second-order / 12 main-effect / 16 asymmetric / **2** context / 1 positive
  control = 160).
- Registry outcome: 140 rejected / 12 degenerate / 4 era-positive-holdout /
  3 near-miss / 1 invalid-duplicate / **0 shortlisted**.
- Walk-forward split: 2016-22 discovery, 2023-26 untouched holdout, 2027
  descriptive.

> **Correction note.** An earlier internal summary listed "10 context
> columns"; the retained registry contains **2** (G01, G02). The public figure
> uses the verified registry count. This is itself an example of the
> re-derive-from-artifact discipline.

## Experimental / engineering design

- Frozen consensus baseline reproduced to max |diff| 7.5e-12.
- ISO-week block bootstrap (1,000 resamples).
- Benjamini-Hochberg FDR control at q ≤ 0.10 across the registry.
- **Planted-leakage sensitivity control**: a candidate with a known leaked
  effect must be detected at ≳1e-3 nats/game — proving the harness sees signal.
- One invalid-duplicate candidate (K01) was caught and pinned as an executable
  test (the registry classifies it invalid-duplicate, matching the outcome
  tally below).

## Failure modes

- Multiplicity: 160 candidates at per-test thresholds admit many chance
  "hits"; BH controls the false-discovery rate.
- Degenerate candidates (zero variance, constant) must be rejected, not scored.
- A tautology (feature == outcome) would "predict perfectly" — caught, not
  celebrated.

## Validation methodology

- Full registry preserved (every candidate, every failure row).
- Frozen baseline reproduced bit-near-exactly before screening.
- Sensitivity control confirms detection capability.

## Actual verified findings (historical aggregate)

**0 / 160 candidates passed.** The only real signal (a main effect, permutation
p = 0.010) failed all gates. The null result is the deliverable.

## Decisions made

- Preserve the entire registry including failures; never prune to survivors.
- Publish the corrected family breakdown (2 context columns), not the stale 10.

## Limitations

- NBA-specific features; the sensitivity floor (~1e-3 nats) bounds what "zero
  survivors" can rule out.
- Agent-only independence (not human-independent replication).

## Transferable engineering lessons

- Preregister the candidate registry before screening.
- Control multiplicity (BH/Holm); report expected false positives.
- Prove the instrument detects signal (planted control) before trusting a null.
- Preserve failures; a registry of survivors only is a marketing artifact.

## Relevant executable demonstration

`pipelines/research/screening_study.py` reruns the pattern on synthetic data:
a planted signal (must PASS), 39 noise candidates (must fail), and a leakage
probe. The **two-screen design** is the lesson: a knowability/provenance screen
runs *first*, then statistics. The leakage probe is strongly significant yet
**excluded by knowability** — significance alone is not sufficient.

```bash
PYTHONPATH=src python3 -m smresearch research screening
```

See `results/sample_output/screening_study.json` and
`charts/candidate_attrition.svg`.

## Evidence references

- Historical aggregate: verified against the private research record (registry
  CSV re-counted). Classification: re-derived.
- Synthetic demonstration: `pipelines/research/screening_study.py`,
  `src/smresearch/metrics.py` (BH/Holm).
- Claim register: private SPORTS-02 evidence map (CLM-C01).