"""Shared exception and rejection taxonomy.

The rejection taxonomy mirrors the discipline used by the original research
programs: invalid records are *classified and retained* (quarantined with
evidence), never silently dropped, and never guessed at.
"""

from __future__ import annotations

from enum import Enum


class RejectClass(str, Enum):
    """Stable machine-readable rejection reasons for ingested records."""

    SCHEMA_MISSING_FIELD = "schema_missing_field"
    SCHEMA_TYPE_ERROR = "schema_type_error"
    SCHEMA_UNKNOWN_VALUE = "schema_unknown_value"
    TIMESTAMP_NAIVE_AMBIGUOUS = "timestamp_naive_ambiguous"
    TIMESTAMP_FUTURE = "timestamp_future"
    ODDS_RANGE = "odds_range"
    IDENTITY_UNRESOLVED = "identity_unresolved"
    IDENTITY_AMBIGUOUS = "identity_ambiguous"
    DUPLICATE_CONFLICT = "duplicate_conflict"
    IN_PROGRESS_FINAL_GATE = "in_progress_final_gate"
    SOURCE_OUTAGE = "source_outage"
    MALFORMED = "malformed"


class SMResearchError(Exception):
    """Base class for all package errors."""


class ValidationError(SMResearchError):
    """A record failed validation; carries its reject class."""

    def __init__(self, reject_class: RejectClass | str, detail: str) -> None:
        self.reject_class = reject_class if isinstance(reject_class, RejectClass) else RejectClass(reject_class)
        self.detail = detail
        super().__init__(f"{self.reject_class.value}: {detail}")


class LockHeldError(SMResearchError):
    """Another process holds the single-writer lock."""


class CapExceededError(SMResearchError):
    """Refusal to authorize a request that would breach the credit ceiling."""


class HaltStateError(SMResearchError):
    """Operation refused because the collector is in a durable halt state."""


class ExpiryInvalidError(SMResearchError):
    """Authorization expiry is missing, corrupt, or unparseable (fail-closed)."""


class ReconciliationError(SMResearchError):
    """Ledger reconciliation identity failed."""


class DuplicateChargeError(SMResearchError):
    """A request id / log id was billed twice with conflicting detail."""


class ProtocolFrozenError(SMResearchError):
    """A frozen research protocol was modified or its hash no longer matches."""


class LeakageError(SMResearchError):
    """An analysis attempted to use information not available at its cutoff."""


class IntegrityFindingError(SMResearchError):
    """An integrity check produced findings that block progression."""