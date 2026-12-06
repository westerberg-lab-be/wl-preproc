"""Matching a re-derivation to what is stored (pure; no database, no I/O).

A reopen re-derives a session's montages and groups.  What the derivation does not change keeps its id; what it
changes is new, under an id above every id the session ever used; what it no longer produces is retired.  Ids are
never reused (spec section 5, D8).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from wl_xpreproc.montage.derive import DerivedMontage
from wl_xpreproc.montage.groups import DerivedGroup


@dataclass(frozen=True)
class Rematch:
    montages: tuple[DerivedMontage, ...]  # the new current set, final ids, in time order
    groups: tuple[DerivedGroup, ...]  # final ids, montage_ids mapped, by id
    new_montages: tuple[int, ...]
    new_groups: tuple[int, ...]
    retired_montages: tuple[int, ...]
    retired_groups: tuple[int, ...]


def _montage_key(m: DerivedMontage) -> tuple:
    return (
        m.start_s,
        m.end_s,
        m.run_numbers,
        tuple(sorted(
            (p.serial, p.insertion_number, p.electrode_config_hash, tuple(sorted(p.sortable_runs)))
            for p in m.probes
        )),
    )


def _group_key(g: DerivedGroup, montage_ids: tuple[int, ...]) -> tuple:
    return (g.serial, g.insertion_number, tuple(sorted(montage_ids)), g.electrodes, tuple(sorted(g.sortable_runs)))


def rematch(
    derived: Sequence[DerivedMontage],
    derived_groups: Sequence[DerivedGroup],
    current: Sequence[DerivedMontage],
    current_groups: Sequence[DerivedGroup],
    max_montage_id: int,
    max_group_id: int,
) -> Rematch:
    stored = {_montage_key(m): m for m in current}
    montages: list[DerivedMontage] = []
    id_map: dict[int, int] = {}  # derived montage_id -> final id
    kept: set[int] = set()
    new_montages: list[int] = []
    next_id = max_montage_id
    for d in derived:
        match = stored.get(_montage_key(d))
        if match is not None and match.montage_id not in kept:
            kept.add(match.montage_id)
            montages.append(match)
            id_map[d.montage_id] = match.montage_id
        else:
            next_id += 1
            montages.append(replace(d, montage_id=next_id))
            id_map[d.montage_id] = next_id
            new_montages.append(next_id)
    retired_montages = tuple(sorted(m.montage_id for m in current if m.montage_id not in kept))

    stored_groups = {_group_key(g, g.montage_ids): g for g in current_groups}
    groups: list[DerivedGroup] = []
    kept_groups: set[int] = set()
    new_groups: list[int] = []
    next_gid = max_group_id
    for g in derived_groups:
        mapped = tuple(id_map[i] for i in g.montage_ids)
        match = stored_groups.get(_group_key(g, mapped))
        if match is not None and match.group_id not in kept_groups:
            kept_groups.add(match.group_id)
            groups.append(match)
        else:
            next_gid += 1
            groups.append(replace(g, group_id=next_gid, montage_ids=mapped))
            new_groups.append(next_gid)
    retired_groups = tuple(sorted(g.group_id for g in current_groups if g.group_id not in kept_groups))
    groups.sort(key=lambda g: g.group_id)

    return Rematch(
        montages=tuple(montages),
        groups=tuple(groups),
        new_montages=tuple(new_montages),
        new_groups=tuple(new_groups),
        retired_montages=retired_montages,
        retired_groups=retired_groups,
    )
