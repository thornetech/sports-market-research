# Runbook — bounded collector operations (reference implementation)

Operational runbook for the demo collector (`pipelines/collect_demo.py`). It is
an **offline reference implementation** — no live provider, no credentials, no
services. The runbook describes how to operate it through its lifecycle:
start, status, halt, recover, expire, and the budget/ceiling guarantees.

All commands assume the repo root and `PYTHONPATH=src` (the CLI bootstraps the
path itself when run as `python -m smresearch`).

## 0. Prerequisites

```bash
python3 -m pip install -r requirements-dev.txt   # pytest (dev only); runtime is stdlib
export PYTHONPATH=src
```

## 1. Start (run a bounded collection)

```bash
python3 -m smresearch collect            # writes work/collector.db; prints completeness report
```

What happens, in order (the guard chain):

1. **Single-writer lock** — a second concurrent writer is refused
   (`LockHeldError`), never allowed to corrupt state.
2. **Gate** — `enabled` must be true (default-deny pattern).
3. **Durable halt check** — if halted in the DB, refuse at zero cost.
4. **Expiry check (fail-closed)** — if the authorization has expired or its
   expiry is missing/corrupt, halt; never extend.
5. **Crash recovery** — book any unconfirmed dispatches (over-charge, never
   under-count), then halt for owner review.
6. **Cap-before-network** — authorize each attempt against the ceiling; a
   capped window makes **zero requests**.

Then: fetch (mock provider) → book charge → store → tick record →
completeness report + reconciliation.

## 2. Status / completeness

The `collect` output is a completeness report. Every planned window lands in
exactly one outcome bucket, and `windows_planned` — THIS run's pending-window
count — is the denominator the buckets reconcile against:
`done / missed / capped / unavailable / halted / outage / expired`. Also
reported: `malformed_dropped`, `observations_stored`, `credits_spent /
remaining` (cumulative persisted ledger state), `reconciles`, and per-window
outcomes.

- **Missed windows are recorded, never fabricated.** A provider outage marks
  windows `outage`; a transient-exhausted window `missed`; the count is honest.
- **Authorization expiry is its own bucket** (`expired`), surfaced with
  `halted: true` + an `expiry:` reason — never laundered into `unavailable`.
- `reconciles` is tri-state: `true` = both accounting identities held
  (identity 1: `SUM(non-anomaly ledger charges) == SUM(fetch_log costs)`;
  identity 2: the provider's in-process counter == credits booked this
  process — see `DemoCollector._reconcile`); `false` = one failed (ledger
  halted fail-closed); `null` = never evaluated (a refused early-return
  run) — not a failure.

## 3. Halt (owner-only, durable)

A halt is durable DB state: every later operation refuses at zero cost. There
is **no CLI un-halt** — un-halting is a deliberate owner-level DB operation, by
design, so a halt cannot be cleared accidentally or by a code path.

To halt the demo collector programmatically, set the durable halt state in the
ledger (`CreditLedger.halt(reason)`); subsequent `authorize`/`book`/`recover`
calls raise `HaltStateError`.

## 4. Recover (crash recovery ladder)

If a run is interrupted between dispatch and booking, the fetch_log retains an
**unconfirmed dispatch**. On the next start, the recovery ladder:

1. Books each unconfirmed dispatch conservatively (over-charge, never
   under-count).
2. **Halts** for owner review (recovery is not a silent resume).

The demo exposes this deterministically via
`DemoCollector.inject_unlinked_dispatch(...)` (simulates the post-crash DB
state) followed by `run()` — see `tests/test_pipelines.py`.

## 5. Expire (fail-closed, no renewal)

The authorization expiry is written once at activation, immutable, and
code-capped at `min(duration_days, 30)`. After expiry:

- The first check past expiry sets the authorization `status` to `expired` —
  a durable authorization state **distinct from the §3 ledger halt** (expiry
  does not halt the ledger);
- A mid-loop expiry is surfaced in the completeness report (`halted: true`,
  an `expiry:` reason, remaining windows bucketed `expired`) — never reported
  as a clean run;
- Every later check refuses at **zero cost**;
- There is **no renewal path** (`reactivate` is explicitly refused).

To exercise it in the demo, activate a short authorization and restart the
collector with a virtual clock past expiry (`virtual_start_utc`), as in
`tests/test_pipelines.py::test_collector_expiry_fail_closed` and
`tests/test_collector_reporting.py`.

## 6. Budget / ceiling guarantees

- **Soft budget** (`ceiling − reserve`) gates *new* windows so the retry
  reserve stays protected.
- **Hard ceiling** gates *every* attempt; a retry may draw the reserve but
  never breach the ceiling.
- **Per-attempt billing:** every dispatch attempt books its own charge
  (failed/retried requests still bill).
- **Reconciliation identity** is checked at the end of every run.

## 7. Teardown

```bash
rm -rf work/        # the demo DB and lock sidecars live under work/ (gitignored)
```

No services are running; nothing to stop. The collector is oneshot-by-design
in the demo (the original production pattern used systemd user timers with
linger; that orchestration is out of scope for this reference repository).