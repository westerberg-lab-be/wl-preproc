from dataclasses import replace

from wl_xpreproc.montage.derive import DerivedMontage as M, DerivedProbe as P
from wl_xpreproc.montage.groups import DerivedGroup
from wl_xpreproc.montage.rematch import Rematch, rematch

M1 = M(1, 0.0, 400.0, (1,), (P("S1", 1, "A", (1,)), P("S2", 2, "B", (1,))))
M2 = M(2, 400.0, 800.0, (2, 3), (P("S1", 1, "A", (2, 3)), P("S2", 3, "B", (2, 3))))
G1 = DerivedGroup(1, "S1", 1, (1, 2), (0, 1, 2, 3), (), (1, 2, 3))
G1_DERIVED = replace(G1, member_hashes=("A", "A"))


def _m2_s2_at_4(mid=2):
    return M(mid, 400.0, 800.0, (2, 3), (P("S1", 1, "A", (2, 3)), P("S2", 4, "B", (2, 3))))


def test_an_unchanged_derivation_keeps_every_id():
    r = rematch((M1, M2), (G1_DERIVED,), (M1, M2), (G1,), 2, 1)
    assert r == Rematch((M1, M2), (G1,), (), (), (), ())
    assert r.montages[0] is M1 and r.groups[0] is G1


def test_a_changed_montage_gets_one_above_the_highest_ever():
    r = rematch((M1, _m2_s2_at_4()), (G1_DERIVED,), (M1, M2), (G1,), 5, 1)
    assert r.montages == (M1, _m2_s2_at_4(6))
    assert r.new_montages == (6,) and r.retired_montages == (2,)
    assert r.groups == (DerivedGroup(2, "S1", 1, (1, 6), (0, 1, 2, 3), ("A", "A"), (1, 2, 3)),)
    assert r.new_groups == (2,) and r.retired_groups == (1,)


def test_a_montage_the_derivation_lacks_is_retired():
    d = M(1, 0.0, 800.0, (1, 2, 3), (P("S1", 1, "A", (1, 2, 3)), P("S2", 2, "B", (1, 2, 3))))
    r = rematch((d,), (), (M1, M2), (G1,), 2, 1)
    assert r.montages == (replace(d, montage_id=3),)
    assert r.retired_montages == (1, 2)
    assert r.retired_groups == (1,)
    assert r.groups == ()


def test_a_group_is_matched_after_its_montages():
    m1 = M(1, 0.0, 400.0, (1,), (P("S1", 1, "A", (1,)), P("S2", 2, "B", (1,))))
    m2 = M(2, 400.0, 800.0, (2, 3), (P("S1", 1, "A", (2, 3)), P("S2", 2, "B", (2, 3))))
    m3 = M(3, 800.0, 900.0, (4,), (P("S1", 5, "A", (4,)), P("S2", 2, "B", (4,))))
    g2 = DerivedGroup(2, "S2", 2, (1, 2, 3), None, (), (1, 2, 3, 4))
    d3 = M(3, 800.0, 900.0, (4,), (P("S1", 5, "A", (4,)), P("S2", 3, "B", (4,))))
    dg1 = DerivedGroup(1, "S1", 1, (1, 2), (0, 1, 2, 3), ("A", "A"), (1, 2, 3))
    dg2 = DerivedGroup(2, "S2", 2, (1, 2), None, (), (1, 2, 3))
    r = rematch((m1, m2, d3), (dg1, dg2), (m1, m2, m3), (G1, g2), 3, 2)
    assert [m.montage_id for m in r.montages] == [1, 2, 4]
    assert r.new_montages == (4,) and r.retired_montages == (3,)
    assert r.groups[0] is G1
    assert r.groups[1] == replace(dg2, group_id=3)
    assert r.new_groups == (3,) and r.retired_groups == (2,)


def test_ids_are_never_reused_across_two_reopens():
    first = rematch((M1, _m2_s2_at_4()), (G1_DERIVED,), (M1, M2), (G1,), 2, 1)
    assert first.new_montages == (3,) and first.retired_montages == (2,)
    assert first.new_groups == (2,) and first.retired_groups == (1,)
    second = rematch((M1, M2), (G1_DERIVED,), first.montages, first.groups, 3, 2)
    assert second.new_montages == (4,) and second.retired_montages == (3,)
    assert second.new_groups == (3,) and second.retired_groups == (2,)
    assert [m.montage_id for m in second.montages] == [1, 4]


def test_new_ids_follow_time_order():
    a = M(1, 0.0, 400.0, (1,), (P("S1", 1, "A", (1,)),))
    b = M(2, 400.0, 800.0, (2,), (P("S1", 1, "A", (2,)),))
    a2 = M(1, 0.0, 400.0, (1,), (P("S1", 2, "A", (1,)),))
    b2 = M(2, 400.0, 800.0, (2,), (P("S1", 2, "A", (2,)),))
    r = rematch((a2, b2), (), (a, b), (), 7, 0)
    assert [(m.montage_id, m.start_s) for m in r.montages] == [(8, 0.0), (9, 400.0)]
    assert r.new_montages == (8, 9)
