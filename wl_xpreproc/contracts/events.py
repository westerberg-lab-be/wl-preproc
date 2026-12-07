"""16-bit strobed event code protocol. Frozen interface — see spec section 4.2.

Range allocation:
    1-255       session/block markers and trial outcomes  (Marker)
    256-4095    task events
    4096-32767  task-specific / condition encoding
    32768+      escape codes introducing multi-word payloads  (Escape)

Task type codes are a separate 1-255 namespace carried *inside* a BLOCK_START
payload, so a block is self-describing in the recording even when the ELN is
wrong or late.

Full width goes to the sync box and NI; Intan RHS receives the strobe only,
because its 16 digital inputs cannot fit 16 data lines plus strobe plus barcode.

**Ownership splits on decodability versus meaning**, per wl-xcon's
ADR-0007 (`docs/design/decisions/ADR-0007-event-vocabulary-ownership.md`,
accepted 2026-08-31). If getting it wrong makes a recording UNDECODABLE it is
this module's; if it makes the recording UNINTERPRETABLE it is `wl-xtasks`':

    framing, escapes, checksum, payload word counts, DVA encoding   here
    Marker 1-255, session/block/trial structure                     here
    TaskEvent 256-4095, lab-wide task-event semantics               wl-xtasks
    TaskTypeCode 100+, lab-defined task identities                  wl-xtasks
    task-specific / condition 4096-32767                            wl-xtasks

That ADR was written because two manifests contradicted each other:
`wl-xtasks/wl.yaml` published `task-event-vocabulary` claiming "wl-xpreproc reads
event handling from here rather than defining it", while this file was already
a frozen interface defining it. `wlo validate` cannot catch that -- it checks
that a published name resolves to exactly one publisher, not that a description
is true -- so it was found by reading both repositories.

**That clause is now settled: AGREED 2026-09-01.** `TaskEvent` 256-4095 is
wl-xtasks' to allocate. The four values already allocated here (256-259)
transfer as ALREADY-ALLOCATED -- ownership moving is not permission to
renumber, and renumbering would silently relabel every event in every prior
recording. wl-xcon is therefore no longer confined to 4096-32767 on
this repository's account.

The enum below stays here because wl-xtasks publishes `task-event-vocabulary`
as `stability: planned` and defines no `TaskEvent` in code, so this is the
only implementation and this pipeline must decode those values today. It is a
MIRROR of wl-xtasks' allocation, not the source of truth -- the same shape
wl-xcon's `encode.py` uses when it mirrors `PAYLOAD_WORD_COUNTS` rather
than importing it. **New task events are requested in wl-xtasks and never added
here.** When wl-xtasks ships a package this becomes a pinned dependency the way
`wl-sync` already is; `wl.yaml`'s `consumes` entry records the edge meanwhile.

Consequences of the rule that bind this module either way: no value is ever
renumbered; a NEW ESCAPE is an amendment to a frozen layer, while a new task
event is not; and nobody writes a second decoder -- wl-xcon tests
conformance by round-tripping its emitted streams through `decode_stream`
below, which is why its `encode.py` may mirror
`PAYLOAD_WORD_COUNTS` without becoming a second source of truth.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum

WORD_MASK = 0xFFFF


class Marker(IntEnum):
    """Session, block and trial markers. Range 1-255."""

    SESSION_START = 1
    SESSION_END = 2
    BLOCK_END = 3
    # A run that ends by design (design spec `2026-10-01-runs-and-trials-design.md`
    # section 2.1). Session structure, so this repository's under ADR-0007; a
    # run that faults sends none. Its start is `Escape.RUN_START`.
    RUN_END = 4
    TRIAL_START = 32
    TRIAL_END = 33
    TRIAL_CORRECT = 34
    TRIAL_ERROR = 35
    TRIAL_ABORT = 36
    TRIAL_FIXATION_BREAK = 37
    TRIAL_NO_RESPONSE = 38


class TaskTypeCode(IntEnum):
    """A task's code, carried inside `RUN_START` and `BLOCK_START` payloads.
    wl-xtasks allocates them, 100-255 (`TASK_CODES`); this class mirrors one
    only once it is allocated, as `TaskEvent` mirrors its vocabulary. None is
    yet. A recording names its run's task by the rig's declared name; a code
    not mirrored here is read and listed as its number.

    **Codes 1-7 were retired on 2026-12-03** by the PI's ruling, "renumber in
    place" (wl-xcon's paradigm design `2026-12-02-paradigms-design.md`
    section 3.2, answer 5b). They were RESTING_DARK 1, RF_MAP 2,
    PASSIVE_FLASH 3, SHAPE_MAP 4, COLOR_MAP 5, MEMORY_GUIDED_SACCADE 6 and
    CALIBRATION 7. wl-xcon never strobed a code but 0, so no recording but
    this repository's synthetic ones carried them, and the PI accepted those
    as test data. Until then this class said its values were "frozen and
    never renumbered"; the ruling is the one exception, made while nothing
    real used them.

    **A whole calibration block** declares itself by the gaze-calibration
    task's code, `GAZE_CALIBRATION_TASK_CODE`, None until wl-xtasks allocates
    it. A calibration epoch inside any task is `TaskEvent.CALIBRATION_START`
    and `CALIBRATION_END`, unchanged.
    """


NO_TASK_CODE = 0
"""A task that declares no code strobes this, as wl-xcon did for every task
before the paradigms build."""

TASK_CODES = range(100, 256)
"""wl-xtasks' range for task codes (wl-xcon's paradigm design section 3.2)."""

GAZE_CALIBRATION_TASK_CODE: int | None = None
"""The gaze-calibration task's code: a block whose `BLOCK_START` carries it
is a calibration block (`schema/eye.py::is_calibration_block`). None until
wl-xtasks allocates it, so until then no block is one by its code. Read at
call time, through this module."""


class TargetRole(IntEnum):
    """Which on-screen target a `TARGET_POSITION` payload describes.

    A memory-guided saccade task puts a fixation point and a target on
    screen simultaneously; without a role two payloads are ambiguous. It also
    tells calibration which target the animal was demonstrably looking at.
    """

    FIXATION_POINT = 0
    SACCADE_TARGET = 1


class Escape(IntEnum):
    """Escape codes introducing multi-word payloads. Range 32768+.

    **`PARAM_CHANGE` carries a sequence number, not the values that
    changed** (HANDOVER-wl-expcontroller.md Ask 2). wl-xcon
    supports live parameter editing between trials -- their own example is
    changing a search array's eccentricity from 0 to 10 degrees while the
    animal works -- and a change at trial 300 is otherwise invisible at
    analysis: the per-trial snapshot holds the content, but not the moment
    on the recorded clock it took effect.

    Follows this module's own reasoning for `BLOCK_START` (module
    docstring: a block is self-describing "even when the ELN is wrong or
    late"): content belongs in the stream when the recording must stay
    interpretable without external files. A task type qualifies; parameter
    VALUES do not, since they always travel with the session directory --
    the same shape `ingest/params.py`'s own `session_params.yaml` already
    gives session parameters that reach this pipeline outside the code
    stream -- and encoding floats into 16-bit words would cost precision
    and buy nothing the session directory does not already have. Two words
    for a uint32 reuses the shape `TRIAL_NUMBER` and `CONDITION` already
    have, below.
    """

    TRIAL_NUMBER = 0x8001
    BLOCK_START = 0x8002
    CONDITION = 0x8003
    TARGET_POSITION = 0x8004
    PARAM_CHANGE = 0x8005
    # A run's start, carrying its number in the session and its task: the
    # run is identified in the recording itself, as a block is, so a lost code
    # costs one run rather than renumbering the rest (design spec
    # `2026-10-01-runs-and-trials-design.md` section 2.1; the requester's
    # vocabulary: a run holds blocks, a block holds trials).
    RUN_START = 0x8006


PAYLOAD_WORD_COUNTS: dict[Escape, int] = {
    Escape.TRIAL_NUMBER: 2,  # uint32, high word first
    Escape.BLOCK_START: 2,  # (block_number, task_type_code)
    Escape.CONDITION: 2,  # uint32, high word first
    Escape.TARGET_POSITION: 3,  # (role, x_dva, y_dva)
    Escape.PARAM_CHANGE: 2,  # uint32 sequence number, high word first
    Escape.RUN_START: 2,  # (run_number, task_type_code), BLOCK_START's layout
}


class TaskEvent(IntEnum):
    """Task events. Range 256-4095. **Allocated in wl-xtasks, mirrored here.**

    Do not add a value to this enum. The range is wl-xtasks' to allocate
    (wl-xcon ADR-0007, its pending clause agreed by this repository
    2026-09-01); a new task event is requested there and mirrored here once it
    exists. The four below predate the split and transfer as already-allocated
    -- **none of them is ever renumbered**, because a renumbering silently
    relabels every event in every recording already on disk.

    Mirrored rather than imported because wl-xtasks publishes this artifact as
    `stability: planned` and has no package to import from yet; this pipeline
    still has to decode these values today. See the module docstring.

    `Marker.TRIAL_FIXATION_BREAK` already covers a failed hold;
    `FIXATION_ACQUIRED`/`FIXATION_END` bound a successful one, which is the
    window calibration fits against.

    **`CALIBRATION_START`/`CALIBRATION_END` are the second of the two
    calibration mechanisms** (ruled 2026-08-31; the first is a block carrying
    the gaze-calibration task's code, `GAZE_CALIBRATION_TASK_CODE`). They
    bound a calibration epoch WITHIN any task, so gathering calibration points
    does not require giving them their own block -- the case a task code
    alone cannot express, since a block has exactly one task.

    The two are complementary, not alternatives: a dedicated block reliably
    supplies six well-spread targets, which is what decides whether a session
    reaches the second-order rung at all, while an in-task epoch is what makes
    the points a normal task already produces attributable.

    **Values are frozen and never renumbered**: a separate piece of software
    is written against these numbers, and a renumbering silently relabels
    every event in every recording made before it.
    """

    FIXATION_ACQUIRED = 256
    FIXATION_END = 257
    CALIBRATION_START = 258
    CALIBRATION_END = 259


# Degrees of visual angle, offset-binary, hundredths of a degree.
#
# **Degrees, not pixels:** this pipeline holds no screen geometry -- no viewing
# distance, no pixel pitch -- and acquiring it would mean a second transport for
# numbers that differ per rig and change whenever a monitor moves. Whatever
# renders the stimulus knows the geometry; this pipeline deliberately holds
# none. (This used to name MonkeyLogic's own `ScreenInfo.PixelsPerDegree` as
# the system that holds it. Under wl-xcon's ADR-0005 MonkeyLogic is
# not deployed at all, so that clause named a system that would not exist --
# and separately, `bhv2.py`'s own module docstring ("Which top-level block,
# and which of its fields") already found no `ScreenInfo` block exists even
# in MonkeyLogic itself: the real block is `MLConfig`. The argument does not
# need either name: it holds for whichever task renders the stimulus.)
#
# **Not even "the" pixels-per-degree of a rig is one number, which only
# strengthens the case above.** HANDOVER-wl-expcontroller.md Ask 5: these rigs
# run a split-screen mirror stereoscope, so one screen carries two viewports
# with their own centres and their own folded optical path lengths, and the
# display itself runs in one of two modes with a different deg/pixel each.
# Degrees stay well-defined regardless of which viewport or mode is active;
# a single PixelsPerDegree for "the rig" would already be the wrong shape to
# put on the wire even if this pipeline wanted screen geometry at all.
#
# **Offset-binary, not two's complement:** no sign-extension convention to get
# wrong across the task, the sync box and this decoder.
DVA_SCALE = 100
DVA_OFFSET = 32768
_DVA_MIN = -DVA_OFFSET / DVA_SCALE
_DVA_MAX = (0xFFFF - DVA_OFFSET) / DVA_SCALE


def encode_dva(degrees: float) -> int:
    """One axis of a target position, as a payload word."""
    if not _DVA_MIN <= degrees <= _DVA_MAX:
        raise ValueError(
            f"target position {degrees} deg is out of range "
            f"[{_DVA_MIN}, {_DVA_MAX}]; refused rather than clamped, because a "
            "clamped target reports a position the task did not use"
        )
    return round(degrees * DVA_SCALE) + DVA_OFFSET


def decode_dva(word: int) -> float:
    """The inverse of `encode_dva`."""
    return (word - DVA_OFFSET) / DVA_SCALE


@dataclass(frozen=True, slots=True)
class SimpleEvent:
    time_s: float
    code: int


@dataclass(frozen=True, slots=True)
class PayloadEvent:
    time_s: float
    escape: Escape
    words: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class DecodeError:
    time_s: float
    reason: str


DecodedEvent = SimpleEvent | PayloadEvent | DecodeError


def _checksum(escape: Escape, words: Sequence[int]) -> int:
    accumulator = int(escape)
    for word in words:
        accumulator ^= word
    return accumulator & WORD_MASK


def encode_payload(escape: Escape, words: Sequence[int]) -> list[int]:
    """Return the full word sequence: escape, payload words, checksum."""
    expected = PAYLOAD_WORD_COUNTS[escape]
    if len(words) != expected:
        raise ValueError(f"{escape.name} takes {expected} words, got {len(words)}")
    for word in words:
        if not 0 <= word <= WORD_MASK:
            raise ValueError(f"payload word out of 16-bit range: {word}")
    return [int(escape), *words, _checksum(escape, words)]


def decode_stream(words: Sequence[tuple[float, int]]) -> list[DecodedEvent]:
    """Decode a strobed word stream into events.

    Never raises on malformed input: a corrupt or truncated payload yields a
    DecodeError and decoding continues, so one bad trial cannot lose a session.
    """
    events: list[DecodedEvent] = []
    index = 0
    while index < len(words):
        time_s, code = words[index]
        try:
            escape = Escape(code)
        except ValueError:
            events.append(SimpleEvent(time_s=time_s, code=code))
            index += 1
            continue

        count = PAYLOAD_WORD_COUNTS[escape]
        needed = count + 1  # payload words plus checksum
        available = words[index + 1 : index + 1 + needed]
        if len(available) < needed:
            events.append(DecodeError(time_s=time_s, reason=f"truncated {escape.name} payload"))
            break

        payload = tuple(word for _, word in available[:count])
        if available[count][1] != _checksum(escape, payload):
            events.append(DecodeError(time_s=time_s, reason=f"{escape.name} checksum mismatch"))
        else:
            events.append(PayloadEvent(time_s=time_s, escape=escape, words=payload))
        index += 1 + needed
    return events
