# CS-2 — A headline result that was wrong, caught by independent audit

**Evidence class:** historical aggregate (private data; aggregate findings
published) + synthetic rerunnable demonstration.

## Executive summary

A feasibility study reported a market-adjacent "blind spot" diagnostic — a
dimensionless correlation between the availability differential and a
market-minus-anchor logit gap — suggesting the market was mispricing an
availability differential. **It was a bug.** Two disjoint re-derivation
audits traced it to a row-order mispair in a feature-construction step,
corrected the association (sign reversal), archived the pre-fix artifact,
and proved the fix output-neutral on the parts that were correct. The
genuine star-differential effect survived the audit; the false discovery did
not. This is the self-correction story with receipts — the measured values
are withheld from the public candidate under the commercial publication
posture (owner/legal review pending); the lesson and the method are
preserved, and the methodology is replayed as clearly labeled synthetic
demonstrations in the dashboard.

## Original question

Do cutoff-known injury-availability differentials add predictive value, and
does the market already price them? (Transferable framing: *how do you catch
your own false discovery?*)

## Why the problem matters

The most damaging error in research engineering is not a wrong number — it is
a *confidently published* wrong number that downstream work builds on. A
program that cannot catch its own false discoveries cannot be trusted, even
when most of its results are sound. The defense here is structural: preregistration,
frozen gates, and **independent re-derivation** by disjoint passes.

## Relevant scale (historical aggregate)

- Two independent audit re-derivations; base model reproduced bit-exactly
  (max |Δp| = 0.0).
  (Population counts and injury-snapshot input counts are withheld under
  the publication posture — SPORTS-06.1 owner decision; private evidence
  records retain them.)

## Experimental / engineering design

- Preregistration with a pre-outcome amendment; gate criteria fixed before
  results.
- 6 folds + era-halves + ISO-week paired bootstrap + permutation null.
- Two **disjoint** audit re-derivations (agent-implemented independent passes —
  not human-independent; this limitation is disclosed).

## Failure modes

- The originally reported blind-spot association was an **m5 row-order
  mispair bug**: a feature was joined on the wrong index, manufacturing a
  spurious correlation (value withheld under the commercial publication
  posture).
- A preregistered market clause was **never performed** (an unjustified
  omission) — caught by the audit, not by the original run.

## Validation methodology

- The audit re-derived the base model **bit-exactly** (max |Δp| = 0.0), proving
  the harness itself was sound before blaming it.
- The bug was reproduced in isolation; the corrected association was
  re-derived independently by the second audit (values withheld under the
  commercial publication posture).
- The pre-fix artifact was archived, not deleted — history is preserved,
  never silently rewritten.

## Actual verified findings (historical aggregate)

Measured values from this program are **excluded from the public candidate**
under the commercial publication posture (register CLM-C02/C03/C04: owner or
legal review required; upstream availability panels derive from stats.nba.com
endpoints under NBA.com ToU §9(ii)/(iv)). The verified *shape* of the
findings is preserved here without values:

- A genuine star-differential effect survived the audit across folds and
  eras (direction and significance class only; magnitudes withheld).
- The originally reported "market blind spot" association was a bug; the
  corrected association reversed sign.
- The market increment over the anchor was statistically indistinguishable
  from zero — the market already prices the differential.
- Near-tip prices outperformed T−2h prices, so the open question is
  *timing*, not features.

The methodology is replayed as clearly labeled synthetic demonstrations in
the dashboard (FIG 11/12); private evidence records retain the exact values.

## Decisions made

- Correct in place; archive the pre-fix artifact; note the supersession.
- Disclose that the audits were agent-disjoint, not human-independent.
- Disclose that the prereg market clause was never performed.

## Limitations

- The third look at the 2023–26 window means future confirmation from those
  seasons is re-testing, not independence.
- Exact reproduction of the original (pre-fix) value is machine/scan-order
  dependent (documented).
- Audit independence was agent-level, not human-level.

## Transferable engineering lessons

- Re-derive the harness bit-exactly before trusting a surprising result.
- Archive pre-fix artifacts; never silently rewrite history.
- Independent re-derivation by disjoint passes catches false discoveries.
- A corrected negative is more valuable than an unverified positive.

## Relevant executable demonstration

The screening rerun (`pipelines/research/screening_study.py`) demonstrates the
*knowability screen* that prevents the class of error CS-2 describes: a
strongly-significant post-event feature is **excluded** by provenance, not
celebrated — significance alone is not sufficient.

```bash
PYTHONPATH=src python3 -m smresearch research screening
```

See `results/sample_output/screening_study.json` and
`charts/candidate_attrition.svg`.

## Evidence references

- Historical aggregate: verified against the private research record
  (feasibility report + two audit reports + archived pre-fix artifact).
  Classification: directly verified.
- Synthetic demonstration: `pipelines/research/screening_study.py`.
- Claim register: private SPORTS-02 evidence map (CLM-C02…C06).
- **Data basis and licensing.** The availability snapshots behind the
  star-differential aggregate come from a public sportsdataverse release
  (`nba_stats_injury_report`); this study did not use the excluded
  `injuries_2010_2020.csv` or NBA.com injury PDFs, and no raw injury records
  are published. NBA.com Terms of Use §9(iv) (gambling-use bar on NBA
  Statistics) is an owner-flagged consideration for this sports-markets
  repository; see [data-provenance.md](../data-provenance.md) for the full
  disposition and the §9(iv) disclosure.