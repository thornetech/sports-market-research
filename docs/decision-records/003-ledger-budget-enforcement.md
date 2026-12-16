# ADR-003 — Ledger-based budget enforcement

**Status:** Accepted (directive §7.D; CS-6 design evidence).

## Context

Metered-API spend control fails in predictable ways: in-memory counters are
lost on restart; retries double-bill; crashes strand in-flight paid requests;
config drift silently raises a ceiling. A budget that can be overspent — or
that hides its misses — is an operational liability.

## Decision

Enforce the budget with an **append-only ledger**, not a counter:

- **Ledger-based, restart-immune.** Spend is immutable charge records in the
  database; a restart/reboot/billing-cycle crossing cannot lose or
  double-count spend.
- **Cap-before-network.** `authorize()` checks projected spend against the
  ceiling *before* any request; a capped window makes **zero requests**
  (CAPPED is a decision, not a failure).
- **Two-tier budget.** A soft budget (`ceiling − reserve`) gates *new* windows
  so the retry reserve stays protected; the hard ceiling gates *every* attempt.
  A retry may draw the reserve but never breach the ceiling.
- **Per-attempt billing.** Every dispatch attempt books its own charge
  (failed/retried requests still bill), keeping ledger and fetch_log in
  lockstep.
- **Over-charge, never under-count.** The crash-recovery ladder books the
  conservative (higher) estimate for unknown outcomes, then halts for owner
  review. An accounting error may cost credits on paper; it may never hide
  real spend.
- **Immutable fail-closed expiry.** Written once at activation, code-capped at
  `min(duration_days, 30)`, fail-closed at tick and mid-loop, **no renewal
  path**, owner-only un-halt.
- **Reconciliation identities.** Two accounting identities are checked at the
  end of every run: (1) `SUM(non-anomaly ledger charges) == SUM(fetch_log
  costs)` — restart-safe, both sides persisted; (2) the provider's in-process
  usage counter == credits booked this process (clock-independent). A mismatch
  on either is a failure, never noise.

## Consequences

- **Positive:** overspend is structurally impossible; misses are honestly
  reported; accounting survives restarts.
- **Positive:** the design transfers to any metered third-party API
  relationship (quotas, budgets, kill switches).
- **Cost:** more moving parts than a counter (ledger, fetch_log, recovery
  ladder). Justified: the failure modes a counter has are exactly the ones this
  prevents.
- **Disclosed caveat:** the crash-recovery ladder was verified hermetically,
  not by a production incident (CS-6 limitation).