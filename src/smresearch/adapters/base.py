"""Provider-neutral adapter protocol, retry classification, rate limiting."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Protocol, runtime_checkable

UTC = timezone.utc


class RetryClassification(str, Enum):
    """Retry semantics for a provider response.

    TRANSIENT   — retry with backoff (429/5xx/network); costs may repeat.
    PERMANENT   — do not retry (4xx client errors, auth); cost was incurred.
    FATAL       — halt (authorization/ceiling signals); stop the run.
    SUCCESS     — normal completion.
    """

    SUCCESS = "success"
    TRANSIENT = "transient"
    PERMANENT = "permanent"
    FATAL = "fatal"


@dataclass
class ProviderResponse:
    """One provider response, vendor-neutral."""

    ok: bool
    status_code: int | None = None
    payload: dict = field(default_factory=dict)
    cost_credits: float = 0.0
    error: str | None = None
    received_at_utc: datetime = field(default_factory=lambda: datetime.now(tz=UTC))

    @property
    def classification(self) -> RetryClassification:
        return classify_retry(self.ok, self.status_code, self.error)


def classify_retry(ok: bool, status_code: int | None, error: str | None) -> RetryClassification:
    """Map a response to retry semantics.

    Rules (documented, deterministic):
    - ok -> SUCCESS
    - 429 or 5xx or network-class error -> TRANSIENT
    - 401/403/422 or auth/ceiling error strings -> FATAL (stop; owner review)
    - other 4xx -> PERMANENT (cost incurred; do not retry)
    """
    if ok:
        return RetryClassification.SUCCESS
    text = (error or "").lower()
    if any(marker in text for marker in ("unauthorized", "forbidden", "ceiling", "quota_exceeded", "halt")):
        return RetryClassification.FATAL
    if status_code is not None:
        if status_code == 429 or status_code >= 500:
            return RetryClassification.TRANSIENT
        if status_code in (401, 403, 422):
            return RetryClassification.FATAL
        if 400 <= status_code < 500:
            return RetryClassification.PERMANENT
    if any(marker in text for marker in ("timeout", "connection", "reset", "temporar")):
        return RetryClassification.TRANSIENT
    return RetryClassification.PERMANENT


@dataclass
class RateLimiter:
    """Minimum-interval request spacing (the 1.2 s discipline pattern).

    ``wait()`` sleeps only the remaining time to the next allowed slot, so
    the limiter is safe across retries and windows. Sleeps are injectable
    for deterministic tests.
    """

    min_interval_seconds: float = 1.2
    _last_request: float | None = field(default=None, init=False, repr=False)
    _sleep: Callable[[float], None] = field(default=time.sleep, init=False, repr=False)

    def wait(self) -> float:
        """Block until the next request slot; returns seconds slept."""
        now = time.monotonic()
        slept = 0.0
        if self._last_request is not None:
            remaining = self.min_interval_seconds - (now - self._last_request)
            if remaining > 0:
                self._sleep(remaining)
                slept = remaining
        self._last_request = time.monotonic()
        return slept


@runtime_checkable
class ProviderAdapter(Protocol):
    """The vendor-neutral contract every adapter implements.

    Implementations MUST:
    - never raise on transient provider conditions; return a
      ``ProviderResponse`` with ``ok=False`` and a status/error instead
      (the collector owns retry policy);
    - report ``cost_credits`` honestly for every dispatched request,
      including failed ones that still bill;
    - be deterministic when seeded (mock adapters) or fully injectable
      (real adapters take a transport).
    """

    name: str

    def fetch_window(self, window_id: str, params: dict) -> ProviderResponse:
        """Fetch one collection window's payload. Cost-accounted."""
        ...

    def account_usage(self) -> float:
        """Provider-side cumulative usage counter, for reconciliation."""
        ...