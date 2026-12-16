"""Identity reconciliation tests: unique-or-reject ladder + collisions."""

from __future__ import annotations

from datetime import timedelta

from smresearch import identity


def _L(i, k): return {"id": f"L{i}", "k": k}
def _R(i, k): return {"id": f"R{i}", "k": k}


def test_exact_match_precedence():
    left = [_L(1, "x"), _L(2, "y")]
    right = [_R(1, "x"), _R(2, "y")]
    # exact id match requires same id on both sides; here ids differ (L vs R),
    # so matching is by attribute key.
    rep = identity.reconcile(left, right, attr_key="k")
    # L1/k=x matches R1/k=x; L2/k=y matches R2/k=y (attribute, unique)
    assert rep.as_dict()["accepted"] == 2


def test_exact_id_match():
    left = [{"id": "SAME", "k": "x"}]
    right = [{"id": "SAME", "k": "x"}]
    rep = identity.reconcile(left, right, attr_key="k")
    assert rep.accepted[0].method == "exact"
    assert rep.accepted[0].left_id == "SAME"


def test_ambiguous_rejected():
    left = [_L(1, "dup")]
    right = [_R(1, "dup"), _R(2, "dup")]  # two candidates for one key
    rep = identity.reconcile(left, right, attr_key="k")
    assert rep.as_dict()["rejected_ambiguous"] == 1
    assert rep.as_dict()["accepted"] == 0


def test_unresolved_recorded():
    left = [_L(1, "solo"), _L(2, "orphan")]
    right = [_R(1, "solo")]
    rep = identity.reconcile(left, right, attr_key="k")
    assert rep.as_dict()["accepted"] == 1
    assert rep.rejected_unresolved == ["L2"]


def test_second_left_unresolved_when_only_one_right():
    # Two left events share an attribute key; only one right candidate exists.
    # The first claims it; the second is unresolved (unique-or-reject), not a
    # silent merge. Collision suppression is exercised via the patch path.
    left = [_L(1, "same"), _L(2, "same")]
    right = [_R(1, "same")]
    rep = identity.reconcile(left, right, attr_key="k")
    assert rep.as_dict()["accepted"] == 1
    assert rep.rejected_unresolved == ["L2"]


def test_apply_mapping_patch_recovers_unresolved():
    left = [_L(1, "a"), _L(2, "b")]
    right = [_R(1, "a"), _R(9, "zzz")]
    rep = identity.reconcile(left, right, attr_key="k")
    assert rep.rejected_unresolved == ["L2"]
    rep2, recovered = identity.apply_mapping_patch(rep, {"L2": "R9"})
    assert recovered == ["L2"]
    assert any(c.method == "patch" and c.left_id == "L2" for c in rep2.accepted)


def test_patch_refuses_non_unresolved():
    left = [_L(1, "a")]
    right = [_R(1, "a")]
    rep = identity.reconcile(left, right, attr_key="k")
    # L1 was resolved (exact/attribute); patching it must be refused.
    rep2, recovered = identity.apply_mapping_patch(rep, {"L1": "R1"})
    assert recovered == []


def test_patch_collision_counted():
    left = [_L(1, "a"), _L(2, "b")]
    right = [_R(1, "a")]
    rep = identity.reconcile(left, right, attr_key="k")
    # L2 unresolved; patch it to R1 which is already claimed by L1 -> collision.
    rep2, recovered = identity.apply_mapping_patch(rep, {"L2": "R1"})
    assert recovered == []
    assert rep2.collisions_suppressed >= 1