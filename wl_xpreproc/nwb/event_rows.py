"""The file's task events, read from the decoded stream (design spec
`2026-12-08-nwb-reader-design.md` section 4).

Read from the stream rather than from element-event's `Event`: `Event` keeps
no stream order, its key (type, time) merges two identical events, and its
times are stored, not the measured doubles. Each row names its event as
`schema/events.py` names the `Event` row, and adds the code word as
transmitted, the trial the event sits in by the stream, and its place in the
stream. Database-free."""

from __future__ import annotations

from wl_xpreproc.contracts.events import DecodeError, DecodedEvent, Escape, Marker, PayloadEvent


def _u32(words: tuple[int, ...]) -> int:
    """Two 16-bit words, high word first (`schema/events.py::_u32`)."""
    return (words[0] << 16) | words[1]


def _named(event) -> dict:
    """The event's name, code and payload fields, as `schema/events.py`
    stores them."""
    if isinstance(event, PayloadEvent):
        row = {"event_type": event.escape.name, "code": int(event.escape.value),
               "trial_id": None, "block_id": None, "condition": None}
        if event.escape is Escape.TRIAL_NUMBER:
            row["trial_id"] = _u32(event.words)
        elif event.escape is Escape.BLOCK_START:
            row["block_id"] = int(event.words[0])
        elif event.escape is Escape.CONDITION:
            row["condition"] = str(_u32(event.words))
        return row
    try:
        name = Marker(event.code).name
    except ValueError:
        name = f"CODE_{event.code}"
    return {"event_type": name, "code": int(event.code), "trial_id": None, "block_id": None, "condition": None}


def _in_trial(events: list) -> list[int]:
    """The trial each event sits in, by the stream, -1 for none, as
    `events/assemble.py` numbers trials: a `TRIAL_START`, or a
    `TRIAL_NUMBER` with no trial open, opens one; its latest `TRIAL_NUMBER`
    names it; its `TRIAL_END`, the next `TRIAL_START` or the stream's end
    closes it. A trial's number arrives after its start, so each is assigned
    when the trial closes."""
    numbers = [-1] * len(events)
    opened: int | None = None  # the position the open trial began at
    named: int | None = None

    def close(through: int) -> None:
        nonlocal opened, named
        if opened is not None and named is not None:
            numbers[opened:through + 1] = [named] * (through + 1 - opened)
        opened = named = None

    for position, event in enumerate(events):
        if isinstance(event, PayloadEvent) and event.escape is Escape.TRIAL_NUMBER:
            if opened is None:
                opened = position
            named = _u32(event.words)
        elif not isinstance(event, PayloadEvent) and event.code == Marker.TRIAL_START:
            close(position - 1)
            opened = position
        elif not isinstance(event, PayloadEvent) and event.code == Marker.TRIAL_END:
            close(position)
    close(len(events) - 1)
    return numbers


def stream_rows(decoded: list[DecodedEvent], bounds: list[tuple[float, float]]) -> list[dict]:
    """One row per decoded event (decode errors are not events) inside one of
    `bounds`, each `(low, high)` inclusive: `time_s, event_type, code,
    trial_id, block_id, condition, in_trial, stream_index`. `stream_index`
    counts the whole session's events from 0, so it is numbered before rows
    outside the bounds are dropped."""
    events = [event for event in decoded if not isinstance(event, DecodeError)]
    trials = _in_trial(events)
    rows = []
    for index, (event, in_trial) in enumerate(zip(events, trials, strict=True)):
        if not any(low <= event.time_s <= high for low, high in bounds):
            continue
        rows.append({"time_s": float(event.time_s), **_named(event), "in_trial": in_trial, "stream_index": index})
    return rows
