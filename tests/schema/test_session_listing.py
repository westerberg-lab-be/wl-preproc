"""The landed-session listing's entries, read from what one daemon pass
measured (design spec `2026-10-01-session-listing-and-run-requests-design.md`
section 2). Subjects and dates checked unclaimed across `tests/` on
2026-10-01."""

from __future__ import annotations

import pytest

from tests.schema.test_spikeglx_restart import RESTART, _session


@pytest.fixture(scope="module")
def listed(dj_conn, prefix, tmp_path_factory):
    """Two sessions, then one daemon pass. `runs`: its blocks wrapped in
    runs, run 1 faulted (its block unclosed), and SpikeGLX restarted at 11 s
    with a new bank, inside run 2. `plain`: no run markers."""
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    sessions = {
        "runs": _session(tmp_path_factory, subject="sllist1", session_id="2025-07-21_01", runs=True,
                         unclosed_blocks=[1], spikeglx_restart={**RESTART, "probe_bank": 1},
                         rig_record={"session_kind": "recording", "warnings": [
                             {"code": "default-calibration"},
                             {"code": "luminance-step", "run": 1, "how": "start",
                              "by": {"kind": "member", "name": "J. W.", "account": "acct-1",
                                     "issuer": "https://wl.works", "token_id": "tok-1"}}],
                             "changes": [{"trial": 1}],
                             "controls": [{"trial": 2}, {"trial": 2, "kind": "resume", "event_code": 4132},
                                          {"trial": 3, "kind": "note", "event_code": None},
                                          {"trial": 4, "kind": "reward", "event_code": 4134}]}),
        "plain": _session(tmp_path_factory, subject="sllist2", session_id="2025-07-22_01"),
        "rigpause": _session(tmp_path_factory, subject="sllist3", session_id="2025-07-23_01", runs=True,
                             rig_record={"session_kind": "recording", "controls": [
                                 {"trial": 2, "by": {"kind": "member", "name": "J. W."}},
                                 {"trial": 2, "by": {"kind": "system", "name": "display"}},
                                 {"trial": 3, "by": None, "event_code": None},
                                 {"trial": 3, "kind": "resume", "event_code": 4132,
                                  "by": {"kind": "system", "name": "display"}}]}),
    }
    daemon.run_once(prefix=prefix)
    return sessions


def test_an_entry_reads_what_the_daemon_measured(listed):
    from wl_xpreproc.listing.entry import session_entry
    from wl_xpreproc.schema import ephys

    recipe, key = listed["runs"]
    entry = session_entry(key)
    assert (entry["subject"], entry["session_name"], entry["probes"]) == (
        "sllist1", recipe.session_id, [recipe.probe_serial])
    assert entry["tier"] in ("A", "B", "C", "D")
    assert [(run["run_number"], run["task"], run["closed"], run["stop_kind"]) for run in entry["runs"]] == [
        (1, recipe.blocks[0].task_type.name.lower(), False, "fault"),
        (2, recipe.blocks[1].task_type.name.lower(), True, "completed")]
    assert [[(block["block_number"], block["block_type"], block["closed"], block["n_trials"])
             for block in run["blocks"]] for run in entry["runs"]] == [[(1, "block-1", False, 3)],
                                                                      [(2, "block-2", True, 1)]]
    first, second = entry["segments"]
    assert [run["segments"] for run in entry["runs"]] == [[first["segment_id"]],
                                                          [first["segment_id"], second["segment_id"]]]
    census = sorted((ephys.ProbeCensus.Probe & key).to_dicts(),
                    key=lambda part: [segment["start_s"] for segment in entry["segments"]
                                      if segment["segment_id"] == part["segment_id"]])
    assert [segment["probes"][0]["imro_table"] for segment in entry["segments"]] == [
        part["imro_table"] for part in census]
    assert [segment["probes"][0]["electrodes"][0] for segment in entry["segments"]] == [0, 384]
    assert [(flag["code"], flag["run_number"]) for flag in entry["flags"]] == [("bank_change_in_run", 2)]


def test_an_entry_carries_what_wl_xcons_record_says_the_session_was(listed):
    """Through one daemon pass: the kind, the calibration the session and each
    run ran against, and each accepted warning, its run as the measured run's
    number and its acceptor without the token (design spec
    `2026-10-14-session-kind-and-warnings-design.md` section 4)."""
    from wl_xpreproc.listing.entry import session_entry

    recipe, key = listed["runs"]
    entry = session_entry(key)
    calibration = recipe.rig_record.calibration_id
    assert (entry["session_kind"], entry["calibration"]) == (
        "recording", {"id": calibration, "standard": False, "measured_on": "2027-03-01"})
    assert [run["calibration"] for run in entry["runs"]] == [calibration, calibration]
    assert [(warning["code"], warning["run_number"], warning["by"]) for warning in entry["accepted_warnings"]] == [
        ("default-calibration", None, {"kind": "box", "name": "synth", "account": None}),
        ("luminance-step", 2, {"kind": "member", "name": "J. W.", "account": "acct-1"})]
    assert "tok-1" not in str(entry)
    plain = session_entry(listed["plain"][1])
    assert (plain["session_kind"], plain["calibration"], plain["accepted_warnings"]) == (None, None, [])


def test_an_entry_counts_the_training_records_and_names_its_clock(listed):
    """Through one daemon pass (design spec
    `2026-10-18-training-records-and-backup-clock-design.md` section 3.4): a
    change, a pause and a manual reward, counted from the database; the
    resume and the note are in neither count. A session wl-xcon did not run
    has none to count, and the sync box kept time in both."""
    from wl_xpreproc.listing.entry import session_entry

    _recipe, key = listed["runs"]
    entry = session_entry(key)
    assert entry["training_records"] == {"parameter_changes": 1, "pauses": 1, "manual_rewards": 1,
                                         "system_pauses": 0}
    assert entry["clock"] == "syncbox"
    plain = session_entry(listed["plain"][1])
    assert (plain["training_records"], plain["clock"]) == (None, "syncbox")


def test_the_listing_does_not_read_the_colour_model_it_does_not_list(listed, monkeypatch):
    """`calibration_cones` is a blob the listing never shows; reading it for
    every listed session on every pass is work for nothing (the session
    kind's deferred minor 4)."""
    import datajoint as dj

    from wl_xpreproc.listing.entry import gather_all

    keys = [key for _recipe, key in listed.values()]
    connection, sent = dj.conn(), []
    real = connection.query

    def capturing(query, *args, **kwargs):
        sent.append(query)
        return real(query, *args, **kwargs)

    monkeypatch.setattr(connection, "query", capturing)
    gather_all(keys)
    monkeypatch.undo()
    assert any("session_kind" in query for query in sent)
    assert not any("calibration_cones" in query for query in sent)


def test_one_sessions_entry_is_found_by_its_key_in_any_form_mysql_compares(listed):
    """Its time as text too, as the per-session reading took it (the M9
    review's M1); a session that has not landed is named."""
    from wl_xpreproc.listing.entry import session_entry

    _recipe, key = listed["runs"]
    assert session_entry({**key, "session_datetime": key["session_datetime"].isoformat(sep=" ")}) == session_entry(key)
    with pytest.raises(LookupError, match="^no landed session sllist1 at 2001-07-21 09:00:00$"):
        session_entry({**key, "session_datetime": key["session_datetime"].replace(year=2001)})


def test_a_session_without_run_markers_is_listed_waiting(listed):
    from wl_xpreproc.listing.entry import session_entry

    _recipe, key = listed["plain"]
    entry = session_entry(key)
    assert entry["runs"] == []
    assert [flag["code"] for flag in entry["flags"]] == ["waiting_for_run_markers"]


def test_a_block_with_no_stored_trial_lists_none(listed):
    """Its BLOCK_START was strobed, and its run stopped, or every trial in it
    was refused, before a trial was stored. Trials are counted in the
    database (the listing's M9), where a count over a join that keeps every
    block counts one for a block it matched to nothing (the M9 review's C1).
    Removed again before the change log's tests."""
    from wl_xpreproc.listing.entry import session_entry
    from wl_xpreproc.schema import core, pipeline

    _recipe, key = listed["runs"]
    run = (core.Run & key & {"run_number": 2}).fetch1()
    start = (run["run_start_time"] + run["run_stop_time"]) / 2
    block = {**key, "block_id": 77}
    core.insert_blocks([{**block, "start_s": start, "stop_s": start + 0.01}])
    try:
        (second,) = [run for run in session_entry(key)["runs"] if run["run_number"] == 2]
        assert [(block["block_number"], block["n_trials"]) for block in second["blocks"]] == [(2, 1), (77, 0)]
    finally:
        (core.BlockTime & block).delete_quick()
        (pipeline.trial.Block & block).delete_quick()



def test_get_sessions_lists_each_logged_session_as_it_stands_and_its_cursor(listed, prefix):
    from wl_xpreproc.listing.entry import session_entry
    from wl_xpreproc.responder.sessions import list_sessions
    from wl_xpreproc.schema import ingest

    listing = list_sessions(None, prefix=prefix)
    assert listing["cursor"] == max(ingest.SessionChange.to_arrays("change_seq"))
    by_subject = {entry["subject"]: entry for entry in listing["sessions"]}
    for _recipe, key in listed.values():
        assert by_subject[key["subject"]] == session_entry(key)
    assert list_sessions(listing["cursor"], prefix=prefix) == {"cursor": listing["cursor"], "sessions": []}


# -- The change log and the listing stage (section 2.1). Run after the
# entries' tests: these append changes and restore what they change.


def _changes(key):
    from wl_xpreproc.schema import ingest

    return (ingest.SessionChange & key).to_dicts(order_by="change_seq")


def test_one_pass_logs_each_listed_session_once_with_its_entrys_digest(listed):
    from wl_xpreproc.listing.entry import session_entry
    from wl_xpreproc.listing.stage import digest

    for _recipe, key in listed.values():
        (change,) = _changes(key)
        assert change["digest"] == digest(session_entry(key))


def test_an_unchanged_entry_is_not_logged_again(listed):
    from wl_xpreproc.listing.stage import run_stage

    before = {name: len(_changes(key)) for name, (_recipe, key) in listed.items()}
    _appended, errors = run_stage()
    assert errors == []
    assert {name: len(_changes(key)) for name, (_recipe, key) in listed.items()} == before


def test_a_fact_that_arrives_later_lists_the_session_again(listed, prefix):
    """A rejected segment recorded after the first listing changes the entry,
    so that session alone is logged again; removing it logs it once more."""
    from wl_xpreproc.listing.stage import run_stage
    from wl_xpreproc.schema import core

    _recipe, key = listed["runs"]
    _plain, other = listed["plain"]
    row = {**key, "system": "spikeglx", "file_path": "late/run_g9_t0.nidq.bin", "reason": "late"}
    from wl_xpreproc.responder.sessions import list_sessions
    from wl_xpreproc.schema import ingest

    before, other_before = len(_changes(key)), len(_changes(other))
    cursor = max(ingest.SessionChange.to_arrays("change_seq"))
    core.RejectedSegment.insert1(row)
    try:
        run_stage()
        assert (len(_changes(key)), len(_changes(other))) == (before + 1, other_before)
    finally:
        (core.RejectedSegment & row).delete_quick()
    run_stage()
    assert len(_changes(key)) == before + 2
    # A reader holding the cursor from before sees that session alone.
    assert [entry["subject"] for entry in list_sessions(cursor, prefix=prefix)["sessions"]] == ["sllist1"]


def test_a_pass_leaves_the_listing_to_a_process_holding_its_lock(listed, prefix):
    from tests.schema.test_request import _raw_connection
    from wl_xpreproc import daemon
    from wl_xpreproc.nwb.lock import lock_name
    from wl_xpreproc.schema import core

    _recipe, key = listed["runs"]
    row = {**key, "system": "spikeglx", "file_path": "late/run_g8_t0.nidq.bin", "reason": "late"}
    before = len(_changes(key))
    core.RejectedSegment.insert1(row)
    other = _raw_connection()
    try:
        with other.cursor() as cursor:
            cursor.execute("SELECT GET_LOCK(%s, 0)", (lock_name(prefix, "listing"),))
            assert cursor.fetchone()[0] == 1
        report = daemon.run_once(prefix=prefix)
    finally:
        other.close()
        (core.RejectedSegment & row).delete_quick()
    assert len(_changes(key)) == before
    assert any(error.startswith("SessionChange: another wlxpp process holds the listing lock")
               for error in report["errors"])



def test_a_session_whose_entry_fails_is_named_in_the_error(listed, prefix, monkeypatch):
    """GET /sessions still answers 500, which wl.works retries, and the error
    names the session (final review M5)."""
    from wl_xpreproc.listing import entry
    from wl_xpreproc.responder.sessions import list_sessions

    real = entry.build_entry

    def broken(facts):
        if facts.subject == "sllist2":
            raise KeyError("imro_table")
        return real(facts)

    monkeypatch.setattr(entry, "build_entry", broken)
    with pytest.raises(RuntimeError, match=r"^session sllist2 at 2025-07-22T09:00:00: KeyError: 'imro_table'$"):
        list_sessions(None, prefix=prefix)


def test_a_stage_that_cannot_read_reports_it_instead_of_raising(listed, monkeypatch):
    """So the daemon's later stages still run (final review M7)."""
    from wl_xpreproc.listing import stage

    def broken():
        raise RuntimeError("the database went away")

    monkeypatch.setattr(stage, "listable", broken)
    assert stage.run_stage() == (0, ["SessionChange: the listing stage could not read the sessions: "
                                     "RuntimeError: the database went away"])


# -- What a pass costs (the listing's M9). Every pass builds every listed
# session's entry, so its reads must not grow with the sessions it lists.


def test_the_stage_reads_each_table_once_however_many_sessions_it_lists(listed, monkeypatch, selects):
    from wl_xpreproc.listing import stage

    keys = [key for _recipe, key in listed.values()]

    def stage_over(chosen):
        def call():
            with monkeypatch.context() as patched:
                patched.setattr(stage, "listable", lambda: chosen)
                assert stage.run_stage()[1] == []
        return call

    selects(stage_over(keys))
    assert selects(stage_over(keys[:1])) == selects(stage_over(keys))


def test_get_sessions_reads_each_table_once_however_many_sessions_it_lists(listed, prefix, selects):
    """The cursors are chosen from the change log so that one, then two,
    sessions changed after them."""
    from wl_xpreproc.responder.sessions import list_sessions
    from wl_xpreproc.schema import ingest

    changes = ingest.SessionChange.to_dicts(order_by="change_seq DESC")
    after, seen = {}, set()
    for change in changes:
        seen.add((change["subject"], change["session_datetime"]))
        after.setdefault(len(seen), change["change_seq"] - 1)
    assert {1, 2} <= set(after)

    def listing_since(since, sessions):
        def call():
            assert len(list_sessions(since, prefix=prefix)["sessions"]) == sessions
        return call

    selects(listing_since(after[2], 2))
    assert selects(listing_since(after[1], 1)) == selects(listing_since(after[2], 2))


def test_the_rigs_pauses_are_counted_from_stored_rows_apart_from_a_persons(listed):
    """A member's pause, the rig's own (`by.kind` "system") and one with no actor, landed and read back:
    the person's two are `pauses`, the rig's is `system_pauses`."""
    from wl_xpreproc.listing.entry import session_entry

    entry = session_entry(listed["rigpause"][1])
    assert (entry["training_records"]["pauses"], entry["training_records"]["system_pauses"]) == (2, 1)
    assert session_entry(listed["runs"][1])["training_records"]["system_pauses"] == 0


def test_the_listing_carries_the_derived_montages(dj_conn, prefix, tmp_path_factory):
    """Through one pass: the montage the stage stored, listed with the seq it was derived from."""
    from tests.identities import new_animal, new_serial
    from tests.positions import before_t0, land, put
    from wl_xpreproc import daemon
    from wl_xpreproc.listing.entry import session_entry
    from wl_xpreproc.schema import core

    daemon.activate_all(prefix=prefix)
    session = new_animal().session()
    serial = new_serial()
    key = land(tmp_path_factory, systems=("syncbox", "spikeglx"), subject=session.subject,
               session_id=session.session_id, session_datetime=session.session_datetime, probe_serial=serial)
    daemon.run_once(prefix=prefix)
    waiting = session_entry(key)
    assert (waiting["positions_status"], waiting["positions_seq"], waiting["montages"]) == ("waiting", None, None)

    put(key, [{"serial": serial, "insertion_number": 1, "inserted_at": before_t0(key)}], seq=1, prefix=prefix)
    report = daemon.run_once(prefix=prefix)
    assert not [error for error in report["errors"] if key["subject"] in error]

    entry = session_entry(key)
    assert (entry["positions_status"], entry["positions_seq"]) == ("placed", 1)
    (montage,) = entry["montages"]
    assert [probe["insertion_number"] for probe in montage["probes"]] == [1]
    assert [probe["serial"] for probe in montage["probes"]] == [serial]
    assert montage["run_numbers"] == [run["run_number"] for run in entry["runs"]]
    assert entry["positions_seq"] == (core.MontageDerivation & key).fetch1("positions_seq")
    assert entry["shared_groups"] == []  # one montage shares nothing


def test_a_retired_montage_names_its_unbuilt_activations(dj_conn, prefix, tmp_path_factory):
    """Spec section 4.4 (amended): activation 1 of montage 2 is the derivative, never built, and has no `GET /nwb`
    entry; the listing states it. Montages 1 and 3 and the reopen with its reason are listed, placed."""
    from tests.positions import reopen_moved_probe
    from wl_xpreproc import daemon
    from wl_xpreproc.listing.entry import session_entry

    daemon.activate_all(prefix=prefix)
    fired = reopen_moved_probe(daemon, prefix, tmp_path_factory)

    entry = session_entry(fired["key"])
    assert entry["retired_montages"] == [{"montage_id": 2, "positions_seq": 2, "activation_ids": [0, 1]}]
    assert [montage["montage_id"] for montage in entry["montages"]] == [1, 3]
    assert [(reopen["positions_seq"], reopen["reason"]) for reopen in entry["reopens"]] == [
        (2, "serial moved after run 1 too")]
    assert entry["positions_status"] == "placed"
