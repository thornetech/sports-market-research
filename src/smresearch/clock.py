"""Point-in-time correctness: capture clock, as-of joins, freshness, leakage.

Design rules encoded here (the "clock rules" of the reference implementation):

1. **Capture clock only.** The pipeline's own ``captured_at_utc`` is the only
   admissible freshness clock. A provider-supplied stamp (``reported_at``) is
   recorded verbatim for provenance but never gates freshness, because
   providers may re-stamp records on revision (quote age then becomes
   unmeasurable from the stamp alone).
2. **Known-at time.** An observation is *knowable* at
   ``known_at_utc = captured_at_utc + publication_delay``. Any analysis with a
   decision cutoff ``T`` may only use observations with ``known_at_utc <= T``.
3. **Future data is rejected, not clamped.** Records whose availability time
   is after the cutoff raise :class:`~smresearch.errors.LeakageError` when the
   caller asks for strict mode; the as-of join simply never selects them.
4. **Event-time boundaries.** Pre-event analysis windows end at the event
   start (tipoff/kickoff) boundary; post-event outcome fields are governed by
   ``outcome_available_at_utc``, never by the event clock.
5. **Time-zone normalization.** All internal times are timezone-aware UTC.
   Naive source stamps are flagged as ambiguous and handled by a conservative
   safe-cutoff rule rather than a silent local-time guess.
6. **Temporal separation.** Train/test splits are separated by event time with
   an explicit gap; no observation may cross the boundary in either direction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Sequence

from smresearch.errors import LeakageError

UTC = timezone.utc

#: Conservative safe-cutoff shift (hours) applied when a source timestamp is
#: known to be timezone-ambiguous. Mirrors the +5 h rule used by the original
#: research program: when a batch stamp could plausibly be local time in
#: either of two zones, push the availability boundary earlier so ambiguous
#: records can never leak into a pre-event window.
SAFE_CUTOFF_HOURS = 5.0


def utcnow() -> datetime:
    """Current time as an aware UTC datetime (single source of 'now')."""
    return datetime.now(tz=UTC)


def parse_utc(value: str) -> datetime:
    """Parse an ISO-8601 timestamp into an aware UTC datetime.

    Accepts a trailing ``Z`` or an explicit offset. Naive timestamps are
    rejected: the caller must have resolved ambiguity explicitly via
    :func:`resolve_naive`.
    """
    if not isinstance(value, str) or not value:
        raise ValueError(f"timestamp must be a non-empty string, got {value!r}")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError(f"naive timestamp is ambiguous, must be resolved first: {value!r}")
    return dt.astimezone(UTC)


def resolve_naive(naive: datetime, assume: str = "utc") -> datetime:
    """Resolve a naive timestamp under an *explicit, recorded* assumption.

    ``assume`` is either ``"utc"`` or an offset string such as ``"-05:00"``.
    The assumption must be recorded by the caller; this module refuses to
    guess.
    """
    if naive.tzinfo is not None:
        return naive.astimezone(UTC)
    if assume == "utc":
        return naive.replace(tzinfo=UTC)
    offset = _parse_offset(assume)
    return naive.replace(tzinfo=timezone(offset)).astimezone(UTC)


def _parse_offset(text: str) -> timedelta:
    sign = -1 if text.startswith("-") else 1
    body = text.lstrip("+-")
    hours, _, minutes = body.partition(":")
    return sign * timedelta(hours=int(hours), minutes=int(minutes or 0))


def publication_delay(captured_at: datetime, source_delay_seconds: int = 0) -> datetime:
    """Availability time of an observation captured at ``captured_at``."""
    if source_delay_seconds < 0:
        raise ValueError("publication delay cannot be negative")
    return captured_at.astimezone(UTC) + timedelta(seconds=source_delay_seconds)


def safe_cutoff(event_start_utc: datetime, ambiguity_hours: float = SAFE_CUTOFF_HOURS) -> datetime:
    """Conservative pre-event boundary when source stamps may be TZ-ambiguous.

    Returns ``event_start - ambiguity_hours``: the latest time at which a
    record can be *unambiguously* known to precede the event even if its stamp
    was misread by up to ``ambiguity_hours``.
    """
    return event_start_utc.astimezone(UTC) - timedelta(hours=ambiguity_hours)


def is_knowable(known_at_utc: datetime, cutoff_utc: datetime, strict: bool = True) -> bool:
    """True iff an observation is knowable at ``cutoff_utc``.

    In strict mode a future availability time raises instead of silently
    returning False, so callers cannot mistake leakage for exclusion.
    """
    if known_at_utc > cutoff_utc and strict:
        raise LeakageError(
            f"observation knowable at {known_at_utc.isoformat()} is after cutoff "
            f"{cutoff_utc.isoformat()}; using it would leak future information"
        )
    return known_at_utc <= cutoff_utc


@dataclass(frozen=True)
class FreshnessClass:
    """Result of classifying an observation's age at a decision time."""

    captured_at: datetime
    age_seconds: float
    bucket: str  # "fresh" | "stale" | "too_stale" | "future"


def freshness(captured_at: datetime, as_of: datetime, fresh_seconds: float = 900.0,
              stale_seconds: float = 43200.0) -> FreshnessClass:
    """Bucket an observation by age against its *capture* clock.

    Buckets: ``fresh`` (<= fresh_seconds), ``stale`` (<= stale_seconds),
    ``too_stale`` (beyond), ``future`` (captured after as_of — excluded from
    as-of joins; flagged here for diagnostics).
    """
    age = (as_of.astimezone(UTC) - captured_at.astimezone(UTC)).total_seconds()
    if age < 0:
        bucket = "future"
    elif age <= fresh_seconds:
        bucket = "fresh"
    elif age <= stale_seconds:
        bucket = "stale"
    else:
        bucket = "too_stale"
    return FreshnessClass(captured_at=captured_at.astimezone(UTC), age_seconds=age, bucket=bucket)


def as_of_join(rows: Sequence[dict], as_of: datetime, *,
               key_fields: Sequence[str] | None = None,
               known_at_field: str = "known_at_utc",
               captured_field: str = "captured_at_utc",
               strict: bool = False) -> list[dict]:
    """Point-in-time join: keep the latest row knowable at ``as_of`` per key.

    ``rows`` are dicts carrying at least ``known_at_field`` (ISO-8601 UTC).
    Grouping identity, in priority order:
      1. ``key_fields`` if given (explicit identity columns);
      2. else the row's ``"key"`` field, if present;
      3. else every field except the time fields (``known_at_field`` /
         ``captured_field``) — callers who do not want payload columns in the
         identity should supply ``key_fields`` or a ``"key"`` field.
    Rows whose availability time is after ``as_of`` are never selected (and
    raise in strict mode). Ties on ``known_at`` keep the first-seen row.
    """
    cutoff = as_of.astimezone(UTC)
    time_fields = {known_at_field, captured_field}
    best: dict[tuple, dict] = {}
    for row in rows:
        known_at = parse_utc(row[known_at_field])
        if known_at > cutoff:
            if strict:
                is_knowable(known_at, cutoff, strict=True)  # raises
            continue
        if key_fields is not None:
            key = tuple(str(row.get(k)) for k in key_fields)
        elif "key" in row:
            key = (str(row["key"]),)
        else:
            key = tuple(str(row[k]) for k in sorted(row) if k not in time_fields and k != "key")
        current = best.get(key)
        if current is None or parse_utc(current[known_at_field]) < known_at:
            best[key] = row
    return [best[k] for k in sorted(best)]


def event_window(event_start_utc: datetime, event_end_utc: datetime | None = None,
                 pre_seconds: float = 0.0) -> tuple[datetime, datetime]:
    """(start, end) boundary tuple for an event window, UTC-normalized.

    ``pre_seconds`` extends the window earlier (e.g. to include pre-event
    observation collection) without ever crossing into outcome availability.
    """
    start = event_start_utc.astimezone(UTC) - timedelta(seconds=pre_seconds)
    end = event_end_utc.astimezone(UTC) if event_end_utc else event_start_utc.astimezone(UTC)
    if end < start:
        raise ValueError("event end precedes event start")
    return start, end


def temporal_split(dates: Iterable[datetime], *, train_end: datetime,
                   test_start: datetime, gap_seconds: float = 0.0) -> tuple[list[datetime], list[datetime]]:
    """Split event-time-ordered data into train/test with an explicit gap.

    Raises :class:`LeakageError` if the gap is negative or the split windows
    overlap — the temporal-separation invariant.
    """
    train_end = train_end.astimezone(UTC)
    test_start = test_start.astimezone(UTC)
    if test_start - train_end < timedelta(seconds=gap_seconds):
        raise LeakageError(
            f"train/test boundary violation: gap {gap_seconds}s required between "
            f"{train_end.isoformat()} and {test_start.isoformat()}"
        )
    train: list[datetime] = []
    test: list[datetime] = []
    for d in dates:
        du = d.astimezone(UTC)
        if du <= train_end:
            train.append(du)
        elif du >= test_start:
            test.append(du)
        # gap region: intentionally dropped from both sides
    train.sort()
    test.sort()
    return train, test


def outcome_admissible(outcome_available_at: datetime | None, decision_cutoff: datetime,
                       outcome: object = None) -> bool:
    """True iff an outcome field may be used at ``decision_cutoff``.

    Outcome leakage prevention: an outcome is admissible only when it exists
    AND its availability timestamp is at or before the cutoff. A missing
    availability timestamp makes the outcome inadmissible (fail-closed).
    """
    if outcome is None or outcome_available_at is None:
        return False
    return outcome_available_at.astimezone(UTC) <= decision_cutoff.astimezone(UTC)