"""Deterministic synthetic dataset generator.

Phases (each with its own seeded RNG stream, consumed in sorted order —
the determinism contract):

1. participants  — synthetic teams and players (generic ids, never real names)
2. events        — scheduled/actual event times per season, postponements
3. outcomes      — scores, winners, availability times (some deliberately absent)
4. observations  — multi-book price snapshots, multi-source attribution,
                   publication delays, known-at times
5. revisions     — schedule revisions and observation restatements
6. artifacts     — the injectable defect catalog (see ``artifacts.py``);
                   every injection is recorded in the artifact manifest with
                   the detector that must catch it

The ``planted_edge`` seed option biases one book's prices toward favorites
(sensitivity control); default OFF, so the baseline dataset is a true null
and any "edge" a study reports on it is a false positive by construction.
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

UTC = timezone.utc
SEEDS_PATH = Path(__file__).resolve().parent / "seeds.json"

#: Phase stream indices (stable; adding a phase must not renumber earlier ones).
_PHASE = {"participants": 1, "events": 2, "outcomes": 3, "observations": 4,
          "revisions": 5, "artifacts": 6}


@dataclass
class Dataset:
    """All synthetic tables plus the artifact manifest.

    Every table row carries ``synthetic: True``. Timestamps are ISO-8601 UTC
    strings everywhere (no datetime objects leak into the tables).
    """

    seeds: dict
    participants: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    outcomes: list[dict] = field(default_factory=list)
    observations: list[dict] = field(default_factory=list)
    schedule_revisions: list[dict] = field(default_factory=list)
    source_outages: list[dict] = field(default_factory=list)
    artifact_manifest: list[dict] = field(default_factory=list)

    def to_json(self) -> str:
        """Deterministic serialization: sorted keys, fixed separators."""
        payload = {
            "seeds": self.seeds,
            "participants": self.participants,
            "events": self.events,
            "outcomes": self.outcomes,
            "observations": self.observations,
            "schedule_revisions": self.schedule_revisions,
            "source_outages": self.source_outages,
            "artifact_manifest": self.artifact_manifest,
        }
        return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

    def summary(self) -> dict:
        return {
            "participants": len(self.participants),
            "events": len(self.events),
            "outcomes": len(self.outcomes),
            "observations": len(self.observations),
            "schedule_revisions": len(self.schedule_revisions),
            "source_outages": len(self.source_outages),
            "artifacts_injected": len(self.artifact_manifest),
        }


def load_seeds(path: str | Path | None = None) -> dict:
    """Load the committed seed configuration."""
    with open(path or SEEDS_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _rng(seeds: dict, phase: str) -> random.Random:
    return random.Random(int(seeds["base_seed"]) + _PHASE[phase])


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


# --------------------------------------------------------------------------
# Phase 1: participants
# --------------------------------------------------------------------------

def _generate_participants(seeds: dict) -> tuple[list[dict], dict[str, float]]:
    rng = _rng(seeds, "participants")
    participants: list[dict] = []
    strengths: dict[str, float] = {}
    for i in range(1, int(seeds["teams_per_season"]) + 1):
        team_id = f"SYN-TEAM-{i:02d}"
        strengths[team_id] = 0.35 + rng.random() * 0.30  # win-probability skill band
        participants.append({
            "participant_id": team_id, "kind": "team", "name": team_id,
            "synthetic": True,
        })
    for i in range(1, int(seeds["teams_per_season"]) + 1):
        team_id = f"SYN-TEAM-{i:02d}"
        for j in range(1, int(seeds["players_per_team"]) + 1):
            pid = f"SYN-PLAYER-{i:02d}-{j:02d}"
            participants.append({
                "participant_id": pid, "kind": "player", "name": pid,
                "team": team_id, "synthetic": True,
            })
    participants.sort(key=lambda p: p["participant_id"])
    return participants, strengths


# --------------------------------------------------------------------------
# Phase 2: events
# --------------------------------------------------------------------------

def _generate_events(seeds: dict, strengths: dict[str, float]) -> list[dict]:
    rng = _rng(seeds, "events")
    epoch = datetime.fromisoformat(seeds["epoch_utc"])
    teams = [f"SYN-TEAM-{i:02d}" for i in range(1, int(seeds["teams_per_season"]) + 1)]
    events: list[dict] = []
    for s_idx, season in enumerate(seeds["seasons"]):
        season_start = epoch + timedelta(days=int(seeds["season_spacing_days"]) * s_idx)
        for e_idx in range(1, int(seeds["events_per_season"]) + 1):
            event_id = f"SYN-EV-{s_idx + 1:02d}-{e_idx:03d}"
            scheduled = season_start + timedelta(hours=int(seeds["event_spacing_hours"]) * (e_idx - 1))
            # Deterministic pairing: round-robin-ish offset over the team list.
            home = teams[(e_idx - 1 + s_idx) % len(teams)]
            away = teams[(e_idx - 1 + s_idx * 3 + 5) % len(teams)]
            if home == away:  # keep pairings valid
                away = teams[(teams.index(home) + 1 + s_idx) % len(teams)]
            postponed = rng.random() < float(seeds.get("postponement_rate", 0.0))
            jitter_min = rng.random() * float(seeds["actual_start_jitter_minutes_max"])
            actual = None if postponed else scheduled + timedelta(minutes=jitter_min)
            events.append({
                "event_id": event_id,
                "league": seeds["league"],
                "season": season,
                "home_team": home,
                "away_team": away,
                "scheduled_utc": _iso(scheduled),
                "actual_utc": _iso(actual) if actual else None,
                "status": "postponed" if postponed else "final",
                "synthetic": True,
                "_strength_home": strengths[home],
                "_strength_away": strengths[away],
            })
    events.sort(key=lambda e: e["event_id"])
    return events


# --------------------------------------------------------------------------
# Phase 3: outcomes
# --------------------------------------------------------------------------

def _generate_outcomes(seeds: dict, events: list[dict],
                       missing_indices: set[int]) -> list[dict]:
    """Strength-driven outcomes.

    The winner is drawn from the same strength + home-advantage model the
    price generator uses (so prices carry real information and the
    planted-edge sensitivity control has something to detect), and scores
    are constructed to agree with the drawn winner (no ties by convention;
    margin >= 1 point). Deterministic: one rng draw per event in sorted
    event order.
    """
    rng = _rng(seeds, "outcomes")
    outcomes: list[dict] = []
    lo, hi = int(seeds["score_min"]), int(seeds["score_max"])
    for idx, ev in enumerate(events):
        if ev["status"] == "postponed" or idx in missing_indices:
            continue
        actual = datetime.fromisoformat(ev["actual_utc"])
        delay_h = float(seeds["outcome_delay_hours_min"]) + \
            rng.random() * (float(seeds["outcome_delay_hours_max"]) - float(seeds["outcome_delay_hours_min"]))
        available = actual + timedelta(hours=delay_h)

        p_home = 0.5 + (ev["_strength_home"] - ev["_strength_away"]) / 2.0 \
            + float(seeds["home_advantage"])
        p_home = min(max(p_home, 0.05), 0.95)
        home_wins = rng.random() < p_home

        margin = rng.randint(1, 15)
        loser_score = rng.randint(lo, max(lo, hi - margin))
        winner_score = min(loser_score + margin, hi)
        if winner_score <= loser_score:  # pathological clamp guard
            loser_score = winner_score - 1
        home_score = winner_score if home_wins else loser_score
        away_score = loser_score if home_wins else winner_score
        winner = "home" if home_wins else "away"

        outcomes.append({
            "event_id": ev["event_id"],
            "winner": winner,
            "home_score": home_score,
            "away_score": away_score,
            "available_at_utc": _iso(available),
            "synthetic": True,
        })
    outcomes.sort(key=lambda o: o["event_id"])
    return outcomes


# --------------------------------------------------------------------------
# Phase 4: observations
# --------------------------------------------------------------------------

def _book_price(seeds: dict, ev: dict, book: str,
                side: str, snapshot_idx: int) -> float:
    """One deterministic price for (event, book, side, snapshot).

    Model: true home win probability from team strengths + home advantage;
    prices target the configured overround via an equal vig split across sides
    (each side's implied = p_side + overround/2, so the pair sums to
    1 + overround *before* jitter). A per-side hash jitter (±0.025 implied)
    then adds cross-book / cross-snapshot dispersion, so a realized home+away
    implied pair varies around 1 + overround by up to ±0.05 rather than landing
    on it exactly. All seeded; no wall-clock, no rng-stream dependence.
    """
    p_home_true = 0.5 + (ev["_strength_home"] - ev["_strength_away"]) / 2.0 \
        + float(seeds["home_advantage"])
    p_home_true = min(max(p_home_true, 0.05), 0.95)
    p = p_home_true if side == "home" else 1.0 - p_home_true

    planted = seeds.get("planted_edge", {})
    if planted.get("enabled") and book == planted.get("book"):
        # Sensitivity control: systematically favor the favorite side.
        bias = float(planted.get("favorite_bias", 0.0))
        is_favorite = p > 0.5
        if is_favorite:
            p = min(p + bias, 0.97)

    overround = float(seeds["target_overround"])
    # Equal vig split: implied_side = p_side + overround/2, so the pair sums to
    # 1 + overround BEFORE the per-side jitter below. (An earlier drift term
    # scaled p but kept the constant vig, collapsing the overround on later
    # snapshots and inflating payout — removed.) The per-side jitter (±0.025
    # implied each) provides cross-book / cross-snapshot dispersion, so a
    # realized home+away implied pair varies around 1 + overround by ±0.05.
    implied = p + overround / 2.0

    # Deterministic per-book jitter (hash-seeded, NOT from the phase rng):
    # books disagree slightly, exactly as real boards do. Same inputs always
    # produce the same price, independent of iteration order.
    book_seed = hashlib.sha256(
        f"{seeds['base_seed']}:book:{book}:{ev['event_id']}:{side}:{snapshot_idx}".encode()
    ).hexdigest()
    jitter = (int(book_seed[:8], 16) / 0xFFFFFFFF - 0.5) * 0.05  # ±0.025 implied
    implied = min(max(implied + jitter, 0.05), 0.95)

    price = 1.0 / implied
    price = min(max(price, float(seeds["price_min"])), float(seeds["price_max"]))
    return round(price, 2)


def _generate_observations(seeds: dict, events: list[dict],
                           drop_book_events: set[tuple[str, str]]) -> list[dict]:
    rng = _rng(seeds, "observations")
    observations: list[dict] = []
    books = list(seeds["books"])
    sources = list(seeds["sources"])
    delays = seeds["source_delay_seconds"]
    jitter_max = float(seeds["publication_jitter_seconds_max"])
    snap_spacing = timedelta(minutes=int(seeds["snapshot_spacing_minutes"]))

    for ev in events:
        if ev["status"] == "postponed":
            continue
        scheduled = datetime.fromisoformat(ev["scheduled_utc"])
        for book in books:
            if (ev["event_id"], book) in drop_book_events:
                continue  # deliberate coverage shortfall (reported, never filled)
            for market in seeds["markets"]:
                source = sources[rng.randrange(len(sources))]
                delay_s = int(delays.get(source, 0))
                for side in seeds["sides"]:
                    for snap_idx in range(int(seeds["snapshots_per_book_per_event"])):
                        captured = scheduled - snap_spacing * (
                            int(seeds["snapshots_per_book_per_event"]) - snap_idx
                        )
                        price = _book_price(seeds, ev, book, side, snap_idx)
                        jitter = rng.random() * jitter_max
                        known = captured + timedelta(seconds=delay_s + jitter)
                        observations.append({
                            "event_id": ev["event_id"],
                            "book": book,
                            "market": market,
                            "side": side,
                            "price_decimal": price,
                            "captured_at_utc": _iso(captured),
                            "reported_at_utc": _iso(captured),  # provider stamp = capture here by default
                            "known_at_utc": _iso(known),
                            "source": source,
                            "status": "final",
                            "revision": 0,
                            "synthetic": True,
                        })
    observations.sort(key=lambda o: (o["event_id"], o["book"], o["market"],
                                     o["side"], o["captured_at_utc"]))
    return observations


# --------------------------------------------------------------------------
# Phase 5: revisions (schedule changes + observation restatements)
# --------------------------------------------------------------------------

def _generate_revisions(seeds: dict, events: list[dict],
                        observations: list[dict], count: int) -> tuple[list[dict], list[dict]]:
    rng = _rng(seeds, "revisions")
    schedule_revisions: list[dict] = []
    restatements: list[dict] = []

    # Schedule revisions: a few events move their scheduled time.
    movable = [ev for ev in events if ev["status"] != "postponed"]
    for ev in rng.sample(movable, min(count, len(movable))):
        shift_h = rng.choice([-3, -2, 2, 3])
        old_scheduled = ev["scheduled_utc"]
        new_scheduled = _iso(datetime.fromisoformat(old_scheduled) + timedelta(hours=shift_h))
        schedule_revisions.append({
            "league": seeds["league"],
            "event_id": ev["event_id"],
            "season": ev["season"],
            "scheduled_utc": new_scheduled,
            "revision": 1,
            "source": "src-alpha",
            "captured_at_utc": _iso(datetime.fromisoformat(old_scheduled) + timedelta(hours=1)),
            "synthetic": True,
        })

    # Observation restatements: a corrected price for an existing observation.
    if observations:
        for obs in rng.sample(observations, min(count, len(observations))):
            corrected = dict(obs)
            corrected["price_decimal"] = round(
                min(max(obs["price_decimal"] + rng.choice([-0.05, 0.05]),
                          float(seeds["price_min"])), float(seeds["price_max"])), 2)
            corrected["revision"] = 1
            corrected["status"] = "final"
            restatements.append(corrected)
    schedule_revisions.sort(key=lambda r: (r["event_id"], r["revision"]))
    restatements.sort(key=lambda r: (r["event_id"], r["book"], r["side"], r["revision"]))
    return schedule_revisions, restatements


# --------------------------------------------------------------------------
# Phase 6: artifact injection (the defect catalog)
# --------------------------------------------------------------------------

def _apply_artifacts(seeds: dict, data: Dataset) -> None:
    """Inject the configured defect classes; record every injection.

    Each manifest entry names the artifact class, its targets, and the
    detector that must catch it — the negative-control contract used by
    ``tests/test_artifacts.py``.
    """
    from fixtures.artifacts import inject_all
    inject_all(seeds, data)


# --------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------

def generate_dataset(seeds: dict | None = None) -> Dataset:
    """Generate the full synthetic dataset deterministically."""
    seeds = seeds if seeds is not None else load_seeds()
    cfg = copy.deepcopy(seeds)  # isolate nested config from the caller's seeds

    participants, strengths = _generate_participants(cfg)
    events = _generate_events(cfg, strengths)

    art_cfg = cfg.get("artifacts", {})
    rng = _rng(cfg, "outcomes")
    # Deterministically choose which events lack outcomes (missing-outcome
    # artifact). The sample is drawn ONCE (hoisted out of the comprehension:
    # re-evaluating it per iteration would consume the rng stream repeatedly).
    final_events = [ev for ev in events if ev["status"] != "postponed"]
    n_missing = min(int(art_cfg.get("missing_outcomes", 0)), len(final_events))
    missing_ids = {e["event_id"] for e in
                   (rng.sample(final_events, n_missing) if n_missing else [])}
    missing_idx = {i for i, ev in enumerate(events)
                   if ev["status"] != "postponed" and ev["event_id"] in missing_ids}

    outcomes = _generate_outcomes(cfg, events, missing_idx)

    # Coverage-shortfall targets decided here (before observation generation).
    rng2 = _rng(cfg, "observations")
    drop_book_events: set[tuple[str, str]] = set()
    n_drop = min(int(art_cfg.get("missing_books_events", 0)), len(final_events))
    for ev in rng2.sample(final_events, n_drop):
        drop_book_events.add((ev["event_id"], cfg["books"][0]))

    observations = _generate_observations(cfg, events, drop_book_events)

    schedule_revisions, restatements = _generate_revisions(
        cfg, events, observations, int(art_cfg.get("revisions", 0)))

    data = Dataset(
        seeds=cfg,
        participants=participants,
        events=events,
        outcomes=outcomes,
        observations=observations,
        schedule_revisions=schedule_revisions,
    )
    # Restatements are separate revision rows, not replacements: the ingest
    # layer keys on (event, book, market, side, captured) + revision.
    data.observations.extend(_with_revision_key(restatements))
    data.observations.sort(key=lambda o: (o["event_id"], o["book"], o["market"],
                                          o["side"], o["captured_at_utc"], o["revision"]))

    # Strip internal strength fields before serialization.
    for ev in data.events:
        ev.pop("_strength_home", None)
        ev.pop("_strength_away", None)

    # Source outages: recorded source-downtime windows illustrating the
    # source-outage defect class. This fixture does NOT suppress coverage
    # inside the windows (observations from the source may fall within
    # them), so no zero-coverage claim is made -- the window is recorded
    # metadata, not an asserted data gap. Generated BEFORE artifact
    # injection so the manifest can summarize every defect class.
    rng3 = _rng(cfg, "artifacts")
    outages: list[dict] = []
    n_outage = min(int(art_cfg.get("outage_windows", 0)), len(cfg["sources"]))
    for source in rng3.sample(list(cfg["sources"]), n_outage):
        start = datetime.fromisoformat(cfg["epoch_utc"]) + timedelta(days=rng3.randint(10, 200))
        outages.append({
            "source": source,
            "window_start_utc": _iso(start),
            "window_end_utc": _iso(start + timedelta(hours=rng3.randint(6, 48))),
            "coverage_suppressed": False,
            "synthetic": True,
        })
    data.source_outages = sorted(outages, key=lambda o: (o["source"], o["window_start_utc"]))

    _apply_artifacts(cfg, data)

    # Final deterministic ordering of every table.
    data.participants.sort(key=lambda p: p["participant_id"])
    data.events.sort(key=lambda e: e["event_id"])
    data.outcomes.sort(key=lambda o: o["event_id"])
    return data


def _with_revision_key(restatements: list[dict]) -> list[dict]:
    """Make restatement rows ingestible alongside their original observations.

    The observations natural key is (event, book, market, side,
    captured_at_utc); a restatement restates the *same* observation, so it
    shares that key. To keep both rows in one idempotent table, the revision
    row's captured/known timestamps are shifted +1 s (key uniqueness) while
    the ``revision`` column preserves the relationship. Research-layer
    as-of logic selects the highest revision knowable at the decision
    cutoff (see pipelines/replay.py); the shift is deterministic and
    documented, never a silent rewrite of history.

    Freshness caveat: ``captured_at_utc`` is the only admissible freshness
    clock (the smresearch.clock capture-clock rule), so a restatement
    row's age is measured against its +1 s-shifted capture stamp. That
    shift is an artifact of keeping the natural key unique, not a real
    re-capture; interpret restatement freshness accordingly.
    """
    out = []
    for r in restatements:
        row = dict(r)
        # Distinct captured timestamp for the revision row keeps the natural
        # key unique while preserving the observation identity via event/book/
        # market/side + revision column.
        base = datetime.fromisoformat(row["captured_at_utc"])
        row["captured_at_utc"] = _iso(base + timedelta(seconds=1))
        row["known_at_utc"] = _iso(datetime.fromisoformat(row["known_at_utc"]) + timedelta(seconds=1))
        out.append(row)
    return out