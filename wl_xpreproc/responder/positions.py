"""What `PUT /positions` does (design spec `2026-11-24-montages-design.md`
section 4.1; plan decisions D1, D2), and how a reopen after firing is stored
(design spec `2026-11-28-reopen-positions-design.md` sections 4.1, 4.2 and
4.5; plan decisions D1, D3, D5).

`handler.py` owns HTTP and imports no DataJoint; this module owns the
database, as `nwb.py` does, and `server.py` runs it under the responder's one
lock. It stores the set wl.works sent and derives nothing: the montages come
from the daemon's next pass."""

from __future__ import annotations

import datetime

from wl_xpreproc.contracts.protocol import PositionsRequest, PositionsResponse, as_naive_utc
from wl_xpreproc.responder.handler import NotFoundError, PositionsConflict
from wl_xpreproc.schema import DEFAULT_PREFIX

_FIELDS = ("insertion_number", "serial", "inserted_at", "ended_at", "end_kind", "inserted_after_run",
           "ended_after_run")


def _naive(value: datetime.datetime | None) -> datetime.datetime | None:
    return None if value is None else as_naive_utc(value)


def _set_of(positions: list[dict]) -> list[tuple]:
    """The set as the sorted list of each position's seven fields, times naive UTC, so the same instants
    written another way are the same set."""
    return sorted(
        (int(p["insertion_number"]), p["serial"], _naive(p["inserted_at"]), _naive(p["ended_at"]), p["end_kind"],
         p["inserted_after_run"], p["ended_after_run"]) for p in positions)


def _as_stored(row: dict) -> dict:
    """A stored `Position` row in `ProbePosition`'s shape."""
    return {"serial": row["probe_serial"], "insertion_number": int(row["insertion_number"]),
            "inserted_at": row["inserted_at"], "ended_at": row["ended_at"], "end_kind": row["end_kind"],
            "inserted_after_run": row["inserted_after_run"], "ended_after_run": row["ended_after_run"]}


def stored_positions(session_key: dict, prefix: str | None = None) -> tuple[int, list[dict], int] | None:
    """The stored seq, the positions as `ProbePosition`-shaped dicts (naive UTC times) by insertion number, and
    the seq at which the set last changed (`PositionSet.set_seq`, reopen plan D1), or None when none has been
    stored for the session.

    It activates `request` under `prefix` when given one. Without one it reads the schemas as already
    activated, as the daemon's montage stage calls it: activating the default prefix there would fail in a
    process bound to another."""
    from wl_xpreproc.schema import request

    if prefix is not None:
        request.activate(prefix=prefix)
    key = {"subject": session_key["subject"], "session_datetime": session_key["session_datetime"]}
    master = (request.PositionSet & key).to_dicts()
    if not master:
        return None
    rows = sorted((request.PositionSet.Position & key).to_dicts(), key=lambda row: row["insertion_number"])
    return int(master[0]["positions_seq"]), [_as_stored(row) for row in rows], int(master[0]["set_seq"])


_HOW_TO_REOPEN = "a correction after firing is sent with reopen"


def put_positions(request: PositionsRequest, prefix: str = DEFAULT_PREFIX) -> dict:
    """Store the session's whole set, or refuse it; returns `PositionsResponse` as a dict.

    In order (reopen plan D5): a session not landed is a `NotFoundError`; a seq below the stored one, or an equal
    seq with another set, is a `PositionsConflict`, and an equal seq with the same set a no-op (a retry, with or
    without `reopen`). Then `reopen` before any accepted request is a `ValueError` (a `422`: nothing is fixed yet).
    Once the session has an accepted request its set is fixed, and a session requested with none on file is fixed
    as the empty set (D20):
    - the same set with `reopen` is a `PositionsConflict` (nothing to reopen); without it the seq is recorded;
    - a changed set while no reopen is pending is a `PositionsConflict` naming the request, unless sent with
      `reopen`;
    - a changed set sent with `reopen`, or while one is pending (spec section 4.2), is stored (latest wins), a
      `PositionReopen` row is written when `reopen` is given, and the derivation's status becomes `reopening`
      at once (D3), so requests are refused from now, not from the next pass.
    Before any request a changed set is stored and the next pass derives it. A stored change moves `set_seq`.

    **A seq recorded for the same set is the derivation's too** (D3, D21), so the listed seq follows the seq
    wl.works holds and the next pass does not rewrite the derivation for it: the set is the same, so the montages
    are what that seq derives. Not while a reopen is pending (spec section 4.5, D15): the reopen's trigger is its
    seq above the derivation's, and that would overtake it. Before the first request only when the derivation
    lists the stored seq: one still derived from an earlier set (a changed set awaiting its pass) keeps its seq,
    or `responder/jobs.py::_check_positions_seq` would take its montages as derived from this set. After it the
    derivation always lists the stored seq, since no change is stored there without making it `reopening`.

    **The derivation's row is taken first**, `FOR UPDATE`, as `accept()` takes it, before anything reads or writes
    the positions: the two take their locks in one order (derivation, then positions) and never interleave. The
    reads after it, the pending reopens among them, are in `READ COMMITTED`, as `montage/stored.py::write`'s are,
    so a request accepted or a reopen stored while this waited for the lock is seen, not missed in a snapshot
    taken before it."""
    import datajoint as dj

    from wl_xpreproc.montage import stored as stored_montages
    from wl_xpreproc.schema import core, pipeline
    from wl_xpreproc.schema import request as schema_request

    schema_request.activate(prefix=prefix)
    moment = as_naive_utc(request.session_datetime)
    key = {"subject": request.subject, "session_datetime": moment}
    if not pipeline.Session & key:
        raise NotFoundError(f"no session of subject {request.subject!r} at {moment.isoformat()} has landed here")
    sent = [position.model_dump() for position in request.positions]
    seq = request.positions_seq
    reopen = request.reopen
    received = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    connection = dj.conn()
    # For this one transaction. A reconnect before it begins loses it, and the reads fall back to the snapshot.
    connection.query("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    with connection.transaction:
        derivation = stored_montages.lock_derivation(key)
        current = stored_positions(key)
        first = schema_request.first_accepted_request(key)
        if first is not None and derivation is None:
            # Raised, not asserted: `python -O` strips an assert.
            raise AssertionError(
                f"session {request.subject}/{moment.isoformat()} has the accepted request {first!r} and no "
                "MontageDerivation: a request is accepted only against a listed derivation")
        pending = schema_request.pending_reopens(key)
        stored_seq = None if current is None else current[0]
        # A session fixed with no positions on file is fixed as the empty set (D5).
        same = (current is not None or first is not None) and (
            _set_of(current[1] if current is not None else []) == _set_of(sent))
        if current is not None:
            if seq < stored_seq:
                raise PositionsConflict(
                    f"positions_seq {seq} is below the {stored_seq} this host holds", stored_seq)
            if seq == stored_seq:
                if not same:
                    raise PositionsConflict(
                        f"positions_seq {seq} is the one this host holds, with another set of positions", stored_seq)
                return PositionsResponse(positions_seq=stored_seq, changed=False).model_dump()
        if reopen is not None and first is None:
            raise ValueError(
                f"reopen is for positions fixed by an accepted request, and none has been accepted for "
                f"{request.subject}/{moment.isoformat()}: send the set without reopen")
        if first is not None:
            # No stored seq to carry for a set fixed as empty with no row, so the 409 says 0.
            held = 0 if stored_seq is None else stored_seq
            if same and reopen is not None:
                raise PositionsConflict(
                    f"positions_seq {seq} with reopen sends the set this host holds: nothing to reopen", held)
            if not same and not pending and reopen is None:
                change = "adds them" if current is None else "changes them"
                raise PositionsConflict(
                    f"the positions are fixed by the request {first!r}; positions_seq {seq} {change}: "
                    f"{_HOW_TO_REOPEN}", held)
        if current is not None and same:
            schema_request.PositionSet.update1({**key, "positions_seq": seq, "received_at": received})
        else:
            (schema_request.PositionSet.Position & key).delete_quick()
            row = {**key, "positions_seq": seq, "set_seq": seq, "received_at": received}
            if current is None:
                schema_request.PositionSet.insert1(row)
            else:
                schema_request.PositionSet.update1(row)
            schema_request.PositionSet.Position.insert([
                {**key, "insertion_number": p["insertion_number"], "probe_serial": p["serial"],
                 "inserted_at": _naive(p["inserted_at"]), "ended_at": _naive(p["ended_at"]),
                 "end_kind": p["end_kind"], "inserted_after_run": p["inserted_after_run"],
                 "ended_after_run": p["ended_after_run"]} for p in sent])
        if reopen is not None:
            schema_request.PositionSet.PositionReopen.insert1(
                {**key, "positions_seq": seq, "reason": reopen.reason, "received_at": received, "placed_at": None})
        if first is not None and not same:
            core.MontageDerivation.update1({**key, "positions_status": "reopening"})
        elif same and not pending and derivation is not None and (
                first is not None or derivation["positions_seq"] == stored_seq):
            core.MontageDerivation.update1({**key, "positions_seq": seq})
    return PositionsResponse(positions_seq=seq, changed=not (current is not None and same)).model_dump()
