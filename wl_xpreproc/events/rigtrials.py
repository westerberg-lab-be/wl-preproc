"""The rig's own record of every trial: wl-xcon's `xcon/trials.jsonl`
(design spec `2026-09-29-nwb-publishing-design.md` section 2.1).

**Codes own identity and timing; the rig's record owns content.** wl-xcon's own
allocation rule, verbatim: "Event codes carry identity and timing. The session
record carries content." (wl-xcon's S2 event-vocabulary design.) Each line of
the record is one trial -- `wl_xcon/record.py::Recorder.trial` -- with its
`index`, `subject`, `outcome`, the scheduler's `block` and `condition` names,
and `params`, "the whole resolved parameter set, per trial": the stimulus
settings it actually ran with.

**Read, never repaired.** A line that is not a JSON object with those fields is
reported as a problem, by line number, and left out; nothing is guessed. Two
animals routinely share one day's session directory, so the record carries the
subject on every line and only this subject's lines are kept: a line naming the
animal's folder spelling (`Ziggy`) is this animal's (`contracts/animals.py`).

**Each line is keyed by its `trial_number`** (design spec
`2026-10-01-runs-and-trials-design.md` section 3.1). Since wl-xcon's slice
b3a-1 a session holds several runs, each line names its run, and each run
counts its `index` from 0; since its XC-155 each line also carries
`trial_number`, counted from 1 across the session and equal to the stream's
`TRIAL_NUMBER`. That number is the key. A record from before XC-155, whose
lines name no run, is keyed by `index`, which then counted across the
session. A line that names a run but carries no `trial_number` has no key
across the session, so it is reported and left out.

**And what the line says beyond its six** (design spec
`2026-11-07-rig-record-fields-design.md` sections 2 and 3): since wl-xcon's
engine build C2a, what the trial did to its condition's count (`counting`,
never its answer, which `outcome` is), whether its stimulus appeared, which
trial it shows again and whether straight after it, the condition before it,
whether it is a drum's repeat and drumming was on, and the training aids on;
since C2b, the trial structure it played and the values its condition set that
a live edit overrode; since C3, where each drawn setting's range came from, the
settings a person held, those whose live change kept it out of moving up, and
a designed block's planned place; since XC-399, where each stimulus it showed
was and when (`stimuli`); since the pop-out search, each color set it drew
at a luminance its run had not yet realized (`color_realized`); since the
console settings build, the training switch the trial was drawn under
(`shaping`) and each look's size, an object's window and its drawn chromaticity
(`size_deg`, `window_deg`, `light_xy`, on a stimulus entry and on its objects,
by eye in a per-eye one); and the fluid it commanded. Each is optional
(`events/rigfields.py`): a line without it reads as before, and one it cannot
read is read as none, said once per field, never left out for it. `carries`
names the ones the line has, so a column is published only where some line
carries its field.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from wl_xpreproc.contracts.animals import same_animal
from wl_xpreproc.contracts.paths import XCON_DIRNAME
from wl_xpreproc.events.rigfields import (
    BOOLEAN,
    DRAWN,
    MAPPING,
    NUMBER,
    OBJECTS,
    TEXT,
    TEXTS,
    WHOLE,
    XY,
    XYZ,
    Fields,
    Kind,
)

RECORD_NAME = "trials.jsonl"
_FIELDS = ("index", "subject", "outcome", "block", "condition", "params")


@dataclasses.dataclass(frozen=True, slots=True)
class Planned:
    """A designed block's planned place for its trial (wl-xcon's engine build
    C3): in a sequence-balanced block its cycle and position, from 0, and
    whether it is in the cycle's lead-in; in a priming block its run of one
    value, from 0, whether it is that run's first, and the value planned."""

    cycle: int | None = None
    position: int | None = None
    lead_in: bool | None = None
    run: int | None = None
    switch: bool | None = None
    value: object = None


def _planned(value):
    if value is None:
        return None, True
    if not isinstance(value, dict):
        return None, False
    wholes, flags = ("cycle", "position", "run"), ("lead_in", "switch")
    if (any(not WHOLE.read(value.get(name))[1] for name in wholes)
            or any(not BOOLEAN.read(value.get(name))[1] for name in flags)):
        return None, False
    return Planned(**{name: value.get(name) for name in (*wholes, *flags)}, value=value.get("value")), True


PLANNED = Kind(_planned, "a planned place")


@dataclasses.dataclass(frozen=True, slots=True)
class Place:
    """Where something was drawn, as the rig's record says (wl-xcon's XC-399):
    its cyclopean per-axis position and its true eccentricity and polar angle,
    in degrees, each None where the record says none."""

    x: float | None = None
    y: float | None = None
    eccentricity: float | None = None
    polar: float | None = None


CONSOLE_KEYS = ("size_deg", "window_deg", "light_xy")


@dataclasses.dataclass(frozen=True, slots=True)
class AsDrawn:
    """What a look was drawn at, as the rig's console build records it: its
    size and an object's window, in degrees, and its drawn chromaticity (CIE
    xy), each None where the record says none or does not say; and, for an
    array's object only, whether it was drawn (False for a place left empty,
    the pop-out revision's XC-543). An entry's own `drawn` is the
    `Stimulus`'s, so an entry's `AsDrawn.drawn` is always None."""

    size_deg: float | None = None
    window_deg: float | None = None
    light_xy: tuple[float, float] | None = None
    drawn: bool | None = None
    # The CIE 1931 XYZ, in cd/m2, of the light the rig drew it with (its Y the
    # CIE luminance, not the macaque luminance a color set holds), null exactly
    # where `light_xy` is (wl-xcon's XC-562).
    light_xyz_cd_m2: tuple[float, float, float] | None = None


@dataclasses.dataclass(frozen=True, slots=True)
class Stimulus:
    """One entry of a trial line's `stimuli` (XC-399): a `Show` that put a
    stimulus up, or an `Update` that changed it while it was up, on the screen
    for at least one frame of the trial. `frame` and `off` are the trial's
    frames, from 1; `off` None while it stayed on to the trial's end. An
    array's `objects` and `target`, how its target is found (`found_by`:
    look, cue or none) and, for one found by none, whose `target` is None,
    the place an odd one would hold (`odd_place`, XC-543); a per-eye
    stimulus's `left` and `right` as
    written, their positions, by eye, in `eye_at`, and their objects, by eye,
    in `eye_objects`."""

    name: str | None
    kind: str | None
    frame: int | None
    off: int | None
    changed: tuple[str, ...]
    drawn: bool | None
    unresolved: str | None
    at: Place
    target: int | None = None
    objects: tuple[Place, ...] | None = None
    left: dict | None = None
    right: dict | None = None
    eye_objects: tuple[tuple[str, tuple[Place, ...]], ...] = ()
    # Each eye's own position, by eye, read as a cyclopean one is (the rig
    # record fields' final review, M4).
    eye_at: tuple[tuple[str, Place], ...] = ()
    # Console settings build: as drawn, on the entry and parallel to its
    # objects (`objects_as_drawn`, and `eye_objects_as_drawn` by eye);
    # `carries` names the CONSOLE_KEYS the entry or any of its objects has,
    # `light_xyz_cd_m2` (XC-562), and the pop-out revision's tokens below.
    as_drawn: AsDrawn = AsDrawn()
    objects_as_drawn: tuple[AsDrawn, ...] = ()
    eye_objects_as_drawn: tuple[tuple[str, tuple[AsDrawn, ...]], ...] = ()
    # The pop-out revision (XC-543): `carries` also names `found_by` and
    # `odd_place` where the entry has them, and `object_drawn` where any of its
    # objects, either eye's included, has `drawn`.
    found_by: str | None = None
    odd_place: int | None = None
    carries: frozenset[str] = frozenset()


def _place(entry: dict, fields: Fields, field: str) -> Place:
    """A position's four numbers. Its polar angle is wl-xcon's `direction`
    until its rename to `polar` (the requester's decision of 2026-10-30, and
    wl-xcon's PI's of 2026-11-04), so either is read."""
    angle = "polar" if "polar" in entry else "direction"
    return Place(**{name: fields.read(entry, key, NUMBER, field=f"{field}.{key}")
                    for name, key in (("x", "x"), ("y", "y"), ("eccentricity", "eccentricity"), ("polar", angle))})


def _as_drawn(entry: dict, fields: Fields, field: str, *, object_drawn: bool = False) -> AsDrawn:
    """An entry's or object's `AsDrawn`; `drawn` is read for an object only."""
    return AsDrawn(size_deg=fields.read(entry, "size_deg", NUMBER, field=f"{field}.size_deg"),
                   window_deg=fields.read(entry, "window_deg", NUMBER, field=f"{field}.window_deg"),
                   light_xy=fields.read(entry, "light_xy", XY, field=f"{field}.light_xy"),
                   light_xyz_cd_m2=fields.read(entry, "light_xyz_cd_m2", XYZ, field=f"{field}.light_xyz_cd_m2"),
                   drawn=fields.read(entry, "drawn", BOOLEAN, field=f"{field}.drawn") if object_drawn else None)


def _places(entry: dict, fields: Fields, field: str) -> tuple[tuple[Place, ...], tuple[AsDrawn, ...], set[str]] | None:
    """An entry's objects: where each was, what each was drawn at, and the
    console keys any carries; None when it names no objects."""
    objects = fields.read(entry, "objects", OBJECTS, field=f"{field}.objects")
    if objects is None:
        return None
    carried = {key for item in objects for key in (*CONSOLE_KEYS, "light_xyz_cd_m2") if key in item}
    if any("drawn" in item for item in objects):
        carried.add("object_drawn")
    return (tuple(_place(item, fields, f"{field}.objects[]") for item in objects),
            tuple(_as_drawn(item, fields, f"{field}.objects[]", object_drawn=True) for item in objects), carried)


def _stimuli(row: dict, fields: Fields) -> tuple[Stimulus, ...] | None:
    entries = fields.read(row, "stimuli", OBJECTS)
    if entries is None:
        return None
    out = []
    for entry in entries:
        eyes = {eye: fields.read(entry, eye, MAPPING, field=f"stimuli[].{eye}") for eye in ("left", "right")}
        eye_objects, eye_at, eye_drawn = [], [], []
        carried = {key for key in (*CONSOLE_KEYS, "light_xyz_cd_m2", "found_by", "odd_place") if key in entry}
        for eye, value in eyes.items():
            if value is not None:
                eye_at.append((eye, _place(value, fields, f"stimuli[].{eye}")))
            objects = None if value is None else _places(value, fields, f"stimuli[].{eye}")
            if objects is not None:
                eye_objects.append((eye, objects[0]))
                eye_drawn.append((eye, objects[1]))
                carried |= objects[2]
        placed = _places(entry, fields, "stimuli[]")
        if placed is not None:
            carried |= placed[2]
        out.append(Stimulus(
            name=fields.read(entry, "name", TEXT, field="stimuli[].name"),
            kind=fields.read(entry, "kind", TEXT, field="stimuli[].kind"),
            frame=fields.read(entry, "frame", WHOLE, field="stimuli[].frame"),
            off=fields.read(entry, "off", WHOLE, field="stimuli[].off"),
            changed=fields.read(entry, "changed", TEXTS, field="stimuli[].changed"),
            drawn=fields.read(entry, "drawn", BOOLEAN, field="stimuli[].drawn"),
            unresolved=fields.read(entry, "unresolved", TEXT, field="stimuli[].unresolved"),
            at=_place(entry, fields, "stimuli[]"), target=fields.read(entry, "target", WHOLE, field="stimuli[].target"),
            objects=None if placed is None else placed[0], left=eyes["left"], right=eyes["right"],
            eye_objects=tuple(eye_objects), eye_at=tuple(eye_at),
            as_drawn=_as_drawn(entry, fields, "stimuli[]"),
            objects_as_drawn=() if placed is None else placed[1], eye_objects_as_drawn=tuple(eye_drawn),
            found_by=fields.read(entry, "found_by", TEXT, field="stimuli[].found_by"),
            odd_place=fields.read(entry, "odd_place", WHOLE, field="stimuli[].odd_place"),
            carries=frozenset(carried)))
    return tuple(out)

# What a line may carry beyond its six, and how each is read.
OPTIONAL: dict[str, Kind] = {
    "counting": TEXT, "shown": BOOLEAN, "repeat_of": WHOLE, "at_once": BOOLEAN, "previous": TEXT,
    "drummed": BOOLEAN, "drumming": TEXT, "aids": TEXTS,  # engine build C2a
    "structure": TEXT, "overridden": TEXTS,  # C2b
    "drawn": DRAWN, "live": TEXTS, "eased": TEXTS, "planned": PLANNED,  # C3
    "fluid_ml": NUMBER,  # XC-026
    # Each color set the trial drew at a luminance its run had not yet
    # realized, by set name; null on every other line (the pop-out search's
    # XC-491, accepted 2026-11-14 and named `color_realized` at our ask).
    "color_realized": MAPPING,
    # The training switch as the trial was drawn: on, frozen or full
    # (wl-xcon's console settings build).
    "shaping": TEXT,
    # The kind of trial it was (normal, or a special kind's name; null for a
    # task declaring none) and whether its outcome counted on its block's
    # staircase (null where the block has none): the pop-out revision's
    # XC-543, accepted 2026-11-19, its `kind` renamed `trial_kind` at our ask.
    "trial_kind": TEXT, "stepped": BOOLEAN,
}


@dataclasses.dataclass(frozen=True, slots=True)
class RigTrial:
    number: int  # the stream's TRIAL_NUMBER: `trial_number`, or `index` before XC-155
    index: int
    outcome: str
    block: str
    condition: str
    params: dict
    run: int | None = None  # wl-xcon's, from 0; None before its slice b3a-1
    counting: str | None = None
    shown: bool | None = None
    repeat_of: int | None = None  # the `index`, in this run, of the trial it shows again
    at_once: bool | None = None
    previous: str | None = None
    drummed: bool | None = None
    drumming: str | None = None
    aids: tuple[str, ...] = ()
    structure: str | None = None
    overridden: tuple[str, ...] = ()
    drawn: dict | None = None
    live: tuple[str, ...] = ()
    eased: tuple[str, ...] = ()
    planned: Planned | None = None
    fluid_ml: float | None = None
    color_realized: dict | None = None
    shaping: str | None = None
    trial_kind: str | None = None
    stepped: bool | None = None
    stimuli: tuple[Stimulus, ...] | None = None
    carries: frozenset[str] = frozenset()


@dataclasses.dataclass(frozen=True, slots=True)
class RigRecord:
    trials: tuple[RigTrial, ...]
    problems: tuple[str, ...]


def read_rig_trials(session_dir: Path, subject: str) -> RigRecord | None:
    """This subject's trials from `<session>/xcon/trials.jsonl`, or `None`
    when the session has no such record."""
    path = Path(session_dir) / XCON_DIRNAME / RECORD_NAME
    if not path.is_file():
        return None
    trials, problems = [], []
    fields = Fields(("trial line", "trial lines"))
    for number_of_line, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {number_of_line}: not JSON")
            continue
        if not isinstance(row, dict) or any(field not in row for field in _FIELDS):
            problems.append(f"line {number_of_line}: missing one of {', '.join(_FIELDS)}")
            continue
        if not isinstance(row["index"], int) or isinstance(row["index"], bool) or not isinstance(row["params"], dict):
            problems.append(f"line {number_of_line}: index is not an integer or params is not an object")
            continue
        if not (isinstance(row["subject"], str) and same_animal(row["subject"], subject)):
            continue
        if "trial_number" in row:
            number = row["trial_number"]
            if not isinstance(number, int) or isinstance(number, bool):
                problems.append(f"line {number_of_line}: trial_number is not an integer")
                continue
        elif "run" in row:
            problems.append(f"line {number_of_line}: it names a run but carries no trial_number, so it has no "
                            "number across the session and joins nothing")
            continue
        else:
            number = row["index"]
        trials.append(RigTrial(number=number, index=row["index"], outcome=str(row["outcome"]),
                               block=str(row["block"]), condition=str(row["condition"]), params=row["params"],
                               run=fields.read(row, "run", WHOLE),
                               **{name: fields.read(row, name, kind) for name, kind in OPTIONAL.items()},
                               stimuli=_stimuli(row, fields),
                               carries=frozenset(name for name in (*OPTIONAL, "stimuli") if name in row)))
    return RigRecord(trials=tuple(trials), problems=(*problems, *fields.problems()))
