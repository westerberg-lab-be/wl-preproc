"""The file's task events from the decoded stream: each one's code, its trial
and its place in the stream (design spec `2026-12-08-nwb-reader-design.md`
section 4)."""

from __future__ import annotations

from wl_xpreproc.contracts.events import DecodeError, Escape, Marker, PayloadEvent, SimpleEvent

EVERYTHING = [(-1.0, 1e9)]


def _number(time_s: float, number: int) -> PayloadEvent:
    return PayloadEvent(time_s, Escape.TRIAL_NUMBER, (number >> 16, number & 0xFFFF))


def _marker(time_s: float, marker: Marker) -> SimpleEvent:
    return SimpleEvent(time_s, int(marker))


def _rows(decoded, bounds=EVERYTHING):
    from wl_xpreproc.nwb.event_rows import stream_rows

    return stream_rows(decoded, bounds)


def test_payload_rows_carry_their_escapes_code():
    (row,) = _rows([_number(1.0, 70000)])

    assert row["event_type"] == "TRIAL_NUMBER"
    assert row["code"] == Escape.TRIAL_NUMBER.value
    assert row["trial_id"] == 70000
    assert (row["block_id"], row["condition"]) == (None, None)


def test_block_and_condition_payloads_carry_what_they_name():
    block, condition = _rows([PayloadEvent(1.0, Escape.BLOCK_START, (4, 2)),
                              PayloadEvent(2.0, Escape.CONDITION, (0, 9))])

    assert (block["code"], block["block_id"]) == (Escape.BLOCK_START.value, 4)
    assert (condition["code"], condition["condition"]) == (Escape.CONDITION.value, "9")


def test_task_event_codes_keep_their_name_and_gain_their_number():
    marker, task = _rows([_marker(1.0, Marker.TRIAL_START), SimpleEvent(1.5, 257)])

    assert (marker["event_type"], marker["code"]) == ("TRIAL_START", 32)
    assert (task["event_type"], task["code"]) == ("CODE_257", 257)


def test_in_trial_follows_the_stream_through_a_burst():
    decoded = [_marker(0.5, Marker.TRIAL_START), _number(0.5, 7), _marker(1.0, Marker.TRIAL_END),
               _marker(1.0, Marker.TRIAL_START), _number(1.0, 8), _marker(1.0, Marker.TRIAL_CORRECT),
               _marker(2.0, Marker.TRIAL_END)]
    rows = _rows(decoded)

    assert [row["in_trial"] for row in rows] == [7, 7, 7, 8, 8, 8, 8]


def test_an_unnamed_trial_and_the_gaps_are_minus_one():
    decoded = [_marker(0.5, Marker.TRIAL_START), SimpleEvent(0.6, 300), _marker(0.7, Marker.TRIAL_END),
               SimpleEvent(0.8, 300),
               _marker(1.0, Marker.TRIAL_START), _number(1.0, 3), _marker(1.5, Marker.TRIAL_END),
               SimpleEvent(1.6, 300)]

    assert [row["in_trial"] for row in _rows(decoded)] == [-1, -1, -1, -1, 3, 3, 3, -1]


def test_a_trial_start_closes_one_left_open():
    decoded = [_marker(0.5, Marker.TRIAL_START), _number(0.5, 1), SimpleEvent(0.6, 300),
               _marker(1.0, Marker.TRIAL_START), _number(1.0, 2), _marker(1.5, Marker.TRIAL_END)]

    assert [row["in_trial"] for row in _rows(decoded)] == [1, 1, 1, 2, 2, 2]


def test_stream_index_counts_the_session_not_the_file():
    decoded = [_marker(0.5, Marker.TRIAL_START), DecodeError(0.55, "lost"), _number(0.5, 1),
               _marker(0.9, Marker.TRIAL_END), _marker(5.0, Marker.TRIAL_START), _number(5.0, 2),
               _marker(5.5, Marker.TRIAL_END)]
    rows = _rows(decoded, bounds=[(4.0, 6.0)])

    assert [row["stream_index"] for row in rows] == [3, 4, 5]
    assert [row["in_trial"] for row in rows] == [2, 2, 2]
