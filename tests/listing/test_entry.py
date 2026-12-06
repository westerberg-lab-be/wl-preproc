"""One landed session's entry in `GET /sessions`, built from rows made by hand
(design spec `2026-10-01-session-listing-and-run-requests-design.md` sections
2.2 and 2.4)."""

from __future__ import annotations

import dataclasses
import datetime

WHEN = datetime.datetime(2027, 7, 22, 9, 0)


def _probe(barcode, config, serial="19011110001"):
    return {"segment_id": barcode, "stream": "imec0", "probe_serial": serial, "part_number": "NP1000",
            "electrode_config_hash": config, "probe_type": "NP1000", "problem": "",
            "imro_table": f"(0,384)({config})"}


def _facts(**changes):
    """Two runs of one block each; one SpikeGLX segment spanning both."""
    from wl_xpreproc.listing.entry import SessionFacts

    facts = SessionFacts(
        subject="pico", session_datetime=WHEN, session_name="2027-07-22_01", tier="A", rejected=[],
        runs=[{"run_number": 1, "task_type": 0, "run_start_time": 1.0, "run_stop_time": 10.0, "closed": 1},
              {"run_number": 2, "task_type": 0, "run_start_time": 12.0, "run_stop_time": 20.0, "closed": 1}],
        records={1: {"task": "rf_map", "stopped_because": "every block is finished", "stop_kind": "completed"},
                 2: {"task": "fixation", "stopped_because": "stopped by jw", "stop_kind": "operator"}},
        blocks=[{"block_id": 1, "start_s": 1.004, "stop_s": 9.9},
                {"block_id": 2, "start_s": 12.004, "stop_s": 19.9}],
        block_attributes={1: {"closed": "1", "block_type": "Bt1"}, 2: {"closed": "1", "block_type": "Bt2"}},
        trial_counts={1: 3, 2: 1},
        segments=[{"segment_id": "100.nidq.bin", "start_s": 0.5, "end_s": 21.0}],
        census=[_probe("100.nidq.bin", "a" * 32)],
        electrodes={("a" * 32, "NP1000"): [0, 1, 2]},
        strobed_runs=[1, 2], strobed_blocks=[1, 2], censused=frozenset({"100.nidq.bin"}), rig_problems=[],
        rig_session=None, run_calibrations={}, warnings=[], parameter_changes=0, control_kinds={}, system_pauses=0, clock="syncbox",
        reference=None,
    )
    return dataclasses.replace(facts, **changes)


def test_a_run_lists_its_task_its_stop_its_segments_and_its_blocks():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts())
    assert (entry["session_name"], entry["tier"], entry["probes"], entry["flags"]) == (
        "2027-07-22_01", "A", ["19011110001"], [])
    first = entry["runs"][0]
    assert {name: first[name] for name in ("run_number", "task", "start_s", "end_s", "closed", "stopped_because",
                                           "stop_kind", "segments")} == {
        "run_number": 1, "task": "rf_map", "start_s": 1.0, "end_s": 10.0, "closed": True,
        "stopped_because": "every block is finished", "stop_kind": "completed", "segments": ["100.nidq.bin"]}
    assert first["blocks"] == [{"block_number": 1, "block_in_run": 1, "block_type": "Bt1", "start_s": 1.004,
                                "end_s": 9.9, "closed": True, "n_trials": 3}]
    (segment,) = entry["segments"]
    assert segment["probes"] == [{"stream": "imec0", "serial": "19011110001", "part_number": "NP1000",
                                  "probe_type": "NP1000", "electrode_config_hash": "a" * 32, "n_electrodes": 3,
                                  "electrodes": [0, 1, 2], "imro_table": f"(0,384)({'a' * 32})", "problem": ""}]


def test_a_recording_with_no_measured_run_is_listed_as_waiting():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(runs=[], records={}, strobed_runs=[]))
    assert entry["runs"] == []
    assert [flag["code"] for flag in entry["flags"]] == ["waiting_for_run_markers"]


def test_a_repeated_run_or_block_number_is_named_once():
    """A crash restart before wl-xcon's XC-026 (the requester's decision 2):
    the tables keep the first; every occurrence is in `Event`."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(strobed_runs=[1, 2, 1, 2, 1], strobed_blocks=[1, 2, 1]))
    assert [(flag["code"], flag["run_number"], flag["block_number"]) for flag in entry["flags"]] == [
        ("repeated_run_number", 1, None), ("repeated_run_number", 2, None), ("repeated_block_number", None, 1)]
    assert entry["flags"][0]["message"] == ("run number 1 appears 3 times in the recording; only the first is "
                                            "listed, and the restarted runs wait for wl-xcon's XC-026")


def test_a_run_that_stopped_before_its_first_trial_has_no_block():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(blocks=[{"block_id": 1, "start_s": 1.004, "stop_s": 9.9}],
                               strobed_blocks=[1]))
    assert entry["runs"][1]["blocks"] == []
    assert [(flag["code"], flag["run_number"]) for flag in entry["flags"]] == [("run_without_block", 2)]


def test_a_bank_change_inside_a_run_is_flagged_and_one_between_runs_is_not():
    """Runs and segments do not align: a segment boundary inside run 2 with a
    different site map is a bank change in that run; the same boundary in the
    gap between runs is not."""
    from wl_xpreproc.listing.entry import build_entry

    inside = _facts(segments=[{"segment_id": "100.nidq.bin", "start_s": 0.5, "end_s": 15.0},
                              {"segment_id": "200.nidq.bin", "start_s": 15.5, "end_s": 21.0}],
                    census=[_probe("100.nidq.bin", "a" * 32), _probe("200.nidq.bin", "b" * 32)], censused=frozenset({"100.nidq.bin", "200.nidq.bin"}),
                    electrodes={("a" * 32, "NP1000"): [0, 1, 2], ("b" * 32, "NP1000"): [384, 385, 386]})
    entry = build_entry(inside)
    assert [run["segments"] for run in entry["runs"]] == [["100.nidq.bin"], ["100.nidq.bin", "200.nidq.bin"]]
    assert [(flag["code"], flag["run_number"]) for flag in entry["flags"]] == [("bank_change_in_run", 2)]

    between = dataclasses.replace(inside, segments=[{"segment_id": "100.nidq.bin", "start_s": 0.5, "end_s": 11.0},
                                                    {"segment_id": "200.nidq.bin", "start_s": 11.5, "end_s": 21.0}])
    assert build_entry(between)["flags"] == []


def test_a_run_or_block_the_rig_did_not_name_is_flagged():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(records={1: {"task": "rf_map", "stopped_because": None, "stop_kind": None}},
                               block_attributes={1: {"closed": "0"}, 2: {"closed": "1", "block_type": "Bt2"}}))
    assert [(flag["code"], flag["run_number"], flag["block_number"]) for flag in entry["flags"]] == [
        ("block_type_unknown", 1, 1), ("task_unknown", 2, None)]
    assert entry["runs"][0]["blocks"][0]["closed"] is False


def test_a_block_in_no_run_is_flagged_when_the_session_has_runs():
    """Its run's RUN_START was lost. With no runs at all, the session is
    waiting for its run markers instead."""
    from wl_xpreproc.listing.entry import build_entry

    stray = {"block_id": 3, "start_s": 25.0, "stop_s": 26.0}
    entry = build_entry(_facts(blocks=[*_facts().blocks, stray], strobed_blocks=[1, 2, 3]))
    assert [(flag["code"], flag["block_number"]) for flag in entry["flags"]] == [("block_outside_runs", 3)]
    waiting = build_entry(_facts(runs=[], records={}, strobed_runs=[], blocks=[stray], strobed_blocks=[3]))
    assert [flag["code"] for flag in waiting["flags"]] == ["waiting_for_run_markers"]


def test_a_probe_the_census_could_not_name_is_listed_with_its_problem():
    """It is in its segment, with no site map, and among no serials; it
    cannot make a bank change."""
    from wl_xpreproc.listing.entry import build_entry

    unnamed = {"segment_id": "100.nidq.bin", "stream": "imec1", "probe_serial": None, "part_number": None,
               "electrode_config_hash": None, "probe_type": None, "problem": "the .meta names no serial (imDatPrb_sn)",
               "imro_table": None}
    entry = build_entry(_facts(census=[_probe("100.nidq.bin", "a" * 32), unnamed]))
    assert entry["segments"][0]["probes"][1] == {
        "stream": "imec1", "serial": None, "part_number": None, "probe_type": None, "electrode_config_hash": None,
        "n_electrodes": None, "electrodes": None, "imro_table": None,
        "problem": "the .meta names no serial (imDatPrb_sn)"}
    assert (entry["probes"], entry["flags"]) == (["19011110001"], [])


def test_a_session_listed_before_its_timing_and_census_has_neither():
    """The event stage is done, and the computed tables are not yet: the
    session is listed now, and again when they are."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(tier=None, segments=[], census=[], electrodes={}, censused=frozenset()))
    assert (entry["tier"], entry["segments"], entry["probes"], entry["flags"]) == (None, [], [], [])
    assert [run["segments"] for run in entry["runs"]] == [[], []]


def test_a_block_starting_just_after_its_run_is_in_it():
    """A block's start and its run's are both measured doubles
    (`core.BlockTime`, `core.Run`), compared exactly: 0.1 ms after a run
    start 12 hours in, where float32 would store both as 43000.125 (design
    spec `2026-11-17-full-precision-trial-times-design.md`)."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(
        runs=[{"run_number": 1, "task_type": 0, "run_start_time": 43000.1234, "run_stop_time": 43100.0, "closed": 1}],
        records={1: {"task": "rf_map", "stopped_because": "every block is finished", "stop_kind": "completed"}},
        blocks=[{"block_id": 1, "start_s": 43000.1235, "stop_s": 43099.9}],
        trial_counts={1: 3}, segments=[], census=[], electrodes={}, strobed_runs=[1], strobed_blocks=[1]))
    assert [block["block_number"] for block in entry["runs"][0]["blocks"]] == [1]
    assert entry["flags"] == []


def test_what_was_never_recorded_is_unknown_and_the_flags_say_only_that():
    """A session event-staged before its block closure, block type and rig
    run record were kept (final review I1): its closure is unknown, not
    false, and no flag names a cause."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(records={}, block_attributes={1: {"task_type": "0"}, 2: {"task_type": "0"}}))
    assert [block["closed"] for run in entry["runs"] for block in run["blocks"]] == [None, None]
    assert [flag["message"] for flag in entry["flags"]] == [
        "run 1 has no recorded task", "block 1 has no recorded block type",
        "run 2 has no recorded task", "block 2 has no recorded block type"]


def test_a_segment_whose_census_was_not_read_has_no_probes_yet():
    """Not read is not the same as no probe recorded (final review M4): its
    probes are null, and it raises no bank change."""
    from wl_xpreproc.listing.entry import build_entry

    unread = build_entry(_facts(census=[], electrodes={}, censused=frozenset()))
    assert unread["segments"][0]["probes"] is None
    assert (unread["probes"], unread["flags"]) == ([], [])
    assert build_entry(_facts(census=[], electrodes={}))["segments"][0]["probes"] == []


def test_a_problem_reading_the_rigs_record_is_flagged():
    """Kept by the event stage, so a run with no task says why (final review
    M2); each names the file it is about, now that the record is more than
    the runs (design spec `2026-10-14-session-kind-and-warnings-design.md`
    section 3)."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(rig_problems=["runs.jsonl line 2: not JSON",
                                             "config.json: session kind 'rehearsal' is not one of training, "
                                             "piloting, recording"]))
    assert [(flag["code"], flag["message"]) for flag in entry["flags"]] == [
        ("rig_record_problem", "the rig's record: runs.jsonl line 2: not JSON"),
        ("rig_record_problem", "the rig's record: config.json: session kind 'rehearsal' is not one of training, "
                               "piloting, recording")]


# -- What wl-xcon's record says the session was (design spec
# `2026-10-14-session-kind-and-warnings-design.md` section 4).

_SESSION_RECORD = {"session_kind": "training", "calibration_id": "rig-a-2026-10-01", "calibration_standard": 0,
                   "calibration_measured_on": "2026-10-01", "calibration_cones": {"dkl": "unit"}}


def _accepted(number, code, run_number=None, **by):
    return {"warning_number": number, "code": code, "detail": f"the {code} sentence", "accepted_in": "training,piloting",
            "session_kind": "training", "how": "open" if run_number is None else "start", "run_index": None,
            "run_number": run_number, "at": 1760000000.5, "at_local": "2026-10-09T09:00:00+02:00",
            "by_kind": None, "by_name": None, "by_account": None, "by_issuer": None, "by_token_id": None, **by}


def test_a_session_lists_its_kind_its_calibration_and_its_accepted_warnings():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(rig_session=_SESSION_RECORD, warnings=[
        _accepted(1, "default-calibration", by_kind="box", by_name="jw"),
        _accepted(2, "luminance-step", run_number=2, by_kind="member", by_name="J. W.", by_account="acct-1",
                  by_issuer="https://wl.works", by_token_id="tok-1")]))
    assert entry["session_kind"] == "training"
    assert entry["calibration"] == {"id": "rig-a-2026-10-01", "standard": False, "measured_on": "2026-10-01"}
    assert entry["accepted_warnings"] == [
        {"code": "default-calibration", "detail": "the default-calibration sentence",
         "accepted_in": ["training", "piloting"], "how": "open", "run_number": None,
         "at_local": "2026-10-09T09:00:00+02:00", "by": {"kind": "box", "name": "jw", "account": None}},
        {"code": "luminance-step", "detail": "the luminance-step sentence", "accepted_in": ["training", "piloting"],
         "how": "start", "run_number": 2, "at_local": "2026-10-09T09:00:00+02:00",
         "by": {"kind": "member", "name": "J. W.", "account": "acct-1"}}]


def test_a_warnings_acceptor_is_listed_without_the_issuer_or_the_token():
    """wl.works gets its own member's name and account; the token's id, and
    who vouched for it, stay in this repository's database (section 0,
    decision 3)."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(rig_session=_SESSION_RECORD, warnings=[
        _accepted(1, "head-free", by_kind="member", by_name="J. W.", by_account="acct-1",
                  by_issuer="https://wl.works", by_token_id="tok-1")]))
    assert "tok-1" not in str(entry) and "https://wl.works" not in str(entry)


def test_a_run_lists_its_calibration():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(run_calibrations={1: "rig-a-2026-10-01"}))
    assert [run["calibration"] for run in entry["runs"]] == ["rig-a-2026-10-01", None]


def test_a_session_wl_xcon_did_not_run_lists_no_kind_no_calibration_and_no_warnings():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts())
    assert (entry["session_kind"], entry["calibration"], entry["accepted_warnings"]) == (None, None, [])


def test_a_kind_not_recorded_lists_none_beside_a_calibration_not_recorded():
    """A `config.json` written before wl-xcon's engine build B: its row holds
    neither, and the entry lists neither."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(rig_session={**{name: None for name in _SESSION_RECORD}}))
    assert (entry["session_kind"], entry["calibration"]) == (None, None)


def test_a_session_lists_how_many_training_records_it_has_and_its_clock():
    """Design spec `2026-10-18-training-records-and-backup-clock-design.md`
    section 3.4: the parameter changes, pauses and manual rewards, counted;
    the rows are not listed. A session wl-xcon did not run lists none."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(rig_session={"session_kind": "training"}, parameter_changes=3,
                               control_kinds={"pause": 2, "resume": 3, "reward": 1, "note": 4}))
    assert entry["training_records"] == {"parameter_changes": 3, "pauses": 2, "manual_rewards": 1,
                                         "system_pauses": 0}
    assert entry["clock"] == "syncbox"
    plain = build_entry(_facts(clock=None))
    assert (plain["training_records"], plain["clock"]) == (None, None)


def test_a_session_lists_t0s_wall_time_as_stored():
    """The wall-clock time of session t = 0, as `timebase.ClockReference`
    stored it, naive UTC with its microseconds, and where it came from; both
    null until it is stored (the requester's choice of 2026-11-24)."""
    from wl_xpreproc.listing.entry import build_entry

    stored = {"reference_time": datetime.datetime(2027, 7, 22, 9, 0, 12, 504318), "reference_source": "rig_clock"}
    entry = build_entry(_facts(reference=stored))
    assert (entry["t0_datetime"], entry["t0_source"]) == ("2027-07-22T09:00:12.504318", "rig_clock")
    assert entry["session_datetime"] == "2027-07-22T09:00:00"
    plain = build_entry(_facts())
    assert (plain["t0_datetime"], plain["t0_source"]) == (None, None)


def test_the_entrys_digest_changes_when_the_stored_t0_does():
    """The listing stage hashes `build_entry`'s output, so a stored value
    that changes, or one stored for the first time, appends a change."""
    from wl_xpreproc.listing.entry import build_entry
    from wl_xpreproc.listing.stage import digest

    stored = {"reference_time": datetime.datetime(2027, 7, 22, 9, 0, 12, 504318), "reference_source": "rig_clock"}
    digests = {digest(build_entry(_facts(reference=reference))) for reference in (
        None, stored, {**stored, "reference_time": stored["reference_time"] + datetime.timedelta(microseconds=1)},
        {**stored, "reference_source": "nidq_meta"})}
    assert len(digests) == 4


def test_a_session_read_before_its_training_records_were_kept_lists_zeros():
    """The plan's Review Focus 5: a session wl-xcon ran whose event stage ran
    before part 1 has its record and no training rows, so it lists zeros,
    never null, as the protocol says."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(rig_session={"session_kind": "training"}))
    assert entry["training_records"] == {"parameter_changes": 0, "pauses": 0, "manual_rewards": 0,
                                         "system_pauses": 0}


def test_a_listed_run_carries_its_task_hash():
    from wl_xpreproc.listing.entry import build_entry

    digest = "sha256:" + "cd34" * 16
    records = {1: {"task": "rf_map", "stopped_because": None, "stop_kind": None, "task_hash": digest},
               2: {"task": "fixation", "stopped_because": None, "stop_kind": None, "task_hash": None}}
    first, second = build_entry(_facts(records=records))["runs"]
    assert (first["task_hash"], second["task_hash"]) == (digest, None)
    (without,) = [run for run in build_entry(_facts(records={}))["runs"] if run["run_number"] == 1]
    assert without["task_hash"] is None


# --- What ends before it starts is left out, flagged, and breaks no page. ---------------------------
# Design spec `2026-11-24-wl-works-requests-design.md` section 4.5.


def _where(flags):
    return [(flag["code"], flag["run_number"], flag["block_number"], flag["segment_id"]) for flag in flags]


def test_a_reversed_file_is_left_out_and_flagged():
    from wl_xpreproc.listing.entry import build_entry

    reversed_file = {"segment_id": "200.nidq.bin", "start_s": 15.0, "end_s": 14.0}
    entry = build_entry(_facts(segments=[*_facts().segments, reversed_file]))
    assert [segment["segment_id"] for segment in entry["segments"]] == ["100.nidq.bin"]
    assert [run["segments"] for run in entry["runs"]] == [["100.nidq.bin"], ["100.nidq.bin"]]
    assert _where(entry["flags"]) == [("ends_before_start", None, None, "200.nidq.bin")]
    assert entry["flags"][0]["message"] == (
        "file 200.nidq.bin ends at 14.000 s, before its start at 15.000 s: left out of this listing")


def test_a_reversed_run_is_left_out_and_flagged():
    """Its block starts between its stop and its start, so lies in no run
    that is listed: the run's blocks are not dropped with it."""
    from wl_xpreproc.listing.entry import build_entry

    runs = [_facts().runs[0], {"run_number": 2, "task_type": 0, "run_start_time": 20.0, "run_stop_time": 12.0,
                               "closed": 1}]
    entry = build_entry(_facts(runs=runs))
    assert [run["run_number"] for run in entry["runs"]] == [1]
    assert _where(entry["flags"]) == [("ends_before_start", 2, None, None), ("block_outside_runs", None, 2, None)]
    assert entry["flags"][0]["message"] == (
        "run 2 ends at 12.000 s, before its start at 20.000 s: left out of this listing")


def test_a_reversed_block_is_left_out_and_flagged():
    """Its run's other blocks are numbered without it, as the file's
    `_blocks` counts only the blocks it holds. One in no run names no run,
    and is not also flagged as outside the runs."""
    from wl_xpreproc.listing.entry import build_entry

    blocks = [{"block_id": 1, "start_s": 1.004, "stop_s": 3.0}, {"block_id": 3, "start_s": 3.5, "stop_s": 3.2},
              {"block_id": 5, "start_s": 4.0, "stop_s": 9.9}, *_facts().blocks[1:],
              {"block_id": 7, "start_s": 25.0, "stop_s": 24.0}]
    attributes = {number: {"closed": "1", "block_type": "Bt1"} for number in (1, 2, 3, 5, 7)}
    entry = build_entry(_facts(blocks=blocks, block_attributes=attributes, strobed_blocks=[1, 2, 3, 5, 7]))
    assert [(block["block_number"], block["block_in_run"]) for block in entry["runs"][0]["blocks"]] == [
        (1, 1), (5, 2)]
    assert [block["block_number"] for block in entry["runs"][1]["blocks"]] == [2]
    assert _where(entry["flags"]) == [("ends_before_start", 1, 3, None), ("ends_before_start", None, 7, None)]
    assert [flag["message"] for flag in entry["flags"]] == [
        "block 3 of run 1 ends at 3.200 s, before its start at 3.500 s: left out of this listing",
        "block 7 ends at 24.000 s, before its start at 25.000 s: left out of this listing"]


def test_a_run_whose_only_block_was_left_out_has_no_run_without_block_flag():
    """It did not stop before its first trial, which is what that flag says."""
    from wl_xpreproc.listing.entry import build_entry

    blocks = [_facts().blocks[0], {"block_id": 2, "start_s": 12.004, "stop_s": 12.002}]
    entry = build_entry(_facts(blocks=blocks))
    assert entry["runs"][1]["blocks"] == []
    assert _where(entry["flags"]) == [("ends_before_start", 2, 2, None)]


def test_equal_times_are_listed():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(blocks=[_facts().blocks[0], {"block_id": 2, "start_s": 12.004, "stop_s": 12.004}],
                               segments=[*_facts().segments, {"segment_id": "200.nidq.bin", "start_s": 21.5,
                                                              "end_s": 21.5}]))
    assert entry["flags"] == []
    assert [block["block_number"] for block in entry["runs"][1]["blocks"]] == [2]
    assert [segment["segment_id"] for segment in entry["segments"]] == ["100.nidq.bin", "200.nidq.bin"]


def test_the_rigs_pauses_are_counted_apart():
    """wl-xcon's display process pauses the session itself when it dies; those rows carry
    `by.kind` "system" and are the rig's, not a person's. A row with no actor is a person's."""
    from wl_xpreproc.listing.entry import build_entry

    # three stored pause rows (member, system, no actor), as the gather reports them: all three, and one system
    entry = build_entry(_facts(rig_session={"session_kind": "training"}, control_kinds={"pause": 3},
                               system_pauses=1))
    assert entry["training_records"]["pauses"] == 2
    assert entry["training_records"]["system_pauses"] == 1


def test_a_person_pausing_during_a_rig_pause_counts_once_each():
    """The rig's pause (carrying PAUSE's code) and the person's (event_code null), and one resume."""
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(rig_session={"session_kind": "training"},
                               control_kinds={"pause": 2, "resume": 1}, system_pauses=1))
    assert (entry["training_records"]["pauses"], entry["training_records"]["system_pauses"]) == (1, 1)


# -- Montages and shared groups (design spec `2026-11-24-montages-design.md` section 4.5; plan D10, D13). ---------

def _stored(status="placed", seq=3, flags=(), **changes):
    from wl_xpreproc.montage.stored import StoredMontages

    config = "a" * 32
    montages = (
        {"montage_id": 1, "start_s": 1.0, "end_s": 11.0,
         "probes": ({"serial": "19011110001", "insertion_number": 1, "electrode_config_hash": config,
                     "probe_type": "NP1000", "sortable_runs": (1,)},)},
        {"montage_id": 2, "start_s": 11.0, "end_s": 21.0,
         "probes": ({"serial": "19011110001", "insertion_number": 1, "electrode_config_hash": config,
                     "probe_type": "NP1000", "sortable_runs": (2,)},)},
    )
    groups = ({"group_id": 1, "serial": "19011110001", "insertion_number": 1, "electrode_config_hash": config,
               "probe_type": "NP1000", "n_electrodes": 3, "montage_ids": (1, 2), "sortable_runs": (1, 2)},)
    fields = {"status": status, "positions_seq": seq, "flags": tuple(flags), "montages": montages, "groups": groups}
    return StoredMontages(**{**fields, **changes})


def test_placed_montages_and_groups_are_listed():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(montages=_stored()))
    assert (entry["positions_status"], entry["positions_seq"]) == ("placed", 3)
    assert entry["montages"] == [
        {"montage_id": 1, "start_s": 1.0, "end_s": 11.0, "run_numbers": [1],
         "probes": [{"serial": "19011110001", "insertion_number": 1, "electrode_config_hash": "a" * 32,
                     "sortable_runs": [1]}]},
        {"montage_id": 2, "start_s": 11.0, "end_s": 21.0, "run_numbers": [2],
         "probes": [{"serial": "19011110001", "insertion_number": 1, "electrode_config_hash": "a" * 32,
                     "sortable_runs": [2]}]},
    ]
    assert entry["shared_groups"] == [
        {"group_id": 1, "serial": "19011110001", "insertion_number": 1, "montage_ids": [1, 2], "n_electrodes": 3,
         "electrodes": [0, 1, 2], "sortable_runs": [1, 2]}]


def test_waiting_and_ambiguous_list_no_montages():
    """D13: the seq is listed whatever the status; montages and groups only at placed or not_needed. The stored
    flags follow the entry's own, in order."""
    from wl_xpreproc.listing.entry import build_entry

    stored_flags = ({"code": "probe_without_position", "message": "no position for 1", "run_number": None,
                     "block_number": None, "segment_id": None},
                    {"code": "position_edge_ambiguous", "message": "edge", "run_number": 2,
                     "block_number": None, "segment_id": None})
    for status in ("waiting", "ambiguous"):
        entry = build_entry(_facts(runs=[], records={}, strobed_runs=[],
                                   montages=_stored(status=status, seq=7, flags=stored_flags)))
        assert (entry["positions_status"], entry["positions_seq"]) == (status, 7)
        assert entry["montages"] is None and entry["shared_groups"] is None
        assert [flag["code"] for flag in entry["flags"]] == [
            "waiting_for_run_markers", "probe_without_position", "position_edge_ambiguous"]
        assert entry["flags"][2]["run_number"] == 2


def test_a_session_not_yet_derived_is_waiting():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(montages=None))
    assert (entry["positions_status"], entry["positions_seq"], entry["montages"], entry["shared_groups"]) == (
        "waiting", None, None, None)


def test_a_group_without_a_channel_map_lists_null_electrodes():
    """D10: an Intan probe's channel map is read by no one here."""
    from wl_xpreproc.listing.entry import build_entry

    group = {"group_id": 1, "serial": "I1", "insertion_number": 2, "electrode_config_hash": None,
             "probe_type": None, "n_electrodes": None, "montage_ids": (1, 2), "sortable_runs": (1, 2)}
    entry = build_entry(_facts(montages=_stored(groups=(group,))))
    assert entry["shared_groups"] == [
        {"group_id": 1, "serial": "I1", "insertion_number": 2, "montage_ids": [1, 2], "n_electrodes": None,
         "electrodes": None, "sortable_runs": [1, 2]}]


def test_a_montages_runs_leave_out_what_ends_before_it_starts():
    from wl_xpreproc.listing.entry import build_entry

    runs = [{"run_number": 1, "task_type": 0, "run_start_time": 1.0, "run_stop_time": 10.0, "closed": 1},
            {"run_number": 2, "task_type": 0, "run_start_time": 12.0, "run_stop_time": 5.0, "closed": 1}]
    entry = build_entry(_facts(runs=runs, montages=_stored(status="placed")))
    first = next(m for m in entry["montages"] if m["montage_id"] == 1)
    second = next(m for m in entry["montages"] if m["montage_id"] == 2)
    assert (first["run_numbers"], second["run_numbers"]) == ([1], [])


def test_a_reopening_session_lists_no_montages():
    from wl_xpreproc.listing.entry import build_entry

    entry = build_entry(_facts(montages=_stored(status="reopening", seq=3)))
    assert (entry["positions_status"], entry["positions_seq"]) == ("reopening", 3)
    assert entry["montages"] is None and entry["shared_groups"] is None


def test_a_reopening_session_does_not_list_the_flags_an_earlier_pass_stored():
    """Task 4's ruling: they describe positions that have since been replaced."""
    from wl_xpreproc.listing.entry import build_entry

    stored_flags = ({"code": "position_edge_ambiguous", "message": "edge", "run_number": 2,
                     "block_number": None, "segment_id": None},)
    reopening = build_entry(_facts(montages=_stored(status="reopening", flags=stored_flags)))
    assert "position_edge_ambiguous" not in [flag["code"] for flag in reopening["flags"]]
    ambiguous = build_entry(_facts(montages=_stored(status="ambiguous", flags=stored_flags)))
    assert "position_edge_ambiguous" in [flag["code"] for flag in ambiguous["flags"]]


def test_retirements_and_reopens_are_listed_at_every_status():
    """D17: a retirement and a reopen are listed whatever the status, and none lists empty lists."""
    from wl_xpreproc.listing.entry import build_entry

    when = datetime.datetime(2027, 7, 22, 12, 0, 0, 5)
    retired = dict(retired_montages=({"montage_id": 2, "positions_seq": 2, "activation_ids": (0, 1)},),
                   retired_groups=({"group_id": 1, "positions_seq": 2, "activation_ids": (0,)},))
    for status in ("placed", "reopening"):
        entry = build_entry(_facts(montages=_stored(status=status, **retired),
                                   reopens=[{"positions_seq": 2, "reason": "moved too", "received_at": when}]))
        assert entry["retired_montages"] == [{"montage_id": 2, "positions_seq": 2, "activation_ids": [0, 1]}]
        assert entry["retired_groups"] == [{"group_id": 1, "positions_seq": 2, "activation_ids": [0]}]
        assert entry["reopens"] == [{"positions_seq": 2, "reason": "moved too", "at": when.isoformat()}]
    for facts in (_facts(montages=_stored()), _facts()):
        entry = build_entry(facts)
        assert (entry["retired_montages"], entry["retired_groups"], entry["reopens"]) == ([], [], [])


def test_stored_flags_carry_their_position():
    from wl_xpreproc.listing.entry import build_entry

    stored_flag = {"code": "position_edge_ambiguous", "message": "edge", "run_number": 2, "block_number": None,
                   "segment_id": None, "serial": "19011110001", "insertion_number": 3, "edge": "start"}
    entry = build_entry(_facts(runs=[], records={}, strobed_runs=[],
                               montages=_stored(status="ambiguous", flags=(stored_flag,))))
    own, stored = entry["flags"][0], entry["flags"][-1]
    assert (stored["serial"], stored["insertion_number"], stored["edge"]) == ("19011110001", 3, "start")
    assert (own["serial"], own["insertion_number"], own["edge"]) == (None, None, None)


def test_a_listed_run_carries_its_paradigm_and_config():
    """The paradigms piece (design spec `2026-12-03-paradigms-design.md` goal
    6): a run with a `core.RunConfig` row lists its fields, the JSON text
    parsed; a run without one, the old form, lists every one as null."""
    import json

    from wl_xpreproc.listing.entry import build_entry

    changed = [{"name": "reward_ml", "config": 0.2, "run": 0.25}]
    row = {"task_file": "tasks/popout_search.py", "paradigm_home": "popout",
           "paradigm_also_in": json.dumps(["attention"]), "config": "standard", "config_version": "sha256:c",
           "config_settings": json.dumps({"reward_ml": 0.2}), "config_changed_at_start": json.dumps(changed),
           "config_changed_at_end": None, "paradigm_versions": json.dumps({"popout": "sha256:d"}),
           "part_versions": json.dumps({})}
    first, second = build_entry(_facts(run_configs={1: row}))["runs"]
    assert (first["task_file"], first["paradigm_home"], first["paradigm_also_in"]) == (
        "tasks/popout_search.py", "popout", ["attention"])
    assert (first["config"], first["config_version"], first["config_settings"]) == (
        "standard", "sha256:c", {"reward_ml": 0.2})
    assert (first["config_changed_at_start"], first["config_changed_at_end"]) == (changed, None)
    assert (first["paradigm_versions"], first["part_versions"]) == ({"popout": "sha256:d"}, {})
    names = ("task_file", "paradigm_home", "paradigm_also_in", "config", "config_version", "config_settings",
             "config_changed_at_start", "config_changed_at_end", "paradigm_versions", "part_versions")
    assert all(second[name] is None for name in names)


def test_a_demo_is_listed_as_one_and_a_session_that_is_not_as_null():
    """The demo marking (design spec `2026-12-05-demo-marking-design.md` goal 3)."""
    from wl_xpreproc.listing.entry import build_entry

    row = {"gaze": "mouse", "noise_deg": 0.02, "stand_in_housings": 1}
    assert build_entry(_facts(demo=row))["demo"] == {"gaze": "mouse", "noise_deg": 0.02, "stand_in_housings": True}
    assert build_entry(_facts())["demo"] is None
    unread = {"gaze": None, "noise_deg": None, "stand_in_housings": None}
    assert build_entry(_facts(demo=unread))["demo"] == unread
