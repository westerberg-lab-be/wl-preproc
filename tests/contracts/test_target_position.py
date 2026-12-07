import pytest

from wl_xpreproc.contracts.events import (
    DVA_OFFSET,
    PAYLOAD_WORD_COUNTS,
    Escape,
    TargetRole,
    TaskEvent,
    TaskTypeCode,
    decode_dva,
    encode_dva,
)


def test_screen_centre_is_the_offset():
    """Design spec section 4.1: straight ahead is 32768 on both axes."""
    assert encode_dva(0.0) == DVA_OFFSET == 32768


def test_the_worked_example_from_the_spec():
    """A target 10 degrees right and 5 up -- section 4.1's own table."""
    assert encode_dva(10.0) == 33768
    assert encode_dva(5.0) == 33268


def test_it_round_trips_across_the_range():
    for deg in (-327.0, -10.5, -0.01, 0.0, 0.01, 10.5, 327.0):
        assert decode_dva(encode_dva(deg)) == pytest.approx(deg, abs=0.005)


def test_a_word_always_fits_sixteen_bits():
    """A payload word wider than the bus would be silently truncated by the
    sync box, and the truncation is not detectable downstream."""
    for deg in (-327.68, 327.67):
        assert 0 <= encode_dva(deg) <= 0xFFFF


def test_out_of_range_is_refused_not_clamped():
    """Clamping would place a target at the edge of the screen and report
    success -- a plausible number, which is this project's signature defect."""
    with pytest.raises(ValueError, match="out of range"):
        encode_dva(400.0)


def test_the_escape_declares_three_payload_words():
    assert PAYLOAD_WORD_COUNTS[Escape.TARGET_POSITION] == 3
    assert Escape.TARGET_POSITION == 0x8004


def test_roles_are_distinct_and_start_at_the_fixation_point():
    assert TargetRole.FIXATION_POINT == 0
    assert TargetRole.SACCADE_TARGET == 1
    assert len(set(TargetRole)) == len(list(TargetRole))


# --- PARAM_CHANGE (HANDOVER-wl-expcontroller.md Ask 2) ----------------------
#
# wl-xcon supports live parameter editing between trials; a change
# at trial 300 is otherwise invisible at analysis. Carries a sequence number,
# not the changed values -- Escape's own docstring gives the reasoning, the
# same one BLOCK_START already follows: content belongs in the stream when
# the recording must stay interpretable without external files, and
# parameter values always travel with the session directory instead.


def test_no_pre_existing_escape_value_moved():
    """A frozen interface a separate piece of software is written against
    (Escape's own docstring: wl-xcon emits against this codec).
    Adding `PARAM_CHANGE` must not renumber anything -- pinned by name AND
    value, the same discipline `test_no_pre_existing_task_type_code_moved`
    applies to `TaskTypeCode`."""
    assert Escape.TRIAL_NUMBER == 0x8001
    assert Escape.BLOCK_START == 0x8002
    assert Escape.CONDITION == 0x8003
    assert Escape.TARGET_POSITION == 0x8004


def test_param_change_takes_the_next_free_escape():
    assert Escape.PARAM_CHANGE == 0x8005


def test_param_change_declares_two_payload_words():
    """A uint32 sequence number, high word first -- the same shape
    `TRIAL_NUMBER` and `CONDITION` already have."""
    assert PAYLOAD_WORD_COUNTS[Escape.PARAM_CHANGE] == 2


# --- Calibration blocks and calibration epochs ------------------------------
#
# Ruled 2026-08-31: BOTH mechanisms, for two different situations. A whole
# dedicated block declares itself in its own `BLOCK_START` payload, since
# 2026-12-03 by the gaze-calibration task's code (`GAZE_CALIBRATION_TASK_CODE`,
# None until wl-xtasks allocates it); an epoch inside any other task is
# bounded by a marker pair (`TaskEvent.CALIBRATION_START`/`CALIBRATION_END`).


def test_task_codes_one_to_seven_are_retired():
    """The PI ruled the standing codes 1-7 renumbered in place on 2026-12-03
    (wl-xcon's paradigm design section 3.2, answer 5b): every task takes a
    code 100-255 from wl-xtasks, and wl-xcon never strobed one but 0. The
    class mirrors only what wl-xtasks allocates, and none is yet."""
    from wl_xpreproc.contracts import events

    assert list(TaskTypeCode) == []
    assert events.GAZE_CALIBRATION_TASK_CODE is None
    assert events.TASK_CODES == range(100, 256)
    assert events.NO_TASK_CODE == 0


def test_no_pre_existing_task_event_moved():
    assert TaskEvent.FIXATION_ACQUIRED == 256
    assert TaskEvent.FIXATION_END == 257


def test_the_calibration_epoch_markers_take_the_next_free_task_events():
    assert TaskEvent.CALIBRATION_START == 258
    assert TaskEvent.CALIBRATION_END == 259


def test_every_task_event_sits_in_its_own_allocated_range():
    """256-4095 (module docstring's range allocation). Below 256 collides with
    `Marker`'s session/block/trial namespace, which shares the same wire and
    is decoded by value alone -- `decode_stream` has no way to tell the two
    apart, so an out-of-range task event would decode AS a marker."""
    for event in TaskEvent:
        assert 256 <= event.value <= 4095


def test_task_type_codes_task_events_and_escapes_are_each_distinct():
    """An IntEnum silently ALIASES a duplicate value rather than refusing it:
    a second member declared `= 7` would become `TaskTypeCode.CALIBRATION`
    under a different name, and iteration would not even list it. Comparing
    the value set's size against the declared-member count is what catches
    that, since `len(TaskTypeCode)` counts canonical members only.

    `Escape` joins `TaskTypeCode`/`TaskEvent` here rather than getting a
    fourth, separately-written copy of the same check: `PARAM_CHANGE` is a
    new member of exactly the same kind of frozen, by-value interface, and
    this is the one place that must catch it colliding with an existing
    Escape value, such as `TARGET_POSITION`."""
    for enum_type in (TaskTypeCode, TaskEvent, Escape):
        values = [member.value for member in enum_type]
        assert len(set(values)) == len(values)
        assert len(values) == len(enum_type.__members__)
