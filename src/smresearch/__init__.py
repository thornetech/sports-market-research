"""smresearch — sports-market research reference implementation.

A synthetic-first reference implementation accompanying the
``sports-market-research`` repository. Every dataset in this package is
synthetic and clearly labeled; nothing here connects to a network, a live
service, or a private datastore.

Modules
-------
clock      point-in-time correctness (capture clock, as-of joins, freshness)
normalize  odds/timestamp normalization and validation taxonomy
identity   cross-provider event reconciliation (unique-or-reject ladder)
storage    SQLite schema, migrations, single-writer lock, idempotent ingest
ledger     metered-API credit ledger (cap-before-network, restart-safe)
expiry     immutable hard-expiry enforcement (fail-closed)
adapters   provider-neutral interface + deterministic MockProviderAdapter
integrity  defect detection, disjoint-source audit, repair planning
metrics    statistical machinery (log loss, Brier, calibration, bootstrap)

Runtime dependencies: Python >= 3.12 standard library only.
"""

from __future__ import annotations

__version__ = "0.1.0"

from smresearch.errors import (  # noqa: F401
    CapExceededError,
    DuplicateChargeError,
    ExpiryInvalidError,
    HaltStateError,
    IntegrityFindingError,
    LeakageError,
    LockHeldError,
    ProtocolFrozenError,
    ReconciliationError,
    RejectClass,
    ValidationError,
)

__all__ = [
    "__version__",
    "CapExceededError",
    "DuplicateChargeError",
    "ExpiryInvalidError",
    "HaltStateError",
    "IntegrityFindingError",
    "LeakageError",
    "LockHeldError",
    "ProtocolFrozenError",
    "ReconciliationError",
    "RejectClass",
    "ValidationError",
]