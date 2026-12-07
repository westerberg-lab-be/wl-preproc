"""Placing wl-xcon's training records on the session's clock: each row by the
code its act strobed, and a control that strobed nothing through the rig's
clock fit (design spec `2026-10-18-training-records-and-backup-clock-design.md`
section 3.3, amendment 2)."""

from __future__ import annotations

import random

import pytest

# The rig's anchored wall clock at session t = 0, POSIX seconds, and its rate.
ZERO = 1_773_478_790.0
DRIFT_PPM = 20.0


def _rig(session_s: float, jitter: float = 0.0) -> float:
    return ZERO + session_s * (1 + DRIFT_PPM / 1e6) + jitter


def _change(line, code=4130, coded=True):
    from wl_xpreproc.events.rigrecords import ParameterChange

    return ParameterChange(line=line, sequence=line, name="reward_ml", was="0.2", now="0.25", run_index=0,
                           event_code=code, coded=coded, by_kind="box", by_name="rig-a", by_account=None,
                           by_issuer=None, by_token_id=None, row="{}")


def _control(line, kind="pause", code=4131, at=None, coded=True):
    from wl_xpreproc.events.rigrecords import Control

    return Control(line=line, kind=kind, at=at, at_local=None, trial_index=line, run_index=0, event_code=code,
                   coded=coded, detail="{}", by_kind="box", by_name="rig-a", by_account=None, by_issuer=None,
                   by_token_id=None, row="{}")


def _records(changes=(), controls=()):
    from wl_xpreproc.events.rigrecords import RigRecords

    return RigRecords(changes=tuple(changes), controls=tuple(controls), problems=())


def test_the_sessions_codes_are_its_simple_events_by_number_not_a_payloads_words():
    """A payload word equal to a framework code's number is not that code:
    `decode_stream` reads payloads by position, and only its simple events
    are codes a row can have strobed."""
    from wl_xpreproc.contracts.events import Escape, decode_stream, encode_payload
    from wl_xpreproc.events.rigtiming import code_times

    words = [(1.0, 4130), *((2.0 + 0.001 * i, word) for i, word in enumerate(encode_payload(
        Escape.TRIAL_NUMBER, [0, 4130]))), (3.0, 4131), (4.0, 4130)]
    assert code_times(decode_stream(words)) == {4130: [1.0, 4.0], 4131: [3.0]}


def test_each_row_takes_the_time_of_its_numbers_occurrence_in_order():
    """The n-th row of a file carrying a number takes the n-th occurrence of
    that number; each file's rows are counted alone."""
    from wl_xpreproc.events.rigtiming import time_records

    codes = {4130: [10.0, 20.0], 4131: [12.0, 30.0], 4132: [14.0], 4134: [13.0]}
    timing = time_records(_records(
        changes=[_change(1), _change(2)],
        controls=[_control(1), _control(2, "reward", 4134), _control(3, "resume", 4132), _control(4)]), codes, [])
    assert timing.changes == (10.0, 20.0)
    assert timing.controls == ((12.0, "code"), (13.0, "code"), (14.0, "code"), (30.0, "code"))
    assert timing.problems == ()


def test_a_count_that_disagrees_leaves_that_numbers_rows_untimed_and_names_both_counts():
    """A code the recording lost, or one strobed with no row (wl-xcon's
    corrections 2 and 3), leaves that number's rows untimed; the other
    numbers' rows are timed."""
    from wl_xpreproc.events.rigtiming import time_records

    codes = {4130: [10.0, 20.0, 25.0], 4131: [12.0], 4134: [13.0, 15.0]}
    timing = time_records(_records(
        changes=[_change(1), _change(2)],
        controls=[_control(1), _control(2, "reward", 4134)]), codes, [])
    assert timing.changes == (None, None)
    assert timing.controls == ((12.0, "code"), (None, None))
    assert timing.problems == (
        "parameter_changes.jsonl: 2 rows carry code 4130 and the recording holds 3, so none of them is timed",
        "controls.jsonl: 1 row carries code 4134 and the recording holds 2, so it is not timed",
    )


def test_a_tasks_own_code_with_a_framework_codes_number_untimes_that_numbers_rows():
    """The plan's Review Focus 4: a task's mark strobing `PARAM_CHANGED`'s
    number (wl-xcon's XC-382, a load-time warning there) is one more such
    code than the change log has rows, so no change is timed by it; the
    pause, another number, still is."""
    from wl_xpreproc.events.rigtiming import time_records

    timing = time_records(_records(changes=[_change(1), _change(2)], controls=[_control(1)]),
                          {4130: [5.0, 10.0, 20.0], 4131: [12.0]}, [])
    assert (timing.changes, timing.controls) == ((None, None), ((12.0, "code"),))
    assert timing.problems == (
        "parameter_changes.jsonl: 2 rows carry code 4130 and the recording holds 3, so none of them is timed",)


def test_a_row_that_does_not_say_its_code_is_untimed():
    """Amendment 2: written before wl-xcon carried `event_code`, it is
    unknown, so neither joined nor fitted; one problem per file."""
    from wl_xpreproc.events.rigtiming import time_records

    timing = time_records(_records(changes=[_change(1, None, coded=False), _change(2, None, coded=False)],
                                   controls=[_control(1, "note", None, at=_rig(5.0), coded=False)]),
                          {4130: [10.0]}, [(_rig(0.0), 0.0), (_rig(100.0), 100.0)])
    assert (timing.changes, timing.controls) == ((None, None), ((None, None),))
    assert timing.problems == (
        "parameter_changes.jsonl: 2 rows do not say which code they strobed, so they are not timed",
        "controls.jsonl: 1 row does not say which code it strobed, so it is not timed",
    )


def test_a_control_that_strobed_nothing_is_timed_through_the_rigs_clock():
    """The run rows' instants and the coded controls' instants, against
    their codes, fit the rig's clock; a note, which strobes nothing, is
    timed through it."""
    from wl_xpreproc.events.rigtiming import time_records

    timing = time_records(_records(controls=[_control(1, at=_rig(12.0)), _control(2, "note", None, at=_rig(40.0))]),
                          {4131: [12.0]}, [(_rig(0.0), 0.0), (_rig(60.0), 60.0)])
    assert timing.controls[0] == (12.0, "code")
    time, source = timing.controls[1]
    assert source == "rig_clock" and time == pytest.approx(40.0, abs=1e-6)
    clock = timing.clock
    assert (clock.n_matched, clock.drift_ppm, clock.rig_at_zero) == (3, pytest.approx(DRIFT_PPM, abs=0.01),
                                                                     pytest.approx(ZERO, abs=1e-5))
    assert timing.problems == ()


def test_the_rigs_clock_is_fitted_within_its_stated_jitter():
    """Spec section 10, item 10: instants stamped up to 5 ms either side of
    their codes (`synth/peripherals.py`'s `RIG_STAMP_JITTER_S`), over a short
    session and an hour, fit within the limit, the drift found to the ppm
    the jitter allows."""
    from wl_xpreproc.events.rigtiming import RIG_CLOCK_LIMIT_S, fit_rig_clock

    generator = random.Random(20271018)
    for duration_s, n in ((15.0, 4), (3600.0, 60)):
        times = sorted(generator.uniform(0.0, duration_s) for _ in range(n - 2)) + [0.0, duration_s]
        clock = fit_rig_clock([(_rig(time, generator.uniform(-0.005, 0.005)), time) for time in times])
        assert clock.residual_ms_max <= 10.0 < RIG_CLOCK_LIMIT_S * 1e3
        assert clock.drift_ppm == pytest.approx(DRIFT_PPM, abs=0.01 / duration_s * 1e6)


def test_a_rig_clock_re_anchored_mid_session_has_no_fit():
    """A resumed session's process anchors the rig's clock again; one line
    cannot follow the step, so there is no fit, and the controls that needed
    it say why."""
    from wl_xpreproc.events.rigtiming import time_records

    step = 2.0
    instants = [(_rig(0.0), 0.0), (_rig(30.0), 30.0), (_rig(40.0) + step, 40.0), (_rig(90.0) + step, 90.0)]
    timing = time_records(_records(controls=[_control(1, "note", None, at=_rig(50.0) + step),
                                             _control(2, "schedule", None, at=_rig(60.0) + step)]), {}, instants)
    assert timing.clock is None
    assert timing.controls == ((None, None), (None, None))
    (problem,) = timing.problems
    assert problem.startswith("controls.jsonl: 2 rows strobed nothing, and the rig's clock could not be fitted "
                              "to the recording (its instants miss their codes by up to ")
    assert problem.endswith(" s, past the 0.05 s limit), so they are not timed")


def test_a_rig_whose_instants_do_not_advance_or_run_backwards_has_no_fit():
    """The final review's M2: instants that do not advance divided by a rate
    of zero, failing the session's events stage on every pass; two that run
    backwards, as two killed processes across a backward re-anchor leave,
    timed a note 100 s before the session. Neither is a clock."""
    from wl_xpreproc.events.rigtiming import fit_rig_clock

    assert fit_rig_clock([(ZERO, 0.0), (ZERO, 10.0), (ZERO, 20.0)]) == (
        "its instants do not advance with the recording's")
    assert fit_rig_clock([(ZERO + 50.0, 0.0), (ZERO, 50.0)]) == "its instants do not advance with the recording's"


def test_a_rate_no_clock_runs_at_has_no_fit():
    """Two instants always fit exactly, so a step in the rig's clock between
    them shows as a rate, not a miss: 3 s over 10 s is 300,000 ppm."""
    from wl_xpreproc.events.rigtiming import fit_rig_clock

    assert fit_rig_clock([(_rig(0.0), 0.0), (_rig(10.0) + 3.0, 10.0)]) == (
        "its instants run +300,020 ppm against the recording's, past the 1,000 ppm a clock may")


def test_fewer_than_two_matched_instants_is_no_fit():
    from wl_xpreproc.events.rigtiming import fit_rig_clock

    assert fit_rig_clock([]) == "none of its instants matched a code"
    assert fit_rig_clock([(_rig(3.0), 3.0)]) == "only 1 of its instants matched a code, and a fit needs 2"
    assert fit_rig_clock([(_rig(3.0), 3.0), (_rig(3.0) + 0.001, 3.0)]) == (
        "its instants matched codes at a single time")


def test_the_measured_runs_give_the_rigs_start_and_end_instants():
    """Each run's start row against its measured `RUN_START`; its end row
    against its `RUN_END`, only when the run closed: a run that faulted sent
    none, and its stop is its last event."""
    from wl_xpreproc.events.rigruns import RigRun
    from wl_xpreproc.events.rigtiming import run_instants

    runs = [RigRun(number=1, task=None, stopped_because=None, stop_kind=None, start_at=_rig(0.5), end_at=_rig(9.5)),
            RigRun(number=2, task=None, stopped_because=None, stop_kind=None, start_at=_rig(10.0),
                   end_at=_rig(15.0)),
            RigRun(number=3, task=None, stopped_because=None, stop_kind=None, start_at=_rig(16.0), end_at=None),
            RigRun(number=4, task=None, stopped_because=None, stop_kind=None, start_at=_rig(20.0),
                   end_at=_rig(25.0))]
    measured = {1: (0.5, 9.5), 2: (10.0, None), 3: (16.0, 18.0)}
    assert run_instants(runs, measured) == [(_rig(0.5), 0.5), (_rig(9.5), 9.5), (_rig(10.0), 10.0),
                                            (_rig(16.0), 16.0)]


def _c3_change(line, code=4130, at=None, coded=True):
    """A change row as wl-xcon's engine build C3 writes it, with its instant."""
    import dataclasses

    return dataclasses.replace(_change(line, code, coded), at=at)


def test_a_change_that_strobed_nothing_is_timed_through_the_rigs_clock():
    """Design spec `2026-11-07-rig-record-fields-design.md` section 7: a clear
    or a switch, written to the change log since C3, strobes nothing, and is
    timed as such a control is."""
    from wl_xpreproc.events.rigtiming import time_records

    instants = [(_rig(0.0), 0.0), (_rig(100.0), 100.0)]
    timing = time_records(_records(changes=[_c3_change(1, code=None, at=_rig(40.0))]), {}, instants)
    assert timing.changes[0] == pytest.approx(40.0, abs=1e-6)
    assert timing.problems == ()
    unfitted = time_records(_records(changes=[_c3_change(1, code=None, at=_rig(40.0))]), {}, [])
    assert unfitted.changes == (None,)
    assert unfitted.problems == ("parameter_changes.jsonl: 1 row strobed nothing, and the rig's clock could not be "
                                 "fitted to the recording (none of its instants matched a code), so it is not timed",)


def test_a_coded_change_joins_the_clock_fit_unless_with_it_the_fit_would_fail():
    """Its instant and its code are one more pair, as a coded control's are;
    a change whose instant misses its code past the fit's limit is left out
    of the fit, never leaving untimed what was timed before."""
    from wl_xpreproc.events.rigtiming import time_records

    instants = [(_rig(0.0), 0.0), (_rig(100.0), 100.0)]
    joined = time_records(_records(changes=[_c3_change(1, at=_rig(50.0))]), {4130: [50.0]}, instants)
    assert joined.clock.n_matched == 3 and joined.problems == ()
    late = time_records(_records(changes=[_c3_change(1, at=_rig(50.0) + 1.0),
                                          _c3_change(2, code=None, at=_rig(60.0))]), {4130: [50.0]}, instants)
    assert late.clock.n_matched == 2
    assert late.changes[0] == 50.0 and late.changes[1] == pytest.approx(60.0, abs=1e-6)
    assert late.problems == ("parameter_changes.jsonl: with its rows the rig's clock would not fit (its instants miss "
                             "their codes by up to 0.667 s, past the 0.05 s limit), so it is fitted without them",)


def test_when_neither_fit_holds_the_reason_given_is_the_sessions_own():
    """With its coded change rows the fit fails, and without them it fails
    too: the reason a clear's row is left untimed is the fit the session
    would have had alone, never the one the change rows broke (the rig
    record fields' final review, M8)."""
    from wl_xpreproc.events.rigtiming import time_records

    changes = [_c3_change(1, at=_rig(50.0) + 1.0), _c3_change(2, at=_rig(60.0)), _c3_change(3, at=_rig(70.0)),
               _c3_change(4, code=None, at=_rig(65.0))]
    timing = time_records(_records(changes=changes), {4130: [50.0, 60.0, 70.0]}, [])
    assert timing.clock is None and timing.changes[3] is None
    # The older minors' a2: the change rows' own miss, which can show a step in
    # the rig's clock, is said too, not only the session's reason.
    with_rows, unfitted = timing.problems
    assert with_rows.startswith("parameter_changes.jsonl: with its rows the rig's clock would not fit (its "
                                "instants ")
    assert with_rows.endswith(", nor without them (none of its instants matched a code)")
    assert unfitted == ("parameter_changes.jsonl: 1 row strobed nothing, and the rig's clock could not be "
                        "fitted to the recording (none of its instants matched a code), so it is not timed")


def test_a_form_is_timed_by_its_code_and_a_shaping_or_withdrawn_row_by_the_rigs_clock():
    """Timing joins a row by its `event_code`, never by kind: a form strobed 4130, a shaping or withdrawn row
    strobed nothing."""
    from wl_xpreproc.events.rigtiming import time_records

    instants = [(_rig(0.0), 0.0), (_rig(100.0), 100.0)]
    changes = [_c3_change(1, at=_rig(50.0)), _c3_change(2, code=None, at=_rig(40.0)),
               _c3_change(3, code=None, at=_rig(60.0))]
    timing = time_records(_records(changes=changes), {4130: [50.0]}, instants)
    assert timing.changes[0] == 50.0
    assert timing.changes[1] == pytest.approx(40.0, abs=1e-6) and timing.changes[2] == pytest.approx(60.0, abs=1e-6)
    assert timing.problems == ()


def test_instants_that_are_all_one_time_do_not_advance():
    """The older minors' a5 (wl-xcon's finding): rig instants that are all one
    float give a rate of about 1e-22, not 0, so the fit used to report a miss
    of about 1e15 s; they do not advance, and the reason says so."""
    from wl_xpreproc.events.rigtiming import fit_rig_clock

    # Found by search: the mean of these three floats is not the float itself.
    at = 1738120423.7688212
    pairs = [(at, 1899.4658917046336), (at, 2613.0693652074547), (at, 3488.546341058758)]
    assert fit_rig_clock(pairs) == "its instants do not advance with the recording's"
