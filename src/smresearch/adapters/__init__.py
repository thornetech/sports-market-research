"""Provider-neutral adapter interface + deterministic mock provider.

The reference implementation ships exactly one adapter: ``MockProviderAdapter``
— a deterministic, seeded, offline simulator of a metered odds-data provider.
It exists to prove the collector's guard chain, ledger, and recovery paths
without any network access, credentials, or provider integration.

A real provider integration would implement the same ``ProviderAdapter``
protocol; nothing else in the repository assumes a specific vendor.
"""

from smresearch.adapters.base import (
    ProviderAdapter,
    ProviderResponse,
    RetryClassification,
    classify_retry,
    RateLimiter,
)
from smresearch.adapters.mock import MockProviderAdapter, MockProviderConfig

__all__ = [
    "ProviderAdapter",
    "ProviderResponse",
    "RetryClassification",
    "classify_retry",
    "RateLimiter",
    "MockProviderAdapter",
    "MockProviderConfig",
]