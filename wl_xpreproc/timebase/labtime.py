"""The rig's timed event log and its clock pairs, placed on session time:
lab time's clock (design spec
`2026-10-18-training-records-and-backup-clock-design.md` amendments 21-23,
and 73 for the shapes; wl-xcon's `docs/pending-wl-preproc-amendments.md`,
"lab time, `words.jsonl` and `clock.jsonl`", final as merged at its
`7c0845b6` and accepted by the requester on 2026-12-05).

**The rig's own clock keeps the time** (amendment 21). t = 0 is process 0's
open, `opened` on its `open` row, on its anchored clock; its instants are on
session time at rate 1. A resumed process is anchored again, so it is joined
to process 0 through the host clock: each process's `open`, `pair` and
`close` rows give a line from its anchored clock to the host's, and an
instant goes from its process's anchored clock to the host's to process 0's
(amendment 23). A process whose line does not fit its rows within
`LAB_FIT_LIMIT_S` (a host clock stepped within it) has no map: its words are
not placed and the problem names it, rather than a piecewise repair.

**Decoding is split at every loss** (wl-xcon's W4): an overflow row, a gap in
a process's `n`, or a process boundary each start a new stretch, decoded on
its own. A killed process may lose its last words with no trace in `n` (its
`clock.jsonl` has no `close` row); that is said, not repaired.

Pure: reads two files, returns plain data."""

from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

import numpy as np

from wl_xpreproc.contracts.paths import XCON_DIRNAME

WORDS_NAME = "words.jsonl"
CLOCK_NAME = "clock.jsonl"
# The largest residual of a process's line from its anchored clock to the
# host's that still places its words: lab time serves behaviour to
# milliseconds or tens of milliseconds (amendment 20). An engineering
# default, not a measurement.
LAB_FIT_LIMIT_S = 0.010
# The largest drift of a process's anchored clock against the host's that
# still places its words, parts per million: two rows (a process shorter than
# a pair's minute) always fit exactly, so a step between them shows only in
# the rate (the final review's I1; as amendment 18's rig clock drift limit).
# Clocks drift tens of ppm; 1000 is an engineering default.
LAB_RATE_LIMIT_PPM = 1000.0
_KINDS = ("open", "pair", "close")


@dataclasses.dataclass(frozen=True, slots=True)
class ClockRow:
    kind: str
    process: int
    at: float
    host: float
    spread: float
    synchronized: bool | None
    offset: float | None
    error: float | None
    source: str | None
    read_at: float | None
    opened: float | None = None


@dataclasses.dataclass(frozen=True, slots=True)
class ProcessMap:
    """`host = rate * at + offset` over a process's clock rows."""

    process: int
    rate: float
    offset: float
    n_rows: int
    max_residual_s: float


@dataclasses.dataclass(frozen=True, slots=True)
class LabTimeline:
    # Process 0's open on its anchored clock: session t = 0.
    opened: float
    # Process 0's open row's `sync.synchronized`: None is unknown.
    synchronized_at_open: bool | None
    # Each stretch's `(session seconds, word)`, in emission order; a stretch
    # ends at a loss or a process boundary.
    stretches: tuple[tuple[tuple[float, int], ...], ...]
    # A sentence per loss.
    losses: tuple[str, ...]
    # The processes with no map, whose words are not placed.
    unjoined: tuple[int, ...]
    problems: tuple[str, ...]
    maps: tuple[ProcessMap, ...] = ()


def _whole(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _lines(path: Path) -> list[tuple[int, object]]:
    """Each line of `path` as `(its number, the JSON it holds)`, or `None`
    where it is not JSON."""
    out = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            out.append((number, json.loads(line)))
        except json.JSONDecodeError:
            out.append((number, None))
    return out


def _clock_row(row: object) -> ClockRow | None:
    if not isinstance(row, dict) or row.get("kind") not in _KINDS or not _whole(row.get("process")):
        return None
    if not all(_number(row.get(name)) for name in ("at", "host")):
        return None
    sync = row.get("sync") if isinstance(row.get("sync"), dict) else {}
    synchronized = sync.get("synchronized")
    return ClockRow(
        kind=row["kind"], process=row["process"], at=float(row["at"]), host=float(row["host"]),
        spread=float(row["spread"]) if _number(row.get("spread")) else 0.0,
        synchronized=synchronized if isinstance(synchronized, bool) else None,
        offset=float(sync["offset"]) if _number(sync.get("offset")) else None,
        error=float(sync["error"]) if _number(sync.get("error")) else None,
        source=sync.get("source") if isinstance(sync.get("source"), str) else None,
        read_at=float(sync["read_at"]) if _number(sync.get("read_at")) else None,
        opened=float(row["opened"]) if _number(row.get("opened")) else None)


def read_clock_rows(session_dir: Path) -> tuple[list[ClockRow], list[str]] | None:
    """`xcon/clock.jsonl`'s rows, and a problem per line that is not one (a
    torn line among them), or None without the file."""
    path = Path(session_dir) / XCON_DIRNAME / CLOCK_NAME
    if not path.is_file():
        return None
    rows, problems = [], []
    for number, row in _lines(path):
        read = _clock_row(row)
        if read is None:
            problems.append(f"{CLOCK_NAME} line {number}: not a clock row or JSON (a torn line), so it is skipped")
        else:
            rows.append(read)
    return rows, problems


def fit_process(process: int, rows: list[ClockRow]) -> ProcessMap | None:
    """A process's line from its anchored clock to the host's, by least
    squares over its rows; None with fewer than two, or with a residual past
    `LAB_FIT_LIMIT_S`."""
    mine = [row for row in rows if row.process == process]
    if len(mine) < 2 or len({row.at for row in mine}) < 2:
        return None
    at = np.array([row.at for row in mine]) - mine[0].at
    host = np.array([row.host for row in mine]) - mine[0].host
    rate, intercept = np.polyfit(at, host, 1)
    residual = float(np.max(np.abs(host - (rate * at + intercept))))
    if residual > LAB_FIT_LIMIT_S or abs(rate - 1.0) * 1e6 > LAB_RATE_LIMIT_PPM:
        return None
    # Back to absolute instants: host = rate * (at - at0) + intercept + host0.
    offset = float(intercept + mine[0].host - rate * mine[0].at)
    return ProcessMap(process=process, rate=float(rate), offset=offset, n_rows=len(mine), max_residual_s=residual)


def read_lab_timeline(session_dir: Path) -> LabTimeline | None:
    """The session's words on session time, or None where either file, or
    process 0's `open` row, is missing: lab time has nothing to keep."""
    xcon = Path(session_dir) / XCON_DIRNAME
    if not (xcon / WORDS_NAME).is_file():
        return None
    read = read_clock_rows(session_dir)
    if read is None:
        return None
    clock_rows, problems = read
    opens = [row for row in clock_rows if row.process == 0 and row.kind == "open" and row.opened is not None]
    if not opens:
        return None
    open_row = opens[0]
    opened = open_row.opened

    # Each process's words, and what broke its stream, in file order.
    by_process: dict[int, list[list[tuple[float, int]]]] = {}
    last_n: dict[int, int] = {}
    losses = []
    for number, row in _lines(xcon / WORDS_NAME):
        if isinstance(row, dict) and _whole(row.get("process")) and _whole(row.get("lost")):
            process = row["process"]
            losses.append(f"process {process} lost {row['lost']} word(s) after word {row.get('after_n')}")
            by_process.setdefault(process, [[]]).append([])
            continue
        if not (isinstance(row, dict) and _whole(row.get("process")) and _whole(row.get("n"))
                and _whole(row.get("word")) and 0 <= row["word"] <= 0xFFFF and _number(row.get("at"))):
            problems.append(f"{WORDS_NAME} line {number}: not a word, an overflow or JSON (a torn line), so it is "
                            "skipped")
            continue
        process = row["process"]
        stretches = by_process.setdefault(process, [[]])
        if process in last_n and row["n"] != last_n[process] + 1 and stretches[-1]:
            losses.append(f"process {process} skips from word {last_n[process]} to word {row['n']}, a loss")
            stretches.append([])
        last_n[process] = row["n"]
        stretches[-1].append((float(row["at"]), row["word"]))

    maps = {process: fit_process(process, clock_rows) for process in by_process if process != 0}
    zero = fit_process(0, clock_rows) if maps else None
    unjoined = []
    placed: list[tuple[tuple[float, int], ...]] = []
    for process in sorted(by_process):
        if process == 0:
            convert = lambda at: at - opened  # noqa: E731 -- rate 1 on its own anchored clock
        elif maps.get(process) is not None and zero is not None:
            own = maps[process]
            convert = lambda at, own=own: (own.rate * at + own.offset - zero.offset) / zero.rate - opened  # noqa: E731
        else:
            unjoined.append(process)
            why = "its clock rows do not fit one line" if maps.get(process) is None else (
                "process 0's clock rows do not fit one line")
            problems.append(f"process {process}'s words are not placed: {why} within {LAB_FIT_LIMIT_S} s and "
                            f"{LAB_RATE_LIMIT_PPM:g} ppm (a host clock stepped, or too few rows), so it cannot be "
                            "joined to process 0")
            continue
        placed += [tuple((convert(at), word) for at, word in stretch) for stretch in by_process[process] if stretch]
    killed = sorted({row.process for row in clock_rows if row.kind == "open"}
                    - {row.process for row in clock_rows if row.kind == "close"})
    # A folder can be copied while its session is still open (wl-xcon,
    # 2026-12-05), so a missing close row is either.
    problems += [f"process {process} has no close row: it was killed, or its session is not yet closed, and may "
                 "have lost its words since its last boundary" for process in killed]
    return LabTimeline(opened=opened, synchronized_at_open=open_row.synchronized, stretches=tuple(placed),
                       losses=tuple(losses), unjoined=tuple(unjoined), problems=tuple(problems),
                       maps=tuple(m for m in [zero, *maps.values()] if m is not None))
