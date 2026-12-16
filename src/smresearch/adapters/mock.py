"""Deterministic mock provider: a seeded, offline simulator.

This adapter exists so the collector pipeline can be exercised end-to-end —
including rate limiting, transient failures, provider outages, malformed
records, and credit accounting — with zero network access. Everything it
produces is synthetic and labeled as such.

Determinism contract:
- Same ``MockProviderConfig`` (seed + schedule) -> byte-identical payloads.
- Failure injection is driven by the seeded PRNG, never by wall-clock or
  real randomness, so test runs are reproducible.
- ``received_at`` comes from a virtual clock (1 s per request), so outputs
  never depend on wall-clock time.
- ``account_usage()`` reflects exactly the credits this adapter has billed
  in-process, which lets reconciliation tests assert the identity.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from smresearch.adapters.base import ProviderResponse

UTC = timezone.utc


@dataclass
class MockProviderConfig:
    """Seed + behavior knobs for the mock provider."""

    seed: int = 20261216
    books: tuple[str, ...] = ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot")
    markets: tuple[str, ...] = ("moneyline",)
    sides: tuple[str, ...] = ("home", "away")
    cost_per_request: float = 3.0
    #: Virtual clock start; advances 1 s per request (determinism contract).
    virtual_start_utc: str = "2026-01-01T00:00:00+00:00"
    #: Probability (per request) of a transient 429/5xx-style failure.
    transient_failure_rate: float = 0.0
    #: Probability (per request) of a permanent 4xx-style failure.
    permanent_failure_rate: float = 0.0
    #: Probability (per request) of returning a malformed record batch.
    malformed_rate: float = 0.0
    #: Probability (per request) of a provider-side outage (zero coverage).
    outage_rate: float = 0.0
    #: Decimal price range for generated quotes.
    price_min: float = 1.30
    price_max: float = 3.70
    #: Records per (window, book) — small by construction (fixtures stay small).
    snapshots_per_book: int = 3


@dataclass
class MockProviderAdapter:
    """Seeded deterministic provider simulator implementing ProviderAdapter."""

    name: str = "mock"
    config: MockProviderConfig = field(default_factory=MockProviderConfig)
    _rng: random.Random = field(init=False, repr=False)
    _usage: float = field(default=0.0, init=False, repr=False)
    _request_count: int = field(default=0, init=False, repr=False)
    _virtual_now: datetime = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.config.seed)
        self._virtual_now = datetime.fromisoformat(self.config.virtual_start_utc)

    def _is_outage(self, window_id: str) -> bool:
        """Deterministic per-window outage decision.

        Hash-seeded from (seed, window_id) — independent of the request rng
        stream and of wall-clock — so a given window is consistently an
        outage or not, and the knob works with real collector window ids
        (the previous pre-decided ``outage-{i}`` set could never match them,
        which made the outage knob dead in collector integration).
        """
        if self.config.outage_rate <= 0:
            return False
        digest = hashlib.sha256(
            f"{self.config.seed}:outage:{window_id}".encode()).hexdigest()
        return int(digest[:8], 16) / 0xFFFFFFFF < self.config.outage_rate

    # ------------------------------------------------------------ public API

    def fetch_window(self, window_id: str, params: dict) -> ProviderResponse:
        """Produce one window's payload; bills ``cost_per_request`` always."""
        self._request_count += 1
        self._virtual_now += timedelta(seconds=1)
        self._usage += self.config.cost_per_request  # failed requests still bill

        roll = self._rng.random()
        if roll < self.config.transient_failure_rate:
            return ProviderResponse(
                ok=False, status_code=429, cost_credits=self.config.cost_per_request,
                error="rate_limited: transient", received_at_utc=self._now(),
            )
        if roll < self.config.transient_failure_rate + self.config.permanent_failure_rate:
            return ProviderResponse(
                ok=False, status_code=400, cost_credits=self.config.cost_per_request,
                error="bad_request: permanent", received_at_utc=self._now(),
            )
        if self._is_outage(window_id):
            return ProviderResponse(
                ok=True, status_code=200, cost_credits=self.config.cost_per_request,
                payload={"window_id": window_id, "observations": [], "outage": True},
                received_at_utc=self._now(),
            )

        malformed = self._rng.random() < self.config.malformed_rate
        observations = self._generate(window_id, params, malformed=malformed)
        return ProviderResponse(
            ok=True, status_code=200, cost_credits=self.config.cost_per_request,
            payload={"window_id": window_id, "observations": observations,
                     "synthetic": True},
            received_at_utc=self._now(),
        )

    def account_usage(self) -> float:
        return self._usage

    @property
    def request_count(self) -> int:
        return self._request_count

    # ------------------------------------------------------------- internals

    def _now(self) -> datetime:
        """Virtual clock: deterministic, advances 1 s per request."""
        return self._virtual_now

    def _quote(self, event_id: str, book: str, market: str, side: str,
               snapshot_index: int) -> dict:
        """One deterministic quote; hash-seeded per (event, book, side, idx)."""
        seed_material = f"{self.config.seed}:{event_id}:{book}:{market}:{side}:{snapshot_index}"
        digest = hashlib.sha256(seed_material.encode()).hexdigest()
        # Map the first 8 hex chars into the configured price range.
        fraction = int(digest[:8], 16) / 0xFFFFFFFF
        price = round(self.config.price_min + fraction * (self.config.price_max - self.config.price_min), 2)
        captured = self._schedule_time(event_id, snapshot_index)
        return {
            "event_id": event_id,
            "book": book,
            "market": market,
            "side": side,
            "price_decimal": price,
            "captured_at_utc": captured.isoformat(),
            "reported_at_utc": captured.isoformat(),
            "synthetic": True,
        }

    def _schedule_time(self, event_id: str, snapshot_index: int) -> datetime:
        """Deterministic pseudo-schedule derived from the event id hash."""
        digest = hashlib.sha256(f"{self.config.seed}:sched:{event_id}".encode()).hexdigest()
        base_epoch = 1767225600  # 2026-01-01T00:00:00Z, fixed constant
        offset_hours = int(digest[:6], 16) % 720  # spread over 30 days
        tip = datetime.fromtimestamp(base_epoch + offset_hours * 3600, tz=UTC)
        # Snapshots precede tip by 1..snapshot window minutes.
        return tip - timedelta(minutes=30 * (snapshot_index + 1))

    def _generate(self, window_id: str, params: dict, *, malformed: bool) -> list[dict]:
        event_ids: list[str] = params.get("event_ids", [])
        captured_base = params.get("captured_at_utc")
        out: list[dict] = []
        for event_id in event_ids:
            for book in self.config.books:
                for market in self.config.markets:
                    for side in self.config.sides:
                        for idx in range(self.config.snapshots_per_book):
                            quote = self._quote(event_id, book, market, side, idx)
                            if captured_base:
                                quote["captured_at_utc"] = captured_base
                                quote["reported_at_utc"] = captured_base
                            out.append(quote)
        if malformed and out:
            # Inject a deterministic malformed record: price out of range.
            bad = dict(out[0])
            bad["price_decimal"] = 0.5  # <= 1.0 is invalid by construction
            bad["event_id"] = f"{bad['event_id']}-MALFORMED"
            out.append(bad)
        return out