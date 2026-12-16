"""SQLite storage: schema, migrations, single-writer lock, idempotent ingest.

Design rules encoded here:

1. **Single-writer protection.** A lockfile plus ``BEGIN IMMEDIATE``
   transactions; a second writer attempting to take the lock gets
   :class:`~smresearch.errors.LockHeldError` instead of corrupting state.
   Readers may open the database read-only alongside the writer.
2. **Idempotent ingestion.** Every record type has a natural composite key;
   re-ingesting an identical record is a no-op that is *counted*, not
   silently ignored. Conflicting duplicates (same key, different payload) are
   quarantined with :class:`~smresearch.errors.RejectClass.DUPLICATE_CONFLICT`.
3. **Final-only ingestion gate (classifier).** On tables that carry a
   ``status`` column, a conflict between a stored ``final`` row and an
   incoming non-final payload is classified ``IN_PROGRESS_FINAL_GATE``
   rather than a generic duplicate conflict. This is a *classifier*, not a
   write-guard: ingest never overwrites an existing row under any
   circumstance (rule 2), so a final row cannot be replaced by any record.
   Tables without ``status`` (e.g. ``outcomes``) are not gated here;
   outcome availability is governed by the research layer's
   outcome-admissibility logic, not by this gate.
4. **Invalid-record isolation.** Validation failures are quarantined with
   their reject class and the original record retained — never dropped, never
   guessed at.
5. **Transactions and recovery.** Batch ingest runs inside one transaction;
   an interruption rolls the whole batch back (SQLite journaling), and the
   reconciliation counters report exactly what landed.
6. **Audit records.** Every *successful insert* appends to an append-only
   ``audit_log`` with a SHA-256 hash chain, so tampering with ingested
   history is detectable. Rejected/quarantined records are *not* chained
   into ``audit_log``; the append-only ``quarantine`` table is the
   rejection-evidence store (each row carries its reject class, detail, and
   the original record). The chain detects modification and middle-row
   deletion by any party that does not recompute downstream hashes; an
   adversary who re-chains, truncates, or appends a fabricated row to the
   tail evades detection exactly the same way — all require the external
   head-hash anchor that this reference implementation does not publish.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from smresearch.errors import (
    LockHeldError,
    RejectClass,
    ValidationError,
)

UTC = timezone.utc

SCHEMA_VERSION = "smresearch-1.0"

#: Tables and their composite natural keys (idempotency keys).
TABLE_KEYS: dict[str, tuple[str, ...]] = {
    "events": ("event_id",),
    "observations": ("event_id", "book", "market", "side", "captured_at_utc"),
    "schedules": ("league", "event_id", "revision"),
    "outcomes": ("event_id",),
    "audit_log": (),  # append-only, no key
    "quarantine": (),  # append-only, no key
}

_DDL = f"""
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    event_id        TEXT NOT NULL,
    league          TEXT NOT NULL,
    season          TEXT NOT NULL,
    home_team       TEXT NOT NULL,
    away_team       TEXT NOT NULL,
    scheduled_utc   TEXT NOT NULL,
    actual_utc      TEXT,
    status          TEXT NOT NULL DEFAULT 'scheduled',
    synthetic       INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (event_id)
);

CREATE TABLE IF NOT EXISTS schedules (
    league        TEXT NOT NULL,
    event_id      TEXT NOT NULL,
    season        TEXT NOT NULL,
    scheduled_utc TEXT NOT NULL,
    revision      INTEGER NOT NULL DEFAULT 0,
    source        TEXT NOT NULL,
    captured_at_utc TEXT NOT NULL,
    synthetic     INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (league, event_id, revision)
);

CREATE TABLE IF NOT EXISTS observations (
    event_id        TEXT NOT NULL,
    book            TEXT NOT NULL,
    market          TEXT NOT NULL,
    side            TEXT NOT NULL,
    price_decimal   REAL NOT NULL,
    captured_at_utc TEXT NOT NULL,
    reported_at_utc TEXT NOT NULL,
    known_at_utc    TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'final',
    revision        INTEGER NOT NULL DEFAULT 0,
    source          TEXT NOT NULL DEFAULT 'synthetic',
    synthetic       INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (event_id, book, market, side, captured_at_utc)
);

CREATE TABLE IF NOT EXISTS outcomes (
    event_id             TEXT PRIMARY KEY,
    winner               TEXT,
    home_score           INTEGER,
    away_score           INTEGER,
    available_at_utc     TEXT,
    synthetic            INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS audit_log (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc     TEXT NOT NULL,
    action     TEXT NOT NULL,
    table_name TEXT,
    row_key    TEXT,
    detail     TEXT,
    prev_hash  TEXT NOT NULL,
    row_hash   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quarantine (
    qid         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc      TEXT NOT NULL,
    table_name  TEXT NOT NULL,
    reject_class TEXT NOT NULL,
    detail      TEXT NOT NULL,
    record_json TEXT NOT NULL,
    synthetic   INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS ix_observations_event ON observations (event_id, captured_at_utc);
CREATE INDEX IF NOT EXISTS ix_observations_known ON observations (known_at_utc);
CREATE INDEX IF NOT EXISTS ix_schedules_league ON schedules (league, season);
"""


class SingleWriterLock:
    """Advisory lockfile guard around the writer connection."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.lock_path = self.db_path.with_suffix(self.db_path.suffix + ".lock")
        self._fd: int | None = None

    def acquire(self) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            raise LockHeldError(f"another writer holds {self.lock_path}") from exc
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None

    def __enter__(self) -> "SingleWriterLock":
        self.acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def connect(db_path: str | Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open a connection with sane defaults (FK on, busy timeout, JSON text).

    WAL is enabled only on writable connections: switching journal mode is a
    write-side operation, and opening a WAL database read-only requires its
    ``-shm`` file to exist and be accessible. The read-only URI is built with
    :meth:`pathlib.Path.as_uri` so ``#``, ``?`` and ``%`` in the path are
    percent-escaped and cannot corrupt URI parsing.
    """
    path = Path(db_path)
    if read_only:
        if not path.exists():
            raise FileNotFoundError(path)
        uri = path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=5.0)
        conn.execute("PRAGMA journal_mode = WAL")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def migrate(conn: sqlite3.Connection) -> str:
    """Create the schema if absent; returns the schema version now in place.

    This reference implementation carries a single schema version
    (``SCHEMA_VERSION``). A database stamped with any other version is
    refused rather than silently migrated: no upgrade ladder exists yet, and
    guessing at a forward migration would be unsound. Additive changes
    (``ALTER TABLE ADD COLUMN``) and destructive rebuilds each require an
    explicit, reviewed migration step before a second version is introduced.
    """
    conn.executescript(_DDL)
    existing = {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM meta")}
    current = existing.get("schema_version")
    if current is None:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,)
        )
    elif current != SCHEMA_VERSION:
        raise ValidationError(
            RejectClass.MALFORMED,
            f"database schema version {current!r} != {SCHEMA_VERSION!r}; "
            "no migration path is defined for this reference schema",
        )
    conn.commit()
    return SCHEMA_VERSION


# --------------------------------------------------------------------------
# Audit hash chain
# --------------------------------------------------------------------------

def _hash_payload(prev_hash: str, ts_utc: str, action: str, table_name: str | None,
                  row_key: str | None, detail: str | None) -> str:
    payload = json.dumps(
        [prev_hash, ts_utc, action, table_name, row_key, detail],
        sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def audit_append(conn: sqlite3.Connection, *, action: str, table_name: str | None = None,
                 row_key: str | None = None, detail: str | None = None,
                 ts: datetime | None = None) -> int:
    """Append one audit record, extending the SHA-256 hash chain."""
    ts_utc = (ts or datetime.now(tz=UTC)).astimezone(UTC).isoformat()
    last = conn.execute("SELECT seq, row_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    prev_hash = last["row_hash"] if last else ("0" * 64)
    row_hash = _hash_payload(prev_hash, ts_utc, action, table_name, row_key, detail)
    cur = conn.execute(
        "INSERT INTO audit_log (ts_utc, action, table_name, row_key, detail, prev_hash, row_hash) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (ts_utc, action, table_name, row_key, detail, prev_hash, row_hash),
    )
    return int(cur.lastrowid)


def audit_verify(conn: sqlite3.Connection) -> tuple[bool, int]:
    """Recompute the hash chain; returns (ok, records_checked)."""
    rows = conn.execute(
        "SELECT seq, ts_utc, action, table_name, row_key, detail, prev_hash, row_hash "
        "FROM audit_log ORDER BY seq"
    ).fetchall()
    prev = "0" * 64
    for row in rows:
        if row["prev_hash"] != prev:
            return False, len(rows)
        expected = _hash_payload(prev, row["ts_utc"], row["action"], row["table_name"],
                                 row["row_key"], row["detail"])
        if row["row_hash"] != expected:
            return False, len(rows)
        prev = row["row_hash"]
    return True, len(rows)


# --------------------------------------------------------------------------
# Idempotent ingest
# --------------------------------------------------------------------------

@dataclass
class IngestReport:
    """Counters for one ingest pass; the reconciliation surface."""

    inserted: int = 0
    unchanged_duplicates: int = 0
    conflicts_quarantined: int = 0
    invalid_quarantined: int = 0
    gated_rejections: int = 0
    rows_seen: int = 0
    quarantine_details: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "rows_seen": self.rows_seen,
            "inserted": self.inserted,
            "unchanged_duplicates": self.unchanged_duplicates,
            "conflicts_quarantined": self.conflicts_quarantined,
            "invalid_quarantined": self.invalid_quarantined,
            "gated_rejections": self.gated_rejections,
            "reconciles": (
                self.rows_seen
                == self.inserted + self.unchanged_duplicates
                + self.conflicts_quarantined + self.invalid_quarantined + self.gated_rejections
            ),
        }


def _row_to_tuple(row: dict, columns: tuple[str, ...]) -> tuple:
    out = []
    for col in columns:
        value = row.get(col)
        if isinstance(value, datetime):
            value = value.astimezone(UTC).isoformat()
        out.append(value)
    return tuple(out)


def ingest_table(conn: sqlite3.Connection, table: str, rows: list[dict], *,
                 validate=None, audit: bool = True,
                 fault_after: int | None = None) -> IngestReport:
    """Idempotently ingest rows into a keyed table.

    Per-row semantics (exactly one bucket per row — the reconciliation
    identity in :meth:`IngestReport.as_dict` holds by construction):

    - ``validate(record)`` raises :class:`~smresearch.errors.ValidationError`
      -> quarantined with its reject class. Any other exception propagates and
      rolls the batch back, so validators must wrap their own errors.
    - key fields missing -> quarantined (SCHEMA_MISSING_FIELD).
    - row already stored, payload identical on every non-key column the
      incoming record carries -> counted as an unchanged duplicate (no write,
      no audit entry). Detection is subset-based: non-key columns absent from
      the incoming record are not compared.
    - row already stored, payload differs -> quarantined as
      DUPLICATE_CONFLICT; conflicting payloads are NEVER merged or
      overwritten at ingest (revision handling belongs to the research
      layer via explicit ``revision`` columns and as-of joins).
    - final-only gate (a *classifier*, not a write-guard): on ``status``-
      bearing tables, a stored ``final`` row conflicting with an incoming
      non-final payload is classified IN_PROGRESS_FINAL_GATE. Ingest never
      overwrites an existing row, so this classifies the conflict rather than
      preventing a write.
    - otherwise -> inserted (plain INSERT; audit entry appended).

    All mutations happen inside one ``BEGIN IMMEDIATE`` transaction; an
    exception rolls the entire batch back.
    """
    if table not in TABLE_KEYS:
        raise ValueError(f"unsupported table {table!r}")
    key_cols = TABLE_KEYS[table]
    if not key_cols:
        raise ValueError(f"table {table!r} has no natural key for idempotent ingest")

    report = IngestReport()
    conn.execute("BEGIN IMMEDIATE")
    try:
        cols = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
        for raw in rows:
            report.rows_seen += 1
            if fault_after is not None and report.rows_seen > fault_after:
                # Testing seam: raise INSIDE the open transaction so the
                # rollback path below is genuinely exercised (no rows land).
                raise InterruptedError(
                    f"simulated interruption after {fault_after} rows of {table}")
            try:
                record = validate(raw) if validate else dict(raw)
            except ValidationError as exc:
                _quarantine(conn, table, exc.reject_class, exc.detail, raw)
                report.invalid_quarantined += 1
                continue

            missing = [c for c in key_cols if record.get(c) is None]
            if missing:
                _quarantine(conn, table, RejectClass.SCHEMA_MISSING_FIELD,
                            f"key fields missing: {missing}", raw)
                report.invalid_quarantined += 1
                continue

            existing = _fetch_by_key(conn, table, key_cols, record)
            write_cols = tuple(c for c in cols if c in record)
            non_key_cols = tuple(c for c in write_cols if c not in key_cols)

            # Final-only ingestion gate.
            if existing is not None and "status" in cols and record.get("status") is not None:
                if existing["status"] == "final" and record["status"] != "final":
                    _quarantine(conn, table, RejectClass.IN_PROGRESS_FINAL_GATE,
                                f"refusing to replace final row with status={record['status']!r}", raw)
                    report.gated_rejections += 1
                    continue

            if existing is not None:
                same = all(
                    _values_equal(existing[c], record.get(c)) for c in non_key_cols
                )
                if same:
                    report.unchanged_duplicates += 1
                else:
                    _quarantine(conn, table, RejectClass.DUPLICATE_CONFLICT,
                                "conflicting payload on identical key; overwrite refused", raw)
                    report.conflicts_quarantined += 1
                continue

            values = _row_to_tuple(record, write_cols)
            placeholders = ",".join("?" for _ in write_cols)
            sql = f"INSERT INTO {table} ({','.join(write_cols)}) VALUES ({placeholders})"
            try:
                conn.execute(sql, values)
            except sqlite3.IntegrityError as exc:
                msg = str(exc)
                if "UNIQUE constraint failed" in msg:
                    # True duplicate: the natural key already exists.
                    _quarantine(conn, table, RejectClass.DUPLICATE_CONFLICT, msg, raw)
                    report.conflicts_quarantined += 1
                else:
                    # NOT NULL / CHECK / FK violation: an invalid record, not
                    # a duplicate. Classify it as such so the reject taxonomy
                    # stays precise (a missing non-key NOT NULL field such as
                    # known_at_utc was previously mislabelled duplicate_conflict).
                    _quarantine(conn, table, RejectClass.SCHEMA_MISSING_FIELD, msg, raw)
                    report.invalid_quarantined += 1
                continue
            report.inserted += 1
            if audit:
                audit_append(conn, action="ingest", table_name=table,
                             row_key=json.dumps([record.get(k) for k in key_cols],
                                                sort_keys=True, default=str))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return report


def _canonical(value: Any) -> Any:
    """Canonical storage / key-lookup / compare form of one field value.

    ``datetime`` values become UTC ISO-8601 strings -- the same representation
    ``_row_to_tuple`` writes -- so a value is identical whether it arrives as
    a ``datetime`` or as an already-normalized string. Both the key lookup
    (:func:`_fetch_by_key`) and the duplicate compare (:func:`_values_equal`)
    route through this, which is what makes idempotent re-ingest hold for
    datetime-typed records: the sqlite3 default adapter would otherwise
    serialize datetimes with a space separator that never matches the stored
    T-separator form, turning an identical re-ingest into a spurious
    duplicate conflict.
    """
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return value


def _fetch_by_key(conn: sqlite3.Connection, table: str, key_cols: tuple[str, ...],
                  record: dict) -> sqlite3.Row | None:
    where = " AND ".join(f"{c} = ?" for c in key_cols)
    return conn.execute(
        f"SELECT * FROM {table} WHERE {where}",
        tuple(_canonical(record.get(c)) for c in key_cols),
    ).fetchone()


def _values_equal(a: Any, b: Any) -> bool:
    """Compare two field values under the canonical storage representation.

    Both sides pass through :func:`_canonical`, so a stored ISO-8601 string
    and an incoming ``datetime`` compare equal instead of mismatching on
    separator format.
    """
    return _canonical(a) == _canonical(b)


def _quarantine(conn: sqlite3.Connection, table: str, reject_class: RejectClass | str,
                detail: str, record: Any) -> None:
    rc = reject_class if isinstance(reject_class, RejectClass) else RejectClass(reject_class)
    conn.execute(
        "INSERT INTO quarantine (ts_utc, table_name, reject_class, detail, record_json) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            datetime.now(tz=UTC).isoformat(),
            table,
            rc.value,
            detail,
            json.dumps(record, sort_keys=True, default=str),
        ),
    )


def quarantine_record(conn: sqlite3.Connection, table: str,
                      reject_class: RejectClass | str, detail: str,
                      record: Any) -> None:
    """Public entry point for retaining one rejected record in quarantine.

    :func:`ingest_table` quarantines the records it rejects inline (counted
    in its reconciliation buckets). This is for callers that validate
    records *outside* an ingest batch -- for example a demonstration's
    malformed bait -- and still want the rejection retained with its reject
    class rather than dropped. Such writes are not part of any
    :class:`IngestReport`; they are surfaced through the quarantine census.
    """
    _quarantine(conn, table, reject_class, detail, record)


@contextmanager
def writer(db_path: str | Path) -> Iterator[tuple[sqlite3.Connection, SingleWriterLock]]:
    """Context manager: acquire the single-writer lock, migrate, yield, close.

    The lockfile is an *advisory* fast-fail guard, not the safety mechanism:
    SQLite's ``BEGIN IMMEDIATE`` + ``busy_timeout`` is what actually prevents
    write corruption. Code that calls :func:`connect` directly and writes
    bypasses the lockfile (but is still governed by SQLite's transaction
    locking). ``connect`` runs inside the ``try`` so a failure to open the
    database still releases the lock instead of leaking it.

    Usage::

        with writer("work/demo.db") as (conn, lock):
            ...
    """
    lock = SingleWriterLock(db_path)
    lock.acquire()
    try:
        conn = connect(db_path)
        try:
            migrate(conn)
            yield conn, lock
            conn.commit()
        finally:
            conn.close()
    finally:
        lock.release()


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Row counts per table (diagnostics / reconciliation)."""
    tables = [r["name"] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )]
    return {t: int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t in tables}


def integrity_check(conn: sqlite3.Connection) -> str:
    """Run PRAGMA integrity_check; 'ok' means the database is structurally sound."""
    return str(conn.execute("PRAGMA integrity_check").fetchone()[0])