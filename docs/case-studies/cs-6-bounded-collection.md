# CS-6 — Operating a bounded collector under a hard API budget

**Evidence class:** historical aggregate (design parameters + date-bound
operational observations) + synthetic rerunnable demonstration.

## Executive summary

An automated acquisition pipeline operated inside a **30-day, 1,000-credit
authorization window that code enforces and that cannot be renewed**
(activated 2026-12-08T10:54:23Z, expiring 2027-01-07T10:54:23Z). At the
date-bound evidence cut (2026-12-15) roughly **7 days of the window had
elapsed and been observed**; the remaining ~23 days were still future and were
**not** operated. Over the observed window: **0 missed polls, 0 hard-cap
breaches, 0 identity mismatches, 0 reconciliation anomalies** — daily
credit-reconciliation identity MATCH on every daily summary (2026-12-08 …
12-15). The design is ledger-based (not counter-based), cap-before-network,
with an immutable fail-closed expiry, a crash-recovery ladder that biases
against under-accounting, and honest miss recording.

## Original question

Can an automated acquisition pipeline operate reliably across a 30-day credit
authorization window that the code itself enforces — with no renewal path and
no ability to breach the ceiling — without overspending or hiding misses?
(Transferable framing: *any metered third-party API relationship — quotas,
budgets, kill switches.*)

## Why the problem matters

Metered-API spend is easy to lose: counters reset on restart, retries double
bill, crashes strand in-flight requests, and a config drift can silently raise
a ceiling. A pipeline that can overspend, or that hides its misses, is an
operational liability. The discipline here makes overspend structurally
impossible and misses honestly reported.

## Relevant scale (historical: design parameters + date-bound observations)

The durations below are deliberately kept distinct: the **authorized window
is not the observed operating time**, and no future day is claimed as
completed.

- **Authorized duration:** a 30-day window — activated 2026-12-08T10:54:23Z,
  expiring 2027-01-07T10:54:23Z — under a **1,000-credit** production
  authorization with an **immutable expiry** (code-capped at
  `min(duration_days, 30)`) and **no renewal path**.
- **Scheduled duration / planned coverage:** the strategy-B plan for the full
  window — 63 games in horizon, 25 collection windows, ~232 polls, ~696
  credits estimated.
- **Observed operating duration (date-bound):** ~7 days elapsed at the
  2026-12-15 evidence cut (22.91 days of the authorization still remaining);
  the rest of the window was future, not operated.
- **Actual coverage at the evidence cut (2026-12-15):** 65 polls completed and
  184 still planned (future); **0 missed windows, 0 hard-cap breaches**; daily
  credit-reconciliation identity **MATCH on every daily summary**
  (2026-12-08 … 12-15); 5 cumulative by-design soft-cap alerts (alert-and-
  proceed); observations across 44 distinct games × 12 books × 3 markets;
  65 raw content-addressed captures, all parsed (newest 2026-12-15T01:16:16Z).
- **Completed validation:** a **69-test offline suite** (mocked transports,
  zero network); contract-first 15-table schema.
- **Pending operational evidence:** the full 30-day window was **not**
  completed by the evidence date (184 of the scheduled polls were still
  future); the crash-recovery ladder was never exercised by a production
  incident (test/hermetic only); the first-window verification gate's formal
  pass was never recorded.

> **Phrasing note.** Live credit-burn figures and account balances are
> deliberately **excluded** (owner decision D-4 / licensing review); this
> narrative uses design-parameter phrasing and date-bound aggregate
> operational observations only.

## Experimental / engineering design

- **Guard chain (fixed order):** gates → single-writer lock → durable halt →
  authorization expiry (fail-closed) → free-sync → crash recovery →
  cap-before-network.
  (The reference implementation here omits the historical "free-sync" step
  from the original guard chain; the remaining order is preserved.)
- **Ledger-based budget:** spend is append-only charge records in the DB;
  immune to restart/reboot/billing-cycle crossing.
- **Cap-before-network:** a capped window makes **zero requests** (CAPPED is a
  decision, not a failure).
- **Hard expiry:** written once at activation, immutable at the code level
  (a direct DB write is owner-level access, outside this enforcement);
  fail-closed at tick and mid-loop; after expiry, refusal at zero cost; no
  renewal path.
- **Crash-recovery ladder:** evidence-driven; **over-charge, never
  under-count**; recovery halts for owner review.
- **Honest miss recording:** missed windows recorded `UNAVAILABLE`/`missed`,
  never fabricated; a bounded pilot that failed was closed as MISSION MISS with
  `finished_utc = null` preserved.

## Failure modes

- Counter-based budgeting (lost on restart).
- Retry double-billing.
- Crash stranding an in-flight paid request.
- Config drift raising the effective ceiling.
- Fabricating coverage for a missed window.

## Validation methodology

- Offline test suite with mocked/injected transports (zero network).
- Daily reconciliation identity checked (ledger vs provider counter).
- Crash-recovery ladder verified hermetically — **with an explicit proof
  caveat:** the ladder was never exercised by a *production* incident, so its
  verification is test/hermetic only, not field-proven.

## Actual verified findings

- The guard-chain/ledger/expiry/recovery design operated cleanly over the
  ~7-day observed window — a **partial** window (184 scheduled polls still
  future at the evidence cut), not a completed 30-day run.
- The MISSION-MISS pilot closeout was preserved honestly (never relabeled).

## Decisions made

- Ledger-based, cap-before-network, immutable expiry, owner-only un-halt.
- Publish the design pattern; exclude live burn figures/balances.

## Limitations

- Single provider; no live reboot drill performed (gate residual).
- Crash-recovery ladder verified hermetically, not by a production incident
  (disclosed caveat).
- No production-era independent `verify` re-run.

## Transferable engineering lessons

- Ledger budgets beat counters for metered spend (restart-immune).
- Cap-before-network: a capped window makes zero requests.
- Fail-closed expiry with no renewal path; owner-only un-halt.
- Over-charge, never under-count, in crash recovery.
- Record misses honestly; a failed pilot is a result, not a shame.

## Relevant executable demonstration

`pipelines/collect_demo.py` + `src/smresearch/ledger.py` +
`src/smresearch/expiry.py` + `src/smresearch/adapters/` (mock provider) — a
from-scratch offline reference implementation. It demonstrates budget
exhaustion (soft budget + protected reserve), cap-before-network (zero requests
when capped), per-attempt retry billing, crash-recovery ladder, fail-closed
expiry, and reconciliation.

```bash
PYTHONPATH=src python3 -m smresearch collect
./scripts/demo.sh   # end-to-end
```

See `results/sample_output/collector.json`, `charts/collection_budget.svg`,
`tests/test_ledger.py`, `tests/test_expiry.py`, `tests/test_pipelines.py`.

## Evidence references

- Historical design parameters + date-bound operational observations: verified
  against the private record. Classification: directly verified (design),
  date-bound aggregate (operations).
- Synthetic demonstration: `pipelines/collect_demo.py`.
- Claim register: private SPORTS-02 evidence map (CLM-E06…E11, CLM-F01…F04).