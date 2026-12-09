"""The rig's own record of every run: wl-xcon's `xcon/runs.jsonl` (design spec
`2026-10-01-session-listing-and-run-requests-design.md` section 2.3).

**The recording measures a run; the rig's record names it.** `core.Run` is
measured from the run's `RUN_START` and `RUN_END`; the task that ran and why it
stopped are in wl-xcon's record. `wl_xcon/record.py::run_row` writes one row
per event, `{"event": "start" | "end", "run": <0-based run in session>, ...}`:
the start row carries the `task`, the end row `stopped_because` and
`stop_kind`. Since wl-xcon's session-levels change a start row also carries
`run_in_session`, the number `RUN_START` strobes; before it, that number is
`run` + 1. A start row and its end row share `run`. Since wl-xcon's engine
build B a start row also names the display calibration the run ran against
(design spec `2026-10-14-session-kind-and-warnings-design.md` section 1).

**Read, never repaired.** A row that is not a JSON object naming its event and
run is reported by file and line and left out: the file named, since the rig's
record is more than its runs (design spec
`2026-10-14-session-kind-and-warnings-design.md`, amendment 2). wl-xcon writes a run's end row on every
way out, a fault included (`stop_kind` "fault"); only a killed process leaves
none, and that run's stop reason is absent, not guessed.

**And what the rows say beyond these** (design spec
`2026-11-07-rig-record-fields-design.md` section 5): since wl-xcon's engine
build C2b, the start row's plan and the plan as declared, and the end row's
reason a completed run ended and how each block ended (`block_ends`); since
C2a, the end row's trials and presentations, what each condition left unrun
(`shortfalls`) and each condition's counts (`conditions`); since C3, the
start row's declared draws, the conditions a factorial generated, and the
settings that place a direction; since the pop-out search (agreed with
wl-xcon on 2026-11-07 and 2026-11-14), the block the run started at, each
stage it started having left with its staircase's value, and each color set
its task declares; and the task's content hash and the run's seed. Each is
optional and read by `events/rigfields.py`'s rule: absent, it
reads as before; unreadable, it is none, said once per field.

**One record is one wl-xcon session, which is one animal** (wl-xcon's own
vocabulary). Its rows carry no subject, so the session's `config.json` is
checked instead: a record whose `config.json` names another subject is not
read at all. It names the animal's folder (`Ziggy`), which is the same animal
as its ID (`ziggy`): `contracts/animals.py`.
"""

from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

from wl_xpreproc.contracts.animals import same_animal
from wl_xpreproc.contracts.paths import XCON_DIRNAME
from wl_xpreproc.events.rigfields import ANY, BOOLEAN, MAPPING, OBJECTS, TEXT, TEXTS, WHOLE, Fields

RECORD_NAME = "runs.jsonl"
CONFIG_NAME = "config.json"


@dataclasses.dataclass(frozen=True, slots=True)
class BlockEnd:
    """How one block the run opened ended (wl-xcon's engine build C2b): its
    type, `ended` (rule, time, fall_back, next, back, run_time, run or shaping (the
    training switch closed the stage the full task's start ends, or ended the
    full task's block as training was switched back on)), who moved it by kind, the run's last trial before it ended (an
    index in the run, from 0), its number in the stream (None for a block that
    ran no trial), its place in the run's sequence, and, for a training
    progression's top stage, the trial after which its rule was first met; and
    since C3 what varied in it (each entry's `by` is condition, draw, person or
    scaled: a size scaled by eccentricity, with its from, the form change and
    its factor), its planned sequence and its counts, as written."""

    block: str | None
    ended: str | None
    by_kind: str | None
    after_trial: int | None
    block_in_session: int | None
    position: int | None
    passed_at: int | None
    varied: object = None
    planned: object = None
    counts: object = None


@dataclasses.dataclass(frozen=True, slots=True)
class Shortfall:
    """What a condition left unrun, and why (`cap`, `rig`, `cleared`, `time`,
    `run_time`, `designed`); `after_trial` an index in the run."""

    block: str | None
    condition: str | None
    trials: int | None
    because: str | None
    possible_avoidance: bool | None
    after_trial: int | None
    by_kind: str | None


@dataclasses.dataclass(frozen=True, slots=True)
class ConditionCount:
    """One condition's counts in one block of the run, as the end row writes
    them (wl-xcon's engine build C2a)."""

    block: str | None
    condition: str | None
    trials: int | None
    presentations: int | None
    right: int | None
    wrong: int | None
    right_first: int | None
    owed: int | None
    repeats: int | None
    moved_past: int | None
    possible_avoidance: bool | None
    drummed: int | None
    failing: int | None


_COUNTS = ("trials", "presentations", "right", "wrong", "right_first", "owed", "repeats", "moved_past", "drummed",
           "failing")


def _by_kind(entry: dict, fields: Fields, field: str) -> str | None:
    by = fields.read(entry, "by", MAPPING, field=f"{field}.by")
    return None if by is None else fields.read(by, "kind", TEXT, field=f"{field}.by.kind")


def _entries(row: dict, name: str, fields: Fields) -> list[dict]:
    return fields.read(row, name, OBJECTS) or []


def _block_ends(row: dict, fields: Fields) -> tuple[BlockEnd, ...]:
    field = "block_ends[]"
    return tuple(BlockEnd(
        block=fields.read(entry, "block", TEXT, field=f"{field}.block"),
        ended=fields.read(entry, "ended", TEXT, field=f"{field}.ended"), by_kind=_by_kind(entry, fields, field),
        **{name: fields.read(entry, name, WHOLE, field=f"{field}.{name}")
           for name in ("after_trial", "block_in_session", "position", "passed_at")},
        varied=entry.get("varied"), planned=entry.get("planned"), counts=entry.get("counts"))
        for entry in _entries(row, "block_ends", fields))


def _shortfalls(row: dict, fields: Fields) -> tuple[Shortfall, ...]:
    field = "shortfalls[]"
    return tuple(Shortfall(
        block=fields.read(entry, "block", TEXT, field=f"{field}.block"),
        condition=fields.read(entry, "condition", TEXT, field=f"{field}.condition"),
        trials=fields.read(entry, "trials", WHOLE, field=f"{field}.trials"),
        because=fields.read(entry, "because", TEXT, field=f"{field}.because"),
        possible_avoidance=fields.read(entry, "possible_avoidance", BOOLEAN, field=f"{field}.possible_avoidance"),
        after_trial=fields.read(entry, "after_trial", WHOLE, field=f"{field}.after_trial"),
        by_kind=_by_kind(entry, fields, field))
        for entry in _entries(row, "shortfalls", fields))


def _conditions(row: dict, fields: Fields) -> tuple[ConditionCount, ...]:
    field = "conditions[]"
    return tuple(ConditionCount(
        block=fields.read(entry, "block", TEXT, field=f"{field}.block"),
        condition=fields.read(entry, "condition", TEXT, field=f"{field}.condition"),
        possible_avoidance=fields.read(entry, "possible_avoidance", BOOLEAN, field=f"{field}.possible_avoidance"),
        **{name: fields.read(entry, name, WHOLE, field=f"{field}.{name}") for name in _COUNTS})
        for entry in _entries(row, "conditions", fields))


@dataclasses.dataclass(frozen=True, slots=True)
class RigRun:
    number: int  # the run's number in the session, as RUN_START strobes it
    task: str | None
    stopped_because: str | None
    stop_kind: str | None
    calibration: str | None = None  # the start row's display calibration id
    # Its start and end rows' instants on the rig's anchored wall clock, POSIX
    # seconds: what the training records' clock fit matches to the run's codes
    # (design spec `2026-10-18-training-records-and-backup-clock-design.md`
    # section 3.3). None where a row has none.
    start_at: float | None = None
    end_at: float | None = None
    # wl-xcon's `run`, from 0: how the rows name it, not what it is, so it is
    # not compared, nor is `carries` below.
    index: int | None = dataclasses.field(default=None, compare=False)
    # The start row's, since C2b and C3 (`plan_form`, `draws` and `generated`
    # as written).
    plan: str | None = None
    plan_form: object = None
    task_hash: str | None = None  # `versions.task` where it is the task's content hash (`_content_hash`)
    seed: int | None = None
    draws: object = None
    generated: object = None
    directions: tuple[str, ...] = ()
    # The block it started at, by name: one its trainer picked, or a stopped
    # run's; None where its row names none, the plan's first (the pop-out
    # search's, agreed with wl-xcon on 2026-11-07 and answered 2026-11-14).
    start_block: str | None = None
    # Each stage the run starts having left, by name, with its staircase's
    # value then ({} for a run that starts afresh; None for a plan of any
    # other order), and each
    # color set its task declares, as the rig defined it and drew it (the
    # pop-out search's XC-491, accepted 2026-11-14).
    left: dict | None = None
    color_sets: dict | None = None
    # Each special trial kind its task declares, with the setting that gives its
    # share and the structure it plays; None for a task declaring none (the
    # pop-out revision's XC-543, accepted 2026-11-19). Its keys arrive sorted,
    # as the rig writes every row: the order of the draw is the task's.
    specials: dict | None = None
    # The end row's, since C2a and C2b.
    rig_trials: int | None = None  # a trial and its drummed repeats one
    presentations: int | None = None  # its trial lines
    end_reason: str | None = None
    block_ends: tuple[BlockEnd, ...] = ()
    shortfalls: tuple[Shortfall, ...] = ()
    conditions: tuple[ConditionCount, ...] = ()
    # The paradigms piece (design spec `2026-12-03-paradigms-design.md`;
    # wl-xcon's paradigm design section 5.9). `new_form` is the start row's
    # carrying `task_file`, which every run wl-xcon's paradigm build records
    # carries; every field below is None for any other run. `task_file` is ''
    # where the key holds no non-empty text. The changed settings are
    # `[{"name", "config", "run"}]`, at the run's start and at its end (None
    # with no config, or at the end with no end row).
    new_form: bool = False
    task_file: str | None = None
    task_code: int | None = None
    paradigm_home: str | None = None
    paradigm_also_in: tuple[str, ...] | None = None
    config: str | None = None
    config_settings: dict | None = None
    config_changed_at_start: list[dict] | None = None
    config_changed_at_end: list[dict] | None = None
    config_version: str | None = None
    paradigm_versions: dict | None = None
    part_versions: dict | None = None
    # The optional fields its rows carry, by name; `stopped_because` and
    # `stop_kind` when it has an end row.
    carries: frozenset[str] = dataclasses.field(default=frozenset(), compare=False)


# A new-form start row's fields beside `task_file`, and its `versions`' (the
# paradigms piece). wl-xcon writes each of them on every such row.
_PARADIGM_START = ("task_code", "paradigm_home", "paradigm_also_in", "config", "config_settings", "config_changed")
_PARADIGM_VERSIONS = ("config", "paradigms", "parts")
# The names a new-form run carries, as `RigRun` and the NWB runs table name them.
PARADIGM_FIELDS = frozenset({"task_file", "task_code", "paradigm_home", "paradigm_also_in", "config",
                             "config_settings", "config_changed_at_start", "config_changed_at_end", "config_version",
                             "paradigm_versions", "part_versions"})
_CHANGED_SAYS = "a list of objects each with a text `name`, `config` and `run`"


def task_code_notes(rig_runs: RigRuns, strobed: dict[int, int]) -> list[str]:
    """One note per run whose recorded `task_code` is present and differs
    from the code its `RUN_START` strobed (`strobed`, by run number): a
    disagreement is a note, never a refusal; the stream stays the measurement
    (the paradigms design's section 2a item 5)."""
    return [f"run {run.number}: the rig's record says task code {run.task_code}, the stream strobed "
            f"{strobed[run.number]}"
            for run in rig_runs.runs
            if run.task_code is not None and run.number in strobed and run.task_code != strobed[run.number]]


def _changed(value: object) -> tuple[list[dict] | None, bool]:
    """A `config_changed` list, kept only whole (the design's section 2a item
    4): every item an object with a text `name` and both `config` and `run`,
    each of any value. None reads as None."""
    if value is None:
        return None, True
    if isinstance(value, list) and all(
            isinstance(item, dict) and isinstance(item.get("name"), str) and "config" in item and "run" in item
            for item in value):
        return [dict(item) for item in value], True
    return None, False


def _names(names: list[str]) -> str:
    quoted = [f"`{name}`" for name in names]
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " and " + quoted[-1]


def _paradigm_start(row: dict, versions: dict, index: int, optional: Fields, problems: list[str]) -> dict:
    """A new-form start row's paradigm, config and versions."""
    where = f"{RECORD_NAME}: run {index}'s start row"
    task_file = row.get("task_file")
    if not isinstance(task_file, str) or not task_file:
        problems.append(f"{where} has a `task_file` that is not non-empty text, so it is read as ''")
        task_file = ""
    for name in _PARADIGM_START:
        if name not in row:
            problems.append(f"{where} has no `{name}`, so it is read as null")
    for name in _PARADIGM_VERSIONS:
        if name not in versions:
            problems.append(f"{where} has no `versions.{name}`, so it is read as null")
    task_code = optional.read(row, "task_code", WHOLE)
    if task_code is not None and not 0 <= task_code <= 0xFFFF:
        optional.wrong("task_code", "a whole number from 0 to 65535")
        task_code = None
    changed, readable = _changed(row.get("config_changed"))
    if not readable:
        problems.append(f"{where}'s `config_changed` is not {_CHANGED_SAYS}, so it is read as none")
    # `TEXTS` reads an unreadable value as (), which would say the task
    # declares no other paradigm; it is none (the final review's I1).
    also_in, readable = TEXTS.read(row.get("paradigm_also_in"))
    if row.get("paradigm_also_in") is None:
        also_in = None
    elif not readable:
        optional.wrong("paradigm_also_in", TEXTS.says)
        also_in = None
    return {"new_form": True, "task_file": task_file, "task_code": task_code,
            "paradigm_home": optional.read(row, "paradigm_home", TEXT), "paradigm_also_in": also_in,
            "config": optional.read(row, "config", TEXT),
            "config_settings": optional.read(row, "config_settings", MAPPING),
            "config_changed_at_start": changed,
            "config_version": optional.read(versions, "config", TEXT, field="versions.config"),
            "paradigm_versions": optional.read(versions, "paradigms", MAPPING, field="versions.paradigms"),
            "part_versions": optional.read(versions, "parts", MAPPING, field="versions.parts")}


def _paradigm_end(run: dict, problems: list[str]) -> None:
    """The end row's `config_changed`, for a run whose start row was read: a
    new-form run's, else reported as not read."""
    end = run.pop("end_changed", None)
    if end is None:
        return
    present, value = end
    where = f"{RECORD_NAME}: run {run['index']}'s end row"
    if not run.get("new_form"):
        if present:
            problems.append(f"{where} has `config_changed` but its run no `task_file`, so it is not read")
        return
    if not present:
        problems.append(f"{where} has no `config_changed`, so it is read as null")
        return
    changed, readable = _changed(value)
    if not readable:
        problems.append(f"{where}'s `config_changed` is not {_CHANGED_SAYS}, so it is read as none")
    run["config_changed_at_end"] = changed


@dataclasses.dataclass(frozen=True, slots=True)
class RigRuns:
    runs: tuple[RigRun, ...]
    problems: tuple[str, ...]
    # wl-xcon's 0-based `run` -> the run's number, which joins an accepted
    # warning, named by the former, to the measured run: for runs with a start
    # row only. A run whose start line was lost keeps its stop reason by `run`
    # + 1, a guess no warning is joined by, since wl-xcon's numbers part from
    # it once a session resumes.
    run_numbers: dict[int, int] = dataclasses.field(default_factory=dict)


def _integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _instant(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _content_hash(version: str | None) -> str | None:
    """A start row's `versions.task` where it is the task's content hash,
    `sha256:` and its digest (wl-xcon's `declarations.content_hash`); from
    2026-09-29 until wl-xcon's engine build C1 (`ef23b25`, 2026-10-11) it was
    the task's path, which is no hash (the final review's I2)."""
    return version if version is not None and version.startswith("sha256:") else None


def read_rig_runs(session_dir: Path, subject: str) -> RigRuns | None:
    """This session's runs from `<session>/xcon/runs.jsonl`, or `None` when
    the session has no such record."""
    xcon = Path(session_dir) / XCON_DIRNAME
    path = xcon / RECORD_NAME
    if not path.is_file():
        return None
    try:
        recorded = json.loads((xcon / CONFIG_NAME).read_text(encoding="utf-8")).get("subject")
    except (OSError, ValueError, AttributeError):
        recorded = None
    if recorded is not None and not (isinstance(recorded, str) and same_animal(recorded, subject)):
        return RigRuns(runs=(), problems=(f"{CONFIG_NAME} names subject {recorded!r}, not {subject!r}, so "
                                          "its runs are not this session's",))
    fields: dict[int, dict] = {}
    problems = []
    optional = Fields(("run row", "run rows"))
    for number_of_line, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"{RECORD_NAME} line {number_of_line}: not JSON")
            continue
        if not isinstance(row, dict) or row.get("event") not in ("start", "end") or not _integer(row.get("run")):
            problems.append(f"{RECORD_NAME} line {number_of_line}: not a start or end row naming its run")
            continue
        # A start row and its end row share `run`; only the start row is
        # sure to carry `run_in_session`, so the number is taken from it. A
        # second row of either kind for one run is reported, and the first
        # kept, as everywhere a number repeats here.
        run = fields.setdefault(row["run"], {"number": row["run"] + 1, "index": row["run"], "carries": set()})
        if row["event"] in run.setdefault("seen", set()):
            problems.append(f"{RECORD_NAME} line {number_of_line}: run {row['run']} has a second {row['event']} row; "
                            "the first is kept")
            continue
        run["seen"].add(row["event"])
        if row["event"] == "start":
            run["task"] = _text(row.get("task"))
            run["calibration"] = _text(row.get("calibration"))
            run["start_at"] = _instant(row.get("at"))
            if _integer(row.get("run_in_session")):
                run["number"] = row["run_in_session"]
            versions = optional.read(row, "versions", MAPPING) or {}
            task_hash = _content_hash(optional.read(versions, "task", TEXT, field="versions.task"))
            run.update(plan=optional.read(row, "plan", TEXT), plan_form=optional.read(row, "plan_form", ANY),
                       task_hash=task_hash,
                       seed=optional.read(row, "seed", WHOLE), draws=optional.read(row, "draws", ANY),
                       generated=optional.read(row, "generated", ANY),
                       directions=optional.read(row, "directions", TEXTS),
                       start_block=optional.read(row, "start_block", TEXT),
                       left=optional.read(row, "left", MAPPING), color_sets=optional.read(row, "color_sets", MAPPING),
                       specials=optional.read(row, "specials", MAPPING))
            run["carries"] |= {name for name in ("plan", "plan_form", "seed", "draws", "generated", "directions",
                                                 "start_block", "left", "color_sets", "specials") if name in row} | ({"task_hash"} if task_hash is not None else set())
            if "task_file" in row:
                run.update(_paradigm_start(row, versions, row["run"], optional, problems))
                run["carries"] |= PARADIGM_FIELDS
            else:
                stray = [name for name in _PARADIGM_START if name in row] + [
                    f"versions.{name}" for name in _PARADIGM_VERSIONS if name in versions]
                if stray:
                    problems.append(f"{RECORD_NAME}: run {row['run']}'s start row has {_names(stray)} but no "
                                    "`task_file`, so it is not read")
        else:
            run["stopped_because"] = _text(row.get("stopped_because"))
            run["stop_kind"] = _text(row.get("stop_kind"))
            run["end_at"] = _instant(row.get("at"))
            run.update(rig_trials=optional.read(row, "trials", WHOLE),
                       presentations=optional.read(row, "presentations", WHOLE),
                       end_reason=optional.read(row, "end_reason", TEXT), block_ends=_block_ends(row, optional),
                       shortfalls=_shortfalls(row, optional), conditions=_conditions(row, optional))
            run["end_changed"] = ("config_changed" in row, row.get("config_changed"))
            run["carries"] |= {"stopped_because", "stop_kind"} | {
                {"trials": "rig_trials"}.get(name, name)
                for name in ("trials", "presentations", "end_reason", "block_ends", "shortfalls", "conditions")
                if name in row}
    for run in fields.values():
        _paradigm_end(run, problems)
    runs = tuple(sorted((RigRun(**{"task": None, "stopped_because": None, "stop_kind": None,
                                   **{name: value for name, value in run.items() if name not in ("seen", "carries")}},
                                carries=frozenset(run["carries"]))
                         for run in fields.values()), key=lambda run: run.number))
    return RigRuns(runs=runs, problems=(*problems, *optional.problems()),
                   run_numbers={index: run["number"] for index, run in sorted(fields.items())
                                if "start" in run["seen"]})
