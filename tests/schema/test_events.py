"""Populating element-event's tables from a decoded session."""

from __future__ import annotations

import datetime
import itertools

import pytest

from wl_xpreproc.schema import events


@pytest.fixture(scope="module")
def events_activated(dj_conn, prefix):
    events.activate(prefix=prefix)
    return events


def test_event_types_are_projected_from_the_frozen_marker_enum(events_activated):
    """EventType is a projection of contracts/events.Marker, not a hand-typed
    second list. A marker added to the frozen contract must appear here by
    construction -- a hand-listed copy is the shape that has been missed three
    times in this repository (ingest, timebase, ephys)."""
    from wl_xpreproc.contracts.events import Marker
    from wl_xpreproc.schema import pipeline

    events.sync_event_types()
    stored = set(pipeline.event.EventType.to_arrays("event_type"))
    assert {m.name for m in Marker} <= stored


def test_behavior_recording_is_one_per_session_by_construction(events_activated):
    """element-event declares BehaviorRecording as `-> Session` with NO
    additional key attribute, so its primary key IS the session key. That is
    what makes 'relative to recording start' the same number as session time
    (t=0 at the first barcode) -- and a second recording per session is
    unrepresentable rather than merely discouraged."""
    from wl_xpreproc.schema import pipeline

    assert pipeline.event.BehaviorRecording.primary_key == [
        "subject",
        "session_datetime",
    ]


# A distinct session_datetime per call, so each test using `ci_session` below
# lands its own row in the one database this module's tests share, rather than
# colliding with another test's session on (subject, session_datetime).
_session_datetime_offset = itertools.count()


@pytest.fixture
def ci_session(events_activated, dj_conn, prefix, tmp_path):
    """A landed CI-recipe session, with Lab/Subject/Session in place and its
    files on disk, but nothing from this module populated yet.
    """
    from wl_xpreproc.schema import pipeline
    from wl_xpreproc.synth.recipe import RECIPES
    from wl_xpreproc.synth.session import generate_session

    recipe = RECIPES["ci"]
    generate_session(tmp_path, recipe)
    session_dir = tmp_path / recipe.session_id

    pipeline.lab.Lab.insert1(
        {"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
        skip_duplicates=True,
    )
    pipeline.subject.Subject.insert1(
        {
            "subject": recipe.subject,
            "sex": "M",
            "subject_birth_date": datetime.date(2020, 1, 1),
            "subject_description": "",
        },
        skip_duplicates=True,
    )
    session_key = {
        "subject": recipe.subject,
        "session_datetime": datetime.datetime(2027, 3, 22, 9, 0)
        + datetime.timedelta(minutes=next(_session_datetime_offset)),
    }
    pipeline.Session.insert1(session_key, skip_duplicates=True)
    return session_key, session_dir, recipe


def test_populate_session_builds_the_canonical_trial_and_block_lists(ci_session):
    """The core deliverable, exercised end to end against a real synthetic
    session rather than merely 'some rows exist': the CI recipe's own two
    blocks (3 trials, then 1) land as the exact trial/block ids and the exact
    block-to-trial associations `synth/timeline.py` planted, recovered purely
    from the sync box's own decoded code stream.
    """
    from wl_xpreproc.schema import pipeline

    session_key, session_dir, recipe = ci_session

    events.populate_session(session_key, session_dir)

    assert len(pipeline.event.BehaviorRecording & session_key) == 1

    trial_ids = sorted((pipeline.trial.Trial & session_key).to_arrays("trial_id"))
    assert trial_ids == [1, 2, 3, 4], "CI_RECIPE plants 3 + 1 = 4 trials, ids 1..4"

    block_ids = sorted((pipeline.trial.Block & session_key).to_arrays("block_id"))
    assert block_ids == [1, 2], "CI_RECIPE plants exactly two blocks"

    # Every trial in the block synth/timeline.py actually assigned it to --
    # not merely "every trial landed in some block".
    block_trial_pairs = {
        (row["block_id"], row["trial_id"])
        for row in (pipeline.trial.BlockTrial & session_key).to_dicts()
    }
    assert block_trial_pairs == {(1, 1), (1, 2), (1, 3), (2, 4)}

    # Every trial's outcome is TRIAL_CORRECT -- the only outcome
    # synth/timeline.py ever emits -- so TrialType carries exactly that.
    outcomes = set((pipeline.trial.Trial & session_key).to_arrays("trial_type"))
    assert outcomes == {"correct"}

    # The full decoded stream landed in Event, escape payloads included --
    # not only the Marker subset that feeds trial/block assembly.
    event_types = set((pipeline.event.Event & session_key).to_arrays("event_type"))
    assert {"SESSION_START", "SESSION_END", "TRIAL_START", "BLOCK_END",
            "TRIAL_CORRECT", "TRIAL_NUMBER", "BLOCK_START"} <= event_types

    # BLOCK_START's own payload (block_id, task_type) reached Event.Attribute
    # as scalars, and the measured Block row also carries task_type, per
    # block.
    block_start_task_types = sorted(
        int(value)
        for value in (
            pipeline.event.Event.Attribute
            & session_key
            & {"attribute_name": "task_type"}
        ).to_arrays("attribute_value")
    )
    assert block_start_task_types == sorted(int(block.task_type) for block in recipe.blocks)

    block_task_types = {
        row["block_id"]: row["attribute_value"]
        for row in (
            pipeline.trial.Block.Attribute & session_key & {"attribute_name": "task_type"}
        ).to_dicts()
    }
    assert block_task_types == {
        1: str(int(recipe.blocks[0].task_type)),
        2: str(int(recipe.blocks[1].task_type)),
    }


def test_populate_session_is_idempotent(ci_session):
    """Calling it twice for the same session must not raise and must not
    duplicate rows -- every insert carries skip_duplicates=True so a retried
    ingest, or a second daemon pass, does not fail or double the trial list.
    """
    from wl_xpreproc.schema import pipeline

    session_key, session_dir, _recipe = ci_session

    events.populate_session(session_key, session_dir)
    events.populate_session(session_key, session_dir)

    assert len(pipeline.trial.Trial & session_key) == 4
    assert len(pipeline.trial.Block & session_key) == 2
    assert len(pipeline.event.BehaviorRecording & session_key) == 1


def test_populate_session_writes_the_measured_times(ci_session):
    """Each trial's and block's time is stored as measured (`core.TrialTime`, `core.BlockTime`), and element-event's
    copy is the same value rounded to float32 (design spec `2026-11-17-full-precision-trial-times-design.md`)."""
    import numpy as np

    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.events.runs import stored_doubles
    from wl_xpreproc.schema import core, pipeline
    from wl_xpreproc.timebase.clock import clock_for

    session_key, session_dir, _recipe = ci_session
    events.populate_session(session_key, session_dir)
    assembly = assemble(clock_for(session_key, session_dir).decoded())

    for measured, planted, table, prefix in (
            (core.measured_trials(session_key), {t.trial_id: t.start_s for t in assembly.trials},
             pipeline.trial.Trial, "trial"),
            (core.measured_blocks(session_key), {b.block_id: b.start_s for b in assembly.blocks},
             pipeline.trial.Block, "block")):
        key = f"{prefix}_id"
        assert {row[key]: row["start_s"] for row in measured} == planted
        start, stop = f"{prefix}_start_time", f"{prefix}_stop_time"
        copy = {row[key]: row for row in stored_doubles(table & session_key, start, stop)}
        for row in measured:
            assert float(np.float32(row["start_s"])) == copy[row[key]][start]
            assert float(np.float32(row["stop_s"])) == copy[row[key]][stop]


def test_no_array_is_ever_written_to_event_attribute_blob(ci_session):
    """Constraint: scalars only into Event. attribute_blob is never touched by
    this module -- every attribute row it builds carries a stringified scalar
    in attribute_value, and attribute_blob is left NULL throughout."""
    from wl_xpreproc.schema import pipeline

    session_key, session_dir, _recipe = ci_session

    events.populate_session(session_key, session_dir)

    blobs = (pipeline.event.Event.Attribute & session_key).to_arrays("attribute_blob")
    assert all(value is None for value in blobs)


def test_a_genuinely_truncated_trial_falls_back_to_the_last_stream_event():
    """Fix round 1, Task 8: `synth/timeline.py` now emits `Marker.TRIAL_END`
    for every trial, so `_trial_stop_time`'s inference is unreachable against
    every fixture this repository generates -- but not against reality. A
    real recording can still stop mid-trial (a killed process, a full disk),
    and `assemble()` closes whatever trial was open at end-of-stream with
    `end_s=None` regardless of why the stream ended. This builds exactly that
    shape through the real codec and `assemble()`, not by hand-constructing an
    `AssembledTrial` -- a stream that ends right after `TRIAL_START`, with no
    `TRIAL_NUMBER` payload, no outcome, and no `TRIAL_END` at all.
    """
    from wl_xpreproc.contracts.events import Escape, Marker, decode_stream, encode_payload
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema.events import _trial_stop_time

    words = [(0.0, Marker.SESSION_START.value), (1.0, Marker.TRIAL_START.value)]
    # The TRIAL_NUMBER payload must actually land -- assemble() matches
    # trials by ID, never by position, so a trial whose id never arrived is
    # not merely unclosed, it is unrepresentable and never appended at all
    # (Task 6's own design). Confirmed the hard way: an earlier draft of this
    # test cut the stream right after TRIAL_START, before the payload, and
    # assembly.trials came back EMPTY rather than holding one open trial.
    words += [
        (1.0 + 0.001 * (i + 1), word)
        for i, word in enumerate(encode_payload(Escape.TRIAL_NUMBER, [0, 1]))
    ]
    # Nothing after this -- the recording stops here, mid-trial: no outcome,
    # no TRIAL_END.
    decoded = decode_stream(words)
    assembly = assemble(decoded)

    assert len(assembly.trials) == 1
    (trial,) = assembly.trials
    # The condition this test exists to reach, confirmed rather than assumed:
    # a fixture that did not actually produce end_s=None would make the
    # fallback below pass vacuously.
    assert trial.end_s is None, "this fixture must actually leave the trial unclosed"

    stream_end_s = max(item.time_s for item in decoded)
    stop = _trial_stop_time(
        trial, 0, assembly.trials, containing_block=None, stream_end_s=stream_end_s
    )
    assert stop == stream_end_s


def _stream_at_1ms(words):
    """`words` placed one per millisecond, starting at t=0 -- a minimal stand-
    in for the real `_emit` ratchet in `synth/timeline.py` (private to that
    module), sufficient here because these tests only need strictly
    increasing, uniquely-ordered times, not any particular spacing."""
    return [(index * 0.001, word) for index, word in enumerate(words)]


def test_an_abandoned_trial_whose_block_closed_prefers_the_block_boundary():
    """Fix round 2. The condition this fixture actually produces, checked
    rather than assumed: trial 1's own outcome and TRIAL_END are both
    dropped, so it is closed only when trial 2's TRIAL_START arrives
    (assemble()'s close_trial(end_s=None)) -- but block 1 (trial 1's own
    containing block) already closed for real, via a genuine BLOCK_END,
    BEFORE that happened. assemble()'s BLOCK_END handling does not close an
    open trial, so trial 1 stays open across the block boundary, and the
    trial that finally closes it (trial 2) starts AFTER block 1's own end.
    The fix must prefer block 1's own, tighter end over that later start.

    Reverting _trial_stop_time's branch order to check "next trial's start"
    before the containing block's end makes this test fail: confirmed by
    hand before writing this comment (see fix round 2's report for the
    observed failure) -- stop would come back as trial 2's start_s, which is
    strictly greater than block_one.end_s, tripping the very invariant this
    round adds.
    """
    from wl_xpreproc.contracts.events import (
        Escape,
        Marker,
        decode_stream,
        encode_payload,
    )
    from wl_xpreproc.synth.recipe import SyntheticTask
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema.events import _containing_block, _trial_stop_time

    words = []
    words.extend(encode_payload(Escape.BLOCK_START, [1, int(SyntheticTask.RF_MAP)]))
    words.append(Marker.TRIAL_START.value)  # trial 1 starts
    words.extend(encode_payload(Escape.TRIAL_NUMBER, [0, 1]))  # trial 1, id=1
    # Trial 1's outcome and TRIAL_END are BOTH dropped here -- the lossy case.
    words.append(Marker.BLOCK_END.value)  # block 1 closes for real
    words.append(Marker.TRIAL_START.value)  # trial 2 starts; closes trial 1
    words.extend(encode_payload(Escape.TRIAL_NUMBER, [0, 2]))  # trial 2, id=2

    decoded = decode_stream(_stream_at_1ms(words))
    assembly = assemble(decoded)

    assert [t.trial_id for t in assembly.trials] == [1, 2], (
        "both trials must actually be represented, or this is not exercising "
        "the shape it claims to"
    )
    trial_one, trial_two = assembly.trials
    assert trial_one.end_s is None, "trial 1 must actually be left open"
    assert len(assembly.blocks) == 1
    (block_one,) = assembly.blocks
    assert block_one.end_s is not None, "block 1 must actually have closed for real"
    assert trial_two.start_s > block_one.end_s, (
        "trial 2 must actually start AFTER block 1's own end, or this fixture "
        "does not produce the overshoot condition the fix targets"
    )

    stream_end_s = max(item.time_s for item in decoded)
    containing = _containing_block(trial_one, assembly.blocks, stream_end_s)
    assert containing is block_one

    stop = _trial_stop_time(
        trial_one, 0, assembly.trials, containing_block=containing, stream_end_s=stream_end_s
    )
    assert stop == block_one.end_s
    assert stop <= block_one.end_s, "the invariant fix round 2 adds"


def test_an_abandoned_trial_whose_block_never_closed_falls_to_the_next_trial():
    """Fix round 2's second shape. The condition this fixture actually
    produces: trial 1's own outcome and TRIAL_END are dropped, exactly as
    above, but this time block 1 never gets a BLOCK_END at all -- so
    `_containing_block` still finds it (a block with no recorded end
    contains everything up to the end of the stream), but its `end_s` is
    `None`, and the fix's own guard (`containing_block.end_s is not None`)
    must correctly skip it and fall through to the next available bound --
    the next trial's own start.

    Confirmed to fail if that fallback branch is removed rather than merely
    reordered: with it deleted, this would fall straight to `stream_end_s`
    (checked by hand before writing this comment; see fix round 2's report),
    which is a different, later value than trial 2's start here.
    """
    from wl_xpreproc.contracts.events import (
        Escape,
        Marker,
        decode_stream,
        encode_payload,
    )
    from wl_xpreproc.synth.recipe import SyntheticTask
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema.events import _containing_block, _trial_stop_time

    words = []
    words.extend(encode_payload(Escape.BLOCK_START, [1, int(SyntheticTask.RF_MAP)]))
    words.append(Marker.TRIAL_START.value)  # trial 1 starts
    words.extend(encode_payload(Escape.TRIAL_NUMBER, [0, 1]))  # trial 1, id=1
    # Trial 1's outcome and TRIAL_END are dropped, and block 1 never closes.
    words.append(Marker.TRIAL_START.value)  # trial 2 starts; closes trial 1
    words.extend(encode_payload(Escape.TRIAL_NUMBER, [0, 2]))  # trial 2, id=2

    decoded = decode_stream(_stream_at_1ms(words))
    assembly = assemble(decoded)

    assert [t.trial_id for t in assembly.trials] == [1, 2]
    trial_one, trial_two = assembly.trials
    assert trial_one.end_s is None, "trial 1 must actually be left open"
    assert len(assembly.blocks) == 1
    (block_one,) = assembly.blocks
    assert block_one.end_s is None, "block 1 must actually never have closed"

    stream_end_s = max(item.time_s for item in decoded)
    containing = _containing_block(trial_one, assembly.blocks, stream_end_s)
    assert containing is block_one, "an unclosed block must still be found by containment"
    assert trial_two.start_s != stream_end_s, (
        "trial 2's start and the stream's last event time must actually "
        "differ, or this cannot distinguish the two candidate fallbacks"
    )

    stop = _trial_stop_time(
        trial_one, 0, assembly.trials, containing_block=containing, stream_end_s=stream_end_s
    )
    assert stop == trial_two.start_s


def test_a_trial_whose_real_end_arrives_after_its_block_closed():
    """Fix round 3. The condition this fixture actually produces: trial 1
    starts inside block 1, block 1 closes for real (a genuine BLOCK_END)
    while trial 1 is STILL OPEN -- assemble()'s BLOCK_END handling does not
    close an open trial (fix round 2's own finding) -- and only afterwards
    does trial 1 receive its own real outcome and TRIAL_END. This is an
    ordinary behavioural-rig pattern (a block ending on a time or trial
    limit while a trial is still running), not a corrupt stream, and
    `_containing_block`'s start-time-only containment still assigns trial 1
    to block 1.

    Must return the transmitted end WITHOUT raising, even though it lands
    strictly after block 1's own end -- exactly the shape round 2's
    un-narrowed assertion would have crashed a real session's ingest on.
    """
    from wl_xpreproc.contracts.events import (
        Escape,
        Marker,
        decode_stream,
        encode_payload,
    )
    from wl_xpreproc.synth.recipe import SyntheticTask
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema.events import _containing_block, _trial_stop_time

    words = []
    words.extend(encode_payload(Escape.BLOCK_START, [1, int(SyntheticTask.RF_MAP)]))
    words.append(Marker.TRIAL_START.value)  # trial 1 starts
    words.extend(encode_payload(Escape.TRIAL_NUMBER, [0, 1]))  # trial 1, id=1
    words.append(Marker.BLOCK_END.value)  # block 1 closes -- trial 1 stays open
    words.append(Marker.TRIAL_CORRECT.value)  # trial 1's own outcome, AFTER the block closed
    words.append(Marker.TRIAL_END.value)  # trial 1's own real end, AFTER the block closed

    decoded = decode_stream(_stream_at_1ms(words))
    assembly = assemble(decoded)

    assert len(assembly.trials) == 1
    (trial,) = assembly.trials
    assert trial.end_s is not None, "trial 1 must actually be closed for real by its own TRIAL_END"
    assert len(assembly.blocks) == 1
    (block,) = assembly.blocks
    assert block.end_s is not None, "block 1 must actually have closed for real"
    assert trial.end_s > block.end_s, (
        "trial 1's own real end must actually land AFTER block 1's own end, or "
        "this fixture does not produce the condition the fix targets"
    )

    stream_end_s = max(item.time_s for item in decoded)
    containing = _containing_block(trial, assembly.blocks, stream_end_s)
    assert containing is block, "start-time containment must still assign trial 1 to block 1"

    # The point of the fix: this must not raise, and must return the
    # transmitted value unchanged -- not the (earlier) block boundary.
    stop = _trial_stop_time(
        trial, 0, assembly.trials, containing_block=containing, stream_end_s=stream_end_s
    )
    assert stop == trial.end_s


# -- A block that never closed, because its run faulted (design spec `2026-10-01-runs-and-trials-design.md`
# section 2.3, wl-xcon's warning of 2026-10-01).


def _faulted_run_stream():
    """Run 1: trial 1 complete, trial 2 faults (number, then nothing) and
    the run sends no BLOCK_END. Run 2: trial 3 complete, closed."""
    from wl_xpreproc.contracts.events import Escape, Marker, decode_stream, encode_payload

    words = [*encode_payload(Escape.BLOCK_START, [1, 0]),
             Marker.TRIAL_START.value, *encode_payload(Escape.TRIAL_NUMBER, [0, 1]),
             Marker.TRIAL_CORRECT.value, Marker.TRIAL_END.value,
             Marker.TRIAL_START.value, *encode_payload(Escape.TRIAL_NUMBER, [0, 2]),
             *encode_payload(Escape.BLOCK_START, [2, 0]),
             Marker.TRIAL_START.value, *encode_payload(Escape.TRIAL_NUMBER, [0, 3]),
             Marker.TRIAL_CORRECT.value, Marker.TRIAL_END.value, Marker.BLOCK_END.value]
    return decode_stream(_stream_at_1ms(words))


def test_an_unclosed_block_keeps_its_own_trials_and_no_later_ones():
    """Today the open block reaches the end of the stream and takes trial 3,
    which is block 2's. It ends, for containment, where block 2 starts. Each
    run here has one block."""
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema.events import _containing_block

    decoded = _faulted_run_stream()
    assembly = assemble(decoded)
    stream_end_s = max(item.time_s for item in decoded)
    assert [_containing_block(trial, assembly.blocks, stream_end_s).block_id for trial in assembly.trials] == [1, 1, 2]


def test_a_faulted_trial_stops_inside_its_own_block():
    """Its inferred stop is capped at its block's stop, the block's last
    event, rather than reaching across the gap to the next run's first
    trial."""
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema.events import _block_stop_time, _containing_block, _trial_stop_time

    decoded = _faulted_run_stream()
    assembly = assemble(decoded)
    stream_end_s = max(item.time_s for item in decoded)
    run_one = assembly.blocks[0]
    faulted = assembly.trials[1]
    assert faulted.end_s is None and faulted.outcome is None
    stop = _trial_stop_time(faulted, 1, assembly.trials,
                            _containing_block(faulted, assembly.blocks, stream_end_s), stream_end_s)
    assert stop == run_one.last_s == _block_stop_time(run_one)
    assert stop < assembly.blocks[1].start_s


def test_populate_session_stores_a_faulted_run_and_its_trial_with_no_outcome(events_activated, dj_conn, tmp_path):
    """Through the generator and the database: block 1 sends no BLOCK_END
    and its last trial (trial 3) faults. Each block keeps its own trials,
    and the faulted trial stores with no outcome, stopping inside block 1."""
    from wl_xpreproc.schema import pipeline
    from wl_xpreproc.synth.recipe import CI_RECIPE, SessionRecipe
    from wl_xpreproc.synth.session import generate_session

    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "subject": "rtfault1",
                                           "unclosed_blocks": [1], "faulted_trials": [3]})
    generate_session(tmp_path, recipe)
    pipeline.lab.Lab.insert1({"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
                             skip_duplicates=True)
    pipeline.subject.Subject.insert1({"subject": "rtfault1", "sex": "M", "subject_birth_date": datetime.date(2020, 1, 1),
                                      "subject_description": ""}, skip_duplicates=True)
    key = {"subject": "rtfault1", "session_datetime": datetime.datetime(2027, 3, 23, 9, 0)}
    pipeline.Session.insert1(key, skip_duplicates=True)

    events.populate_session(key, tmp_path / recipe.session_id)

    pairs = {(row["block_id"], row["trial_id"]) for row in (pipeline.trial.BlockTrial & key).to_dicts()}
    assert pairs == {(1, 1), (1, 2), (1, 3), (2, 4)}
    faulted = (pipeline.trial.Trial & key & {"trial_id": 3}).fetch1()
    block_one, block_two = (pipeline.trial.Block & key).to_dicts(order_by="block_id")
    assert faulted["trial_type"] is None
    assert faulted["trial_stop_time"] <= block_one["block_stop_time"] < block_two["block_start_time"]


def test_a_hang_stores_with_no_outcome_and_its_recorded_end():
    """wl-xcon's hang: no outcome marker, then TRIAL_END (design spec
    `2026-10-01-runs-and-trials-design.md` section 3.1)."""
    from wl_xpreproc.contracts.events import Escape, Marker, decode_stream, encode_payload
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema.events import _trial_stop_time

    words = [Marker.TRIAL_START.value, *encode_payload(Escape.TRIAL_NUMBER, [0, 1]), Marker.TRIAL_END.value]
    decoded = decode_stream(_stream_at_1ms(words))
    (trial,) = assemble(decoded).trials
    assert (trial.outcome, trial.end_s) == (None, 0.005)
    assert _trial_stop_time(trial, 0, [trial], None, 0.005) == 0.005


def test_populate_session_stores_the_first_of_a_repeated_number_and_none_too_large(events_activated, dj_conn,
                                                                                  tmp_path):
    """Design spec sections 3.2 and 3.4: the first trial with a number is
    stored and its repeat is not; a number above element-event's smallint is
    left out rather than failing the session; every strobed number stays in
    `Event`, so both are recoverable for the file's notes."""
    from wl_xpreproc.schema import pipeline
    from wl_xpreproc.synth.recipe import CI_RECIPE, SessionRecipe
    from wl_xpreproc.synth.session import generate_session

    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "subject": "rtnums1",
                                           "trial_numbers": [1, 2, 2, 40000]})
    truth = generate_session(tmp_path, recipe)
    pipeline.lab.Lab.insert1({"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
                             skip_duplicates=True)
    pipeline.subject.Subject.insert1({"subject": "rtnums1", "sex": "M", "subject_birth_date": datetime.date(2020, 1, 1),
                                      "subject_description": ""}, skip_duplicates=True)
    key = {"subject": "rtnums1", "session_datetime": datetime.datetime(2027, 3, 24, 9, 0)}
    pipeline.Session.insert1(key, skip_duplicates=True)

    events.populate_session(key, tmp_path / recipe.session_id)

    stored = (pipeline.trial.Trial & key).to_dicts(order_by="trial_id")
    assert [row["trial_id"] for row in stored] == [1, 2]
    assert stored[1]["trial_start_time"] == pytest.approx(truth.trials[1].start_s, abs=0.01)  # the first 2
    strobed = sorted(int(value) for value in (pipeline.event.Event.Attribute & key
                                              & {"attribute_name": "trial_id"}).to_arrays("attribute_value"))
    assert strobed == [1, 2, 2, 40000]


def test_populate_session_measures_each_run_into_core_run(events_activated, dj_conn, tmp_path):
    """Design spec `2026-10-01-runs-and-trials-design.md` section 2.2:
    element-event has no run level, so `core.Run` holds each measured run.
    Run 1's block is unclosed, so run 1 faulted: no RUN_END, and its stop is
    its last event, before run 2 starts."""
    from wl_xpreproc.schema import core, pipeline
    from wl_xpreproc.synth.recipe import CI_RECIPE, SessionRecipe
    from wl_xpreproc.synth.session import generate_session

    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "subject": "rtruns1", "runs": True,
                                           "unclosed_blocks": [1], "faulted_trials": [3]})
    generate_session(tmp_path, recipe)
    pipeline.lab.Lab.insert1({"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
                             skip_duplicates=True)
    pipeline.subject.Subject.insert1({"subject": "rtruns1", "sex": "M", "subject_birth_date": datetime.date(2020, 1, 1),
                                      "subject_description": ""}, skip_duplicates=True)
    key = {"subject": "rtruns1", "session_datetime": datetime.datetime(2027, 3, 25, 9, 0)}
    pipeline.Session.insert1(key, skip_duplicates=True)

    events.populate_session(key, tmp_path / recipe.session_id)

    first, second = (core.Run & key).to_dicts(order_by="run_number")
    assert [(run["run_number"], run["task_type"], run["closed"]) for run in (first, second)] == [
        (1, int(recipe.blocks[0].task_type), 0), (2, int(recipe.blocks[1].task_type), 1)]
    assert first["run_start_time"] < first["run_stop_time"] < second["run_start_time"] < second["run_stop_time"]
    # A block lies inside its run, and so does the run's faulted trial, its
    # last (final review C1).
    block_one = (pipeline.trial.Block & key & {"block_id": 1}).fetch1()
    faulted = (pipeline.trial.Trial & key & {"trial_id": 3}).fetch1()
    assert faulted["trial_stop_time"] <= block_one["block_stop_time"] <= first["run_stop_time"]
    # Every RUN_START keeps its number in Event, as every BLOCK_START and
    # TRIAL_NUMBER does, so a repeated run is recoverable (final review I2).
    numbers = (pipeline.event.Event.Attribute & key & {"event_type": "RUN_START", "attribute_name": "run_number"})
    assert sorted(int(value) for value in numbers.to_arrays("attribute_value")) == [1, 2]


def test_a_faulted_trial_stops_inside_its_own_run_when_runs_are_marked():
    """wl-xcon's order, through the real codec, with two minutes between
    runs: run 1's block never closes and its trial 2 faults. The block's stop
    and the trial's are run 1's last event, never run 2's RUN_START (final
    review C1)."""
    from wl_xpreproc.contracts.events import Escape, Marker, decode_stream, encode_payload
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema.events import _block_stop_time, _containing_block, _trial_stop_time

    run_one = [*encode_payload(Escape.RUN_START, [1, 0]), *encode_payload(Escape.BLOCK_START, [1, 0]),
               Marker.TRIAL_START.value, *encode_payload(Escape.TRIAL_NUMBER, [0, 1]),
               Marker.TRIAL_CORRECT.value, Marker.TRIAL_END.value,
               Marker.TRIAL_START.value, *encode_payload(Escape.TRIAL_NUMBER, [0, 2])]
    run_two = [*encode_payload(Escape.RUN_START, [2, 0]), *encode_payload(Escape.BLOCK_START, [2, 0]),
               Marker.TRIAL_START.value, *encode_payload(Escape.TRIAL_NUMBER, [0, 3]),
               Marker.TRIAL_CORRECT.value, Marker.TRIAL_END.value, Marker.BLOCK_END.value, Marker.RUN_END.value]
    pairs = [*_stream_at_1ms(run_one), *((120.0 + time_s, word) for time_s, word in _stream_at_1ms(run_two))]
    decoded = decode_stream(pairs)
    assembly = assemble(decoded)
    stream_end_s = max(item.time_s for item in decoded)
    block, run, faulted = assembly.blocks[0], assembly.runs[0], assembly.trials[1]
    stop = _trial_stop_time(faulted, 1, assembly.trials,
                            _containing_block(faulted, assembly.blocks, stream_end_s), stream_end_s)
    assert stop <= _block_stop_time(block) <= run.last_s < assembly.runs[1].start_s


# -- What the event stage keeps from wl-xcon's record (design spec
# `2026-10-01-session-listing-and-run-requests-design.md` section 2.3).


def _populate_generated(tmp_path, subject, when, mutate=None, clock=None, **update):
    """Generate a session, `mutate` its folder, land it by hand and stage its
    events. `clock`, where given, is recorded as its clock first, as one
    chosen before the folder changed stands (amendment 3)."""
    from wl_xpreproc.schema import pipeline, timebase
    from wl_xpreproc.synth.recipe import CI_RECIPE, SessionRecipe
    from wl_xpreproc.synth.session import generate_session

    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "subject": subject, **update})
    generate_session(tmp_path, recipe)
    if mutate is not None:
        mutate(tmp_path / recipe.session_id)
    pipeline.lab.Lab.insert1({"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
                             skip_duplicates=True)
    pipeline.subject.Subject.insert1({"subject": subject, "sex": "M", "subject_birth_date": datetime.date(2020, 1, 1),
                                      "subject_description": ""}, skip_duplicates=True)
    key = {"subject": subject, "session_datetime": when}
    pipeline.Session.insert1(key, skip_duplicates=True)
    if clock is not None:
        timebase.SessionClock.insert1({**key, "source": clock, "reason": "recorded by the test"},
                                      allow_direct_insert=True)
    events.populate_session(key, tmp_path / recipe.session_id)
    return recipe, key


def _block_attributes(key, name):
    from wl_xpreproc.schema import pipeline

    rows = (pipeline.trial.Block.Attribute & key & {"attribute_name": name}).to_dicts()
    return {row["block_id"]: row["attribute_value"] for row in rows}


def test_populate_session_keeps_the_rig_record_of_each_run_and_each_blocks_facts(events_activated, dj_conn,
                                                                                  tmp_path):
    """Run 1 faulted (its block unclosed), and wl-xcon's end row says so; run
    2 finished. Each block keeps whether it closed and the block type its
    trials' lines name."""
    from wl_xpreproc.schema import core

    recipe, key = _populate_generated(tmp_path, "slrig1", datetime.datetime(2027, 7, 20, 9, 0),
                                      runs=True, unclosed_blocks=[1])
    records = (core.RunRecord & key).to_dicts(order_by="run_number")
    assert [(row["run_number"], row["task"], row["stopped_because"], row["stop_kind"]) for row in records] == [
        (1, recipe.blocks[0].task_type.name.lower(), "fault, session aborted: RuntimeError: a synthetic fault",
         "fault"),
        (2, recipe.blocks[1].task_type.name.lower(), "every block is finished", "completed")]
    assert _block_attributes(key, "closed") == {1: "0", 2: "1"}
    assert _block_attributes(key, "block_type") == {1: "block-1", 2: "block-2"}


def test_a_block_whose_trials_name_two_types_has_none(events_activated, dj_conn, tmp_path):
    """Nothing is guessed: block 1's second trial's line names another type."""
    import json

    def rename_one(session_dir):
        path = session_dir / "xcon" / "trials.jsonl"
        lines = [json.loads(line) for line in path.read_text().splitlines()]
        lines[1]["block"] = "block-x"
        path.write_text("\n".join(json.dumps(line) for line in lines) + "\n")

    _recipe, key = _populate_generated(tmp_path, "slrig2", datetime.datetime(2027, 7, 21, 9, 0), mutate=rename_one)
    assert _block_attributes(key, "block_type") == {2: "block-2"}
    from wl_xpreproc.schema import core

    assert len(core.RunRecordProblem & key) == 0  # no runs measured, so no run record is missing


def test_a_rig_value_longer_than_its_column_is_cut_not_a_failed_session(events_activated, dj_conn, tmp_path):
    """A value too long for its column would fail the session's whole event
    stage on every pass, so it is cut to the column."""
    import json

    from wl_xpreproc.schema import core

    def long_task(session_dir):
        path = session_dir / "xcon" / "runs.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[0]["task"] = "t" * 300
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")

    _recipe, key = _populate_generated(tmp_path, "slrig3", datetime.datetime(2027, 7, 23, 9, 0), mutate=long_task,
                                       runs=True)
    assert (core.RunRecord & key & {"run_number": 1}).fetch1("task") == "t" * 255



def test_problems_reading_the_rigs_run_record_are_kept(events_activated, dj_conn, tmp_path):
    """A line the reader cannot use, and a session with measured runs and no
    run record at all, are kept for the listing (final review M2)."""
    from wl_xpreproc.schema import core

    def one_bad_line(session_dir):
        path = session_dir / "xcon" / "runs.jsonl"
        path.write_text(path.read_text() + "{not json\n")

    def no_record(session_dir):
        (session_dir / "xcon" / "runs.jsonl").unlink()

    _recipe, bad = _populate_generated(tmp_path / "bad", "slrig4", datetime.datetime(2027, 7, 24, 9, 0),
                                       mutate=one_bad_line, runs=True)
    _recipe, absent = _populate_generated(tmp_path / "absent", "slrig5", datetime.datetime(2027, 7, 25, 9, 0),
                                          mutate=no_record, runs=True)
    problems = lambda key: [row["problem"] for row in (core.RunRecordProblem & key).to_dicts(order_by="problem_number")]
    assert problems(bad) == ["runs.jsonl line 5: not JSON"]
    assert problems(absent) == ["the session has no xcon/runs.jsonl, so its runs have no task or stop reason"]


# -- What the event stage keeps of the session from wl-xcon's record: its kind,
# its calibrations and its accepted warnings (design spec
# `2026-10-14-session-kind-and-warnings-design.md` sections 2 and 3).

_MEMBER = {"kind": "member", "name": "J. W.", "account": "acct-1", "issuer": "https://wl.works", "token_id": "tok-1"}


def _rig_record(**update):
    from wl_xpreproc.synth.recipe import RigRecordSpec, RigWarningSpec

    return RigRecordSpec(**{"session_kind": "training", "warnings": (
        RigWarningSpec(code="default-calibration"),
        RigWarningSpec(code="luminance-step", run=1, how="start", by=_MEMBER)), **update}).model_dump()


def test_populate_session_keeps_the_rigs_kind_calibration_and_accepted_warnings(events_activated, dj_conn,
                                                                                 tmp_path):
    """The session's kind and calibration, each measured run's calibration,
    and each accepted warning as wl-xcon wrote it, its run joined to the
    measured run's number: wl-xcon's run 1, from 0, is run number 2."""
    from wl_xpreproc.schema import core

    recipe, key = _populate_generated(tmp_path, "slkind1", datetime.datetime(2027, 7, 26, 9, 0), runs=True,
                                      rig_record=_rig_record())
    calibration = recipe.rig_record.calibration_id
    record = (core.SessionRecord & key).fetch1()
    assert (record["session_kind"], record["calibration_id"], record["calibration_standard"],
            record["calibration_measured_on"]) == ("training", calibration, 0, "2027-03-01")
    from wl_xpreproc.synth.peripherals import RIG_CONES

    assert record["calibration_cones"] == RIG_CONES  # a nested record, its nulls included, read back unchanged
    assert [(row["run_number"], row["calibration_id"]) for row in
            (core.RunCalibration & key).to_dicts(order_by="run_number")] == [(1, calibration), (2, calibration)]
    warnings = (core.AcceptedWarning & key).to_dicts(order_by="warning_number")
    assert [(row["warning_number"], row["code"], row["how"], row["run_index"], row["run_number"])
            for row in warnings] == [(1, "default-calibration", "open", None, None),
                                     (2, "luminance-step", "start", 1, 2)]
    assert (warnings[1]["by_kind"], warnings[1]["by_name"], warnings[1]["by_account"], warnings[1]["by_issuer"],
            warnings[1]["by_token_id"]) == ("member", "J. W.", "acct-1", "https://wl.works", "tok-1")
    assert warnings[0]["accepted_in"] == "training"
    assert len(core.RunRecordProblem & key) == 0


def test_a_warning_for_a_run_the_recording_did_not_measure_has_no_run_number(events_activated, dj_conn, tmp_path):
    """wl-xcon's run 2, from 0, has a start row, so a number, 3; the
    recording measured runs 1 and 2 only, so the warning names no measured
    run. No stream holds run 3, so no clock would be chosen for it now
    (amendments 41 and 44): its clock is the sync box's, recorded before the
    rig's line for run 3 is read."""
    import json

    from wl_xpreproc.schema import core
    from wl_xpreproc.synth.recipe import RigWarningSpec

    def a_third_run(session_dir):
        path = session_dir / "xcon" / "runs.jsonl"
        path.write_text(path.read_text() + json.dumps({"event": "start", "run": 2, "at": 99.0, "task": "rf_map"})
                        + "\n")

    _recipe, key = _populate_generated(tmp_path, "slkind2", datetime.datetime(2027, 7, 27, 9, 0), mutate=a_third_run,
                                       clock="syncbox", runs=True, rig_record=_rig_record(warnings=(
                                           RigWarningSpec(code="head-free", run=2, how="start"),)))
    row = (core.AcceptedWarning & key).fetch1()
    assert (row["run_index"], row["run_number"]) == (2, None)


def test_problems_reading_the_rigs_session_record_are_kept_with_the_runs(events_activated, dj_conn, tmp_path):
    """Kept beside the run record's, in the reader's order, so they reach
    the listing as its `rig_record_problem` flags."""
    import json

    from wl_xpreproc.schema import core

    def unknown_kind(session_dir):
        path = session_dir / "xcon" / "config.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "session_kind": "rehearsal"}))
        warnings = session_dir / "xcon" / "warnings.jsonl"
        warnings.write_text(warnings.read_text() + "{not json\n")

    _recipe, key = _populate_generated(tmp_path, "slkind3", datetime.datetime(2027, 7, 28, 9, 0),
                                       mutate=unknown_kind, runs=True, rig_record=_rig_record())
    assert (core.SessionRecord & key).fetch1("session_kind") is None
    assert [row["problem"] for row in (core.RunRecordProblem & key).to_dicts(order_by="problem_number")] == [
        "config.json: session kind 'rehearsal' is not one of training, piloting, recording",
        "warnings.jsonl line 3: not JSON"]


def test_a_session_read_again_keeps_one_record_of_its_kind_and_warnings(events_activated, dj_conn, tmp_path):
    """The event stage reads a session again when asked; it adds nothing
    twice (design spec section 8, item 2)."""
    from wl_xpreproc.schema import core

    recipe, key = _populate_generated(tmp_path, "slkind4", datetime.datetime(2027, 7, 29, 9, 0), runs=True,
                                      rig_record=_rig_record())
    events.populate_session(key, tmp_path / recipe.session_id)
    assert (len(core.SessionRecord & key), len(core.RunCalibration & key), len(core.AcceptedWarning & key)) == (
        1, 2, 2)


def test_a_session_without_a_rig_record_keeps_no_kind(events_activated, dj_conn, tmp_path):
    """A recording wl-xcon did not run has no `config.json`: no row, and no
    problem for it."""
    from wl_xpreproc.schema import core

    _recipe, key = _populate_generated(tmp_path, "slkind5", datetime.datetime(2027, 7, 30, 9, 0))
    assert (len(core.SessionRecord & key), len(core.AcceptedWarning & key), len(core.RunRecordProblem & key)) == (
        0, 0, 0)


def test_a_warning_for_a_run_with_no_start_row_has_no_run_number(events_activated, dj_conn, tmp_path):
    """Review Focus 1: wl-xcon's run 7 has no row in `runs.jsonl`, so no number
    to join it by."""
    from wl_xpreproc.schema import core
    from wl_xpreproc.synth.recipe import RigWarningSpec

    _recipe, key = _populate_generated(tmp_path, "slkind6", datetime.datetime(2027, 7, 31, 9, 0), runs=True,
                                       rig_record=_rig_record(warnings=(RigWarningSpec(code="head-free", run=7,
                                                                                       how="start"),)))
    row = (core.AcceptedWarning & key).fetch1()
    assert (row["run_index"], row["run_number"]) == (7, None)


def test_a_record_without_its_runs_keeps_the_kind_and_unjoined_warnings(events_activated, dj_conn, tmp_path):
    """Review Focus 3: `config.json` and `warnings.jsonl` without `runs.jsonl`:
    the kind and the warnings are kept, and no warning names a run, since
    nothing joins wl-xcon's runs to the measured ones; the missing run record
    is the one problem, as before."""
    from wl_xpreproc.schema import core

    def no_runs(session_dir):
        (session_dir / "xcon" / "runs.jsonl").unlink()

    _recipe, key = _populate_generated(tmp_path, "slkind7", datetime.datetime(2027, 8, 1, 9, 0), mutate=no_runs,
                                       runs=True, rig_record=_rig_record())
    assert (core.SessionRecord & key).fetch1("session_kind") == "training"
    assert [row["run_number"] for row in (core.AcceptedWarning & key).to_dicts(order_by="warning_number")] == [
        None, None]
    assert (len(core.RunCalibration & key), len(core.RunRecord & key)) == (0, 0)
    assert [row["problem"] for row in (core.RunRecordProblem & key).to_dicts()] == [
        "the session has no xcon/runs.jsonl, so its runs have no task or stop reason"]


def test_a_warnings_sentence_in_any_script_is_kept_as_written(events_activated, dj_conn, tmp_path):
    """Review Focus 4: a sentence beyond ASCII is stored as written."""
    import json

    from wl_xpreproc.schema import core

    sentence = "Gamma Δ ≠ 2.2 — ¿calibración? 校准"

    def reword(session_dir):
        path = session_dir / "xcon" / "warnings.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[0]["detail"] = sentence
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))

    _recipe, key = _populate_generated(tmp_path, "slkind8", datetime.datetime(2027, 8, 2, 9, 0), mutate=reword,
                                       runs=True, rig_record=_rig_record())
    assert (core.AcceptedWarning & key & {"warning_number": 1}).fetch1("detail") == sentence


def test_a_record_of_another_animal_keeps_no_kind_and_no_warnings(events_activated, dj_conn, tmp_path):
    """Only a session whose `config.json` names its own animal has a
    `core.SessionRecord` row; another's keeps the problem and nothing else
    (the session kind's deferred minor 1)."""
    import json

    from wl_xpreproc.schema import core

    def another_animal(session_dir):
        path = session_dir / "xcon" / "config.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "subject": "zorro"}))

    _recipe, key = _populate_generated(tmp_path, "slkind9", datetime.datetime(2027, 8, 3, 9, 0),
                                       mutate=another_animal, runs=True, rig_record=_rig_record())
    assert (len(core.SessionRecord & key), len(core.AcceptedWarning & key)) == (0, 0)
    # So its NWB file has no `rig_record` module: the builder writes one only
    # for what this returns (the minors' review, Minor 4).
    from wl_xpreproc.nwb.gather import _rig_record as gathered

    assert gathered(key, {1, 2}) is None
    assert "config.json names subject 'zorro', not 'slkind9', so its kind, calibration and warnings are not this " \
           "session's" in [row["problem"] for row in (core.RunRecordProblem & key).to_dicts()]


def test_a_warnings_run_that_will_not_fit_is_a_problem_and_names_no_run(events_activated, dj_conn, tmp_path):
    """Stored with no run, and flagged, so it is not taken silently for one
    accepted at the session's open (the session kind's deferred minor 2)."""
    from wl_xpreproc.schema import core
    from wl_xpreproc.synth.recipe import RigWarningSpec

    _recipe, key = _populate_generated(tmp_path, "slkind10", datetime.datetime(2027, 8, 4, 9, 0), runs=True,
                                       rig_record=_rig_record(warnings=(RigWarningSpec(code="head-free", run=70000,
                                                                                       how="start"),)))
    row = (core.AcceptedWarning & key).fetch1()
    assert (row["run_index"], row["run_number"]) == (None, None)
    assert [row["problem"] for row in (core.RunRecordProblem & key).to_dicts()] == [
        "warnings.jsonl line 1: run 70000 cannot be stored (0 to 65535), so the warning names no run"]


def test_a_lone_surrogate_in_a_warnings_text_is_kept_and_the_stage_completes(events_activated, dj_conn, tmp_path):
    """The training records' final review's I1, in ask 5's columns: a name
    typed at the rig with half an emoji is kept as its escape rather than
    failing the session's events stage on every pass."""
    from wl_xpreproc.schema import core
    from wl_xpreproc.synth.recipe import RigWarningSpec

    _recipe, key = _populate_generated(tmp_path, "slsurr1", datetime.datetime(2027, 9, 1, 9, 0), runs=True,
                                       rig_record=_rig_record(warnings=(
                                           RigWarningSpec(code="head-free", by={"kind": "box", "name": "J\ud83d"}),)))
    assert (core.AcceptedWarning & key).fetch1("by_name") == "J\\ud83d"


def test_populate_session_keeps_the_rigs_display_setup(events_activated, dj_conn, tmp_path):
    """Each eye's visible field, where the session's `config.json` records
    one (design spec `2026-11-06-eye-lost-data-and-region-design.md`
    section 7); a session whose config records none has no row."""
    from wl_xpreproc.schema import core
    from wl_xpreproc.synth.peripherals import RIG_SETUP

    _recipe, key = _populate_generated(tmp_path / "with", "slsetup1", datetime.datetime(2027, 7, 27, 9, 0), runs=True)
    _recipe, bare = _populate_generated(tmp_path / "without", "slsetup2", datetime.datetime(2027, 7, 27, 9, 0),
                                        runs=True, setup_recorded=False)

    assert (core.SessionSetup & key).fetch1("view", "half_field_h_deg", "half_field_v_deg") == (
        "direct", *RIG_SETUP["half_field_deg"])
    assert len(core.SessionSetup & bare) == 0


def test_the_run_record_keeps_the_task_hash(events_activated, dj_conn, tmp_path):
    """A start row whose `versions.task` is a content hash stores it; one
    naming a path (wl-xcon before its engine build C1) stores null."""
    import json

    from wl_xpreproc.schema import core

    digest = "sha256:" + "ab12" * 16

    def name_the_versions(session_dir):
        path = session_dir / "xcon" / "runs.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        starts = [row for row in rows if "versions" in row]
        starts[0]["versions"]["task"] = digest
        starts[1]["versions"]["task"] = "tasks/rf_map.py"
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")

    _recipe, key = _populate_generated(tmp_path, "slhash1", datetime.datetime(2027, 8, 1, 9, 0),
                                       mutate=name_the_versions, runs=True,
                                       rig_record=_rig_record(fields=True))
    records = (core.RunRecord & key).to_dicts(order_by="run_number")
    assert [(row["run_number"], row["task_hash"]) for row in records] == [(1, digest), (2, None)]


def test_a_recorded_task_code_the_stream_contradicts_is_said_and_each_new_form_run_kept(
        events_activated, dj_conn, tmp_path):
    """The paradigms piece's final review, I2: the event stage cross-checks a
    new-form start row's `task_code` against the run's strobed code, and the
    session's flags say where they differ; each new-form run gets its
    `core.RunConfig` row (design spec `2026-12-03-paradigms-design.md` goal
    5 and section 2a item 5)."""
    import json

    from wl_xpreproc.schema import core

    def miscode(session_dir):
        path = session_dir / "xcon" / "runs.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        starts = [row for row in rows if row["event"] == "start"]
        starts[1]["task_code"] = starts[1]["task_code"] + 1
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")

    recipe, key = _populate_generated(tmp_path, "slparad1", datetime.datetime(2027, 8, 3, 9, 0),
                                      mutate=miscode, runs=True, rig_record=_rig_record(paradigms=True))
    strobed = int(recipe.blocks[1].task_type)
    problems = (core.RunRecordProblem & key).fetch("problem").tolist()
    assert f"run 2: the rig's record says task code {strobed + 1}, the stream strobed {strobed}" in problems
    configs = (core.RunConfig & key).to_dicts(order_by="run_number")
    assert [(row["run_number"], row["config"]) for row in configs] == [(1, "standard"), (2, None)]
