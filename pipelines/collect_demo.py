"""Bounded metered collector reference implementation (offline, deterministic).

This is the synthetic demonstration of the CS-6 pattern: operating an
automated acquisition pipeline under a hard credit authorization that code
enforces and that cannot be renewed. It is a *from-scratch* reference
implementation — it borrows the design discipline of the original production
collector, not its private code or data.

Everything runs offline against ``MockProviderAdapter``. No network, no
credentials, no provider integration.

Guard chain (fixed order, per the original design):

    single-writer lock -> gate -> durable halt -> authorization expiry
         -> crash recovery -> cap-before-network -> fetch -> book -> store

Directive §7.D coverage:
- request-cost accounting, credit budgets, persistent consumption ledger
- hard spending ceiling, expiration enforcement (immutable, fail-closed)
- restart-safe accounting (state lives in the DB, never in memory)
- request deduplication (a unique ``log_id`` per physical dispatch; an
  identical re-book is idempotent, a conflicting one halts)
- retry classification (transient / permanent / fatal) + deterministic backoff
- rate limiting (minimum request spacing, injectable sleep)
- interrupted-run recovery (crash-recovery ladder, over-charge-never-under-count)
- reconciliation (ledger total vs provider counter)
- fail-closed behavior (halt / expiry / cap refuse at zero cost)
- collection completeness reporting (planned vs done vs missed vs capped vs
  unavailable; missed windows are recorded, never fabricated)
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from smresearch.adapters import (
    MockProviderAdapter,
    MockProviderConfig,
    RateLimiter,
    RetryClassification,
    classify_retry,
)
from smresearch.adapters.base import ProviderResponse
from smresearch.errors import ExpiryInvalidError, HaltStateError
from smresearch.expiry import ExpiryEnforcer
from smresearch.ledger import CreditLedger, RecoveryOutcome
from smresearch.storage import SingleWriterLock, connect, migrate

UTC = timezone.utc

_COLLECTOR_DDL = """
CREATE TABLE IF NOT EXISTS collector_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plan_windows (
    window_id            TEXT PRIMARY KEY,
    event_id             TEXT NOT NULL,
    scheduled_utc        TEXT NOT NULL,
    status               TEXT NOT NULL DEFAULT 'planned',
    polls_done           INTEGER NOT NULL DEFAULT 0,
    observations_stored  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fetch_log (
    log_id          TEXT PRIMARY KEY,
    window_id       TEXT NOT NULL,
    dispatched_utc  TEXT NOT NULL,
    completed       INTEGER NOT NULL DEFAULT 0,
    cost_credits    REAL NOT NULL,
    response_kind   TEXT
);

CREATE TABLE IF NOT EXISTS collected_observations (
    event_id        TEXT NOT NULL,
    book            TEXT NOT NULL,
    market          TEXT NOT NULL,
    side            TEXT NOT NULL,
    price_decimal   REAL NOT NULL,
    captured_at_utc TEXT NOT NULL,
    reported_at_utc TEXT NOT NULL,
    window_id       TEXT NOT NULL,
    synthetic       INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (event_id, book, market, side, captured_at_utc)
);
"""


@dataclass
class CollectorConfig:
    """Bounded-authorization knobs for the demo collector."""

    enabled: bool = True                 # activation gate (default-deny pattern)
    ceiling_credits: float = 30.0        # hard spending ceiling
    reserve_credits: float = 3.0         # held back for transient retries
    cost_per_request: float = 3.0
    expiry_days: float = 30.0            # clamped to 30 by ExpiryEnforcer
    max_retries: int = 2                 # transient retries per window
    retry_backoff_base: float = 0.0      # seconds (0 = no real sleep in demo)
    min_request_interval: float = 0.0    # rate-limit spacing (0 = no sleep)
    windows_to_plan: int = 12
    provider_seed: int = 20261216
    #: Failure-injection knobs forwarded to the mock provider.
    transient_failure_rate: float = 0.0
    permanent_failure_rate: float = 0.0
    malformed_rate: float = 0.0
    outage_rate: float = 0.0


@dataclass
class TickReport:
    """Completeness report for one collector run."""

    windows_planned: int = 0
    windows_done: int = 0
    windows_missed: int = 0
    windows_capped: int = 0
    windows_unavailable: int = 0
    windows_halted: int = 0
    windows_outage: int = 0
    windows_expired: int = 0  # authorization lapsed mid-loop (distinct bucket)
    malformed_dropped: int = 0
    observations_stored: int = 0
    credits_spent: float = 0.0
    credits_remaining: float = 0.0
    halted: bool = False
    halt_reason: str | None = None
    halt_detail: dict | None = None
    reconciles: bool | None = None  # None = never evaluated (early-return run)
    per_window: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "windows_planned": self.windows_planned,
            "windows_done": self.windows_done,
            "windows_missed": self.windows_missed,
            "windows_capped": self.windows_capped,
            "windows_unavailable": self.windows_unavailable,
            "windows_halted": self.windows_halted,
            "windows_outage": self.windows_outage,
            "windows_expired": self.windows_expired,
            "malformed_dropped": self.malformed_dropped,
            "observations_stored": self.observations_stored,
            "credits_spent": self.credits_spent,
            "credits_remaining": self.credits_remaining,
            "halted": self.halted,
            "halt_reason": self.halt_reason,
            "halt_detail": self.halt_detail,
            "reconciles": self.reconciles,
            "per_window": self.per_window,
        }


class DemoCollector:
    """A bounded, restart-safe metered collector over one SQLite database."""

    def __init__(self, db_path: str | Path, config: CollectorConfig | None = None,
                 *, sleep_fn=None, virtual_start_utc: str = "2026-01-01T00:00:00+00:00"):
        self.db_path = Path(db_path)
        self.config = config or CollectorConfig()
        self.conn = connect(self.db_path)
        migrate(self.conn)
        self.conn.executescript(_COLLECTOR_DDL)
        self.conn.commit()
        self.lock = SingleWriterLock(self.db_path)
        self.ledger = CreditLedger(
            self.conn,
            ceiling_credits=self.config.ceiling_credits,
            reserve_credits=self.config.reserve_credits,
            cost_per_request=self.config.cost_per_request,
        )
        self.expiry = ExpiryEnforcer(self.conn)
        self.provider = MockProviderAdapter(config=MockProviderConfig(
            seed=self.config.provider_seed,
            cost_per_request=self.config.cost_per_request,
            transient_failure_rate=self.config.transient_failure_rate,
            permanent_failure_rate=self.config.permanent_failure_rate,
            malformed_rate=self.config.malformed_rate,
            outage_rate=self.config.outage_rate,
        ))
        self.rate_limiter = RateLimiter(min_interval_seconds=self.config.min_request_interval)
        if sleep_fn is not None:
            self.rate_limiter._sleep = sleep_fn
        self._virtual_clock = datetime.fromisoformat(virtual_start_utc)
        #: Credits charged by THIS process instance. Reconciliation identity
        #: 2 compares the provider's in-process counter against this
        #: (clock-independent); identity 1 (ledger<->fetch_log) is persisted.
        self._booked_this_process = 0.0

    # ------------------------------------------------------------------ setup

    def activate(self, *, duration_days: float | None = None) -> dict:
        """Write the authorization once (immutable, code-capped expiry)."""
        days = self.config.expiry_days if duration_days is None else duration_days
        return self.expiry.activate(duration_days=days, now=self._virtual_clock)

    def plan(self, events: list[dict]) -> int:
        """Deterministically plan collection windows from event schedules.

        Takes the first ``windows_to_plan`` non-postponed events (sorted by
        event_id) and records one window each. Planned windows are the
        completeness denominator; anything not collected is reported missed.
        """
        eligible = sorted(
            (ev for ev in events if ev.get("status") != "postponed"),
            key=lambda e: e["event_id"],
        )[:self.config.windows_to_plan]
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            for ev in eligible:
                window_id = f"W-{ev['event_id']}"
                self.conn.execute(
                    "INSERT INTO plan_windows (window_id, event_id, scheduled_utc) "
                    "VALUES (?, ?, ?) ON CONFLICT(window_id) DO NOTHING",
                    (window_id, ev["event_id"], ev["scheduled_utc"]),
                )
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        return len(eligible)

    # ------------------------------------------------------------- guard chain

    def _guard(self) -> str | None:
        """Run the pre-fetch guard chain; return a refusal reason or None.

        Order: gate -> durable halt -> authorization expiry. The
        single-writer lock is acquired once around the whole run in ``run()``,
        before the gate check. Crash recovery and cap-before-network are
        handled per-window in ``_run_window``.
        """
        if not self.config.enabled:
            return "gate_disabled"
        if self.ledger.is_halted():
            return f"halted:{self.ledger._get_state('halt_reason')}"
        try:
            self.expiry.ensure_active(now=self._virtual_clock)
        except (HaltStateError, ExpiryInvalidError) as exc:
            # Lapsed/invalid authorization: refuse before any dispatch. A
            # non-expiry error propagates fail-closed (never mislabeled as
            # an expiry refusal).
            return f"expiry:{exc}"
        return None

    def recover(self, pending: list[dict] | None = None) -> dict:
        """Crash-recovery ladder over dispatches never charged to the ledger.

        The crash signature is a ``fetch_log`` row with NO corresponding
        ``quota_ledger`` charge (the process died between logging the
        dispatch and booking it). Both completed (finalize) and incomplete
        (conservative) dispatches are booked — the cost was incurred either
        way. The provider-delta rung is a no-op when the in-process counter
        is zero (as after a restart), so recovery is driven by the
        persisted fetch_log<->ledger gap.
        """
        if pending is None:
            pending = [
                {"log_id": r["log_id"], "window_id": r["window_id"],
                 "cost_credits": r["cost_credits"],
                 "completed": bool(r["completed"])}
                for r in self.conn.execute(
                    "SELECT f.log_id, f.window_id, f.cost_credits, f.completed "
                    "FROM fetch_log f "
                    "LEFT JOIN quota_ledger q ON f.log_id = q.log_id "
                    "WHERE q.log_id IS NULL ORDER BY f.log_id"
                ).fetchall()
            ]
        provider_spend = self.provider.account_usage()
        return self.ledger.recover(
            pending_fetch_log=pending, provider_reported_spend=provider_spend)

    def inject_unlinked_dispatch(self, log_id: str, window_id: str,
                                 cost: float, completed: bool = True) -> None:
        """Simulate the post-crash DB state: a dispatch logged, never charged.

        This is an honest simulation of the *effect* of a crash between
        ``_book_fetch_log`` and ``ledger.book`` (the fetch_log row is
        committed, the ledger charge is not). Used by the demo/tests to
        exercise the recovery ladder deterministically.
        """
        self.conn.execute(
            "INSERT INTO fetch_log (log_id, window_id, dispatched_utc, completed, "
            "cost_credits, response_kind) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(log_id) DO NOTHING",
            (log_id, window_id, self._virtual_clock.isoformat(),
             1 if completed else 0, cost, "success" if completed else "transient"),
        )
        self.conn.commit()

    def _run_window(self, window: sqlite3.Row) -> dict:
        """Process one planned window through cap-before-network + fetch.

        Budget model (two tiers, both enforced before any request):
        - **Soft budget** (``usable_remaining = ceiling - reserve - spent``):
          a *new* window only starts if it can afford one request without
          touching the reserve. This protects retry headroom.
        - **Hard ceiling**: every dispatch attempt is authorized against the
          full ceiling before it goes out; a retry may draw the reserve but
          can never breach the ceiling.

        Every dispatch attempt is billed individually (the provider bills per
        request, including failed and retried ones), so the ledger and the
        fetch_log stay in lockstep and reconciliation is exact.
        """
        window_id = window["window_id"]
        event_id = window["event_id"]
        cost = self.config.cost_per_request
        result = {"window_id": window_id, "event_id": event_id,
                  "outcome": None, "retries": 0, "observations": 0,
                  "attempts": 0, "charged": 0.0, "malformed_dropped": 0}

        # Soft budget: a new window must not eat into the retry reserve.
        if self.ledger.usable_remaining() < cost:
            result["outcome"] = "unavailable"
            self._set_window_status(window_id, "unavailable")
            return result

        response, attempts, charged, capped = self._dispatch_with_retry(
            window_id, event_id, result)
        result["attempts"] = attempts
        result["charged"] = charged

        if capped:
            # Hard ceiling reached before/at dispatch: zero requests made.
            result["outcome"] = "capped"
            self._set_window_status(window_id, "capped")
            return result

        classification = classify_retry(response.ok, response.status_code,
                                        response.error)
        if classification == RetryClassification.FATAL:
            self.ledger.halt(f"fatal provider response for {window_id}")
            result["outcome"] = "halted"
            self._set_window_status(window_id, "halted")
            return result

        if not response.ok:
            result["outcome"] = f"failed:{classification.value}"
            self.conn.execute(
                "INSERT INTO collection_failures (ts_utc, window_id, kind, detail) "
                "VALUES (?, ?, ?, ?)",
                (self._virtual_clock.isoformat(), window_id,
                 classification.value, response.error or "unknown"),
            )
            self.conn.commit()
            self._set_window_status(window_id, "missed")
            return result

        stored, dropped = self._store_observations(window_id, response)
        result["observations"] = stored
        result["malformed_dropped"] = dropped
        result["outcome"] = "outage" if response.payload.get("outage") else "done"
        self._set_window_status(window_id, result["outcome"])
        return result

    def _dispatch_with_retry(self, window_id: str, event_id: str,
                             result: dict) -> tuple[ProviderResponse | None, int, float, bool]:
        """Fetch one window; retry transient failures with bounded backoff.

        Each attempt is authorized against the hard ceiling *before* it is
        dispatched (cap-before-network). A durable fetch_log **intent row** is
        written *before* the request goes out, so every provider-billed
        dispatch is recoverable no matter where a crash lands (the recovery
        ladder books ``completed=0`` rows conservatively, then halts). The
        attempt is then finalized in the fetch_log and booked to the ledger
        individually, so the persisted fetch_log<->ledger identity holds.

        ``log_id`` is unique per physical dispatch (a persisted base sequence
        derived from prior fetch_log rows, plus the retry index), so a
        re-dispatch after a crash can never collide with — or silently drop
        the cost of — a pre-crash request.

        Returns ``(final_response, attempts, total_charged, capped)``, where
        ``attempts`` counts the PHYSICAL provider dispatches (every billed
        request), not the retry index: a clean window reports 1, a window
        exhausting ``max_retries`` reports ``max_retries`` + 1, and a capped
        window reports the dispatches that actually went out before the cap
        (0 when the cap blocked the first attempt). ``capped=True`` means the
        hard ceiling blocked dispatch (zero requests were made for this
        attempt); ``final_response`` is then None.
        """
        params = {"event_ids": [event_id], "captured_at_utc": None}
        # Unique-per-dispatch base: prior fetch_log rows for this window, so
        # a re-dispatch after a crash cannot reuse a pre-crash log_id.
        base_seq = int(self.conn.execute(
            "SELECT COUNT(*) FROM fetch_log WHERE window_id = ?",
            (window_id,)).fetchone()[0])
        attempt = 0
        dispatches = 0  # physical provider dispatches (billing-accurate count)
        total_charged = 0.0
        response: ProviderResponse | None = None
        while True:
            # Cap-before-network: authorize THIS attempt against the hard ceiling.
            auth = self.ledger.authorize(window_id=window_id,
                                         cost=self.config.cost_per_request)
            if not auth.allowed:
                return None, dispatches, total_charged, True  # capped: zero requests
            self.rate_limiter.wait()
            self._virtual_clock += timedelta(seconds=1)
            log_id = f"{window_id}:poll:{base_seq + attempt}"
            # Durable intent row BEFORE dispatch (over-charge, never under-count).
            self._write_fetch_intent(log_id, window_id)
            response = self.provider.fetch_window(window_id, params)
            dispatches += 1  # a physical, provider-billed dispatch
            cls = classify_retry(response.ok, response.status_code, response.error)
            self._finalize_fetch_log(log_id, response.cost_credits, cls)
            self.ledger.book(log_id, window_id=window_id,
                             cost=response.cost_credits, kind="request",
                             detail=cls.value)
            total_charged += response.cost_credits
            self._booked_this_process += response.cost_credits
            if cls != RetryClassification.TRANSIENT:
                return response, dispatches, total_charged, False
            if attempt >= self.config.max_retries:
                return response, dispatches, total_charged, False  # exhausted retries
            attempt += 1
            result["retries"] = attempt
            # Deterministic backoff: advance the virtual clock by the
            # backoff interval (base * 2^(attempt-1)); no real sleeping.
            backoff = self.config.retry_backoff_base * (2 ** (attempt - 1))
            self._virtual_clock += timedelta(seconds=backoff)

    def _write_fetch_intent(self, log_id: str, window_id: str) -> None:
        """Durable pre-dispatch intent row.

        The provider bills on dispatch, so the persistent trace must exist
        *before* the request goes out. A crash anywhere after this write is
        recoverable: the recovery ladder books ``completed=0`` rows at the
        conservative estimate and halts (over-charge, never under-count).
        """
        self.conn.execute(
            "INSERT INTO fetch_log (log_id, window_id, dispatched_utc, completed, "
            "cost_credits, response_kind) VALUES (?, ?, ?, 0, ?, 'pending') "
            "ON CONFLICT(log_id) DO NOTHING",
            (log_id, window_id, self._virtual_clock.isoformat(),
             self.config.cost_per_request),
        )
        self.conn.commit()

    def _finalize_fetch_log(self, log_id: str, cost: float,
                            cls: RetryClassification) -> None:
        """Record the dispatch outcome on the pre-written intent row."""
        self.conn.execute(
            "UPDATE fetch_log SET completed = ?, cost_credits = ?, response_kind = ? "
            "WHERE log_id = ?",
            (1 if cls == RetryClassification.SUCCESS else 0, cost, cls.value, log_id),
        )
        self.conn.commit()

    def _store_observations(self, window_id: str, response: ProviderResponse) -> tuple[int, int]:
        """Store well-formed observations; count malformed bait dropped.

        Returns ``(stored, dropped)``. Malformed records (non-numeric or
        ``price_decimal <= 1.0``) are rejected, never stored, and counted so
        the completeness report is honest about what was discarded.
        """
        obs = response.payload.get("observations", [])
        stored = 0
        dropped = 0
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            for o in obs:
                if not isinstance(o.get("price_decimal"), (int, float)):
                    dropped += 1
                    continue
                if float(o["price_decimal"]) <= 1.0:
                    dropped += 1  # malformed bait: reject, never store
                    continue
                cur = self.conn.execute(
                    "INSERT INTO collected_observations "
                    "(event_id, book, market, side, price_decimal, captured_at_utc, "
                    " reported_at_utc, window_id) VALUES (?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(event_id, book, market, side, captured_at_utc) "
                    "DO NOTHING",
                    (o["event_id"], o["book"], o["market"], o["side"],
                     float(o["price_decimal"]), o["captured_at_utc"],
                     o["reported_at_utc"], window_id),
                )
                stored += cur.rowcount
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        return stored, dropped

    def _set_window_status(self, window_id: str, status: str) -> None:
        self.conn.execute(
            "UPDATE plan_windows SET status = ?, polls_done = polls_done + 1 "
            "WHERE window_id = ?", (status, window_id))
        self.conn.commit()

    # -------------------------------------------------------------------- run

    def run(self, events: list[dict]) -> TickReport:
        """Full bounded run: guard chain, recovery, windows, completeness.

        Guard order (fixed): single-writer lock -> gate -> durable halt ->
        authorization expiry -> crash recovery -> cap-before-network. The
        halt/expiry guard runs BEFORE crash recovery, so a halted or expired
        collector refuses at zero cost and never reaches the recovery ladder.
        """
        report = TickReport()
        self.lock.acquire()
        try:
            # 1. Gate (default-deny activation pattern).
            if not self.config.enabled:
                report.halted = True
                report.halt_reason = "gate_disabled"
                # Report authoritative ledger state on every return path (S8-2).
                report.credits_spent = self.ledger.spent()
                report.credits_remaining = self.ledger.remaining()
                return report

            # 2. Expiry activation (idempotent). Swallow ONLY the
            #    "already activated" refusal; a genuine config error
            #    (e.g. a non-positive duration) must surface, not be hidden.
            try:
                self.expiry.activate(duration_days=self.config.expiry_days,
                                     now=self._virtual_clock)
            except ExpiryInvalidError:
                pass  # already activated; ensure_active in the guard enforces it

            # 3. Plan windows (idempotent). The completeness denominator is
            #    THIS run's pending windows (status='planned'), so outcome
            #    buckets reconcile against it even on a re-run over windows a
            #    prior run already completed (current-run vs cumulative state).
            self.plan(events)
            report.windows_planned = int(self.conn.execute(
                "SELECT COUNT(*) FROM plan_windows "
                "WHERE status = 'planned'").fetchone()[0])

            # 4. Guard chain: durable halt -> authorization expiry. These run
            #    BEFORE crash recovery (documented order), so a halted or
            #    expired collector refuses at zero cost instead of raising out
            #    of the recovery ladder.
            refusal = self._guard()
            if refusal:
                report.halted = True
                report.halt_reason = refusal
                # Distinguish an authorization-expiry refusal from a durable
                # halt, and report authoritative ledger state (S8-2).
                if refusal.startswith("expiry:"):
                    report.windows_expired = report.windows_planned
                else:
                    report.windows_halted = report.windows_planned
                report.credits_spent = self.ledger.spent()
                report.credits_remaining = self.ledger.remaining()
                return report

            # 5. Crash recovery — only when a crash left an unlinked dispatch
            #    behind AND the collector is not halted/expired. Clean runs
            #    skip the ladder entirely.
            unlinked = int(self.conn.execute(
                "SELECT COUNT(*) FROM fetch_log f "
                "LEFT JOIN quota_ledger q ON f.log_id = q.log_id "
                "WHERE q.log_id IS NULL").fetchone()[0])
            if unlinked:
                recovery = self.recover()
                if recovery["halted"]:
                    report.halted = True
                    report.halt_reason = "crash_recovery"
                    report.halt_detail = recovery
                    # Account the unprocessed windows and report authoritative
                    # ledger state (S8-2): recovery just booked charges, so the
                    # report must reflect the ledger, not dataclass defaults.
                    report.windows_halted = report.windows_planned
                    report.credits_spent = self.ledger.spent()
                    report.credits_remaining = self.ledger.remaining()
                    return report

            # 6. Process each planned window still in 'planned' state.
            windows = self.conn.execute(
                "SELECT window_id, event_id, scheduled_utc FROM plan_windows "
                "WHERE status = 'planned' ORDER BY window_id"
            ).fetchall()
            for window in windows:
                if self.ledger.is_halted():
                    # Mark remaining as halted-unavailable; never fabricate.
                    self._set_window_status(window["window_id"], "halted")
                    report.windows_halted += 1
                    continue
                try:
                    self.expiry.ensure_active(now=self._virtual_clock)
                except (HaltStateError, ExpiryInvalidError) as exc:
                    # Authorization lapsed/invalid mid-loop: refuse the rest of
                    # the run at zero cost, bucket it distinctly from provider
                    # unavailability, and surface the refusal (the final ledger
                    # read preserves it). A non-expiry error is NOT caught here
                    # — it propagates fail-closed instead of being laundered.
                    self._set_window_status(window["window_id"], "expired")
                    report.windows_expired += 1
                    report.halted = True
                    report.halt_reason = f"expiry:{exc}"
                    continue
                wr = self._run_window(window)
                report.per_window.append(wr)
                report.malformed_dropped += wr.get("malformed_dropped", 0)
                outcome = wr["outcome"]
                if outcome == "done":
                    report.windows_done += 1
                    report.observations_stored += wr["observations"]
                elif outcome == "outage":
                    # A provider outage collected nothing: recorded as an
                    # outage, never counted as a completed window.
                    report.windows_outage += 1
                elif outcome == "capped":
                    report.windows_capped += 1
                elif outcome == "halted":
                    report.windows_halted += 1
                elif outcome and outcome.startswith("failed"):
                    report.windows_missed += 1
                else:
                    report.windows_unavailable += 1

            # Final state. Reconcile BEFORE reading halted so a reconciliation
            # mismatch (which halts fail-closed) is reflected in the report.
            report.credits_spent = self.ledger.spent()
            report.credits_remaining = self.ledger.remaining()
            report.reconciles = self._reconcile()
            # A durable ledger halt (explicit, or a reconciliation mismatch)
            # is authoritative; otherwise PRESERVE any mid-loop expiry refusal
            # set in the window loop. Expiry sets the authorization status, not
            # the ledger halt, so reading is_halted() alone would clobber it.
            if self.ledger.is_halted():
                report.halted = True
                report.halt_reason = self.ledger._get_state("halt_reason")
        finally:
            self.lock.release()
        return report

    def _reconcile(self) -> bool:
        """Two accounting identities; a mismatch is a hard failure.

        Identity 1 (restart-safe; both sides persisted in the DB):
            SUM(fetch_log cost_credits)
              == SUM(quota_ledger cost_credits WHERE kind != 'anomaly')
          Every fetch_log row corresponds to a ledger charge — kind
          'request' for a normal dispatch, 'recovery' for a conservatively
          booked incomplete dispatch — while provider-delta anomaly charges
          have no fetch_log row and are excluded.

        Identity 2 (this process only; clock-independent):
            provider in-process counter == credits booked by this instance.
            (The provider counter resets across restarts, so this check is
            scoped to the current process; Identity 1 is the durable one.)

        On any mismatch the ledger is halted (fail-closed) and the run is
        reported as not reconciling — a reconciliation failure is never
        silent noise.
        """
        fetch_total = float(self.conn.execute(
            "SELECT COALESCE(SUM(cost_credits), 0) FROM fetch_log").fetchone()[0])
        ledger_matched = float(self.conn.execute(
            "SELECT COALESCE(SUM(cost_credits), 0) FROM quota_ledger "
            "WHERE kind != 'anomaly'").fetchone()[0])
        identity1_ok = abs(ledger_matched - fetch_total) <= 1e-6
        provider_total = self.provider.account_usage()
        identity2_ok = abs(provider_total - self._booked_this_process) <= 1e-6
        if identity1_ok and identity2_ok:
            return True
        detail = (f"identity1 fetch_log={fetch_total:.2f} ledger={ledger_matched:.2f}; "
                  f"identity2 provider={provider_total:.2f} booked={self._booked_this_process:.2f}")
        if not self.ledger.is_halted():
            self.ledger.halt(f"reconciliation mismatch: {detail}")
        return False

    def status(self) -> dict:
        return {
            "ledger": self.ledger.summary(),
            "expiry": self.expiry.status(now=self._virtual_clock),
            "windows": {r["status"]: r["c"] for r in self.conn.execute(
                "SELECT status, COUNT(*) AS c FROM plan_windows GROUP BY status")},
            "provider_requests": self.provider.request_count,
            "provider_usage": self.provider.account_usage(),
        }

    def close(self) -> None:
        self.conn.close()


def run_demo(db_path: str | Path, config: CollectorConfig | None = None,
             events: list[dict] | None = None) -> dict:
    """One-shot demo run returning the completeness report + status."""
    from fixtures import generate_dataset
    data = events if events is not None else generate_dataset().events
    collector = DemoCollector(db_path, config)
    report = collector.run(data)
    out = {"provenance": "SYNTHETIC", "report": report.as_dict(), "status": collector.status()}
    collector.close()
    return out


if __name__ == "__main__":  # pragma: no cover - manual invocation
    import json
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
    out = run_demo(Path(__file__).resolve().parent.parent / "work" / "collector_demo.db")
    print(json.dumps(out, indent=2, sort_keys=True))