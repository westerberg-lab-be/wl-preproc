"""The montage stage, stored (design spec `2026-11-24-montages-design.md`
sections 4.1-4.4; plan decisions D6-D10, D13): each daemon pass derives every
listable session's montages and shared groups from its stored positions, its
runs and its census, and rewrites them only when the result changes, until the
session's first accepted request.

The synthetic sessions' t = 0 comes from the manifest, so an edge's window
widens by a minute each side and any time near the session touches every gap:
an edge near the runs names its gap (`*_after_run`), as wl.works would. An
insertion ten minutes before t = 0 (`before_t0`) touches only the gap before
the first run."""

from __future__ import annotations

import datetime

import pytest

from tests.identities import new_animal, new_serial
from tests.positions import (before_t0, fired_moved_probe, job, land, listed_seq, moved_probe_positions, put,
                             reopen_moved_probe, reopen_serial_moved)
from tests.schema.test_spikeglx_restart import RESTART

_EPHYS = ("syncbox", "spikeglx")
_MONTAGE_TABLES = ("MontageDerivation", "MontageDerivation.Flag", "Montage", "MontageProbe", "MontageSortableRun",
                   "PlacedPosition", "SharedGroup", "SharedGroup.Member", "SharedGroup.SortableRun")


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


def _landed(tmp_path_factory, systems=_EPHYS, **update) -> tuple[dict, str]:
    """A new animal's CI session with runs, recording `systems`; returns its key and `imec0`'s serial."""
    session = new_animal().session()
    serial = new_serial()
    key = land(tmp_path_factory, systems=systems, subject=session.subject, session_id=session.session_id,
               session_datetime=session.session_datetime, probe_serial=serial, **update)
    return key, serial


def _pass(daemon, prefix, key) -> dict:
    report = daemon.run_once(prefix=prefix)
    mine = [error for error in report["errors"] if key["subject"] in error]
    assert not mine, mine
    return report


def _t0(key) -> datetime.datetime:
    """t = 0's minute: under the manifest's widening its window touches every gap of these short sessions."""
    return before_t0(key, 0)


def _position(serial: str, number: int, inserted_at: datetime.datetime, **more) -> dict:
    return {"serial": serial, "insertion_number": number, "inserted_at": inserted_at, **more}


def _table(name: str):
    from wl_xpreproc.schema import core

    table = core
    for part in name.split("."):
        table = getattr(table, part)
    return table


def _rows(key) -> dict:
    """Every montage table's rows of the session, `derived_at` included."""
    return {name: sorted((_table(name) & key).to_dicts(), key=repr) for name in _MONTAGE_TABLES}


def _derivation(key) -> tuple[str, int | None]:
    from wl_xpreproc.schema import core

    row = (core.MontageDerivation & key).fetch1()
    return row["positions_status"], row["positions_seq"]


def _runs(key) -> list[dict]:
    from wl_xpreproc.schema import core

    return (core.Run & key).to_dicts(order_by="run_number")


def _montages(key) -> list[tuple[int, float, float]]:
    from wl_xpreproc.schema import core

    return [(row["montage_id"], row["start_s"], row["end_s"])
            for row in (core.Montage & key).to_dicts(order_by="montage_id")]


def _probes(key) -> dict:
    """`{(montage_id, serial): (insertion_number, electrode_config_hash, [sortable runs])}`."""
    from wl_xpreproc.schema import core

    probes = {}
    for row in (core.MontageProbe & key).to_dicts():
        where = {**key, "montage_id": row["montage_id"], "probe_serial": row["probe_serial"]}
        runs = sorted(int(n) for n in (core.MontageSortableRun & where).to_arrays("run_number"))
        probes[(row["montage_id"], row["probe_serial"])] = (
            row["insertion_number"], row["electrode_config_hash"], runs)
    return probes


def _census(key, serial) -> list[str]:
    """The serial's `electrode_config_hash` in each SpikeGLX segment, by the segment's start."""
    from wl_xpreproc.schema import core, ephys

    segments = (core.Segment & key & {"system": "spikeglx"}).proj("start_s")
    rows = (ephys.ProbeCensus.Probe * segments & {"probe_serial": serial}).to_dicts(order_by="start_s")
    return [row["electrode_config_hash"] for row in rows]


def test_a_session_without_ephys_has_one_montage_at_once(daemon_module, prefix, tmp_path_factory):
    from wl_xpreproc.schema import core

    key, _serial = _landed(tmp_path_factory, systems=("syncbox",))
    _pass(daemon_module, prefix, key)

    assert _derivation(key) == ("not_needed", None)
    first, second = _runs(key)
    assert _montages(key) == [(1, first["run_start_time"], second["run_stop_time"])]
    assert not core.MontageProbe & key


def test_positions_for_a_session_without_ephys_change_nothing(daemon_module, prefix, tmp_path_factory):
    """Review Focus 4: they are stored and listed by their seq, and the session keeps its one montage."""
    key, serial = _landed(tmp_path_factory, systems=("syncbox",))
    _pass(daemon_module, prefix, key)
    montages = _montages(key)

    put(key, [_position(serial, 1, before_t0(key))], seq=4, prefix=prefix)
    _pass(daemon_module, prefix, key)

    assert _derivation(key) == ("not_needed", 4)
    assert _montages(key) == montages and len(montages) == 1


def test_a_recording_waits_for_its_positions(daemon_module, prefix, tmp_path_factory):
    from wl_xpreproc.schema import core

    key, serial = _landed(tmp_path_factory)
    _pass(daemon_module, prefix, key)
    assert _derivation(key) == ("waiting", None)
    assert not core.Montage & key

    put(key, [_position(serial, 1, before_t0(key))], seq=1, prefix=prefix)
    _pass(daemon_module, prefix, key)

    assert _derivation(key) == ("placed", 1)
    first, second = _runs(key)
    assert _montages(key) == [(1, first["run_start_time"], second["run_stop_time"])]
    (config,) = set(_census(key, serial))
    assert _probes(key) == {(1, serial): (1, config, [1, 2])}
    placed = (core.PlacedPosition & key).fetch1()
    assert (placed["insertion_number"], placed["probe_serial"], placed["start_s"], placed["end_s"]) == (
        1, serial, first["run_start_time"], second["run_stop_time"])


def test_positions_sent_on_landing_are_placed_on_the_first_pass(daemon_module, prefix, tmp_path_factory):
    """Review Focus 2: no `ClockReference` is stored yet, so the time is ten minutes before the session's
    `session_datetime`, the manifest's t = 0 in these sessions."""
    key, serial = _landed(tmp_path_factory)
    put(key, [_position(serial, 1, key["session_datetime"] - datetime.timedelta(minutes=10))], seq=1,
        prefix=prefix)
    _pass(daemon_module, prefix, key)

    assert _derivation(key) == ("placed", 1)


def test_a_moved_probe_splits_the_montages_and_the_other_probe_shares_its_electrodes(
        daemon_module, prefix, tmp_path_factory):
    from wl_xpreproc.schema import core, ephys

    other = new_serial()
    key, serial = _landed(tmp_path_factory, extra_probes=[{"serial": other, "part_number": "NP1032", "bank": 1}])
    _pass(daemon_module, prefix, key)
    put(key, [
        _position(serial, 1, before_t0(key)),
        _position(other, 2, before_t0(key), ended_at=_t0(key), end_kind="moved", ended_after_run=1),
        _position(other, 3, _t0(key), inserted_after_run=1),
    ], seq=1, prefix=prefix)
    _pass(daemon_module, prefix, key)

    assert _derivation(key) == ("placed", 1)
    first, second = _runs(key)
    assert _montages(key) == [(1, first["run_start_time"], second["run_start_time"]),
                              (2, second["run_start_time"], second["run_stop_time"])]
    (config,) = set(_census(key, serial))
    (other_config,) = set(_census(key, other))
    assert _probes(key) == {(1, serial): (1, config, [1]), (2, serial): (1, config, [2]),
                            (1, other): (2, other_config, [1]), (2, other): (3, other_config, [2])}

    group = (core.SharedGroup & key).fetch1()
    assert (group["group_id"], group["probe_serial"], group["insertion_number"]) == (1, serial, 1)
    # The identity intersection: one selection over both montages is the same config.
    assert group["electrode_config_hash"] == config
    assert group["n_electrodes"] == 4
    assert group["probe_type"] == (ephys.ElectrodeConfig & {"electrode_config_hash": config}).fetch1("probe_type")
    where = {**key, "group_id": 1}
    assert sorted(int(m) for m in (core.SharedGroup.Member & where).to_arrays("montage_id")) == [1, 2]
    assert sorted(int(r) for r in (core.SharedGroup.SortableRun & where).to_arrays("run_number")) == [1, 2]


def test_a_bank_change_inside_a_run_leaves_the_run_unsortable(daemon_module, prefix, tmp_path_factory):
    """SpikeGLX restarts at 11 s, inside run 2, with another bank (section 4.3)."""
    from wl_xpreproc.schema import core

    key, serial = _landed(tmp_path_factory, spikeglx_restart={**RESTART, "probe_bank": 1})
    _pass(daemon_module, prefix, key)
    put(key, [_position(serial, 1, before_t0(key))], seq=1, prefix=prefix)
    _pass(daemon_module, prefix, key)

    assert _derivation(key) == ("placed", 1)
    first, second = _runs(key)
    assert _montages(key) == [(1, first["run_start_time"], second["run_stop_time"])]
    before, after = _census(key, serial)
    assert before != after
    assert _probes(key) == {(1, serial): (1, before, [1])}
    assert not core.SharedGroup & key


def test_without_a_pending_reopen_a_fired_session_is_left_alone(daemon_module, prefix, tmp_path_factory):
    """D8, and reopen plan D4: once a request is accepted the session is derived again only for a pending reopen,
    so a change to its positions without one -- here made in the database, past `PUT /positions`' own refusal --
    changes none of its rows."""
    from wl_xpreproc.contracts.protocol import JobRequest, MetadataBundle
    from wl_xpreproc.montage.derive import derive
    from wl_xpreproc.montage.stage import gather_input
    from wl_xpreproc.responder.jobs import accept
    from wl_xpreproc.schema import request

    key, serial = _landed(tmp_path_factory)
    _pass(daemon_module, prefix, key)
    put(key, [_position(serial, 1, before_t0(key), ended_at=_t0(key), end_kind="withdrawn", ended_after_run=1)],
        seq=1, prefix=prefix)
    _pass(daemon_module, prefix, key)
    assert _derivation(key) == ("placed", 1)
    assert [probe[2] for probe in _probes(key).values()] == [[1]]

    runs = [{"run_number": row["run_number"], "start_s": row["run_start_time"], "end_s": row["run_stop_time"],
             "works_run_id": f"wr-{row['run_number']}"} for row in _runs(key)]
    accept(JobRequest(
        domain="neural", parameters={}, idempotency_key=f"{key['subject']}-canonical",
        selection={"session_datetime": key["session_datetime"].replace(tzinfo=datetime.UTC), "montage_id": 1,
                   "positions_seq": listed_seq(key)},
        metadata=MetadataBundle(runs=runs, probes=[], experimenter="jw", subject=key["subject"], task_types=[]),
    ), prefix=prefix)
    assert request.first_accepted_request(key) == f"{key['subject']}-canonical"
    stored = _rows(key)

    request.PositionSet.Position.update1({**key, "insertion_number": 1, "ended_after_run": 2})
    # Derived again, the probe would now cover both runs.
    (montage,) = derive(gather_input(key)).montages
    assert [probe.sortable_runs for probe in montage.probes] == [(1, 2)]
    _pass(daemon_module, prefix, key)

    assert _rows(key) == stored


def _placed_and_listed(daemon, prefix, tmp_path_factory) -> dict:
    """A session placed with one montage and listed, no request yet accepted for it; returns its key."""
    key, serial = _landed(tmp_path_factory)
    _pass(daemon, prefix, key)
    put(key, [_position(serial, 1, before_t0(key))], seq=1, prefix=prefix)
    _pass(daemon, prefix, key)
    assert _derivation(key) == ("placed", 1) and [m[0] for m in _montages(key)] == [1]
    return key


def _request_row(key, idempotency_key: str) -> None:
    """The `Request` an `Activation` names, as `accept()` would have stored it."""
    from wl_xpreproc.schema import request

    request.Request.insert1({"idempotency_key": idempotency_key, "task_type": "neural", "origin": "wl_works",
                             "payload": {}, "requested_by": "jw",
                             "requested_at": datetime.datetime(2027, 1, 1, 9, 0)})


def _rederived():
    from wl_xpreproc.montage.stored import StoredMontages

    return StoredMontages(status="waiting", positions_seq=2, flags=(), montages=(), groups=())


def test_a_session_given_an_accepted_request_before_its_write_is_not_rewritten(
        daemon_module, prefix, tmp_path_factory):
    """D8 at the write itself: the stage checks for an accepted request before it derives, and a request can be
    accepted between that check and the write. `write()` checks again under the derivation's lock, and writes
    nothing."""
    from wl_xpreproc.montage.stored import write
    from wl_xpreproc.schema import request

    key = _placed_and_listed(daemon_module, prefix, tmp_path_factory)
    _request_row(key, f"{key['subject']}-k1")
    request.Activation.insert1({**key, "montage_id": 1, "activation_id": 0, "role": "canonical",
                                "request_key": f"{key['subject']}-k1",
                                "created_at": datetime.datetime(2027, 1, 1, 9, 0)})
    stored = _rows(key)

    assert write(key, _rederived()) is False
    assert _rows(key) == stored


def test_a_request_accepted_while_the_write_waits_for_its_lock_is_seen(daemon_module, prefix, tmp_path_factory,
                                                                       monkeypatch):
    """The same race with real timing: the request's transaction commits on another connection after the write's
    transaction has begun and before it holds the derivation's lock, as when `accept()` held that lock first. A
    transaction reading from the snapshot it began with would not see the activation, and would try to rewrite the
    session under it."""
    from tests.schema.test_request import _raw_connection
    from wl_xpreproc.montage import stored as stored_module
    from wl_xpreproc.schema import request

    key = _placed_and_listed(daemon_module, prefix, tmp_path_factory)
    _request_row(key, f"{key['subject']}-k1")
    before = _rows(key)
    locked = stored_module.lock_derivation

    def accepted_meanwhile(session_key):
        connection = _raw_connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO {request.Activation.full_table_name} (subject, session_datetime, montage_id, "
                    "activation_id, role, request_key, created_at) VALUES (%s, %s, 1, 0, 'canonical', %s, %s)",
                    (key["subject"], key["session_datetime"], f"{key['subject']}-k1",
                     datetime.datetime(2027, 1, 1, 9, 0)))
        finally:
            connection.close()
        return locked(session_key)

    monkeypatch.setattr(stored_module, "lock_derivation", accepted_meanwhile)
    assert stored_module.write(key, _rederived()) is False
    assert _rows(key) == before


def _job(key, idempotency_key: str, **selection):
    """wl.works' request naming montage 1, asserting every run, with no probes, and the seq the session lists."""
    from wl_xpreproc.contracts.protocol import JobRequest, MetadataBundle

    runs = [{"run_number": row["run_number"], "start_s": row["run_start_time"], "end_s": row["run_stop_time"],
             "works_run_id": f"wr-{row['run_number']}"} for row in _runs(key)]
    return JobRequest(
        domain="neural", parameters={}, idempotency_key=idempotency_key,
        selection={"session_datetime": key["session_datetime"].replace(tzinfo=datetime.UTC), "montage_id": 1,
                   "positions_seq": listed_seq(key), **selection},
        metadata=MetadataBundle(runs=runs, probes=[], experimenter="jw", subject=key["subject"], task_types=[]))


def test_a_seq_recorded_alone_after_a_request_is_listed_and_requests_go_on(daemon_module, prefix, tmp_path_factory):
    """D2: after the first request, the same set at a higher seq records the seq alone. The stage never derives the
    session again (D8), so the derivation takes the seq with it: `GET /sessions` lists it, and a request is not
    refused for positions its montages were not derived from."""
    from wl_xpreproc.responder.jobs import accept
    from wl_xpreproc.responder.sessions import list_sessions
    from wl_xpreproc.schema import request

    key, serial = _landed(tmp_path_factory)
    _pass(daemon_module, prefix, key)
    positions = [_position(serial, 1, before_t0(key))]
    put(key, positions, seq=1, prefix=prefix)
    _pass(daemon_module, prefix, key)
    first = accept(_job(key, f"{key['subject']}-k1"), prefix=prefix)
    montages = _rows(key)

    assert put(key, positions, seq=2, prefix=prefix) == {"positions_seq": 2, "changed": False}
    _pass(daemon_module, prefix, key)

    (entry,) = [e for e in list_sessions(None, prefix=prefix)["sessions"] if e["subject"] == key["subject"]]
    assert (entry["positions_status"], entry["positions_seq"]) == ("placed", 2)
    derivative = accept(_job(key, f"{key['subject']}-k2", run_numbers=[1]), prefix=prefix)
    assert (request.Activation & derivative).fetch1("role") == "derivative"
    # The first request, retried as it was accepted: built from the listing at seq 1.
    assert accept(_job(key, f"{key['subject']}-k1", positions_seq=1), prefix=prefix) == first
    # Nothing but the seq moved.
    after = _rows(key)
    assert [{k: v for k, v in row.items() if k != "positions_seq"} for row in after.pop("MontageDerivation")] == [
        {k: v for k, v in row.items() if k != "positions_seq"} for row in montages.pop("MontageDerivation")]
    assert after == montages


def test_an_empty_set_after_a_request_on_a_session_without_ephys_leaves_requests_accepted(
        daemon_module, prefix, tmp_path_factory):
    """The other route to a seq the derivation never had: a session without ephys is requested with no positions on
    file, and an empty set arrives after. Its derivation takes the seq, and the next request is accepted."""
    from wl_xpreproc.responder.jobs import accept

    key, _serial = _landed(tmp_path_factory, systems=("syncbox",))
    _pass(daemon_module, prefix, key)
    assert _derivation(key) == ("not_needed", None)
    first = accept(_job(key, f"{key['subject']}-k1"), prefix=prefix)

    assert put(key, [], seq=1, prefix=prefix) == {"positions_seq": 1, "changed": True}

    assert _derivation(key) == ("not_needed", 1)
    assert accept(_job(key, f"{key['subject']}-k2", run_numbers=[1]), prefix=prefix) != first


def test_a_session_fixed_as_empty_takes_a_reopen(daemon_module, prefix, tmp_path_factory):
    """Reopen plan D20 and D5: a session without ephys, requested with no positions on file, is fixed as the empty
    set. A non-empty set without `reopen` is the *... adds them* 409, which says how to send it; with `reopen` it is
    stored, and the session is `reopening`."""
    from wl_xpreproc.responder.handler import PositionsConflict
    from wl_xpreproc.responder.jobs import accept
    from wl_xpreproc.schema import core, request

    key, serial = _landed(tmp_path_factory, systems=("syncbox",))
    _pass(daemon_module, prefix, key)
    accept(_job(key, f"{key['subject']}-k1"), prefix=prefix)
    sent = [_position(serial, 1, before_t0(key))]

    with pytest.raises(PositionsConflict) as raised:
        put(key, sent, seq=1, prefix=prefix)
    assert raised.value.positions_seq == 0
    assert str(raised.value) == (f"the positions are fixed by the request '{key['subject']}-k1'; positions_seq 1 "
                                 "adds them: a correction after firing is sent with reopen")
    assert not request.PositionSet & key

    assert put(key, sent, seq=1, prefix=prefix, reopen="the probe was in after all") == {
        "positions_seq": 1, "changed": True}
    assert (request.PositionSet & key).fetch1("positions_seq", "set_seq") == (1, 1)
    assert (request.PositionSet.PositionReopen & key).fetch1("positions_seq", "reason", "placed_at") == (
        1, "the probe was in after all", None)
    assert (core.MontageDerivation & key).fetch1("positions_status", "positions_seq", "derived_seq") == (
        "reopening", None, None)


def test_a_derivation_records_the_set_seq_it_came_from(daemon_module, prefix, tmp_path_factory):
    """Reopen plan D3 and D21: a pass stores the `PositionSet.set_seq` it derived from as `derived_seq`; a same-set
    `PUT` after it raises the derivation's `positions_seq` alone, and the next pass finds nothing to rewrite."""
    from wl_xpreproc.montage.stage import derive_session, gather_input
    from wl_xpreproc.schema import core

    key, serial = _landed(tmp_path_factory)
    sent = [_position(serial, 1, key["session_datetime"] - datetime.timedelta(minutes=10))]
    put(key, sent, seq=1, prefix=prefix)
    _pass(daemon_module, prefix, key)
    assert (core.MontageDerivation & key).fetch1("positions_status", "positions_seq", "derived_seq") == (
        "placed", 1, 1)

    assert put(key, sent, seq=3, prefix=prefix)["changed"] is False
    assert (gather_input(key).positions_seq, gather_input(key).set_seq) == (3, 1)
    assert (core.MontageDerivation & key).fetch1("positions_seq", "derived_seq") == (3, 1)
    stored = _rows(key)
    assert derive_session(key) is False
    assert _rows(key) == stored


def test_the_derivation_changes_only_when_its_result_does(daemon_module, prefix, tmp_path_factory):
    from wl_xpreproc.montage.stage import derive_session, run_stage

    key, serial = _landed(tmp_path_factory)
    put(key, [_position(serial, 1, key["session_datetime"] - datetime.timedelta(minutes=10))], seq=1,
        prefix=prefix)
    _pass(daemon_module, prefix, key)
    stored = _rows(key)
    assert stored["MontageDerivation"][0]["positions_status"] == "placed"

    _pass(daemon_module, prefix, key)

    assert _rows(key) == stored
    assert derive_session(key) is False
    written, _errors = run_stage()
    assert written == 0


def test_serials_that_sql_and_python_order_differently_are_written_once(daemon_module, prefix, tmp_path_factory):
    """The montages review's M1: MySQL orders "a1" before "B2" (without case), Python after. The stored probes are
    ordered as the derivation's are, so a second derivation finds them equal and writes nothing."""
    from wl_xpreproc.montage.stage import derive_session
    from wl_xpreproc.montage.stored import read_stored

    key, serial = _landed(tmp_path_factory)
    _pass(daemon_module, prefix, key)
    put(key, [_position(serial, 1, before_t0(key)), _position("a1", 2, before_t0(key)),
              _position("B2", 3, before_t0(key))], seq=1, prefix=prefix)
    _pass(daemon_module, prefix, key)
    assert _derivation(key) == ("placed", 1)

    (montage,) = read_stored([key])[(key["subject"], key["session_datetime"])].montages
    assert [probe["serial"] for probe in montage["probes"]] == sorted([serial, "a1", "B2"])
    assert derive_session(key) is False


def test_a_session_with_intan_and_no_spikeglx_is_placed_once_its_positions_arrive(
        daemon_module, prefix, tmp_path_factory):
    """Plan decision D7: Intan is ephys, so the session waits for positions; with no SpikeGLX there is no census to
    wait for. An Intan probe is never in the census (D10): it is listed with no selection, sortable on the runs its
    position covers. A session of Intan alone, with no sync box, has no events stage to give it runs or t = 0, so
    this is the standalone Intan rig's session, the sync box beside it."""
    from wl_xpreproc.schema import core

    key, _serial = _landed(tmp_path_factory, systems=("syncbox", "rhs"))
    _pass(daemon_module, prefix, key)
    assert _derivation(key) == ("waiting", None)
    assert not core.Montage & key

    intan = new_serial()
    put(key, [_position(intan, 1, before_t0(key))], seq=1, prefix=prefix)
    _pass(daemon_module, prefix, key)

    assert _derivation(key) == ("placed", 1)
    first, second = _runs(key)
    assert _montages(key) == [(1, first["run_start_time"], second["run_stop_time"])]
    assert _probes(key) == {(1, intan): (1, None, [1, 2])}
    assert (core.MontageProbe & key).fetch1("probe_type") is None
    placed = (core.PlacedPosition & key).fetch1()
    assert (placed["probe_serial"], placed["start_s"], placed["end_s"]) == (
        intan, first["run_start_time"], second["run_stop_time"])


# ---- Reopening a fired session's positions (reopen-positions spec 2026-11-28 sections 4.2-4.3; plan D4, D6, D8,
# D9, D15, D20). ----

def _montage_rows(key, montage_id: int) -> dict:
    """A montage's own rows: `Montage`, `MontageProbe` and `MontageSortableRun`."""
    where = {**key, "montage_id": montage_id}
    return {name: sorted((_table(name) & where).to_dicts(), key=repr)
            for name in ("Montage", "MontageProbe", "MontageSortableRun")}


def _seqs(key) -> tuple:
    from wl_xpreproc.schema import core

    return (core.MontageDerivation & key).fetch1("positions_status", "positions_seq", "derived_seq")


def _reopens(key) -> dict:
    """`{positions_seq: placed_at}` of the session's reopens."""
    from wl_xpreproc.schema import request

    return {int(row["positions_seq"]): row["placed_at"]
            for row in (request.PositionSet.PositionReopen & key).to_dicts()}


def _retired(table: str, key) -> list[tuple[int, int]]:
    from wl_xpreproc.schema import core

    id_name = "montage_id" if table == "RetiredMontage" else "group_id"
    return sorted((int(row[id_name]), int(row["positions_seq"])) for row in (getattr(core, table) & key).to_dicts())


def _placed(key) -> list[tuple]:
    from wl_xpreproc.schema import core

    return [(row["insertion_number"], row["probe_serial"], row["start_s"], row["end_s"])
            for row in (core.PlacedPosition & key).to_dicts(order_by="insertion_number")]


def _ambiguous_positions(fired) -> list[dict]:
    """`serial`'s move at t = 0's minute with no gap named: the manifest's widening makes both its end and its next
    insertion touch every gap."""
    key, serial = fired["key"], fired["serial"]
    positions = moved_probe_positions(key, serial, fired["other"])
    positions[0] = {**positions[0], "ended_at": _t0(key), "end_kind": "moved"}
    positions.append(_position(serial, 4, _t0(key)))
    return positions


def _reopened_ambiguously(daemon, prefix, tmp_path_factory) -> dict:
    fired = fired_moved_probe(daemon, prefix, tmp_path_factory)
    fired["before"] = _rows(fired["key"])
    assert put(fired["key"], _ambiguous_positions(fired), seq=2, prefix=prefix,
               reopen="serial moved after run 1 too")["changed"] is True
    _pass(daemon, prefix, fired["key"])
    return fired


def test_a_reopen_keeps_what_it_does_not_change_and_retires_the_rest(daemon_module, prefix, tmp_path_factory):
    """Spec section 4.2: montage 1 is unchanged and keeps its id and rows; montage 2 is retired at the reopen's seq,
    its activations kept, and its successor takes id 3; group 1 no longer holds and is retired. `read_stored` lists
    only the current ones, and the retired ones apart."""
    from wl_xpreproc.montage.stored import read_stored
    from wl_xpreproc.schema import core, request

    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key, serial, other = fired["key"], fired["serial"], fired["other"]
    montage_1 = _montage_rows(key, 1)
    activations_2 = sorted((request.Activation & key & {"montage_id": 2}).to_dicts(), key=repr)
    assert len(activations_2) == 2

    reopen_serial_moved(daemon_module, prefix, fired)

    assert _derivation(key) == ("placed", 2)
    assert _seqs(key)[2] == 2
    assert _montage_rows(key, 1) == montage_1
    assert _retired("RetiredMontage", key) == [(2, 2)]
    first, second = _runs(key)
    assert _montages(key) == [(1, first["run_start_time"], second["run_start_time"]),
                              (2, second["run_start_time"], second["run_stop_time"]),
                              (3, second["run_start_time"], second["run_stop_time"])]
    (config,) = set(_census(key, serial))
    (other_config,) = set(_census(key, other))
    probes = _probes(key)
    assert probes[(3, serial)] == (4, config, [2])
    assert probes[(3, other)] == (3, other_config, [2])
    assert _retired("RetiredGroup", key) == [(1, 2)]
    assert not (core.SharedGroup & key) - core.RetiredGroup
    assert _reopens(key)[2] is not None
    assert _placed(key) == [(1, serial, first["run_start_time"], first["run_stop_time"]),
                            (2, other, first["run_start_time"], first["run_stop_time"]),
                            (3, other, second["run_start_time"], second["run_stop_time"]),
                            (4, serial, second["run_start_time"], second["run_stop_time"])]
    assert sorted((request.Activation & key & {"montage_id": 2}).to_dicts(), key=repr) == activations_2

    stored = read_stored([key])[(key["subject"], key["session_datetime"])]
    assert [m["montage_id"] for m in stored.montages] == [1, 3] and stored.groups == ()
    assert stored.retired_montages == ({"montage_id": 2, "positions_seq": 2, "activation_ids": tuple(
        sorted(int(a["activation_id"]) for a in activations_2))},)
    assert stored.retired_groups == ({"group_id": 1, "positions_seq": 2, "activation_ids": ()},)


def test_reopen_moved_probe_returns_its_session_and_requests(daemon_module, prefix, tmp_path_factory):
    from wl_xpreproc.schema import request

    fired = reopen_moved_probe(daemon_module, prefix, tmp_path_factory)

    assert set(fired) == {"key", "serial", "other", "canonicals", "derivative"}
    assert sorted(fired["canonicals"]) == [1, 2]
    assert (request.Activation & fired["canonicals"][2]).fetch1("role") == "canonical"
    assert (request.Activation & fired["derivative"]).fetch1("role", "montage_id") == ("derivative", 2)
    assert _derivation(fired["key"]) == ("placed", 2)


def test_an_ambiguous_reopen_keeps_the_session_open_and_the_reopen_pending(daemon_module, prefix,
                                                                           tmp_path_factory):
    """Spec section 4.2: a correction that is itself ambiguous leaves the stored montages, groups and placed
    positions untouched, lists `ambiguous` with its flags, and keeps the reopen pending; requests are refused."""
    from wl_xpreproc.responder.jobs import accept

    fired = _reopened_ambiguously(daemon_module, prefix, tmp_path_factory)
    key, before = fired["key"], fired["before"]

    assert _derivation(key)[0] == "ambiguous"
    flags = (_table("MontageDerivation.Flag") & key).to_dicts()
    assert {flag["code"] for flag in flags} == {"position_edge_ambiguous"}
    assert {(flag["probe_serial"], flag["insertion_number"], flag["edge"]) for flag in flags} == {
        (fired["serial"], 1, "end"), (fired["serial"], 4, "start")}
    after = _rows(key)
    for name in ("Montage", "MontageProbe", "MontageSortableRun", "SharedGroup", "SharedGroup.Member",
                 "SharedGroup.SortableRun", "PlacedPosition"):
        assert after[name] == before[name], name
    assert _reopens(key) == {2: None}
    assert not _retired("RetiredMontage", key) and not _retired("RetiredGroup", key)
    with pytest.raises(ValueError):
        accept(job(key, f"{key['subject']}-k-ambiguous", 1, run_numbers=[1]), prefix=prefix)


def test_the_pending_reopen_survives_an_ambiguous_pass(daemon_module, prefix, tmp_path_factory):
    fired = _reopened_ambiguously(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]
    first = _rows(key)

    _pass(daemon_module, prefix, key)

    assert _reopens(key) == {2: None}
    assert _rows(key) == first


def test_a_plain_change_while_a_reopen_is_pending_is_derived_from(daemon_module, prefix, tmp_path_factory):
    """Spec section 4.2 (amended): after an ambiguous pass, a corrected set at a higher seq is accepted without
    `reopen`, and the next pass derives from it; the retirement is at the reopen's seq (D6)."""
    fired = _reopened_ambiguously(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]

    assert put(key, moved_probe_positions(key, fired["serial"], fired["other"], serial_moved=True), seq=3,
               prefix=prefix) == {"positions_seq": 3, "changed": True}
    assert _derivation(key)[0] == "reopening"
    _pass(daemon_module, prefix, key)

    assert _seqs(key) == ("placed", 3, 3)
    assert _retired("RetiredMontage", key) == [(2, 2)]
    assert _retired("RetiredGroup", key) == [(1, 2)]
    assert _reopens(key)[2] is not None


def test_after_the_placing_pass_a_change_needs_another_reopen(daemon_module, prefix, tmp_path_factory):
    from wl_xpreproc.responder.handler import PositionsConflict

    fired = reopen_moved_probe(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]

    with pytest.raises(PositionsConflict) as raised:
        put(key, moved_probe_positions(key, fired["serial"], fired["other"]), seq=3, prefix=prefix)
    assert "a correction after firing is sent with reopen" in str(raised.value)
    assert _seqs(key) == ("placed", 2, 2)


def test_an_operators_delete_from_request_leaves_a_reopened_session_derivable(
        daemon_module, prefix, tmp_path_factory):
    """Final review M2: `wlxpp delete --from-stage Request` on a reopened session removes its requests and their
    activations, and leaves `RetiredMontage` and `RetiredGroup` (they name montages and groups, not requests).
    With no accepted request the stage derives the session again through `write()`, which deletes montages and
    groups: it deletes the retired rows first, or their foreign keys refuse it and the session fails every pass."""
    from wl_xpreproc.schema import core, request

    fired = reopen_moved_probe(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]
    assert _retired("RetiredMontage", key) == [(2, 2)] and _retired("RetiredGroup", key) == [(1, 2)]
    keys = [{"idempotency_key": name} for name in
            {*(request.Activation & key).to_arrays("request_key"), *(request.SharedActivation & key).to_arrays(
                "request_key")}]
    assert keys
    (request.Request & keys).delete(prompt=False)
    assert not request.Activation & key

    _pass(daemon_module, prefix, key)  # derives from the stored set; a foreign key's refusal would be an error here

    assert _seqs(key) == ("placed", 2, 2)
    assert _retired("RetiredMontage", key) == [] and _retired("RetiredGroup", key) == []
    ids = sorted(int(i) for i in (core.Montage & key).to_arrays("montage_id"))
    assert ids and ids == list(range(ids[0], ids[0] + len(ids)))


def test_two_corrections_before_the_pass_retire_at_the_latest_reopen(daemon_module, prefix, tmp_path_factory):
    """Review Focus 1: reopens at 2 and 3, then a plain set at 4, then one pass. It derives from seq 4's set,
    retires at seq 3 (D6), and places both reopens."""
    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key, serial, other = fired["key"], fired["serial"], fired["other"]
    corrected = moved_probe_positions(key, serial, other, serial_moved=True)
    renumbered = [*corrected[:3], {**corrected[3], "insertion_number": 5}]

    assert put(key, corrected, seq=2, prefix=prefix, reopen="serial moved after run 1 too")["changed"] is True
    assert put(key, renumbered, seq=3, prefix=prefix, reopen="its second insertion is number 5")["changed"] is True
    assert put(key, corrected, seq=4, prefix=prefix)["changed"] is True
    _pass(daemon_module, prefix, key)

    assert _seqs(key) == ("placed", 4, 4)
    assert _retired("RetiredMontage", key) == [(2, 3)]
    assert _retired("RetiredGroup", key) == [(1, 3)]
    reopens = _reopens(key)
    assert sorted(reopens) == [2, 3] and None not in reopens.values()
    assert _probes(key)[(3, serial)][0] == 4


def test_a_reopen_that_changes_no_montage_retires_nothing(daemon_module, prefix, tmp_path_factory, monkeypatch):
    """Review Focus 2: `serial`'s insertion moves within the gap before run 1. The pass places the reopen, every
    montage and group keeps its id and rows, nothing is retired, and the listed seq moves. What the stage hands
    `write_reopened` for the kept montages and group is what is stored."""
    from wl_xpreproc.montage import stage
    from wl_xpreproc.montage.stored import read_stored
    from wl_xpreproc.schema import core

    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]
    before = _rows(key)
    stored_before = read_stored([key])[(key["subject"], key["session_datetime"])]
    moved = moved_probe_positions(key, fired["serial"], fired["other"])
    moved[0] = {**moved[0], "inserted_at": before_t0(key, 20)}
    handed = []
    original = stage.write_reopened

    def recorded(session_key, stored, *args, **kwargs):
        if session_key["subject"] == key["subject"]:
            handed.append(stored)
        return original(session_key, stored, *args, **kwargs)

    monkeypatch.setattr(stage, "write_reopened", recorded)

    assert put(key, moved, seq=2, prefix=prefix, reopen="inserted earlier")["changed"] is True
    _pass(daemon_module, prefix, key)

    (stored,) = handed
    assert (stored.montages, stored.groups) == (stored_before.montages, stored_before.groups)
    assert len(stored.groups) == 1 and stored.groups[0]["electrode_config_hash"] is not None

    assert _seqs(key) == ("placed", 2, 2)
    assert not core.RetiredMontage & key and not core.RetiredGroup & key
    after = _rows(key)
    for name in ("Montage", "MontageProbe", "MontageSortableRun", "SharedGroup", "SharedGroup.Member",
                 "SharedGroup.SortableRun", "PlacedPosition"):
        assert after[name] == before[name], name
    assert _reopens(key)[2] is not None


def test_a_reopen_of_a_session_without_ephys_keeps_its_montage(daemon_module, prefix, tmp_path_factory):
    """Review Focus 3, D20: a session fixed as empty takes a reopen; the pass keeps its one montage, retires
    nothing, records the set's seqs, and requests go on."""
    from wl_xpreproc.responder.jobs import accept
    from wl_xpreproc.schema import core

    key, serial = _landed(tmp_path_factory, systems=("syncbox",))
    _pass(daemon_module, prefix, key)
    first = accept(job(key, f"{key['subject']}-k1", 1), prefix=prefix)
    montages = _rows(key)["Montage"]

    put(key, [_position(serial, 1, before_t0(key))], seq=1, prefix=prefix, reopen="the probe was in after all")
    _pass(daemon_module, prefix, key)

    assert _seqs(key) == ("not_needed", 1, 1)
    assert _rows(key)["Montage"] == montages
    assert not core.RetiredMontage & key
    assert _reopens(key)[1] is not None
    assert accept(job(key, f"{key['subject']}-k2", 1, run_numbers=[1]), prefix=prefix) != first


def test_montage_ids_stop_at_the_columns_bound(daemon_module, prefix, tmp_path_factory):
    """D8: a new montage id above 127 (`core.Montage.montage_id : tinyint`) stops that session's pass with a clear
    error, and nothing is written."""
    from wl_xpreproc.schema import core

    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]
    core.Montage.insert1({**key, "montage_id": 127, "start_s": 0.0, "end_s": 1.0})
    core.RetiredMontage.insert1({**key, "montage_id": 127, "positions_seq": 1,
                                 "retired_at": datetime.datetime(2027, 1, 1, 9, 0)})
    put(key, moved_probe_positions(key, fired["serial"], fired["other"], serial_moved=True), seq=2, prefix=prefix,
        reopen="serial moved after run 1 too")
    before = {**_rows(key), "RetiredMontage": _retired("RetiredMontage", key),
              "RetiredGroup": _retired("RetiredGroup", key)}

    try:
        report = daemon_module.run_once(prefix=prefix)

        mine = [error for error in report["errors"] if key["subject"] in error]
        assert len(mine) == 1 and "montage ids would pass 127, core.Montage.montage_id's bound" in mine[0], mine
        assert {**_rows(key), "RetiredMontage": _retired("RetiredMontage", key),
                "RetiredGroup": _retired("RetiredGroup", key)} == before
        assert _reopens(key) == {2: None}
    finally:
        # The test database is shared: left as it is, the session fails every later pass, and the daemon tests
        # that expect a pass without errors with it. Without montage 127 the next pass places the reopen.
        (core.RetiredMontage & {**key, "montage_id": 127}).delete_quick()
        (core.Montage & {**key, "montage_id": 127}).delete_quick()
    _pass(daemon_module, prefix, key)
    assert _seqs(key) == ("placed", 2, 2)


def _matched(key):
    """What a pass derives and matches for the session now: `(stored, matched, pending, set_seq)`."""
    from wl_xpreproc.montage import stage
    from wl_xpreproc.montage.rematch import rematch
    from wl_xpreproc.schema import request

    facts = stage.gather_input(key)
    derivation = stage.derive(facts)
    groups = stage.shared_groups(derivation.montages, stage._electrodes_of(derivation))
    current, current_groups = stage._current(key, facts.runs)
    matched = rematch(derivation.montages, groups, current, current_groups, *stage._max_ids(key))
    stored = stage.to_stored(stage.dataclasses.replace(derivation, montages=matched.montages), matched.groups,
                             facts.runs)
    return stored, matched, request.pending_reopens(key), facts.set_seq


def test_a_reopened_write_looks_again_under_the_lock(daemon_module, prefix, tmp_path_factory):
    """D9: `write_reopened` writes nothing when, under the derivation's lock, the set it derived from has been
    replaced, or another pass has placed the reopens it derived for."""
    from wl_xpreproc.montage.stored import write_reopened

    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key, serial, other = fired["key"], fired["serial"], fired["other"]
    put(key, moved_probe_positions(key, serial, other, serial_moved=True), seq=2, prefix=prefix,
        reopen="serial moved after run 1 too")
    stored, matched, pending, set_seq = _matched(key)
    assert (pending, set_seq) == ([2], 2) and matched.new_montages == (3,)
    renumbered = moved_probe_positions(key, serial, other, serial_moved=True)
    renumbered[3] = {**renumbered[3], "insertion_number": 5}
    put(key, renumbered, seq=3, prefix=prefix)
    before = _rows(key)

    assert write_reopened(key, stored, matched, pending=pending, set_seq=set_seq) is False
    assert _rows(key) == before and _reopens(key) == {2: None}

    _pass(daemon_module, prefix, key)
    placed = _rows(key)
    stored, matched, _pending, set_seq = _matched(key)
    assert write_reopened(key, stored, matched, pending=[2], set_seq=set_seq) is False
    assert _rows(key) == placed


def test_a_pending_write_looks_again_under_the_lock(daemon_module, prefix, tmp_path_factory):
    """D9: `write_pending` writes nothing when the set it derived from has been replaced under it."""
    from wl_xpreproc.montage import stage
    from wl_xpreproc.montage.stored import write_pending
    from wl_xpreproc.schema import request

    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]
    put(key, _ambiguous_positions(fired), seq=2, prefix=prefix, reopen="serial moved after run 1 too")
    facts = stage.gather_input(key)
    derivation = stage.derive(facts)
    assert derivation.status == "ambiguous"
    stored = stage.to_stored(derivation, (), facts.runs)
    put(key, moved_probe_positions(key, fired["serial"], fired["other"], serial_moved=True), seq=3, prefix=prefix)
    before = _rows(key)

    assert write_pending(key, stored, pending=request.pending_reopens(key), set_seq=facts.set_seq) is False
    assert _rows(key) == before


def test_a_same_set_seq_while_a_reopen_is_pending_is_listed_by_the_placing_pass(daemon_module, prefix,
                                                                                tmp_path_factory):
    """D15 and the carried requirement: a same-set `PUT` while a reopen is pending moves only
    `PositionSet.positions_seq`, so the placing pass lists that seq, and records the set's seq as `derived_seq`."""
    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]
    corrected = moved_probe_positions(key, fired["serial"], fired["other"], serial_moved=True)
    put(key, corrected, seq=2, prefix=prefix, reopen="serial moved after run 1 too")

    assert put(key, corrected, seq=3, prefix=prefix) == {"positions_seq": 3, "changed": False}
    _pass(daemon_module, prefix, key)

    assert _seqs(key) == ("placed", 3, 2)


def test_a_same_set_seq_while_a_reopen_is_pending_is_listed_by_an_ambiguous_pass(daemon_module, prefix,
                                                                                 tmp_path_factory):
    """The same for `write_pending`: the ambiguous pass lists the latest seq, and the set's seq as `derived_seq`."""
    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]
    put(key, _ambiguous_positions(fired), seq=2, prefix=prefix, reopen="serial moved after run 1 too")

    assert put(key, _ambiguous_positions(fired), seq=3, prefix=prefix) == {"positions_seq": 3, "changed": False}
    _pass(daemon_module, prefix, key)

    assert _seqs(key) == ("ambiguous", 3, 2)
