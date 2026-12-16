# ADR-006 — What we deliberately don't ship

**Status:** Accepted (directive §3/§11; SPORTS-01 10 §4 deferred list).

## Context

A reference implementation can quietly become a product. Several additions
would be easy, impressive-looking, and wrong for this repository's purpose —
a sanitized research-engineering portfolio, not a gambling product, not a
production system, not a framework.

## Decision — explicitly NOT shipped

- **No live provider integration.** The collector contacts only the offline
  `MockProviderAdapter`. No real API, no credentials, no network at runtime.
- **No betting product surface.** No picks, staking, bankroll, odds-comparison
  shopping, or profit claims. Legitimate statistical/market terminology (vig,
  bookmaker, closing line, moneyline, CLV) is preserved where technically
  necessary — the disclosure audit allowlists it.
- **No third-party runtime dependencies.** Runtime is Python standard library
  only; `pytest` is the single dev dependency. No pandas/duckdb/frameworks.
- **No GPU, no database server, no web framework, no deployment tooling.**
  SQLite (stdlib `sqlite3`) is the only storage; the explorer is a static
  self-contained page.
- **No production system represented as public.** The original research
  repositories stay private; this is an independently constructed reference
  implementation. No claims of production readiness.
- **No redistribution of restricted data.** No raw provider data, proprietary
  datasets, book-level financials, account balances, or personal financial
  information.
- **No CI success badge** until a real successful run is observed (directive
  §12) — and no GitHub repository is created in this phase (hard stop).
- **No deferred-list creep:** `bench/` harness, user-supplied-data adapter SDK
  beyond the documented interface, multi-sport expansion beyond reuse-pattern
  references, monitoring integration, and containerization are all deferred
  (SPORTS-01 10 §4) and not built here.

## Consequences

- **Positive:** the repository stays honest about what it is; the dependency
  surface is minimal; the disclosure story is clean.
- **Positive:** "no live provider" makes the whole repository testable offline
  and safe to publish.
- **Cost:** it is not a plug-and-play framework or a product. That is the
  intended scope — a research-engineering reference + case-study collection.
- **Guard:** the quality gate (disclosure audit + labeling audit + dependency
  policy) mechanically enforces most of these constraints on every change.