"""Injectable known-defect catalog (the CS-5/CS-7 artifact classes).

Every injection is deterministic (seeded) and recorded in the dataset's
``artifact_manifest`` with:

- ``artifact``: the defect class name (stable identifier),
- ``targets``: the row identifiers affected,
- ``expected_detector``: the check that MUST catch it (the negative-control
  contract — ``tests/test_artifacts.py`` asserts each detector fires).

Classes injected here (the generator itself handles missing outcomes,
coverage shortfall, schedule revisions, and source outages; those appear in
the manifest via ``record_generator_class`` so the catalog is complete):

- ``side_swaps``               — home/away prices exchanged for an event
                                 (the provider side-swap artifact class)
- ``restamped_quotes``         — provider ``reported_at`` re-stamped later
                                 than capture (quote age unmeasurable from
                                 the stamp; capture-clock-only rule wins)
- ``stale_snapshots``          — captured far before the event (stale bucket)
- ``duplicate_identical``      — exact duplicate rows (idempotency counters)
- ``duplicate_conflicting``    — same natural key, different price (quarantine)
- ``malformed_records``        — invalid prices / naive stamps / missing fields
- ``zero_zero_games``          — 0-0 stored as final (impossible-score class)
- ``winner_flips``             — winner contradicts stored scores
- ``future_dated_observations``— post-event captures (leakage bait; clock
                                 rules must exclude them from pre-event windows)
"""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from fixtures.generator import Dataset

UTC = timezone.utc

_ARTIFACT_PHASE_SEED_OFFSET = 101


def _rng(seeds: dict) -> random.Random:
    return random.Random(int(seeds["base_seed"]) + _ARTIFACT_PHASE_SEED_OFFSET)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


def record_generator_class(data: "Dataset", artifact: str, count: int,
                           expected_detector: str, note: str = "") -> None:
    """Record a defect class the generator produced (not injected here)."""
    data.artifact_manifest.append({
        "artifact": artifact,
        "targets": [],
        "count": count,
        "expected_detector": expected_detector,
        "injected_by": "generator",
        "note": note,
    })


def _record(data: "Dataset", artifact: str, targets: list, expected_detector: str,
            note: str = "") -> None:
    data.artifact_manifest.append({
        "artifact": artifact,
        "targets": targets,
        "count": len(targets),
        "expected_detector": expected_detector,
        "injected_by": "artifacts.inject_all",
        "note": note,
    })


def _median(values: list[float]) -> float:
    """Median of a non-empty numeric list (local helper; no package import)."""
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])


def inject_all(seeds: dict, data: "Dataset") -> None:
    """Apply every configured artifact class; extend the manifest."""
    cfg = dict(seeds.get("artifacts", {}))
    rng = _rng(seeds)

    final_events = [ev for ev in data.events if ev["status"] != "postponed"]

    # --- side swaps -------------------------------------------------------
    # The historical artifact class is ONE book quoted inverted against the
    # board (~1.30/3.70 vs ~3.8/1.28), so exactly one book per target event
    # is swapped; the LOSO consensus detector then sees a genuine outlier.
    # Targets are pre-filtered to events whose board home/away price gap is
    # identifiable (>= detector min_gap + margin) so the negative control
    # fires deterministically instead of by luck.
    # board_gap measures the event's inherent home/away price dispersion and
    # must be planted-independent, or toggling planted_edge would shift which
    # events clear the identifiability threshold and change the swap targets
    # (confounding any baseline-vs-planted comparison). The planted book is
    # therefore EXCLUDED from the medians: it is the only book planted_edge
    # perturbs, so the gap is computed from the stable board.
    planted_book = seeds.get("planted_edge", {}).get("book")
    board_gap: dict[str, float] = {}
    for ev in final_events:
        homes = [o["price_decimal"] for o in data.observations
                 if o["event_id"] == ev["event_id"] and o["side"] == "home"
                 and o.get("book") != planted_book]
        aways = [o["price_decimal"] for o in data.observations
                 if o["event_id"] == ev["event_id"] and o["side"] == "away"
                 and o.get("book") != planted_book]
        if homes and aways:
            board_gap[ev["event_id"]] = abs(_median(homes) - _median(aways))
    identifiable = [ev for ev in final_events
                    if board_gap.get(ev["event_id"], 0.0) >= 0.45]
    n = min(int(cfg.get("side_swaps", 0)), len(identifiable))
    targets = []
    if n:
        for ev in rng.sample(identifiable, n):
            swap_book = rng.choice(list(seeds["books"]))
            groups: dict[tuple, dict[str, int]] = {}
            for idx, obs in enumerate(data.observations):
                if obs["event_id"] != ev["event_id"] or obs["book"] != swap_book:
                    continue
                gkey = (obs["market"], obs["captured_at_utc"])
                groups.setdefault(gkey, {})[obs["side"]] = idx
            for gkey, sides in sorted(groups.items()):
                if "home" in sides and "away" in sides:
                    hi, ai = sides["home"], sides["away"]
                    (data.observations[hi]["price_decimal"],
                     data.observations[ai]["price_decimal"]) = (
                        data.observations[ai]["price_decimal"],
                        data.observations[hi]["price_decimal"])
            targets.append({"event_id": ev["event_id"], "book": swap_book,
                            "board_gap": round(board_gap[ev["event_id"]], 3)})
        _record(data, "side_swaps", targets,
                "smresearch.integrity.check_side_swap_suspected",
                f"one book quoted inverted per event in {n} events "
                "(targets pre-filtered to identifiable board gaps)")

    # --- restamped quotes --------------------------------------------------
    n = min(int(cfg.get("restamped_quotes", 0)), len(data.observations))
    targets = []
    if n and data.observations:
        for obs in rng.sample(data.observations, n):
            captured = datetime.fromisoformat(obs["captured_at_utc"])
            # Provider re-stamps 1..6 h later: the stamp no longer measures age.
            obs["reported_at_utc"] = _iso(captured + timedelta(hours=rng.randint(1, 6)))
            targets.append(obs["event_id"])
        _record(data, "restamped_quotes", targets,
                "smresearch.clock (capture-clock-only rule)",
                "reported_at re-stamped after captured_at; stamp age unmeasurable")
    # Kept for the duplicate guards below: copies must never land on a
    # restamped event (they would satisfy reported > captured and inflate the
    # restamped census).
    restamped_event_ids = set(targets)

    # --- stale snapshots ----------------------------------------------------
    n = min(int(cfg.get("stale_snapshots", 0)), len(final_events))
    targets = []
    if n:
        for ev in rng.sample(final_events, n):
            scheduled = datetime.fromisoformat(ev["scheduled_utc"])
            for obs in data.observations:
                if obs["event_id"] == ev["event_id"]:
                    old = datetime.fromisoformat(obs["captured_at_utc"]) - timedelta(hours=30)
                    obs["captured_at_utc"] = _iso(old)
                    # reported_at moves WITH the capture clock: the stale class
                    # shifts the whole timeline, so reported > captured stays
                    # structurally unique to the restamped class. Shifting only
                    # captured would make every observation of a stale event
                    # satisfy reported > captured, inflating the restamped
                    # census whenever a stale event is also a restamped target.
                    obs["reported_at_utc"] = _iso(
                        datetime.fromisoformat(obs["reported_at_utc"]) - timedelta(hours=30))
                    obs["known_at_utc"] = _iso(old + timedelta(seconds=60))
            targets.append(ev["event_id"])
        _record(data, "stale_snapshots", targets,
                "smresearch.clock.freshness (stale/too_stale buckets)",
                "captures moved 30 h earlier than generated")

    # --- duplicates ----------------------------------------------------------
    # Copies must never land on a restamped event: an exact copy of a
    # restamped observation also satisfies reported_at > captured_at and would
    # inflate the restamped census the capture-clock control pins exactly. A
    # drawn row from a restamped event is re-drawn (deterministic rejection;
    # no rng consumed while no draw hits) until a non-restamped observation is
    # picked. The snapshot pools keep the sample populations byte-identical to
    # the unguarded stream, so committed-seed artifacts are unchanged.
    pool = list(data.observations)
    n_id = min(int(cfg.get("duplicate_identical", 0)), len(pool))
    dup_targets = []
    if n_id and pool:
        for obs in rng.sample(pool, n_id):
            while obs["event_id"] in restamped_event_ids:
                obs = rng.choice(pool)
            copy = dict(obs)
            data.observations.append(copy)
            dup_targets.append(obs["event_id"])
        data.observations.sort(key=lambda o: (o["event_id"], o["book"], o["market"],
                                              o["side"], o["captured_at_utc"], o["revision"]))
        _record(data, "duplicate_identical", dup_targets,
                "smresearch.storage.ingest_table (unchanged_duplicates counter)",
                "exact duplicate rows appended")

    pool_cf = list(data.observations)
    n_cf = min(int(cfg.get("duplicate_conflicting", 0)), len(pool_cf))
    cf_targets = []
    if n_cf and pool_cf:
        for obs in rng.sample(pool_cf, n_cf):
            while obs["event_id"] in restamped_event_ids:
                obs = rng.choice(pool_cf)
            copy = dict(obs)
            copy["price_decimal"] = round(obs["price_decimal"] + 0.25, 2)
            data.observations.append(copy)
            cf_targets.append(obs["event_id"])
        data.observations.sort(key=lambda o: (o["event_id"], o["book"], o["market"],
                                              o["side"], o["captured_at_utc"], o["revision"]))
        _record(data, "duplicate_conflicting", cf_targets,
                "smresearch.storage.ingest_table (DUPLICATE_CONFLICT quarantine)",
                "same natural key, differing price")

    # --- malformed records ----------------------------------------------------
    n_mf = int(cfg.get("malformed_records", 0))
    mf_targets = []
    kinds = ["price_out_of_range", "naive_timestamp", "missing_field"]
    for i in range(n_mf):
        kind = kinds[i % len(kinds)]
        bad: dict = {
            "event_id": f"SYN-EV-MALFORMED-{i:03d}",
            "book": "book-alpha", "market": "moneyline", "side": "home",
            "price_decimal": 1.9,
            "captured_at_utc": "2026-01-01T18:00:00+00:00",
            "reported_at_utc": "2026-01-01T18:00:00+00:00",
            "known_at_utc": "2026-01-01T18:00:05+00:00",
            "source": "src-alpha", "status": "final", "revision": 0,
            "synthetic": True,
        }
        if kind == "price_out_of_range":
            bad["price_decimal"] = 0.5
        elif kind == "naive_timestamp":
            bad["captured_at_utc"] = "2026-01-01T18:00:00"  # naive: ambiguous
            bad["reported_at_utc"] = "2026-01-01T18:00:00"
            bad["known_at_utc"] = "2026-01-01T18:00:05"
        else:
            del bad["book"]
        data.observations.append(bad)
        mf_targets.append(bad["event_id"])
    _record(data, "malformed_records", mf_targets,
            "smresearch.normalize.normalize_price_record (RejectClass taxonomy)",
            "rotating invalid-price / naive-stamp / missing-field records")

    # --- zero-zero games -------------------------------------------------------
    n_zz = min(int(cfg.get("zero_zero_games", 0)), len(data.outcomes))
    zz_targets = []
    if n_zz and data.outcomes:
        for out in rng.sample(data.outcomes, n_zz):
            out["home_score"] = 0
            out["away_score"] = 0
            out["winner"] = "home"  # deliberately inconsistent too
            zz_targets.append(out["event_id"])
        _record(data, "zero_zero_games", zz_targets,
                "smresearch.integrity.check_impossible_scores",
                "0-0 stored as final with a winner (freeze-defect class)")

    # --- winner flips -------------------------------------------------------------
    n_wf = min(int(cfg.get("winner_flips", 0)), len(data.outcomes))
    wf_targets = []
    if n_wf and data.outcomes:
        candidates = [o for o in data.outcomes if o["event_id"] not in set(zz_targets)]
        for out in rng.sample(candidates, min(n_wf, len(candidates))):
            out["winner"] = "away" if out["winner"] == "home" else "home"
            wf_targets.append(out["event_id"])
        _record(data, "winner_flips", wf_targets,
                "smresearch.integrity.check_winner_consistency",
                "stored winner contradicts stored scores")

    # --- future-dated observations (leakage bait) ----------------------------------
    # Realistic leakage trap: *settled* post-event market data encodes the
    # outcome. For each target event we ADD an outcome-informative post-event
    # board (winner side priced short, loser side long) dated 26 h after the
    # event, while KEEPING the original pre-event observations. A naive
    # pipeline that ignores knowability folds this settled data in and looks
    # far better than it is; a point-in-time analysis excludes it (its
    # known_at is after the decision cutoff). This is the classic
    # "used the closing/settled line as if it were available pre-event" error.
    winner_by_event = {o["event_id"]: o["winner"] for o in data.outcomes}
    informative_events = [ev for ev in final_events if ev["event_id"] in winner_by_event]
    n_fd = min(int(cfg.get("future_dated_observations", 0)), len(informative_events))
    fd_targets = []
    if n_fd:
        books = list(seeds["books"])
        markets = list(seeds["markets"])
        snap_spacing_min = int(seeds.get("snapshot_spacing_minutes", 45))
        for ev in rng.sample(informative_events, n_fd):
            winner = winner_by_event[ev["event_id"]]
            actual = datetime.fromisoformat(ev["actual_utc"]) if ev["actual_utc"] \
                else datetime.fromisoformat(ev["scheduled_utc"])
            settled_base = actual + timedelta(hours=26)
            for market in markets:
                for book in books:
                    for side in ("home", "away"):
                        is_winner = (side == winner)
                        for snap_idx in range(int(seeds.get("snapshots_per_book_per_event", 3))):
                            # Hash-seeded jitter keeps per-book prices distinct
                            # but the board is uniformly outcome-informative.
                            jit_seed = hashlib.sha256(
                                f"{seeds['base_seed']}:settled:{ev['event_id']}:"
                                f"{book}:{side}:{snap_idx}".encode()).hexdigest()
                            jitter = (int(jit_seed[:8], 16) / 0xFFFFFFFF - 0.5) * 0.06
                            price = (1.12 if is_winner else 5.00) + jitter
                            price = round(min(max(price, 1.02), 12.0), 2)
                            cap = settled_base + timedelta(minutes=snap_spacing_min * snap_idx)
                            data.observations.append({
                                "event_id": ev["event_id"],
                                "book": book,
                                "market": market,
                                "side": side,
                                "price_decimal": price,
                                "captured_at_utc": _iso(cap),
                                "reported_at_utc": _iso(cap),
                                "known_at_utc": _iso(cap + timedelta(seconds=60)),
                                "source": "settled-post-event",
                                "status": "final",
                                "revision": 0,
                                "synthetic": True,
                            })
            fd_targets.append(ev["event_id"])
        # Robust sort key: malformed bait records may lack some fields.
        data.observations.sort(key=lambda o: (
            str(o.get("event_id", "")), str(o.get("book", "")), str(o.get("market", "")),
            str(o.get("side", "")), str(o.get("captured_at_utc", "")),
            int(o.get("revision", 0) or 0)))
        _record(data, "future_dated_observations", fd_targets,
                "smresearch.clock.as_of_join / is_knowable (future exclusion)",
                "outcome-informative settled board added 26 h post-event "
                "(pre-event observations retained; leakage bait for knowability filters)")

    # --- generator-produced classes (manifest completeness) --------------------------
    outcome_ids = {o["event_id"] for o in data.outcomes}
    record_generator_class(
        data, "missing_outcomes",
        sum(1 for ev in final_events if ev["event_id"] not in outcome_ids),
        "smresearch.clock.outcome_admissible (fail-closed on missing outcome)",
        "events with no outcome row; outcome use must fail closed")
    first_book = seeds["books"][0]
    events_with_first_book = {o["event_id"] for o in data.observations
                              if o.get("book") == first_book}
    record_generator_class(
        data, "coverage_shortfall",
        len({ev["event_id"] for ev in final_events} - events_with_first_book),
        "smresearch.integrity.check_coverage (reported, never zero-filled)",
        "events missing the first roster book's observations")
    record_generator_class(
        data, "schedule_revisions", len(data.schedule_revisions),
        "as-of join on schedule revisions (latest knowable wins)",
        "events whose scheduled time moved; revision rows recorded")
    record_generator_class(
        data, "source_outage", len(data.source_outages),
        "none -- recorded defect-class metadata, not an enforced data gap",
        "source-downtime windows; coverage inside them is not suppressed in this fixture")