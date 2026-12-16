"""Cross-provider event identity reconciliation: the unique-or-reject ladder.

When two sources describe the same real-world event with different
identifiers, a mapping must be established before any join. The reference
implementation uses a strict ladder:

1. **Exact identifier match** — accepted only when unique on both sides.
2. **Attribute match** (participants + scheduled-time bucket via ``attr_key``) —
   accepted only when it yields exactly one candidate on each side; ties are
   *rejected*, never broken by a heuristic preference.
3. **Reject** — unresolved/ambiguous pairs are recorded with their class and
   excluded from joins. The rejection taxonomy is preserved so recovery
   patches can be evaluated against it (the original program's ±20-minute
   unique-identity patch is the pattern this ladder generalizes).

Invariants:
- A mapping is accepted only if it is 1:1 on both sides (collision
  suppression counts and reports duplicates rather than silently merging).
- Rejections are never re-attempted implicitly; a patch must be explicit,
  tested, and its recovered-row count reported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

from smresearch.errors import RejectClass


@dataclass(frozen=True)
class IdentityCandidate:
    """One candidate mapping between two event spaces."""

    left_id: str
    right_id: str
    method: str  # "exact" | "attribute"
    score: float = 1.0  # attribute methods may carry a similarity score


@dataclass
class ReconciliationReport:
    """Outcome of a full reconciliation pass; counts are per-class."""

    accepted: list[IdentityCandidate] = field(default_factory=list)
    rejected_ambiguous: list[IdentityCandidate] = field(default_factory=list)
    rejected_unresolved: list[str] = field(default_factory=list)
    collisions_suppressed: int = 0
    left_total: int = 0
    right_total: int = 0
    #: Right-space event ids known at reconcile time; lets apply_mapping_patch
    #: verify a patch references a real right id, not merely an unclaimed one.
    right_ids: set[str] = field(default_factory=set)

    def as_dict(self) -> dict:
        return {
            "accepted": len(self.accepted),
            "rejected_ambiguous": len(self.rejected_ambiguous),
            "rejected_unresolved": len(self.rejected_unresolved),
            "collisions_suppressed": self.collisions_suppressed,
            "left_total": self.left_total,
            "right_total": self.right_total,
            "accepted_pairs": [[c.left_id, c.right_id, c.method] for c in self.accepted],
        }


def _unique_or_reject(candidates: Sequence[IdentityCandidate]) -> tuple[IdentityCandidate | None, bool]:
    """Return (candidate, ambiguous). None+False = no candidate; ambiguous=True
    means multiple distinct candidates tied at the best score."""
    if not candidates:
        return None, False
    best_score = max(c.score for c in candidates)
    best = [c for c in candidates if c.score == best_score]
    distinct_right = {c.right_id for c in best}
    if len(distinct_right) > 1:
        return None, True
    return best[0], False


def reconcile(left_events: Iterable[dict], right_events: Iterable[dict], *,
              attr_key: str = "match_key") -> ReconciliationReport:
    """Run the unique-or-reject ladder over two event spaces.

    Each event dict must carry ``id`` and the attribute key ``attr_key``
    (a string derived from participants + scheduled time bucket, or an exact
    shared identifier). Exact-ID matches (identical ``id`` values present on
    both sides) take precedence; remaining events are matched on ``attr_key``
    with a uniqueness requirement.

    Left events with no right-side candidate are reported unresolved;
    attr_key ties are reported ambiguous. Right events never mapped are
    counted via totals. Duplicate mappings (a right id claimed twice) are
    suppressed as collisions.
    """
    left = list(left_events)
    right = list(right_events)
    report = ReconciliationReport(left_total=len(left), right_total=len(right))

    right_by_id = {str(e["id"]): e for e in right if "id" in e}
    report.right_ids = set(right_by_id)
    right_by_attr: dict[str, list[dict]] = {}
    for e in right:
        if attr_key in e and e[attr_key] is not None:
            right_by_attr.setdefault(str(e[attr_key]), []).append(e)

    claimed_right: set[str] = set()

    for lev in left:
        lid = str(lev.get("id"))
        # Ladder rung 1: exact identifier match, unique on both sides.
        if lid in right_by_id and lid not in claimed_right:
            report.accepted.append(IdentityCandidate(lid, lid, "exact"))
            claimed_right.add(lid)
            continue
        # Ladder rung 2: attribute match, unique-or-reject.
        attr = lev.get(attr_key)
        candidates = [
            IdentityCandidate(lid, str(re_["id"]), "attribute")
            for re_ in right_by_attr.get(str(attr), [])
            if str(re_["id"]) not in claimed_right
        ]
        cand, ambiguous = _unique_or_reject(candidates)
        if ambiguous:
            report.rejected_ambiguous.append(cand if cand else candidates[0])
            continue
        if cand is None:
            report.rejected_unresolved.append(lid)
            continue
        # No collision re-check needed here: candidates were already filtered
        # to exclude claimed right ids above, so cand.right_id is unclaimed by
        # construction. Collision suppression is exercised on the patch path.
        report.accepted.append(cand)
        claimed_right.add(cand.right_id)

    # Right-side events that no left event mapped to are implicitly unresolved
    # on the right; expose the count through totals vs accepted.
    return report


def apply_mapping_patch(report: ReconciliationReport, patch: dict[str, str]) -> tuple[ReconciliationReport, list[str]]:
    """Apply an explicit recovery patch: {left_id: right_id} for previously
    unresolved left events.

    The patch is applied only to ids that appear in ``rejected_unresolved``,
    and only when the right id exists and is unclaimed. Returns the updated
    report and the list of recovered left ids. Patched mappings are labeled
    ``"patch"`` so their provenance is never confused with ladder matches.
    """
    unresolved = set(report.rejected_unresolved)
    claimed = {c.right_id for c in report.accepted}
    right_ids = set()
    recovered: list[str] = []
    new_unresolved: list[str] = []
    for lid, rid in sorted(patch.items()):
        if lid not in unresolved:
            new_unresolved.append(lid)
            continue
        if report.right_ids and rid not in report.right_ids:
            # The patch references a right id absent from the right space;
            # refuse it rather than silently mapping to an unknown id.
            new_unresolved.append(lid)
            continue
        if rid in claimed:
            report.collisions_suppressed += 1
            new_unresolved.append(lid)
            continue
        report.accepted.append(IdentityCandidate(lid, rid, "patch"))
        claimed.add(rid)
        right_ids.add(rid)
        recovered.append(lid)
    report.rejected_unresolved = sorted(unresolved - set(recovered) - set(new_unresolved))
    return report, recovered