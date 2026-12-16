# Research limitations

What the findings in this repository **cannot** establish. Stated plainly,
because an honest negative result is only worth as much as its disclosed
limits.

## The central constraint

**"Zero credible positives" is not proof that no inefficiency exists.** A null
result bounds what was tested, not what is true. Every null in this repository
carries this caveat:

- **Per-cell power is bounded.** The 92-cell study required n ≥ 30 per cell;
  56 of the 60 covered cells (the WEAK+/WEAK− verdicts) had CIs straddling
  zero. A cell can be genuinely inefficient and still not clear the bar at
  its sample size.
- **The close proxy is not a true closing line.** Historical "close" values are
  proxies (latest pre-tip snapshot within freshness rules), not exchange
  official closes.
- **Single market.** The efficiency study is moneyline-only; spreads/totals were
  tested separately (and returned their own nulls).
- **Historical prices only.** No prospective validation was performed;
  historical inefficiency does not guarantee prospective inefficiency.

## Multiplicity

- The historical **92-cell study applied no formal FDR control.** Its per-cell
  95% bars admit ~1.5 expected false positives across 60 testable cells; the
  3 credible-negative cells rest on robustness checks (LOSO sign stability),
  not family-wise error control. This is disclosed in
  [CS-1](case-studies/cs-1-efficiency-testing.md), not hidden.
- The screening program (CS-3) applies a formal multiplicity **control**
  (Benjamini-Hochberg FDR). The frozen-protocol demonstration (CS-4) and the
  historical ST/E1 pattern apply **expected-false-positive accounting**
  (CI-based verdicts, no p-values, so no formal FWER/FDR control) — that
  accounting is disclosed, not conflated with formal control.

## Independence and replication

- **Agent-only independence.** The audit re-derivations (CS-2) were
  agent-implemented independent passes, **not human-independent**. They catch
  implementation errors but are not a substitute for human replication.
- **No external replication.** No finding in this repository has been
  independently replicated outside the original program.
- **Single-researcher program.** Convergence of disjoint passes is not the same
  as convergence of independent researchers.

## The NFL environment

- **NFL has zero research findings.** It contributed infrastructure-and-
  governance maturity (collection design, budgets, expiry, testing), never
  research results. No NFL research claim appears anywhere in this repository,
  and the two domains are never conflated. At the planned 30-day/63-game collection
  scale, only one registered research direction (freshness/staleness) was
  well-powered; regime claims would need multiple prospective seasons.

## Synthetic demonstrations

- The synthetic reruns (`pipelines/research/`, `pipelines/replay.py`,
  `pipelines/incident_demo.py`, `pipelines/collect_demo.py`) are
  **methodology demonstrations**, not historical findings. They prove the
  machinery works on data with known properties; they do not re-derive the
  historical results (whose data is not redistributable).
- The synthetic market is a **true null by construction** (planted edge off by
  default), so any hypothesis that clears the pre-set bars is a false positive
  *by construction* — the frozen-protocol rerun (CS-4) demonstrates exactly
  this (1 of 4 hypotheses cleared the bars on the true null, within the
  expected-FP accounting). The planted-signal sensitivity controls exist
  precisely to prove the harness would detect a real edge if one were present;
  the bars firing on a true null is not proof of an edge, and "no edge found"
  would not be proof of efficiency either.

## Generalization

- Features, markets, and league structure are domain-specific (synthetic
  sports markets). The *methodology* transfers; the *findings* do not generalize
  beyond the domains studied.
- Effect sizes are reported with CIs and economic floors; a statistically
  significant effect below the economic floor is not actionable.

## Operational claims

- The crash-recovery ladder (CS-6) was verified **hermetically**, not by a
  production incident — disclosed in that case study.
- No live reboot drill was performed for the original collector; no
  production-era independent `verify` re-run exists. These are stated as gaps,
  not glossed.

## What would strengthen the work

Prospective validation; human-independent replication; formal multiplicity
control in the historical efficiency study; true closing lines rather than
proxies; multiple markets and seasons; and an external reproduction of at
least one negative result.