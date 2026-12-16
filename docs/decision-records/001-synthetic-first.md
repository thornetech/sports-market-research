# ADR-001 — Synthetic-first data foundation

**Status:** Accepted (owner decision D-1/D-2, SPORTS-02 directive §3).

## Context

The underlying research uses paid, licensed, and scraped data that is **not
redistributable**. A public repository that shipped that data would be a
licensing violation regardless of how it was obtained. The repository still
needs to demonstrate the engineering and research methodology credibly.

## Decision

Build the data foundation **synthetic-first**: a deterministic, seeded
generator (`fixtures/`) produces all datasets, every record labeled
`synthetic: true` (league `SYN-LEAGUE`, ids prefixed `SYN-`). Historical
research appears only as **owner-cleared aggregate findings** (counts, tallies,
effect sizes) — never raw records, book-level financials, account balances, or
provider data.

## Consequences

- **Positive:** no restricted data is distributed; the methodology is fully
  rerunnable; provenance is unambiguous (SYNTHETIC vs HISTORICAL_AGGREGATE,
  enforced by the labeling audit).
- **Positive:** deterministic fixtures make the whole repository reproducible
  and testable offline.
- **Cost:** the historical empirical results cannot be re-run by the public;
  the repository publishes methodology + aggregates + synthetic reruns that
  exercise identical code paths, and states this separation explicitly.
- **Constraint:** the synthetic market is a true null by default (planted edge
  off), so "no edge found" on it is expected; sensitivity controls prove the
  harness would detect a planted signal.