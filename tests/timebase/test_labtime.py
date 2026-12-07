"""The rig's timed event log and clock pairs, placed on session time (design
spec `2026-10-18-training-records-and-backup-clock-design.md` amendments 21-23
and 73; wl-xcon's shapes as merged at `7c0845b6`)."""

from __future__ import annotations

import json

import pytest

OPENED = 1_800_000_000.25  # process 0's open on its anchored clock
HOST_LEAD = 0.0004  # the host clock ahead of the anchored clock at the open


def _sync(synchronized=True):
    return {"source": "chrony", "synchronized": synchronized, "offset": 0.0002, "error": 0.005, "read_at": 0.0}


def _clock_row(kind, process, at, host, *, opened=None, synchronized=True):
    row = {"kind": kind, "process": process, "at": at, "host": host, "spread": 1e-6,
           "sync": {**_sync(synchronized), "read_at": at}}
    if opened is not None:
        row["opened"] = opened
    return row


def _write(tmp_path, words, clock, *, torn_words=None, torn_clock=None):
    xcon = tmp_path / "xcon"
    xcon.mkdir()
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in words) + (torn_words or "")
    (xcon / "words.jsonl").write_text(text, encoding="utf-8")
    text = "".join(json.dumps(row) + "\n" for row in clock) + (torn_clock or "")
    (xcon / "clock.jsonl").write_text(text, encoding="utf-8")
    return tmp_path


def _process(process, anchor, session_times, words, *, start_n=0, rate=1.0, host_of=None):
    """Words at `session_times` for a process whose anchored clock reads
    `anchor + t` at session time t, and its clock rows: an open at its first
    word's time, a pair a minute, and a close."""
    host_of = host_of or (lambda t: OPENED + HOST_LEAD + t * rate)
    rows = [{"at": anchor + t, "n": start_n + i, "process": process, "word": word}
            for i, (t, word) in enumerate(zip(session_times, words, strict=True))]
    first, last = session_times[0], session_times[-1]
    pair_times = [first + 60.0 * k for k in range(1, int((last - first) // 60.0) + 1)]
    clock = [_clock_row("open", process, anchor + first, host_of(first), opened=anchor + first)]
    clock += [_clock_row("pair", process, anchor + t, host_of(t)) for t in pair_times]
    clock.append(_clock_row("close", process, anchor + last, host_of(last)))
    return rows, clock


def test_one_process_is_on_session_time_at_rate_one(tmp_path):
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    times = [0.0, 0.5, 61.0, 125.25]
    words, clock = _process(0, OPENED, times, [1, 2, 3, 4])
    timeline = read_lab_timeline(_write(tmp_path, words, clock))
    assert timeline.opened == OPENED and timeline.problems == () and timeline.unjoined == ()
    ((stretch),) = timeline.stretches
    assert [word for _, word in stretch] == [1, 2, 3, 4]
    assert [t for t, _ in stretch] == pytest.approx(times, abs=1e-9)


def test_a_resumed_process_is_joined_through_the_host_clock(tmp_path):
    """Process 1's anchor is 3.7 s off process 0's, and its host clock runs
    20 ppm fast against it: its words land at their true session times."""
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    host = lambda t: OPENED + HOST_LEAD + t  # noqa: E731 -- lab time, the truth
    first, first_clock = _process(0, OPENED, [0.0, 30.0, 70.0], [1, 2, 3], host_of=host)
    # Process 1's anchored clock reads `OPENED + 3.7 + t * (1 - 20e-6)` at
    # session time t, so its host (the truth) is that reading's inverse.
    anchor_k, drift = OPENED + 3.7, 20e-6
    times = [200.0, 260.0, 330.0]
    second = [{"at": anchor_k + t * (1 - drift), "n": i, "process": 1, "word": w}
              for i, (t, w) in enumerate(zip(times, [4, 5, 6], strict=True))]
    second_clock = [_clock_row("open", 1, anchor_k + 200.0 * (1 - drift), host(200.0), opened=anchor_k + 200.0)]
    second_clock += [_clock_row("pair", 1, anchor_k + t * (1 - drift), host(t)) for t in (260.0, 300.0)]
    second_clock.append(_clock_row("close", 1, anchor_k + 330.0 * (1 - drift), host(330.0)))
    timeline = read_lab_timeline(_write(tmp_path, first + second, first_clock + second_clock))
    assert timeline.unjoined == () and timeline.problems == ()
    process_0, process_1 = timeline.stretches
    assert [t for t, _ in process_0] == pytest.approx([0.0, 30.0, 70.0], abs=1e-6)
    assert [t for t, _ in process_1] == pytest.approx(times, abs=1e-4)


def test_a_stepped_host_clock_leaves_that_process_unjoined(tmp_path):
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    first, first_clock = _process(0, OPENED, [0.0, 70.0], [1, 2])
    stepped = lambda t: OPENED + HOST_LEAD + t + (0.5 if t > 250.0 else 0.0)  # noqa: E731
    second, second_clock = _process(1, OPENED + 2.0, [200.0, 330.0], [3, 4], host_of=stepped)
    second_clock.insert(1, _clock_row("pair", 1, OPENED + 2.0 + 260.0, stepped(260.0)))
    timeline = read_lab_timeline(_write(tmp_path, first + second, first_clock + second_clock))
    assert timeline.unjoined == (1,)
    assert len(timeline.stretches) == 1 and [w for _, w in timeline.stretches[0]] == [1, 2]
    assert any("process 1" in problem and "not placed" in problem for problem in timeline.problems)


def test_a_lost_row_and_a_gap_in_n_split_the_stretches_and_are_losses(tmp_path):
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    words, clock = _process(0, OPENED, [0.0, 1.0, 2.0, 3.0, 4.0], [1, 2, 3, 4, 5])
    words[3]["n"], words[4]["n"] = 5, 6  # a gap after n = 2 with no row
    lost = {"after_n": 0, "lost": 3, "process": 0}
    timeline = read_lab_timeline(_write(tmp_path, [words[0], lost, *words[1:]], clock))
    assert [[w for _, w in stretch] for stretch in timeline.stretches] == [[1], [2, 3], [4, 5]]
    assert len(timeline.losses) == 2


def test_a_torn_last_line_is_skipped_and_said(tmp_path):
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    words, clock = _process(0, OPENED, [0.0, 1.0], [1, 2])
    timeline = read_lab_timeline(_write(tmp_path, words, clock, torn_words='{"at": 1800000002.0, "n": 2, "pro',
                                        torn_clock='{"kind": "pair", "pro'))
    assert [w for _, w in timeline.stretches[0]] == [1, 2]
    assert timeline.problems == ("clock.jsonl line 3: not a clock row or JSON (a torn line), so it is skipped",
                                 "words.jsonl line 3: not a word, an overflow or JSON (a torn line), so it is skipped")


@pytest.mark.parametrize("synchronized", [True, False, None])
def test_synchronized_at_open_is_process_zeros(tmp_path, synchronized):
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    words, clock = _process(0, OPENED, [0.0, 1.0], [1, 2])
    clock[0]["sync"]["synchronized"] = synchronized
    assert read_lab_timeline(_write(tmp_path, words, clock)).synchronized_at_open is synchronized


def test_no_open_row_for_process_zero_is_no_timeline(tmp_path):
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    words, clock = _process(0, OPENED, [0.0, 1.0], [1, 2])
    assert read_lab_timeline(_write(tmp_path, words, clock[1:])) is None
    assert read_lab_timeline(tmp_path / "absent") is None


def test_a_step_between_a_processs_only_two_rows_is_refused_by_its_rate(tmp_path):
    """The final review's I1: two rows always fit exactly, so a short
    process's step shows only in its rate; past `LAB_RATE_LIMIT_PPM` it has
    no map (as amendment 18's rig clock drift limit)."""
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    first, first_clock = _process(0, OPENED, [0.0, 70.0], [1, 2])
    stepped = lambda t: OPENED + HOST_LEAD + t + (0.5 if t > 225.0 else 0.0)  # noqa: E731
    second, second_clock = _process(1, OPENED + 2.0, [200.0, 250.0], [3, 4], host_of=stepped)
    assert [row["kind"] for row in second_clock] == ["open", "close"]
    timeline = read_lab_timeline(_write(tmp_path, first + second, first_clock + second_clock))
    assert timeline.unjoined == (1,)
    assert any("process 1" in problem and "ppm" in problem for problem in timeline.problems)


# --- wl-xcon's own sessions (its paradigms branch at f9be72dd, 2026-12-05) ---

_REAL = __import__("pathlib").Path(__file__).resolve().parents[1] / "fixtures" / "xcon_lab_time"


@pytest.mark.parametrize(("host", "synchronized"), [("mac", None), ("wh-dws0", True)])
def test_wl_xcons_reference_sessions_are_timed_whole(host, synchronized):
    """Two real, closed sessions (the fixtures' README): one process, every
    word placed, nothing lost or said, and the five trials the rig ran."""
    from wl_xpreproc.contracts.events import DecodeError, decode_stream
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    timeline = read_lab_timeline(_REAL / host)
    assert (timeline.problems, timeline.losses, timeline.unjoined) == ((), (), ())
    assert timeline.synchronized_at_open is synchronized
    (stretch,) = timeline.stretches
    events = decode_stream(list(stretch))
    assert not [event for event in events if isinstance(event, DecodeError)]
    assert len(assemble(events).trials) == 5


def test_a_session_not_closed_is_said_to_be_killed_or_still_open(tmp_path):
    """wl-xcon, 2026-12-05: a folder can be copied while its session is still
    open, so a missing close row is "killed, or not yet closed"."""
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    words, clock = _process(0, OPENED, [0.0, 1.0], [1, 2])
    timeline = read_lab_timeline(_write(tmp_path, words, clock[:-1]))
    assert timeline.problems == ("process 0 has no close row: it was killed, or its session is not yet closed, and "
                                 "may have lost its words since its last boundary",)
