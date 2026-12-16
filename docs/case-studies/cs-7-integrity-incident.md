# CS-7 — A production data-corruption incident, end to end

**Evidence class:** historical aggregate (private data) + synthetic rerunnable
demonstration.

## Executive summary

Stored final scores were corrupted: **35 of 311** season rows carried live
in-progress scores, including **5 winner flips** and one physically impossible
**85–85 tie**. The incident was caught by an independent audit, the root cause
was reproduced in isolation, the repair changed **exactly 35 rows** with
everything else **byte-identical**, and a permanent disjoint-source monitor was
shipped. A 29-check regression suite re-detects the original corruption. This
is the full incident lifecycle with receipts.

## Original question

When stored finals were wrong, how do you prove it, fix it safely, and prevent
recurrence? (Transferable framing: *incident response for data pipelines.*)

## Why the problem matters

Data corruption that is fixed by "making it look right" is not a fix — it is a
cover-up. Trustworthy incident response requires: independent detection, a
reproduced root cause, a repair that provably changes only what it should,
verification, and a permanent control. Each step is a place where teams usually
cut corners.

## Relevant scale (historical aggregate)

- 35 of 311 rows corrupted; 5 winner flips; one impossible 85–85 tie.
- Repair changed exactly 35 rows; everything else byte-identical;
  `PRAGMA integrity_check` ok.
- Downstream derived analyses were affected (betting-ledger detail excluded
  per D-4 — described qualitatively, without bet counts); team ratings wrong
  for all 30 teams during the corruption window (mean magnitude ~7.7).
- Permanent control: hourly disjoint-source monitor + 29-check regression
  suite; 20 regression cases × 2 runs, 0 fails.

## Experimental / engineering design

- **Detection by disjoint source:** the audit cross-checks stored finals
  against a source the ingestion path never reads. Independence is the point —
  an auditor sharing the writer's inputs inherits the writer's blind spots.
- **Root cause reproduced in isolation:** an idempotent write
  (`INSERT OR IGNORE`) froze the first-seen in-progress row and never updated
  it to final; no status check gated the overwrite.
- **Containment before repair:** affected rows quarantined and writes halted
  first; repair is a separate, planned, verified step.
- **Exact-row repair plan:** the plan names the rows to change and asserts
  everything else is untouched (population hash before/after).
- **Recurrence prevention:** the final-only ingestion gate now rejects
  in-progress-over-final writes; the disjoint-source monitor runs on a schedule.

## Failure modes

- The idempotency tool (`INSERT OR IGNORE`) caused the corruption it was meant
  to prevent — a documented, honest failure mode.
- Repairing without a byte-identity assertion (how do you know you only fixed
  what was broken?).
- Detection that shares inputs with the writer (no independence).

## Validation methodology

- Root cause reproduced in isolation before repair.
- Repair verified: exactly 35 rows changed, rest byte-identical,
  `PRAGMA integrity_check` ok.
- 29-check regression suite re-detects the original corruption on a pre-repair
  backup; 20 cases × 2 runs.
- Independent re-verification session (declined to act on a stale instruction —
  no changes made; honesty over activity).

## Actual verified findings

- The incident scale, repair discipline, and permanent control (above).
- The synthetic demonstration reproduces the full lifecycle and verifies
  byte-identity restoration.

## Decisions made

- Contain before repair; exact-row plans; byte-identity verification.
- Ship a permanent disjoint-source monitor; pin the regression suite.
- Publish the aggregate incident facts; exclude betting-ledger detail.

## Limitations

- The historical incident is aggregate-only here; the raw records are not
  redistributable.
- Single-host deployment context; no HA/centralized logging in the source
  environment.

## Transferable engineering lessons

- Detect with a source independent of the writer.
- Reproduce the root cause in isolation before fixing.
- Repair with an exact-row plan; verify byte-identity of everything else.
- Contain before you cure; ship a permanent control; pin a regression suite.
- An idempotency shortcut can become the corruption source — gate on status.

## Relevant executable demonstration

`pipelines/incident_demo.py` + `src/smresearch/integrity.py` — the full
lifecycle on a synthetic store: corrupt → detect (disjoint-source audit) →
classify → contain → repair (exact-row plan) → verify (byte-identity restored,
`integrity_check` ok, zero post-repair findings) → root-cause record →
recurrence-prevention gate demo.

```bash
PYTHONPATH=src python3 -m smresearch incident
```

See `results/sample_output/incident_demo.json`, `charts/incident_lifecycle.svg`,
`tests/test_integrity.py`, `tests/test_pipelines.py`.

## Evidence references

- Historical aggregate: verified against the private integrity-audit record.
  Classification: directly verified.
- Synthetic demonstration: `pipelines/incident_demo.py`,
  `src/smresearch/integrity.py`.
- Claim register: private SPORTS-02 evidence map (CLM-D01…D06).