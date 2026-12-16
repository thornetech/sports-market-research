# CS-1 — Testing market efficiency across 92 bookmaker-season cells

**Evidence class:** historical aggregate (private data; aggregate findings
published) + synthetic rerunnable demonstration.

## Executive summary

Across four seasons of a paid historical price archive, a preregistered
cell-level study tested whether any bookmaker×season moneyline cell showed a
statistically robust exploitable positive edge. The study grid is **92 cells
(23 books × 4 seasons)**; **60 were populated and evaluated** (22 / 16 / 11 /
11 books per season), and **32 grid cells were no-bets** (the book did not
operate that season). **Zero of the 60 covered cells showed a credible
positive edge.** Three cells showed robust *negative* edges (an
adverse-selection pattern). The result is an honest negative, preserved as the
deliverable.

## Original question

Do any bookmaker×season moneyline prices show a statistically robust
exploitable edge? (Transferable framing: *is any vendor/market channel
systematically mispriced for our use case?*)

## Why the problem matters

Market-efficiency questions are only meaningful if the testing apparatus
cannot be fooled by noise, multiplicity, or look-ahead. A study that "finds an
edge" by selecting cells post hoc, ignoring multiple comparisons, or leaking
future information is worse than no study. The discipline here — pre-set bars,
multiplicity accounting, point-in-time joins — is what makes a *negative*
result trustworthy.

## Relevant scale (historical aggregate)

Population accounting (reconciled against the retained results; the grid, the
covered cells, and the no-bets are distinct populations and are never merged):

- **Study grid (possible combinations):** 92 cells = 23 books × 4 seasons
  (2022-23 … 2025-26).
- **Covered / evaluated cells:** 60 = 22 + 16 + 11 + 11 (books present per
  season; composition changes). Every covered cell was evaluated.
- **No-bets grid cells:** 32 = 92 − 60 (book absent that season; no
  observations, never evaluated).
- 4,929 odds-aligned games (1,231 / 1,231 / 1,234 / 1,233 per season).
- 572,638 paid price observations (provider rows; moneyline only).

*Counting-unit discipline:* these are provider rows and games, not snapshots
or derived records. They are never summed into a single headline number, and
the 92-cell grid is never reported as "92 evaluated cells."

## Experimental / engineering design

- Strict event-ID joins; an API-clock rule (zero post-tip observations).
- Valid price = both sides quoted at the same snapshot timestamp, ≤48 h fresh.
- Consensus = leave-one-source-out (LOSO) median, vig-removed, at strict
  simultaneity.
- Strategies evaluated per cell; game-level bootstrap (2,000 resamples, seed 7).
- **Pre-set** decision bars: CREDIBLE+ requires n ≥ 30 ∧ CI_lo > 0.

## Failure modes

- Multiplicity: 60 testable cells at a per-cell 95% level admit ~1.5 expected
  false positives (one-sided reading: each credible verdict is a 2.5% tail,
  60 × 0.025 ≈ 1.5); the 3 CREDIBLE− cells rest on robustness checks (LOSO
  sign stability), **not** on family-wise error control.
- **Cells are not independent:** within a season the books share the same game
  outcomes (they differ only in price), so the 60 covered cells are ≈ 4
  season-level outcome streams, not 60 independent tests. The ~1.5 figure is a valid
  *expectation* (linearity needs no independence), but false positives arrive
  in season-level clusters.
- Sparse coverage per book-season (book count shrinks 22→16→11→11).
- The close proxy is not a true closing line.

## Validation methodology

- Tally arithmetic re-verified against the retained results: covered-cell
  verdicts 0 + 3 + 22 + 34 + 1 = 60, plus 32 no-bets grid cells = 92 = 23×4.
- ROI values re-derived from the retained results JSON.
- Supersession check: the verdict is standing, extended by an independent
  cross-book study and closed out by a frozen-protocol confirmatory test.

## Actual verified findings (historical aggregate)

Verdicts apply to the **60 covered cells**; the **32 no-bets** grid cells
(book absent that season) carry no verdict:

| Verdict (covered cells) | Cells |
|---|---|
| CREDIBLE+ | **0** |
| CREDIBLE− | 3 |
| WEAK+ | 22 |
| WEAK− | 34 |
| INCONCLUSIVE | 1 |
| **Covered subtotal** | **60** |
| no-bets (grid cells, book absent) | 32 |
| **Grid total** | **92** |

Pooled per-book closing-line-value vs consensus spans roughly +0.14% … +2.76%
across the 23 books — all below a ~4% vig (published as an unnamed aggregate
range; book-level financials are excluded).

## Decisions made

- Publish the aggregate tally and methodology; keep book-level financial
  details private (owner decision D-4).
- Preserve the negative result; do not re-test the hypotheses after the fact
  (retirement discipline).

## Limitations

- **"0 credible+" is not proof that no inefficiency exists.** Per-cell power is
  bounded; the market is moneyline-only; the close proxy is not a true close.
- **No formal multiplicity control** was applied in the historical study; the
  3 credible-negative cells rest on robustness checks, not FDR control.
- Historical prices only; no prospective validation.
- Season-level book counts shrink; later seasons have thinner per-cell evidence.

## Transferable engineering lessons

- Pre-set decision bars before evaluation; never move them to fit results.
- Account for multiplicity explicitly, or disclose its absence.
- LOSO consensus prevents self-inclusion bias.
- A rigorous negative is a deliverable, not a failure.

## Relevant executable demonstration

`pipelines/research/efficiency_study.py` reruns the cell-level pattern on
synthetic data: (book, season) cells, always-back-home ROI at the latest
point-in-time-correct price, seeded bootstrap CIs, pre-set verdict bars, and a
planted-edge **sensitivity control** establishing perturbation response (the
planted book's cells must shift more than any other's, so the null is not
vacuous); detection / direction / power ride on the pre-set decision bars,
which are known-answer tested separately.

```bash
PYTHONPATH=src python3 -m smresearch research efficiency
```

The synthetic baseline is a true null (no credible positives expected); the
sensitivity control isolates the planted book. See `results/sample_output/efficiency_study.json`.

## Evidence references

- Historical aggregate: verified against the private research record (aggregate
  findings only; raw data not redistributable). Classification: re-derived
  tally + re-derived ROI from retained results.
- Synthetic demonstration: `fixtures/`, `pipelines/research/efficiency_study.py`,
  `charts/negative_results.svg`, `charts/statistical_uncertainty.svg`.
- Claim register: private SPORTS-02 evidence map (CLM-B01…B07).