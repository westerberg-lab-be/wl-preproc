"""`PUT /positions` stored (design spec `2026-11-24-montages-design.md` section 4.1, plan decisions D1, D2)."""

from __future__ import annotations

import datetime

import pytest

from tests.positions import listed_seq, put, seed_group, seed_montage

_AT = datetime.datetime(2027, 6, 1, 9, 0)


@pytest.fixture
def landed_session(dj_conn, prefix):
    """A `(subject, session_datetime)` with Lab/Subject/Session on file; a copy of
    `tests/responder/test_jobs.py`'s fixture, with its runs (measured) when given."""
    from wl_xpreproc.schema import core, pipeline
    from wl_xpreproc.schema import request as schema_request

    schema_request.activate(prefix=prefix)

    def _land(subject: str, session_datetime: datetime.datetime, runs=((1, 0.0, 4.0), (2, 5.0, 11.0))) -> dict:
        pipeline.lab.Lab.insert1({"lab": "wl", "lab_name": "W", "address": "y", "time_zone": "UTC"},
                                 skip_duplicates=True)
        pipeline.subject.Subject.insert1(
            {"subject": subject, "sex": "M", "subject_birth_date": datetime.date(2020, 1, 1),
             "subject_description": ""}, skip_duplicates=True)
        key = {"subject": subject, "session_datetime": session_datetime}
        pipeline.Session.insert1(key, skip_duplicates=True)
        if runs:
            core.Run.insert([{**key, "run_number": n, "task_type": 0, "run_start_time": a, "run_stop_time": b,
                              "closed": 1} for n, a, b in runs], skip_duplicates=True)
        return key

    return _land


def _position(number: int = 1, serial: str = "19011110001", start=_AT, **more) -> dict:
    return {"serial": serial, "insertion_number": number, "inserted_at": start, **more}


def _two() -> list[dict]:
    return [_position(1, start=_AT, ended_at=_AT + datetime.timedelta(hours=1), end_kind="moved",
                      ended_after_run=1),
            _position(2, start=_AT + datetime.timedelta(hours=1, microseconds=500))]


def _stored(key):
    from wl_xpreproc.schema import request

    master = (request.PositionSet & key).fetch1()
    rows = (request.PositionSet.Position & key).to_dicts()
    return master, sorted(rows, key=lambda r: r["insertion_number"])


def test_a_first_set_is_stored(landed_session, prefix):
    key = landed_session("pstfirst", _AT)
    assert put(key, _two(), seq=1, prefix=prefix) == {"positions_seq": 1, "changed": True}
    master, rows = _stored(key)
    assert master["positions_seq"] == 1
    assert [(r["insertion_number"], r["probe_serial"], r["inserted_at"], r["ended_at"], r["end_kind"],
             r["inserted_after_run"], r["ended_after_run"]) for r in rows] == [
        (1, "19011110001", _AT, _AT + datetime.timedelta(hours=1), "moved", None, 1),
        (2, "19011110001", _AT + datetime.timedelta(hours=1, microseconds=500), None, None, None, None)]


def test_a_higher_seq_replaces_the_set(landed_session, prefix):
    key = landed_session("pstmore", _AT)
    put(key, _two(), seq=1, prefix=prefix)
    assert put(key, [_position(1), ], seq=2, prefix=prefix) == {"positions_seq": 2, "changed": True}
    master, rows = _stored(key)
    assert (master["positions_seq"], [r["insertion_number"] for r in rows]) == (2, [1])
    put(key, [_position(1), _position(3, serial="2", start=_AT)], seq=3, prefix=prefix)
    assert [r["insertion_number"] for r in _stored(key)[1]] == [1, 3]


def test_a_stale_seq_is_a_409_carrying_the_stored_one(landed_session, prefix):
    from wl_xpreproc.responder.handler import PositionsConflict

    key = landed_session("pststale", _AT)
    put(key, _two(), seq=5, prefix=prefix)
    with pytest.raises(PositionsConflict) as raised:
        put(key, [_position(1)], seq=4, prefix=prefix)
    assert raised.value.positions_seq == 5
    assert "4" in str(raised.value) and "5" in str(raised.value)
    master, rows = _stored(key)
    assert (master["positions_seq"], len(rows)) == (5, 2)


def test_an_equal_seq_with_the_same_set_is_a_no_op(landed_session, prefix):
    key = landed_session("pstsame", _AT)
    put(key, _two(), seq=1, prefix=prefix)
    received = _stored(key)[0]["received_at"]
    assert put(key, list(reversed(_two())), seq=1, prefix=prefix) == {"positions_seq": 1, "changed": False}
    assert _stored(key)[0]["received_at"] == received


def test_an_equal_seq_with_another_set_is_a_409(landed_session, prefix):
    from wl_xpreproc.responder.handler import PositionsConflict

    key = landed_session("pstother", _AT)
    put(key, _two(), seq=3, prefix=prefix)
    with pytest.raises(PositionsConflict) as raised:
        put(key, [_position(1)], seq=3, prefix=prefix)
    assert raised.value.positions_seq == 3
    assert len(_stored(key)[1]) == 2


def test_aware_times_are_the_same_set(landed_session, prefix):
    """Review Focus 1: the same instants, however written, are the same set."""
    utc = datetime.timezone.utc
    plus_one = datetime.timezone(datetime.timedelta(hours=1))
    key = landed_session("pstaware", _AT)

    def shifted(zone):
        return [{**p, **{f: (p[f].replace(tzinfo=utc).astimezone(zone) if zone else p[f])
                         for f in ("inserted_at", "ended_at") if p.get(f) is not None}} for p in _two()]

    assert put(key, shifted(utc), seq=1, prefix=prefix)["changed"] is True
    assert put(key, shifted(None), seq=1, prefix=prefix) == {"positions_seq": 1, "changed": False}
    assert put(key, shifted(plus_one), seq=1, prefix=prefix) == {"positions_seq": 1, "changed": False}
    assert [r["inserted_at"] for r in _stored(key)[1]][0] == _AT


def test_a_session_not_landed_is_a_404(dj_conn, prefix):
    from wl_xpreproc.responder.handler import NotFoundError
    from wl_xpreproc.schema import request

    request.activate(prefix=prefix)
    key = {"subject": "pstnone", "session_datetime": _AT}
    with pytest.raises(NotFoundError) as raised:
        put(key, [_position(1)], prefix=prefix)
    assert "pstnone" in str(raised.value) and _AT.isoformat() in str(raised.value)
    assert len(request.PositionSet & key) == 0


def test_after_the_first_request_the_set_is_fixed(landed_session, prefix):
    """Section 4.1 and D2: a changed set is refused, naming the canonical's key; the same set records the
    seq alone."""
    from wl_xpreproc.contracts.protocol import JobRequest, MetadataBundle
    from wl_xpreproc.responder.handler import PositionsConflict
    from wl_xpreproc.responder.jobs import accept

    key = landed_session("pstfixed", _AT)
    put(key, _two(), seq=2, prefix=prefix)
    seed_montage(key, {"montage_id": 0, "start_s": 0.0, "end_s": 12.0})
    job = JobRequest(
        domain="neural", selection={"session_datetime": _AT.replace(tzinfo=datetime.UTC), "montage_id": 0,
                                    "positions_seq": listed_seq(key)},
        parameters={}, idempotency_key="pstfixed-k1",
        metadata=MetadataBundle(
            runs=[{"run_number": n, "start_s": a, "end_s": b, "works_run_id": f"wr-{n}"}
                  for n, a, b in ((1, 0.0, 4.0), (2, 5.0, 11.0))],
            probes=[], experimenter="jw", subject="pstfixed", task_types=[], subject_details=None))
    accept(job, prefix=prefix)

    with pytest.raises(PositionsConflict) as raised:
        put(key, [_position(1)], seq=9, prefix=prefix)
    assert raised.value.positions_seq == 2 and "pstfixed-k1" in str(raised.value)

    assert put(key, _two(), seq=9, prefix=prefix) == {"positions_seq": 9, "changed": False}
    master, rows = _stored(key)
    assert (master["positions_seq"], len(rows)) == (9, 2)

    with pytest.raises(PositionsConflict) as stale:
        put(key, _two(), seq=8, prefix=prefix)
    assert stale.value.positions_seq == 9


def test_a_shared_request_also_fixes_the_set(landed_session, prefix):
    """Section 4.1 for a session whose only accepted request is a shared group's (D11): a changed set is refused,
    naming its key."""
    from wl_xpreproc.contracts.protocol import JobRequest, MetadataBundle
    from wl_xpreproc.responder.handler import PositionsConflict
    from wl_xpreproc.responder.jobs import accept
    from wl_xpreproc.schema import request

    key = landed_session("pstshare", _AT)
    put(key, _two(), seq=2, prefix=prefix)
    for montage_id, start, end, run in ((1, 0.0, 5.0, 1), (2, 5.0, 12.0, 2)):
        seed_montage(key, {"montage_id": montage_id, "start_s": start, "end_s": end},
                     probes=[{"serial": "19011110001", "insertion_number": 1, "sortable_runs": [run]}])
    seed_group(key, {"group_id": 1, "serial": "19011110001", "insertion_number": 1, "montage_ids": [1, 2],
                     "sortable_runs": [1, 2]})
    job = JobRequest(
        domain="neural", parameters={}, idempotency_key="pstshare-k1",
        selection={"role": "shared", "group_id": 1, "session_datetime": _AT,
                   "probe_runs": {"19011110001": [1, 2]}, "positions_seq": listed_seq(key)},
        metadata=MetadataBundle(
            runs=[{"run_number": n, "start_s": a, "end_s": b, "works_run_id": f"wr-{n}"}
                  for n, a, b in ((1, 0.0, 4.0), (2, 5.0, 11.0))],
            probes=[{"serial": "19011110001", "insertion_number": 1}], experimenter="jw", subject="pstshare",
            task_types=[]))
    accept(job, prefix=prefix)
    assert not request.Activation & key

    with pytest.raises(PositionsConflict) as raised:
        put(key, [_position(1)], seq=9, prefix=prefix)
    assert raised.value.positions_seq == 2 and "pstshare-k1" in str(raised.value)
    assert len(_stored(key)[1]) == 2


def test_before_t0_is_the_stored_reference_floored_less_minutes(dj_conn, prefix, tmp_path_factory):
    """The helper later tasks place positions with: `ClockReference.reference_time` floored to its minute."""
    from tests.identities import new_animal
    from tests.positions import before_t0
    from tests.schema.test_spikeglx_restart import _session
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import timebase

    daemon.activate_all(prefix=prefix)
    session = new_animal().session()
    _recipe, key = _session(tmp_path_factory, subject=session.subject, session_id=session.session_id,
                            session_datetime=session.session_datetime, runs=True)
    daemon.run_once(prefix=prefix)
    reference = (timebase.ClockReference & key).fetch1("reference_time")
    assert before_t0(key, 3) == reference.replace(second=0, microsecond=0) - datetime.timedelta(minutes=3)
    assert before_t0(key).second == 0


def test_a_request_accepted_while_the_put_waits_for_its_lock_fixes_the_set(landed_session, prefix, monkeypatch):
    """The `PUT` takes the derivation's lock before it reads the positions, as `accept()` does, and reads after it
    in `READ COMMITTED`. A request committed on another connection after the `PUT`'s transaction began and before
    it held the lock, as when `accept()` held that lock first, is seen: a changed set is refused, never stored
    under the activation."""
    from tests.schema.test_request import _raw_connection
    from wl_xpreproc.montage import stored as stored_montages
    from wl_xpreproc.responder.handler import PositionsConflict
    from wl_xpreproc.schema import request

    key = landed_session("pstrace", _AT)
    put(key, _two(), seq=1, prefix=prefix)
    seed_montage(key, {"montage_id": 0, "start_s": 0.0, "end_s": 12.0})
    request.Request.insert1({"idempotency_key": "pstrace-k1", "task_type": "neural", "origin": "wl_works",
                             "payload": {}, "requested_by": "jw", "requested_at": _AT})
    locked = stored_montages.lock_derivation

    def accepted_meanwhile(session_key):
        connection = _raw_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO {request.Activation.full_table_name} (subject, session_datetime, montage_id, "
                    "activation_id, role, request_key, created_at) VALUES (%s, %s, 0, 0, 'canonical', %s, %s)",
                    (key["subject"], key["session_datetime"], "pstrace-k1", _AT))
        finally:
            connection.close()
        return locked(session_key)

    monkeypatch.setattr(stored_montages, "lock_derivation", accepted_meanwhile)
    with pytest.raises(PositionsConflict, match="fixed by the request 'pstrace-k1'"):
        put(key, [_position(1)], seq=2, prefix=prefix)
    assert len(_stored(key)[1]) == 2


# -- Reopening after firing (design spec `2026-11-28-reopen-positions-design.md` sections 4.1, 4.2, 4.5; plan D3,
# D5, D15, D21). ----------------------------------------------------------------------------------------------------

_REASON = "probe 1 was never moved: the second insertion was a typing slip"


def _fire(key, prefix, idempotency_key: str) -> None:
    """`test_after_the_first_request_the_set_is_fixed`'s request: montage 0, listed from the stored positions,
    accepted."""
    from wl_xpreproc.contracts.protocol import JobRequest, MetadataBundle
    from wl_xpreproc.responder.jobs import accept

    seed_montage(key, {"montage_id": 0, "start_s": 0.0, "end_s": 12.0})
    accept(JobRequest(
        domain="neural", selection={"session_datetime": _AT.replace(tzinfo=datetime.UTC), "montage_id": 0,
                                    "positions_seq": listed_seq(key)},
        parameters={}, idempotency_key=idempotency_key,
        metadata=MetadataBundle(
            runs=[{"run_number": n, "start_s": a, "end_s": b, "works_run_id": f"wr-{n}"}
                  for n, a, b in ((1, 0.0, 4.0), (2, 5.0, 11.0))],
            probes=[], experimenter="jw", subject=key["subject"], task_types=[], subject_details=None)),
        prefix=prefix)


def _fired(landed_session, prefix, subject: str) -> dict:
    """A session whose `_two()` positions, at seq 2, are fixed by the request `'<subject>-k1'`."""
    key = landed_session(subject, _AT)
    put(key, _two(), seq=2, prefix=prefix)
    _fire(key, prefix, f"{subject}-k1")
    return key


def _reopens(key) -> list[tuple]:
    from wl_xpreproc.schema import request

    return [(r["positions_seq"], r["reason"], r["placed_at"])
            for r in sorted((request.PositionSet.PositionReopen & key).to_dicts(), key=lambda r: r["positions_seq"])]


def _seqs(key) -> dict:
    """`PositionSet`'s two seqs and the derivation's status and two."""
    from wl_xpreproc.schema import core

    master = _stored(key)[0]
    derivation = (core.MontageDerivation & key).fetch1()
    return {"positions_seq": master["positions_seq"], "set_seq": master["set_seq"],
            "status": derivation["positions_status"], "derivation_positions_seq": derivation["positions_seq"],
            "derived_seq": derivation["derived_seq"]}


def test_a_reopen_before_any_request_is_a_422(landed_session, prefix):
    """D5's first row: nothing is fixed yet, so there is nothing to reopen. Nothing is stored."""
    from wl_xpreproc.schema import request

    key = landed_session("pstrearl", _AT)
    with pytest.raises(ValueError) as raised:
        put(key, _two(), seq=1, prefix=prefix, reopen=_REASON)
    message = str(raised.value)
    assert "reopen" in message and message.endswith("send the set without reopen")
    assert "pstrearl" in message and _AT.isoformat() in message
    assert not request.PositionSet & key

    put(key, _two(), seq=1, prefix=prefix)
    with pytest.raises(ValueError, match="send the set without reopen"):
        put(key, [_position(1)], seq=2, prefix=prefix, reopen=_REASON)
    master, rows = _stored(key)
    assert (master["positions_seq"], len(rows), _reopens(key)) == (1, 2, [])


def test_a_change_after_firing_without_reopen_says_how_to_send_it(landed_session, prefix):
    from wl_xpreproc.responder.handler import PositionsConflict

    key = _fired(landed_session, prefix, "pstrhow")
    with pytest.raises(PositionsConflict) as raised:
        put(key, [_position(1)], seq=9, prefix=prefix)
    assert raised.value.positions_seq == 2
    assert str(raised.value) == ("the positions are fixed by the request 'pstrhow-k1'; positions_seq 9 changes them: "
                                 "a correction after firing is sent with reopen")
    assert (len(_stored(key)[1]), _reopens(key)) == (2, [])


def test_a_reopen_stores_the_set_and_its_reason(landed_session, prefix):
    """D5: the set is stored, with its reopen, and the session is `reopening` at once (D3), its derivation's seqs
    as they were until a pass places it."""
    from wl_xpreproc.schema import request

    key = _fired(landed_session, prefix, "pstrstor")
    assert put(key, [_position(1)], seq=9, prefix=prefix, reopen=_REASON) == {"positions_seq": 9, "changed": True}

    assert [r["insertion_number"] for r in _stored(key)[1]] == [1]
    assert _seqs(key) == {"positions_seq": 9, "set_seq": 9, "status": "reopening", "derivation_positions_seq": 2,
                          "derived_seq": 2}
    assert _reopens(key) == [(9, _REASON, None)]
    assert (request.PositionSet.PositionReopen & key).fetch1("received_at") is not None


def test_a_reopen_of_the_same_set_is_a_409(landed_session, prefix):
    from wl_xpreproc.responder.handler import PositionsConflict

    key = _fired(landed_session, prefix, "pstrsame")
    with pytest.raises(PositionsConflict) as raised:
        put(key, list(reversed(_two())), seq=9, prefix=prefix, reopen=_REASON)
    assert raised.value.positions_seq == 2
    assert str(raised.value) == "positions_seq 9 with reopen sends the set this host holds: nothing to reopen"
    assert (_seqs(key), _reopens(key)) == (
        {"positions_seq": 2, "set_seq": 2, "status": "placed", "derivation_positions_seq": 2, "derived_seq": 2}, [])


def test_a_retried_reopen_is_a_no_op(landed_session, prefix):
    key = _fired(landed_session, prefix, "pstrretr")
    put(key, [_position(1)], seq=9, prefix=prefix, reopen=_REASON)
    assert put(key, [_position(1)], seq=9, prefix=prefix, reopen=_REASON) == {"positions_seq": 9, "changed": False}
    assert _reopens(key) == [(9, _REASON, None)]


def test_while_a_reopen_is_pending_a_plain_change_is_taken(landed_session, prefix):
    """Spec section 4.2, amended: until a pass places the reopen, a changed set is taken without `reopen`, latest
    wins, and adds no reopen; one sent with `reopen` adds its own."""
    key = _fired(landed_session, prefix, "pstrlate")
    put(key, [_position(1)], seq=9, prefix=prefix, reopen=_REASON)

    assert put(key, [_position(1), _position(3, serial="2")], seq=10, prefix=prefix) == {
        "positions_seq": 10, "changed": True}
    assert [r["insertion_number"] for r in _stored(key)[1]] == [1, 3]
    assert _seqs(key) == {"positions_seq": 10, "set_seq": 10, "status": "reopening", "derivation_positions_seq": 2,
                          "derived_seq": 2}
    assert _reopens(key) == [(9, _REASON, None)]

    assert put(key, [_position(3, serial="2")], seq=11, prefix=prefix, reopen="and probe 1 was never in")[
        "changed"] is True
    assert _reopens(key) == [(9, _REASON, None), (11, "and probe 1 was never in", None)]
    assert _seqs(key)["set_seq"] == 11


def test_while_a_reopen_is_pending_the_same_set_moves_no_derivation_seq(landed_session, prefix):
    """Spec section 4.5 and D15: the seq is recorded on `PositionSet` alone, so the reopen's trigger is not
    overtaken."""
    key = _fired(landed_session, prefix, "pstrhold")
    put(key, [_position(1)], seq=9, prefix=prefix, reopen=_REASON)

    assert put(key, [_position(1)], seq=10, prefix=prefix) == {"positions_seq": 10, "changed": False}
    assert _seqs(key) == {"positions_seq": 10, "set_seq": 9, "status": "reopening", "derivation_positions_seq": 2,
                          "derived_seq": 2}
    assert _reopens(key) == [(9, _REASON, None)]


def test_a_same_set_records_its_seq_on_the_derivation(landed_session, prefix):
    """D3 and D21: with no reopen pending, before any request and after one, a same-set `PUT` at a higher seq
    raises `PositionSet.positions_seq` and the derivation's; the seq the set and the montages came from stays."""
    key = landed_session("pstrrec", _AT)
    put(key, _two(), seq=2, prefix=prefix)
    seed_montage(key, {"montage_id": 0, "start_s": 0.0, "end_s": 12.0})

    assert put(key, _two(), seq=4, prefix=prefix) == {"positions_seq": 4, "changed": False}
    assert _seqs(key) == {"positions_seq": 4, "set_seq": 2, "status": "placed", "derivation_positions_seq": 4,
                          "derived_seq": 2}

    _fire(key, prefix, "pstrrec-k1")
    assert put(key, list(reversed(_two())), seq=6, prefix=prefix) == {"positions_seq": 6, "changed": False}
    assert _seqs(key) == {"positions_seq": 6, "set_seq": 2, "status": "placed", "derivation_positions_seq": 6,
                          "derived_seq": 2}


def test_a_changed_set_before_any_request_moves_its_set_seq(landed_session, prefix):
    """D1: `set_seq` is the seq at which the stored set last changed; the derivation is the next pass's to write."""
    key = landed_session("pstrset", _AT)
    put(key, _two(), seq=2, prefix=prefix)
    seed_montage(key, {"montage_id": 0, "start_s": 0.0, "end_s": 12.0})
    assert put(key, [_position(1)], seq=5, prefix=prefix) == {"positions_seq": 5, "changed": True}
    assert _seqs(key) == {"positions_seq": 5, "set_seq": 5, "status": "placed", "derivation_positions_seq": 2,
                          "derived_seq": 2}


def test_a_fired_session_with_no_derivation_is_an_internal_fault(landed_session, prefix):
    """A request is accepted only against a listed derivation, so a fired session without one is a broken
    invariant: raised, and nothing stored."""
    from wl_xpreproc.schema import core

    key = _fired(landed_session, prefix, "pstrnodv")
    (core.MontageDerivation & key).delete_quick()
    with pytest.raises(AssertionError, match="no MontageDerivation"):
        put(key, [_position(1)], seq=9, prefix=prefix, reopen=_REASON)
    assert (len(_stored(key)[1]), _reopens(key)) == (2, [])


def test_a_same_set_before_its_pass_leaves_a_stale_derivation_behind(landed_session, prefix):
    """D21 holds only where the derivation lists the stored seq: one still derived from an earlier set keeps its
    seq, so a request is refused until a pass derives the stored set (`responder/jobs.py::_check_positions_seq`)."""
    key = landed_session("pstrstal", _AT)
    put(key, _two(), seq=2, prefix=prefix)
    seed_montage(key, {"montage_id": 0, "start_s": 0.0, "end_s": 12.0})
    put(key, [_position(1)], seq=3, prefix=prefix)

    assert put(key, [_position(1)], seq=4, prefix=prefix) == {"positions_seq": 4, "changed": False}
    assert _seqs(key) == {"positions_seq": 4, "set_seq": 3, "status": "placed", "derivation_positions_seq": 2,
                          "derived_seq": 2}
