"""Metered-API credit ledger: cap-before-network, restart-safe accounting.

Design rules encoded here (transferred from the original production collector
patterns, re-implemented from scratch for this repository):

1. **Ledger-based, never counter-based.** Spend is tracked by appending
   immutable charge records to a persistent table. A process restart, crash,
   or billing-cycle crossing cannot lose or double-count spend because the
   truth lives in the database, not in memory.
2. **Cap before network.** ``authorize()`` checks the projected spend against
   the ceiling *before* any request is allowed; a capped window makes zero
   requests (CAPPED is a decision, not a failure).
3. **Over-charge, never under-count.** Crash recovery books the conservative
   (higher) estimate for any request whose outcome is unknown, then halts.
   An accounting error may cost credits on paper; it may never hide real
   spend.
4. **Duplicate-billing protection.** Each request carries a unique
   ``log_id``; billing the same ``log_id`` twice with different detail is a
   hard error (halt), not a silent merge.
5. **Reserve for transient retries.** A configurable credit reserve is held
   back from the usable ceiling so retry paths can never breach the hard cap.
6. **Reconciliation identity.** ``sum(ledger charges) == provider-reported
   usage`` (within the documented anomaly-charge allowance) is checked and
   reported; a mismatch is a reconciliation failure, never noise.
7. **Anomaly charges count toward the cap basis.** Provider-side anomalies
   (e.g., billing for rejected requests) are booked as charges too.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from smresearch.errors import (
    CapExceededError,
    DuplicateChargeError,
    HaltStateError,
    ReconciliationError,
)

UTC = timezone.utc

_LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS quota_ledger (
    charge_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    log_id      TEXT NOT NULL UNIQUE,
    ts_utc      TEXT NOT NULL,
    window_id   TEXT,
    cost_credits REAL NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'request',   -- request | anomaly | reserve_release | recovery
    detail      TEXT,
    synthetic   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS collector_state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS collection_failures (
    failure_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc     TEXT NOT NULL,
    window_id  TEXT,
    kind       TEXT NOT NULL,
    detail     TEXT,
    synthetic  INTEGER NOT NULL DEFAULT 1
);
"""

#: Recovery ladder outcomes, in evaluation order (evidence-driven).
class RecoveryOutcome(str, Enum):
    FINALIZE_SNAPSHOT = "finalize_snapshot"        # paid fetch completed but was never booked
    CONSERVATIVE_BOOK = "conservative_book"        # pending fetch, no completion marker: book its cost
    PROVIDER_DELTA_BOOK = "provider_delta_book"    # provider counter exceeded ledger: book the delta
    ABANDONED_PRECRASH = "abandoned_pre_crash"     # nothing found: record, charge nothing


@dataclass
class Authorization:
    """Result of a cap-before-network decision."""

    allowed: bool
    reason: str
    projected_spend: float
    remaining_after: float
    capped: bool = False


class CreditLedger:
    """Persistent, restart-safe credit accounting over one SQLite database."""

    def __init__(self, conn: sqlite3.Connection, *,
                 ceiling_credits: float,
                 reserve_credits: float = 0.0,
                 cost_per_request: float = 1.0) -> None:
        conn.executescript(_LEDGER_DDL)
        conn.commit()
        self.conn = conn
        self.ceiling_credits = float(ceiling_credits)
        self.reserve_credits = float(reserve_credits)
        self.cost_per_request = float(cost_per_request)
        if self.ceiling_credits < 0:
            raise ValueError("ceiling cannot be negative")
        if self.reserve_credits < 0:
            raise ValueError("reserve cannot be negative")

    # ------------------------------------------------------------------ state

    def _get_state(self, key: str) -> Optional[str]:
        row = self.conn.execute(
            "SELECT value FROM collector_state WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def _set_state(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO collector_state (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    def is_halted(self) -> bool:
        return self._get_state("halted") == "1"

    def halt(self, reason: str) -> None:
        """Durable halt: survives restart; every later operation refuses."""
        self._set_state("halted", "1")
        self._set_state("halt_reason", reason)
        self.conn.execute(
            "INSERT INTO collection_failures (ts_utc, kind, detail) VALUES (?, 'halt', ?)",
            (datetime.now(tz=UTC).isoformat(), reason),
        )
        self.conn.commit()

    def _refuse_if_halted(self, operation: str) -> None:
        if self.is_halted():
            raise HaltStateError(
                f"collector is halted ({self._get_state('halt_reason')}); {operation} refused"
            )

    # ---------------------------------------------------------------- spending

    def spent(self) -> float:
        """Total booked credits (charges only; never in-memory)."""
        row = self.conn.execute(
            "SELECT COALESCE(SUM(cost_credits), 0) AS total FROM quota_ledger"
        ).fetchone()
        return float(row["total"])

    def remaining(self) -> float:
        return self.ceiling_credits - self.spent()

    def usable_remaining(self) -> float:
        """Remaining ceiling minus the transient-retry reserve."""
        return max(0.0, self.remaining() - self.reserve_credits)

    def authorize(self, *, window_id: str | None = None,
                  cost: float | None = None) -> Authorization:
        """Cap-before-network decision. NEVER touches the network.

        Refuses (raises :class:`~smresearch.errors.HaltStateError`) if the
        collector is halted. If projected spend would exceed the ceiling it
        returns ``capped=True`` with ``allowed=False`` — a decision that makes
        zero requests, never a raise.
        """
        self._refuse_if_halted("authorize")
        charge = self.cost_per_request if cost is None else float(cost)
        if charge < 0:
            raise ValueError("request cost cannot be negative")
        projected = self.spent() + charge
        if projected > self.ceiling_credits:
            return Authorization(
                allowed=False,
                reason=f"projected spend {projected:.2f} exceeds ceiling {self.ceiling_credits:.2f}",
                projected_spend=projected,
                remaining_after=self.remaining() - charge,
                capped=True,
            )
        return Authorization(
            allowed=True,
            reason="within ceiling",
            projected_spend=projected,
            remaining_after=self.ceiling_credits - projected,
        )

    def book(self, log_id: str, *, window_id: str | None = None,
             cost: float | None = None, kind: str = "request",
             detail: str | None = None, ts: datetime | None = None) -> int:
        """Append one immutable charge. Duplicate log_id with different
        detail is a hard error; identical re-book is idempotent."""
        self._refuse_if_halted("book")
        charge = self.cost_per_request if cost is None else float(cost)
        if charge < 0:
            raise ValueError("charge cannot be negative")
        ts_utc = (ts or datetime.now(tz=UTC)).astimezone(UTC).isoformat()
        existing = self.conn.execute(
            "SELECT cost_credits, kind, detail, window_id FROM quota_ledger WHERE log_id = ?",
            (log_id,),
        ).fetchone()
        if existing is not None:
            same = (
                abs(float(existing["cost_credits"]) - charge) < 1e-9
                and existing["kind"] == kind
                and (existing["detail"] or None) == detail
                and (existing["window_id"] or None) == window_id
            )
            if same:
                row = self.conn.execute(
                    "SELECT charge_id FROM quota_ledger WHERE log_id = ?", (log_id,)
                ).fetchone()
                return int(row["charge_id"])
            # Conflicting duplicate billing: halt, never merge silently.
            self.halt(f"duplicate log_id {log_id} with conflicting detail")
            raise DuplicateChargeError(
                f"log_id {log_id} already billed with different detail; halted"
            )
        cur = self.conn.execute(
            "INSERT INTO quota_ledger (log_id, ts_utc, window_id, cost_credits, kind, detail) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (log_id, ts_utc, window_id, charge, kind, detail),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    # ---------------------------------------------------------------- recovery

    def recover(self, *, pending_fetch_log: list[dict] | None = None,
                provider_reported_spend: float | None = None) -> dict:
        """Crash-recovery ladder. Evidence-driven, conservative, halting.

        ``pending_fetch_log``: records of requests that were dispatched but
        whose outcome was never booked (from a durable fetch log, if the
        collector keeps one). ``provider_reported_spend``: the provider's own
        usage counter when available.

        Ladder (additive - charges accumulate across rungs, not first-match):
        1. A pending fetch with a *completed* marker -> book it (finalize).
        2. A pending fetch with no marker -> conservative-book its cost.
        3. Provider counter exceeds ledger total -> book the delta as an
           anomaly charge (over-charge, never under-count).
        4. Nothing found -> record ABANDONED_PRECRASH, charge nothing.

        Any of 1-3 halts the collector: recovery is a human-reviewed state,
        not a silent resume.
        """
        self._refuse_if_halted("recover")
        actions: list[dict] = []
        ledger_total = self.spent()

        for entry in pending_fetch_log or []:
            log_id = entry.get("log_id")
            if not log_id:
                continue
            existing = self.conn.execute(
                "SELECT charge_id FROM quota_ledger WHERE log_id = ?", (log_id,)
            ).fetchone()
            if existing is not None:
                continue  # already booked; nothing to do
            cost = float(entry.get("cost_credits", self.cost_per_request))
            completed = bool(entry.get("completed"))
            kind = "request" if completed else "recovery"
            self.book(log_id, window_id=entry.get("window_id"), cost=cost,
                      kind=kind, detail="crash-recovery ladder")
            actions.append({
                "outcome": RecoveryOutcome.FINALIZE_SNAPSHOT.value if completed
                           else RecoveryOutcome.CONSERVATIVE_BOOK.value,
                "log_id": log_id, "cost": cost,
            })

        if provider_reported_spend is not None:
            provider = float(provider_reported_spend)
            booked_during_recovery = sum(float(a.get("cost", 0.0)) for a in actions)
            projected_total = ledger_total + booked_during_recovery
            if provider > projected_total + 1e-9:
                delta = provider - projected_total
                log_id = "recovery:provider-delta:" + hashlib.sha256(
                    f"{provider}:{projected_total}:{delta}".encode()
                ).hexdigest()[:16]
                already = self.conn.execute(
                    "SELECT charge_id FROM quota_ledger WHERE log_id = ?", (log_id,)
                ).fetchone()
                if already is None:
                    self.book(log_id, cost=delta, kind="anomaly",
                              detail="provider counter exceeded ledger; conservative delta")
                    actions.append({
                        "outcome": RecoveryOutcome.PROVIDER_DELTA_BOOK.value,
                        "log_id": log_id, "cost": delta,
                    })

        if actions:
            self.halt("crash recovery booked charges; owner review required")
        else:
            self.conn.execute(
                "INSERT INTO collection_failures (ts_utc, kind, detail) VALUES (?, ?, ?)",
                (datetime.now(tz=UTC).isoformat(),
                 RecoveryOutcome.ABANDONED_PRECRASH.value,
                 "recovery ladder found nothing to book"),
            )
            self.conn.commit()
            actions.append({"outcome": RecoveryOutcome.ABANDONED_PRECRASH.value})

        return {"actions": actions, "ledger_total_after": self.spent(),
                "ceiling": self.ceiling_credits, "halted": self.is_halted()}

    # ------------------------------------------------------------ reconciliation

    def reconcile(self, provider_reported_spend: float,
                  *, tolerance: float = 1e-6) -> dict:
        """Check the reconciliation identity: ledger total vs provider counter.

        Returns a report; raises :class:`~smresearch.errors.ReconciliationError`
        when the mismatch exceeds tolerance. Anomaly charges are part of the
        ledger total and therefore part of the cap basis.
        """
        ledger_total = self.spent()
        delta = abs(ledger_total - float(provider_reported_spend))
        report = {
            "ledger_total": ledger_total,
            "provider_reported": float(provider_reported_spend),
            "delta": delta,
            "match": delta <= tolerance,
            "checked_at_utc": datetime.now(tz=UTC).isoformat(),
        }
        if not report["match"]:
            raise ReconciliationError(
                f"reconciliation mismatch: ledger {ledger_total:.2f} vs provider "
                f"{provider_reported_spend:.2f} (delta {delta:.2f})"
            )
        return report

    def ledger_rows(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT charge_id, log_id, ts_utc, window_id, cost_credits, kind, detail "
            "FROM quota_ledger ORDER BY charge_id"
        ).fetchall()
        return [dict(r) for r in rows]

    def summary(self) -> dict:
        kinds = {
            r["kind"]: float(r["total"])
            for r in self.conn.execute(
                "SELECT kind, COALESCE(SUM(cost_credits),0) AS total FROM quota_ledger GROUP BY kind"
            )
        }
        return {
            "ceiling_credits": self.ceiling_credits,
            "reserve_credits": self.reserve_credits,
            "spent": self.spent(),
            "remaining": self.remaining(),
            "usable_remaining": self.usable_remaining(),
            "charges_by_kind": kinds,
            "charge_count": int(self.conn.execute("SELECT COUNT(*) FROM quota_ledger").fetchone()[0]),
            "halted": self.is_halted(),
            "halt_reason": self._get_state("halt_reason"),
        }