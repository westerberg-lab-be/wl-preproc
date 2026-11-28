"""A session's montages and shared groups as stored in `core` (plan decision D9): the one copy the listing, the
request checks and the NWB build read (spec section 5's "one definition"), never re-derived.

`StoredMontages` is what `stage.to_stored` builds from a derivation and what `read_stored` reads back, in one shape,
so the stage compares the two and rewrites a session only when they differ. `derived_at` is written, never compared.

**The derivation's row is the session's lock.** `write()` rewrites a session's montages, and `responder/jobs.py::
accept` writes an activation that freezes them (plan decision D8); each takes the session's `MontageDerivation` row
`FOR UPDATE` (`lock_derivation`) in its own transaction before anything else, so the two never interleave. `write()`
then looks again for an accepted request and writes nothing when one has been, and `accept()` checks that the
derivation it read is still the one stored (`derivation_row`), so an activation never lands on montages it was not
checked against. `write()` reads in `READ COMMITTED`, because DataJoint begins every transaction `WITH CONSISTENT
SNAPSHOT`: a snapshot taken before the lock was granted would not show the activation of the transaction that held
it (`tests/schema/test_montage_stage.py::test_a_request_accepted_while_the_write_waits_for_its_lock_is_seen`).

A session with an accepted request is written again only while a positions reopen is pending (reopen-positions plan
decisions D4, D9), by `write_reopened` (a pass that places it) or `write_pending` (one that leaves it ambiguous or
waiting). Each takes the same lock first, in the same isolation, and looks again under it: if the pending reopens or
`PositionSet.set_seq` are not the ones the pass derived from (`PUT /positions` stored another set, or another pass
placed the reopen), it writes nothing, and the next pass derives again. `PUT /positions` takes the lock first too
(`responder/positions.py::put_positions`), so what these read under it holds until they commit. Neither deletes a
montage or a group: a retired one keeps its rows, which its activations name.
"""

from __future__ import annotations

import collections
import datetime
from dataclasses import dataclass

_SESSION = ("subject", "session_datetime")


@dataclass(frozen=True)
class StoredMontages:
    status: str
    positions_seq: int | None
    flags: tuple[dict, ...]  # the listing's `_flag` shape, in the derivation's order
    # Each {montage_id, start_s, end_s, probes: ({serial, insertion_number, electrode_config_hash, probe_type,
    # sortable_runs},)}, by montage_id; probes by serial; runs ascending.
    montages: tuple[dict, ...]
    # Each {group_id, serial, insertion_number, electrode_config_hash, probe_type, n_electrodes, montage_ids,
    # sortable_runs}, by group_id; ids and runs ascending.
    groups: tuple[dict, ...]
    # Each {serial, insertion_number, start_s, end_s}, by insertion_number: `core.PlacedPosition`.
    placed: tuple[dict, ...] = ()
    # The `PositionSet.set_seq` the montages came from, None with no positions (reopen plan D3).
    derived_seq: int | None = None
    # What reopens retired (reopen plan D2, D17), apart from `montages` and `groups`, which list only current ones:
    # each {montage_id, positions_seq, activation_ids} by montage_id, and {group_id, positions_seq, activation_ids}
    # by group_id; `activation_ids` ascending, every `request.Activation` (or `SharedActivation`) of it, built or not.
    retired_montages: tuple[dict, ...] = ()
    retired_groups: tuple[dict, ...] = ()


def _session(row: dict) -> tuple[str, datetime.datetime]:
    return row["subject"], row["session_datetime"]


def _int(value) -> int | None:
    return None if value is None else int(value)


def _float(value) -> float | None:
    return None if value is None else float(value)


def _str(value) -> str | None:
    return None if value is None else str(value)


def _by_session(rows: list[dict]) -> dict[tuple[str, datetime.datetime], list[dict]]:
    grouped = collections.defaultdict(list)
    for row in rows:
        grouped[_session(row)].append(row)
    return grouped


def _flag_of(row: dict) -> dict:
    """A `MontageDerivation.Flag` row in the listing's `_flag` shape, as `stage.to_stored` builds one."""
    return {"code": str(row["code"]), "message": str(row["message"]), "run_number": _int(row["run_number"]),
            "block_number": None, "segment_id": None, "serial": _str(row["probe_serial"]),
            "insertion_number": _int(row["insertion_number"]), "edge": _str(row["edge"])}


def _activation_ids(rows: list[dict], id_name: str) -> dict[tuple, list[int]]:
    ids = collections.defaultdict(list)
    for row in rows:
        ids[(*_session(row), int(row[id_name]))].append(int(row["activation_id"]))
    return ids


def read_stored(keys: list[dict]) -> dict[tuple[str, datetime.datetime], StoredMontages]:
    """What is stored for each of `keys`' sessions that has a `MontageDerivation`, by `(subject,
    session_datetime)`. Each table is read once for all of them, as `listing/entry.py::gather_all` reads.
    A retired montage or group (reopen plan D2) is left out of `montages` and `groups`, and named in
    `retired_montages` and `retired_groups` with its seq and its activations' ids."""
    from wl_preproc.schema import core, request

    keys = [{name: key[name] for name in _SESSION} for key in keys]
    if not keys:
        return {}
    masters = (core.MontageDerivation & keys).to_dicts()
    if not masters:
        return {}
    # Ordered here, never by ORDER BY: MySQL's collation orders strings without case ("a1" before "B2"), Python
    # with it, and `stage.to_stored` orders in Python. Two orders would never compare equal, and the session would
    # be rewritten on every pass (the montages review's M1).
    flags = _by_session(sorted((core.MontageDerivation.Flag & keys).to_dicts(), key=lambda r: int(r["flag_number"])))
    retired_montages = _by_session(sorted((core.RetiredMontage & keys).to_dicts(), key=lambda r: int(r["montage_id"])))
    retired_groups = _by_session(sorted((core.RetiredGroup & keys).to_dicts(), key=lambda r: int(r["group_id"])))
    gone = {(*_session(row), int(row["montage_id"])) for rows in retired_montages.values() for row in rows}
    gone_groups = {(*_session(row), int(row["group_id"])) for rows in retired_groups.values() for row in rows}
    activations = (_activation_ids((request.Activation & core.RetiredMontage.proj() & keys).to_dicts(), "montage_id")
                   if gone else {})
    shared = (_activation_ids((request.SharedActivation & core.RetiredGroup.proj() & keys).to_dicts(), "group_id")
              if gone_groups else {})
    montages = _by_session(sorted((row for row in (core.Montage & keys).to_dicts()
                                   if (*_session(row), int(row["montage_id"])) not in gone),
                                  key=lambda r: int(r["montage_id"])))
    probes = _by_session(sorted((core.MontageProbe & keys).to_dicts(),
                                key=lambda r: (int(r["montage_id"]), str(r["probe_serial"]))))
    probe_runs = collections.defaultdict(list)
    for row in (core.MontageSortableRun & keys).to_dicts():
        probe_runs[(*_session(row), int(row["montage_id"]), row["probe_serial"])].append(int(row["run_number"]))
    placed = _by_session(sorted((core.PlacedPosition & keys).to_dicts(), key=lambda r: int(r["insertion_number"])))
    groups = _by_session(sorted((row for row in (core.SharedGroup & keys).to_dicts()
                                 if (*_session(row), int(row["group_id"])) not in gone_groups),
                                key=lambda r: int(r["group_id"])))
    members = collections.defaultdict(list)
    for row in (core.SharedGroup.Member & keys).to_dicts():
        members[(*_session(row), int(row["group_id"]))].append(int(row["montage_id"]))
    group_runs = collections.defaultdict(list)
    for row in (core.SharedGroup.SortableRun & keys).to_dicts():
        group_runs[(*_session(row), int(row["group_id"]))].append(int(row["run_number"]))

    stored = {}
    for master in masters:
        session = _session(master)
        probes_of = collections.defaultdict(list)
        for row in probes.get(session, []):
            montage_id = int(row["montage_id"])
            probes_of[montage_id].append({
                "serial": str(row["probe_serial"]), "insertion_number": int(row["insertion_number"]),
                "electrode_config_hash": _str(row["electrode_config_hash"]), "probe_type": _str(row["probe_type"]),
                "sortable_runs": tuple(sorted(probe_runs[(*session, montage_id, row["probe_serial"])])),
            })
        stored[session] = StoredMontages(
            status=str(master["positions_status"]),
            positions_seq=_int(master["positions_seq"]),
            derived_seq=_int(master["derived_seq"]),
            flags=tuple(_flag_of(row) for row in flags.get(session, [])),
            montages=tuple({"montage_id": int(row["montage_id"]), "start_s": float(row["start_s"]),
                            "end_s": float(row["end_s"]), "probes": tuple(probes_of[int(row["montage_id"])])}
                           for row in montages.get(session, [])),
            groups=tuple({"group_id": int(row["group_id"]), "serial": str(row["probe_serial"]),
                          "insertion_number": int(row["insertion_number"]),
                          "electrode_config_hash": _str(row["electrode_config_hash"]),
                          "probe_type": _str(row["probe_type"]), "n_electrodes": _int(row["n_electrodes"]),
                          "montage_ids": tuple(sorted(members[(*session, int(row["group_id"]))])),
                          "sortable_runs": tuple(sorted(group_runs[(*session, int(row["group_id"]))]))}
                         for row in groups.get(session, [])),
            placed=tuple({"serial": str(row["probe_serial"]), "insertion_number": int(row["insertion_number"]),
                          "start_s": _float(row["start_s"]), "end_s": _float(row["end_s"])}
                         for row in placed.get(session, [])),
            retired_montages=tuple(
                {"montage_id": int(row["montage_id"]), "positions_seq": int(row["positions_seq"]),
                 "activation_ids": tuple(sorted(activations.get((*session, int(row["montage_id"])), [])))}
                for row in retired_montages.get(session, [])),
            retired_groups=tuple(
                {"group_id": int(row["group_id"]), "positions_seq": int(row["positions_seq"]),
                 "activation_ids": tuple(sorted(shared.get((*session, int(row["group_id"])), [])))}
                for row in retired_groups.get(session, [])),
        )
    return stored


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _derivation_query(session_key: dict, lock: str) -> dict | None:
    import datajoint as dj

    from wl_preproc.schema import core

    key = {name: session_key[name] for name in _SESSION}
    # Raw rows, as `schema/request.py::_locking_read_one` reads one: DataJoint's fetch cannot lock. None of these
    # columns is a blob, so nothing is left undecoded.
    sql = (core.MontageDerivation & key).proj("positions_status", "positions_seq", "derived_seq",
                                              "derived_at").make_sql()
    rows = list(dj.conn().query(sql + lock, as_dict=True).fetchall())
    if not rows:
        return None
    row = rows[0]
    return {"positions_status": str(row["positions_status"]), "positions_seq": _int(row["positions_seq"]),
            "derived_seq": _int(row["derived_seq"]), "derived_at": row["derived_at"]}


def derivation_row(session_key: dict) -> dict | None:
    """The session's stored derivation, `{positions_status, positions_seq, derived_seq, derived_at}`, or None when
    it has none.
    Every write of the session's rows gives it a new `derived_at`, so a row read before a check and equal to the
    row `lock_derivation` takes after it means nothing was rewritten in between."""
    return _derivation_query(session_key, "")


def lock_derivation(session_key: dict) -> dict | None:
    """`derivation_row`, read `FOR UPDATE`: the latest committed row, held until the caller's transaction ends. An
    exact primary-key match, so the lock is the one row's alone (`schema/request.py::_locking_read_one` says why a
    range would deadlock). Raises outside a transaction, where the lock would end with the statement."""
    import datajoint as dj

    if not dj.conn().in_transaction:
        raise dj.DataJointError("lock_derivation() holds its lock only inside a transaction; call it in one")
    return _derivation_query(session_key, " FOR UPDATE")


def write(session_key: dict, stored: StoredMontages) -> bool:
    """Replace the session's rows with `stored`'s, in one transaction, unless a request has been accepted for the
    session (plan decision D8). True when it wrote.

    The stage looks for an accepted request before it derives, and one can be accepted between that look and this
    write; so the write takes the derivation's lock and looks again (the module docstring). A montage an
    activation names could not be deleted anyway (its foreign key), but the session would fail on every pass."""
    import datajoint as dj

    from wl_preproc.schema import core, request

    key = {name: session_key[name] for name in _SESSION}
    connection = dj.conn()
    # For this one transaction (the module docstring). Lost with a reconnect before it begins, which leaves the
    # snapshot read and, at worst, the foreign key's refusal: never a rewrite under an activation.
    connection.query("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    with connection.transaction:
        lock_derivation(key)
        if request.first_accepted_request(key) is not None:
            return False
        # Children before parents: `delete_quick` does not cascade, so a row something else still names stops it.
        for table in (core.SharedGroup.SortableRun, core.SharedGroup.Member, core.SharedGroup,
                      core.MontageSortableRun, core.MontageProbe, core.PlacedPosition, core.MontageDerivation.Flag,
                      core.MontageDerivation, core.Montage):
            (table & key).delete_quick()

        core.MontageDerivation.insert1({**key, "positions_status": stored.status,
                                        "positions_seq": stored.positions_seq, "derived_seq": stored.derived_seq,
                                        "derived_at": _now()})
        core.MontageDerivation.Flag.insert([
            {**key, "flag_number": number, "code": flag["code"], "message": flag["message"],
             "run_number": flag["run_number"], "probe_serial": flag["serial"],
             "insertion_number": flag["insertion_number"], "edge": flag["edge"]}
            for number, flag in enumerate(stored.flags, start=1)])
        core.Montage.insert([{**key, "montage_id": m["montage_id"], "start_s": m["start_s"], "end_s": m["end_s"]}
                             for m in stored.montages])
        core.MontageProbe.insert([
            {**key, "montage_id": m["montage_id"], "probe_serial": p["serial"],
             "insertion_number": p["insertion_number"], "electrode_config_hash": p["electrode_config_hash"],
             "probe_type": p["probe_type"]} for m in stored.montages for p in m["probes"]])
        core.MontageSortableRun.insert([
            {**key, "montage_id": m["montage_id"], "probe_serial": p["serial"], "run_number": run}
            for m in stored.montages for p in m["probes"] for run in p["sortable_runs"]])
        core.PlacedPosition.insert([
            {**key, "insertion_number": p["insertion_number"], "probe_serial": p["serial"],
             "start_s": p["start_s"], "end_s": p["end_s"]} for p in stored.placed])
        core.SharedGroup.insert([
            {**key, "group_id": g["group_id"], "probe_serial": g["serial"], "insertion_number": g["insertion_number"],
             "electrode_config_hash": g["electrode_config_hash"], "probe_type": g["probe_type"],
             "n_electrodes": g["n_electrodes"]} for g in stored.groups])
        core.SharedGroup.Member.insert([{**key, "group_id": g["group_id"], "montage_id": montage_id}
                                        for g in stored.groups for montage_id in g["montage_ids"]])
        core.SharedGroup.SortableRun.insert([{**key, "group_id": g["group_id"], "run_number": run}
                                             for g in stored.groups for run in g["sortable_runs"]])
    return True


def _positions_seqs(key: dict) -> tuple[int, int] | None:
    """The session's `PositionSet` `(positions_seq, set_seq)`, or None when none is stored."""
    from wl_preproc.schema import request

    rows = (request.PositionSet & key).to_dicts()
    return (int(rows[0]["positions_seq"]), int(rows[0]["set_seq"])) if rows else None


def _held(key: dict, pending: list[int], set_seq: int) -> tuple[dict, int] | None:
    """Take the derivation's lock: its row and the listed seq (`PositionSet.positions_seq`), when the pending
    reopens and `PositionSet.set_seq` are still the ones the pass derived from, else None (the module docstring)."""
    from wl_preproc.schema import request

    row = lock_derivation(key)
    if row is None:
        # Raised, not asserted: `python -O` strips an assert.
        raise AssertionError(f"session {key['subject']}/{key['session_datetime'].isoformat()} has a pending reopen "
                             "and no MontageDerivation: a reopen is stored only after a request was accepted")
    seqs = _positions_seqs(key)
    if seqs is None or seqs[1] != set_seq or request.pending_reopens(key) != list(pending):
        return None
    return row, seqs[0]


def _write_flags(key: dict, flags: tuple[dict, ...]) -> None:
    from wl_preproc.schema import core

    (core.MontageDerivation.Flag & key).delete_quick()
    core.MontageDerivation.Flag.insert([
        {**key, "flag_number": number, "code": flag["code"], "message": flag["message"],
         "run_number": flag["run_number"], "probe_serial": flag["serial"],
         "insertion_number": flag["insertion_number"], "edge": flag["edge"]}
        for number, flag in enumerate(flags, start=1)])


def write_reopened(session_key: dict, stored: StoredMontages, matched, *, pending: list[int], set_seq: int) -> bool:
    """Place a reopened session (reopen plan D9): `stored` is `stage.to_stored` of `matched`'s montages and groups
    (`montage/rematch.py::Rematch`), derived from `PositionSet.set_seq` `set_seq` while `pending` were the pending
    reopens. True when it wrote.

    In one transaction, under the derivation's lock, and only when the two have not moved (the module docstring):
    the new montages' and groups' rows are inserted and the retired ones get their `RetiredMontage` and
    `RetiredGroup` rows, at the latest pending reopen's seq (D6); a kept montage or group is left exactly as stored,
    and no montage or group row is deleted. `PlacedPosition` and the flags are replaced; the derivation takes
    `stored`'s status, the listed seq `PositionSet.positions_seq` read under the lock, `set_seq` as `derived_seq`,
    and a new `derived_at`; and every pending reopen is placed."""
    import datajoint as dj

    from wl_preproc.schema import core, request

    key = {name: session_key[name] for name in _SESSION}
    new_montages, new_groups = set(matched.new_montages), set(matched.new_groups)
    montages = [m for m in stored.montages if m["montage_id"] in new_montages]
    groups = [g for g in stored.groups if g["group_id"] in new_groups]
    connection = dj.conn()
    # For this one transaction, as `write()`'s.
    connection.query("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    with connection.transaction:
        held = _held(key, pending, set_seq)
        if held is None:
            return False
        _row, listed = held
        now = _now()
        retired_seq = max(pending)
        core.Montage.insert([{**key, "montage_id": m["montage_id"], "start_s": m["start_s"], "end_s": m["end_s"]}
                             for m in montages])
        core.MontageProbe.insert([
            {**key, "montage_id": m["montage_id"], "probe_serial": p["serial"],
             "insertion_number": p["insertion_number"], "electrode_config_hash": p["electrode_config_hash"],
             "probe_type": p["probe_type"]} for m in montages for p in m["probes"]])
        core.MontageSortableRun.insert([
            {**key, "montage_id": m["montage_id"], "probe_serial": p["serial"], "run_number": run}
            for m in montages for p in m["probes"] for run in p["sortable_runs"]])
        core.RetiredMontage.insert([{**key, "montage_id": montage_id, "positions_seq": retired_seq, "retired_at": now}
                                    for montage_id in matched.retired_montages])
        core.SharedGroup.insert([
            {**key, "group_id": g["group_id"], "probe_serial": g["serial"], "insertion_number": g["insertion_number"],
             "electrode_config_hash": g["electrode_config_hash"], "probe_type": g["probe_type"],
             "n_electrodes": g["n_electrodes"]} for g in groups])
        core.SharedGroup.Member.insert([{**key, "group_id": g["group_id"], "montage_id": montage_id}
                                        for g in groups for montage_id in g["montage_ids"]])
        core.SharedGroup.SortableRun.insert([{**key, "group_id": g["group_id"], "run_number": run}
                                             for g in groups for run in g["sortable_runs"]])
        core.RetiredGroup.insert([{**key, "group_id": group_id, "positions_seq": retired_seq, "retired_at": now}
                                  for group_id in matched.retired_groups])

        (core.PlacedPosition & key).delete_quick()
        core.PlacedPosition.insert([
            {**key, "insertion_number": p["insertion_number"], "probe_serial": p["serial"],
             "start_s": p["start_s"], "end_s": p["end_s"]} for p in stored.placed])
        _write_flags(key, stored.flags)
        core.MontageDerivation.update1({**key, "positions_status": stored.status, "positions_seq": listed,
                                        "derived_seq": set_seq, "derived_at": now})
        for seq in pending:
            request.PositionSet.PositionReopen.update1({**key, "positions_seq": seq, "placed_at": now})
    return True


def write_pending(session_key: dict, stored: StoredMontages, *, pending: list[int], set_seq: int) -> bool:
    """A reopened session's pass that does not place it (`ambiguous` or `waiting`; reopen plan D9): only the
    derivation's status, its seqs (the listed `PositionSet.positions_seq` read under the lock, and `set_seq`), its
    `derived_at` and its flags are written, and only when they differ from the stored ones. The montages, groups and
    `PlacedPosition` stay as they are, and the reopens stay pending (spec section 4.2). Taken under the derivation's
    lock and checked again under it, as `write_reopened` is. True when it wrote."""
    import datajoint as dj

    from wl_preproc.schema import core

    key = {name: session_key[name] for name in _SESSION}
    connection = dj.conn()
    connection.query("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    with connection.transaction:
        held = _held(key, pending, set_seq)
        if held is None:
            return False
        row, listed = held
        flags = tuple(_flag_of(flag) for flag in sorted((core.MontageDerivation.Flag & key).to_dicts(),
                                                        key=lambda r: int(r["flag_number"])))
        if ((row["positions_status"], row["positions_seq"], row["derived_seq"], flags)
                == (stored.status, listed, set_seq, stored.flags)):
            return False
        _write_flags(key, stored.flags)
        core.MontageDerivation.update1({**key, "positions_status": stored.status, "positions_seq": listed,
                                        "derived_seq": set_seq, "derived_at": _now()})
    return True
