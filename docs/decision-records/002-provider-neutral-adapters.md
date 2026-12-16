# ADR-002 — In-package CLI and provider-neutral adapter contract

**Status:** Accepted (SPORTS-01 review finding RevDataEng F2; directive §7.D).

## Context

Two placement/contract decisions affect reproducibility and testability:

1. Where the CLI lives. A sibling `cli.py` next to the package would not
   resolve under `python -m <package>` from a clean clone.
2. How the collector contacts a data provider. Direct vendor coupling makes
   the pipeline untestable offline and leaks vendor specifics into the core.

## Decision

1. **The CLI lives INSIDE the package** (`src/smresearch/cli.py` +
   `src/smresearch/__main__.py`), so `python -m smresearch` resolves from a
   clean clone with no path tricks. Scripts set `PYTHONPATH=src`.
2. **Provider contact is isolated behind a neutral protocol**
   (`smresearch.adapters.base.ProviderAdapter`). The only shipped adapter is
   `MockProviderAdapter` — deterministic, seeded, offline. A real integration
   would implement the same protocol; nothing else assumes a vendor.

## Consequences

- **Positive:** `python -m smresearch` works from a fresh clone; the collector
  is fully exercisable offline (mocked transports, zero network), which is what
  makes the test suite network-free by construction.
- **Positive:** vendor specifics are confined to an adapter; the core
  (ledger, expiry, storage) is vendor-neutral and reusable.
- **Cost:** one extra indirection (the protocol). Justified by testability and
  by the directive's "no live-provider integration" constraint.
- **Note:** the mock adapter uses a virtual clock (1 s/request) so outputs never
  depend on wall-clock time — part of the determinism contract.