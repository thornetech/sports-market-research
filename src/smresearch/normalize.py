"""Typed normalization and validation for market records.

Covers the normalization classes the original programs relied on:

- American <-> decimal odds conversion (exact, with range validation)
- Implied probability and vig (overround) computation and removal
- UTC timestamp normalization with explicit naive-stamp handling
- A validation taxonomy that classifies every rejection (see
  :class:`~smresearch.errors.RejectClass`) and retains the rejected record
  for quarantine rather than discarding it.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from smresearch.clock import parse_utc, utcnow
from smresearch.errors import RejectClass, ValidationError

UTC = timezone.utc

#: American odds magnitude bounds seen in practice; outside these the record
#: is malformed rather than merely unusual.
AMERICAN_MIN = -10000
AMERICAN_MAX = 10000
DECIMAL_MIN = 1.01
DECIMAL_MAX = 201.0


def american_to_decimal(american: int) -> float:
    """Convert American odds to decimal odds (exact rational conversion).

    +150 -> 2.5, -110 -> 1.909090... The conversion is the standard one:
    positive: 1 + a/100; negative: 1 + 100/|a|.
    """
    if not isinstance(american, int) or isinstance(american, bool):
        raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, f"american odds must be int, got {type(american).__name__}")
    if american == 0:
        raise ValidationError(RejectClass.ODDS_RANGE, "american odds cannot be 0")
    if american < AMERICAN_MIN or american > AMERICAN_MAX:
        raise ValidationError(RejectClass.ODDS_RANGE, f"american odds out of range: {american}")
    if american > 0:
        return 1.0 + american / 100.0
    return 1.0 + 100.0 / float(-american)


def decimal_to_american(decimal: float) -> int:
    """Convert decimal odds to American odds (rounded to nearest integer)."""
    if not isinstance(decimal, (int, float)) or isinstance(decimal, bool):
        raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, f"decimal odds must be numeric, got {type(decimal).__name__}")
    d = float(decimal)
    if d < DECIMAL_MIN or d > DECIMAL_MAX:
        raise ValidationError(RejectClass.ODDS_RANGE, f"decimal odds out of range: {decimal}")
    if d >= 2.0:
        return int(round((d - 1.0) * 100.0))
    return int(round(-100.0 / (d - 1.0)))


def implied_probability(decimal_odds: float) -> float:
    """Raw implied probability = 1 / decimal odds (vig included)."""
    if not isinstance(decimal_odds, (int, float)) or isinstance(decimal_odds, bool):
        raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, "decimal odds must be numeric")
    d = float(decimal_odds)
    if d <= 1.0:
        raise ValidationError(RejectClass.ODDS_RANGE, f"decimal odds must exceed 1.0, got {d}")
    return 1.0 / d


def overround(probs: list[float]) -> float:
    """Book overround (vig) = sum(implied probabilities) - 1."""
    if not probs:
        raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, "empty probability set")
    return sum(probs) - 1.0


def remove_vig(probs: list[float]) -> list[float]:
    """Multiplicative vig removal: normalize implied probabilities to sum 1.

    This is the simple proportional method used for consensus construction in
    the reference implementation. It is a *modeling choice*, documented as
    such; the original program also compared it against alternative vig
    removals in sensitivity analyses.
    """
    if not probs:
        raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, "empty probability set")
    if any((not isinstance(p, (int, float))) or isinstance(p, bool) for p in probs):
        raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, "probabilities must be numeric")
    p = [float(x) for x in probs]
    if any(x <= 0.0 for x in p):
        raise ValidationError(RejectClass.ODDS_RANGE, f"probabilities must be positive: {p}")
    total = sum(p)
    if math.isnan(total) or total <= 0.0:
        raise ValidationError(RejectClass.ODDS_RANGE, f"degenerate probability set: {p}")
    return [x / total for x in p]


def normalize_price_record(record: dict[str, Any]) -> dict[str, Any]:
    """Validate + normalize one price observation record.

    Required fields: ``event_id`` (str), ``book`` (str), ``market`` (str),
    ``side`` (str), ``price_decimal`` (float > 1), ``captured_at_utc``
    (ISO-8601 UTC), ``reported_at_utc`` (ISO-8601 UTC, provider stamp,
    recorded verbatim), and ``known_at_utc`` (ISO-8601 UTC -- the
    availability clock that drives point-in-time as-of joins). Optional:
    ``price_american`` (int) -- when present it must agree with
    ``price_decimal`` within rounding tolerance.

    Raises :class:`~smresearch.errors.ValidationError` with a specific
    :class:`~smresearch.errors.RejectClass`; the caller quarantines the
    original record with the reject class attached.
    """
    if not isinstance(record, dict):
        raise ValidationError(RejectClass.MALFORMED, f"record must be a dict, got {type(record).__name__}")

    out: dict[str, Any] = {}
    for field in ("event_id", "book", "market", "side"):
        value = record.get(field)
        if value is None or not isinstance(value, str) or not value.strip():
            raise ValidationError(RejectClass.SCHEMA_MISSING_FIELD, f"field {field!r} missing or empty")
        out[field] = value.strip()

    price = record.get("price_decimal")
    if price is None:
        raise ValidationError(RejectClass.SCHEMA_MISSING_FIELD, "field 'price_decimal' missing")
    if isinstance(price, bool) or not isinstance(price, (int, float)):
        raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, f"price_decimal must be numeric, got {type(price).__name__}")
    price_f = float(price)
    if price_f <= 1.0:
        raise ValidationError(RejectClass.ODDS_RANGE, f"price_decimal must exceed 1.0, got {price_f}")
    out["price_decimal"] = price_f

    american = record.get("price_american")
    if american is not None:
        if isinstance(american, bool) or not isinstance(american, int):
            raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, "price_american must be int when present")
        expected = decimal_to_american(price_f)
        if abs(american - expected) > 1:
            raise ValidationError(
                RejectClass.SCHEMA_TYPE_ERROR,
                f"price_american {american} disagrees with price_decimal {price_f} (expected ~{expected})",
            )
        out["price_american"] = american

    for field in ("captured_at_utc", "reported_at_utc", "known_at_utc"):
        raw = record.get(field)
        if raw is None:
            raise ValidationError(RejectClass.SCHEMA_MISSING_FIELD, f"field {field!r} missing")
        if not isinstance(raw, str):
            raise ValidationError(RejectClass.SCHEMA_TYPE_ERROR, f"{field} must be an ISO-8601 string")
        try:
            out[field] = parse_utc(raw)
        except ValueError as exc:
            if "naive" in str(exc):
                raise ValidationError(RejectClass.TIMESTAMP_NAIVE_AMBIGUOUS, f"{field}: {exc}") from exc
            raise ValidationError(RejectClass.MALFORMED, f"{field}: {exc}") from exc

    if out["reported_at_utc"] > out["captured_at_utc"]:
        # Provider stamp later than our capture clock: possible but must be
        # recorded, never silently trusted for freshness.
        out["provider_stamp_after_capture"] = True
    return out


def validate_event_row(row: dict[str, Any], required: tuple[str, ...]) -> dict[str, Any]:
    """Generic required-field + type validation for event/schedule rows."""
    if not isinstance(row, dict):
        raise ValidationError(RejectClass.MALFORMED, "row must be a dict")
    out: dict[str, Any] = {}
    for field in required:
        if field not in row or row[field] is None:
            raise ValidationError(RejectClass.SCHEMA_MISSING_FIELD, f"field {field!r} missing")
        out[field] = row[field]
    return out


def is_stale(captured_at: datetime, as_of: datetime | None = None,
             max_age_seconds: float = 86400.0) -> bool:
    """True when an observation's capture clock is older than max age."""
    ref = as_of if as_of is not None else utcnow()
    return (ref.astimezone(UTC) - captured_at.astimezone(UTC)).total_seconds() > max_age_seconds