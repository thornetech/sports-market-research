"""Hard-expiry enforcement: written once, immutable, fail-closed.

Design rules encoded here (transferred from the original production
collector's authorization design, re-implemented from scratch):

1. **Written once at activation.** The expiry timestamp is computed at
   activation time and stored in durable state. Any later attempt to
   overwrite it is refused (immutable).
2. **Hard cap in code.** ``min(duration_days, HARD_EXPIRY_CAP_DAYS)`` — the
   cap lives in this module, not in configuration, so a config drift can
   never extend an authorization.
3. **Fail-closed.** A missing, corrupt, or unparseable expiry halts the
   collector; it is never treated as "no expiry" and never extended.
4. **Checked at tick AND mid-loop.** ``ensure_active()`` is cheap and called
   before every request batch; an authorization that lapses mid-run stops the
   run at the next check, on the real clock.
5. **No renewal path.** After expiry, the first check records the halt
   state; every later check refuses at zero cost. Re-activation is a
   separate, explicit, owner-level operation (``reactivate`` refuses by
   default — this module has no renewal affordance).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from smresearch.errors import ExpiryInvalidError, HaltStateError

UTC = timezone.utc

#: Absolute maximum authorization duration enforced in code (days).
HARD_EXPIRY_CAP_DAYS = 30

_EXPIRY_DDL = """
CREATE TABLE IF NOT EXISTS authorization (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

KEY_ACTIVATED_AT = "activated_at_utc"
KEY_EXPIRES_AT = "expires_at_utc"
KEY_DURATION_DAYS = "duration_days_requested"
KEY_EFFECTIVE_DAYS = "duration_days_effective"
KEY_STATUS = "status"  # active | expired


class ExpiryEnforcer:
    """Immutable, fail-closed expiry enforcement over one SQLite database."""

    def __init__(self, conn: sqlite3.Connection, *,
                 hard_cap_days: int = HARD_EXPIRY_CAP_DAYS) -> None:
        if hard_cap_days < 1 or hard_cap_days > HARD_EXPIRY_CAP_DAYS:
            raise ValueError(
                f"hard_cap_days must be within [1, {HARD_EXPIRY_CAP_DAYS}] "
                "(the cap is a code constant, not a tuning knob)"
            )
        conn.executescript(_EXPIRY_DDL)
        conn.commit()
        self.conn = conn
        self.hard_cap_days = int(hard_cap_days)

    # ---------------------------------------------------------------- activate

    def activate(self, *, duration_days: float, now: datetime | None = None) -> dict:
        """Write the authorization once. Refuses if one already exists.

        The effective duration is ``min(duration_days, hard_cap_days)``;
        both the requested and effective values are stored so the clamp is
        auditable.
        """
        now = (now or datetime.now(tz=UTC)).astimezone(UTC)
        existing = self._get(KEY_EXPIRES_AT)
        if existing is not None:
            raise ExpiryInvalidError(
                "authorization already exists; expiry is immutable and re-activation "
                "is not supported by this module (owner-level operation required)"
            )
        if duration_days <= 0:
            raise ValueError("duration_days must be positive")
        effective = min(float(duration_days), float(self.hard_cap_days))
        expires_at = now + timedelta(days=effective)
        self._set(KEY_ACTIVATED_AT, now.isoformat())
        self._set(KEY_EXPIRES_AT, expires_at.isoformat())
        self._set(KEY_DURATION_DAYS, repr(float(duration_days)))
        self._set(KEY_EFFECTIVE_DAYS, repr(effective))
        self._set(KEY_STATUS, "active")
        self.conn.commit()
        return self.status(now=now)

    # ------------------------------------------------------------------- read

    def _get(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT value FROM authorization WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else None

    def _set(self, key: str, value: str) -> None:
        # Immutable keys: refuse overwrite once written.
        if key in (KEY_ACTIVATED_AT, KEY_EXPIRES_AT, KEY_EFFECTIVE_DAYS):
            existing = self._get(key)
            if existing is not None:
                raise ExpiryInvalidError(f"immutable key {key!r} already set; overwrite refused")
        self.conn.execute(
            "INSERT INTO authorization (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def expires_at(self) -> datetime:
        """Parse the stored expiry; fail closed on anything unparseable."""
        raw = self._get(KEY_EXPIRES_AT)
        if raw is None:
            raise ExpiryInvalidError("no expiry recorded; failing closed (never treated as infinite)")
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError as exc:
            raise ExpiryInvalidError(f"stored expiry is corrupt ({raw!r}); failing closed") from exc
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    def status(self, now: datetime | None = None) -> dict:
        now = (now or datetime.now(tz=UTC)).astimezone(UTC)
        try:
            expires = self.expires_at()
        except ExpiryInvalidError as exc:
            return {"status": "invalid", "detail": str(exc), "days_remaining": None}
        remaining = (expires - now).total_seconds() / 86400.0
        status = "active" if remaining > 0 else "expired"
        if status != self._get(KEY_STATUS):
            self._set_status(status)
        return {
            "status": status,
            "activated_at_utc": self._get(KEY_ACTIVATED_AT),
            "expires_at_utc": expires.isoformat(),
            "days_remaining": round(remaining, 4),
            "duration_requested_days": self._get(KEY_DURATION_DAYS),
            "duration_effective_days": self._get(KEY_EFFECTIVE_DAYS),
            "hard_cap_days": self.hard_cap_days,
        }

    def _set_status(self, status: str) -> None:
        self.conn.execute(
            "INSERT INTO authorization (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (KEY_STATUS, status),
        )
        self.conn.commit()

    # ----------------------------------------------------------------- checks

    def ensure_active(self, now: datetime | None = None) -> dict:
        """Tick-level and mid-loop check. Fail-closed.

        Returns the status dict while active. On expiry or invalidity:
        records the durable halt state (first time) and raises
        :class:`~smresearch.errors.HaltStateError` /
        :class:`~smresearch.errors.ExpiryInvalidError`. Later calls refuse
        at zero cost (the halt state is already recorded; nothing is
        extended, nothing is renewed).
        """
        now = (now or datetime.now(tz=UTC)).astimezone(UTC)
        try:
            expires = self.expires_at()
        except ExpiryInvalidError as exc:
            self._set_status("invalid")
            raise HaltStateError(f"expiry invalid, collector halted fail-closed: {exc}") from exc
        if now >= expires:
            if self._get(KEY_STATUS) != "expired":
                self._set_status("expired")
            raise HaltStateError(
                f"authorization expired at {expires.isoformat()}; refusing (no renewal path)"
            )
        return self.status(now=now)

    def reactivate(self, *, duration_days: float, now: datetime | None = None) -> dict:
        """Explicitly refused by default: there is no renewal path here.

        Re-authorization is an owner-level operation outside this module;
        calling this is an error by design so no caller can accidentally
        build a renewal flow on top of it.
        """
        raise HaltStateError(
            "re-activation is not supported: expired authorizations are never renewed "
            "by code (owner decision required, outside this module)"
        )