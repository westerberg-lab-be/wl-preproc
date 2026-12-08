"""wl-xeval's reader of wl-xpreproc's NWB files (design spec
`2026-12-08-nwb-reader-design.md` section 5).

A file says which layout it was written in (`/processing/wl_xpreproc/
file_identity`, `layout.py`); the reader reads each layout by its own frozen
branch (`read_layouts/v<n>.py`), so a file published under layout 1 reads the
same way forever. A file it cannot vouch for is refused, naming the file and
the part: one with no layout number, or a number it has no branch for; a table
its layout requires that is missing; a column its layout does not list; a
column of the wrong kind.

Imports only the standard library, NumPy and h5py: wl-xeval imports it on
every job. Every call opens the file read-only and closes it before it
returns."""

from __future__ import annotations

import dataclasses
import datetime
from pathlib import Path

import h5py
import numpy as np

from wl_xpreproc.nwb.layout import IDENTITY_PATH

#: A table: its columns by name, in the file's column order.
Table = dict[str, np.ndarray]

# Each layout this reader has a branch for.
_BRANCHES = (1,)


class ReadRefused(Exception):
    """A file the reader will not vouch for; the message names the file (its
    `/identifier`, or its path where it has none) and the part."""


class LayoutUnknown(ReadRefused):
    """The file carries no layout number, or one this reader has no branch for."""


class PartMissing(ReadRefused):
    """A table, column or series the file's layout requires is not there, or
    a part is there that the layout has no place for."""


class ColumnUnknown(ReadRefused):
    """A covered table holds a column its layout does not list: the writer
    changed without a new layout number, or something was appended."""


class KindWrong(ReadRefused):
    """A column, dataset or series is not of the kind its layout declares."""


@dataclasses.dataclass(frozen=True)
class FileIdentity:
    """What the file says it is: its identity record, its start and its
    subject. Instants are UTC."""

    layout: int
    identifier: str
    subject: str
    session_id: str
    session_datetime: datetime.datetime
    rig: str | None
    montage_id: str
    role: str
    activation_id: int
    supersedes_activation_id: int | None
    demo: dict | None
    session_start_time: datetime.datetime
    subject_details: dict[str, str]


@dataclasses.dataclass(frozen=True)
class SeriesInfo:
    """A sample series' shape, without its samples."""

    name: str
    columns: tuple[str, ...]
    units: tuple[str, ...]
    n_samples: int


@dataclasses.dataclass(frozen=True)
class Series:
    """A sample series' times (session seconds) and values, one unit per column."""

    name: str
    times: np.ndarray
    values: np.ndarray
    columns: tuple[str, ...]
    units: tuple[str, ...]
    layout: int


@dataclasses.dataclass(frozen=True)
class NwbSession:
    """Every table wl-xeval reads, as plain data. A table the file may lack
    is None where it does; detections are keyed by (detector, trace)."""

    layout: int
    identity: FileIdentity
    runs: Table
    trials: Table
    task_events: Table
    blocks: Table | None
    conditions: Table | None
    controls: Table | None
    parameter_changes: Table | None
    stimuli: Table | None
    stimulus_objects: Table | None
    detections: dict[tuple[str, str], Table]
    sources: dict[str, Table]
    agreement: Table | None
    validity: dict[str, Table]
    series: dict[str, SeriesInfo]


def _named(handle: h5py.File, path: Path) -> str:
    """The file as a refusal names it: its `/identifier`, else its path."""
    identifier = handle.get("identifier")
    if isinstance(identifier, h5py.Dataset) and identifier.shape == ():
        value = identifier[()]
        return value.decode() if isinstance(value, bytes) else str(value)
    return str(path)


def _layout(handle: h5py.File, named: str) -> int:
    table = handle.get(IDENTITY_PATH)
    if not isinstance(table, h5py.Group) or not isinstance(table.get("layout"), h5py.Dataset):
        raise LayoutUnknown(f"{named}: no layout number ({IDENTITY_PATH}): a file built before layout 1 is not "
                            "read; rebuild it")
    values = table["layout"][()]
    if values.dtype.kind not in "iu" or values.shape != (1,):
        raise LayoutUnknown(f"{named}: its layout number is not one integer ({values!r})")
    number = int(values[0])
    if number not in _BRANCHES:
        raise LayoutUnknown(f"{named}: layout {number}, which this reader has no branch for (it reads "
                            f"{', '.join(str(n) for n in sorted(_BRANCHES))})")
    return number


def _branch(number: int):
    """Layout `number`'s branch, imported only when a file of it is read."""
    if number == 1:
        from wl_xpreproc.nwb.read_layouts import v1
        return v1
    raise LayoutUnknown(f"layout {number} has no branch")  # unreachable: `_layout` refused it


def _open(path: Path):
    """The open file, its name for refusals, its layout and that layout's branch."""
    handle = h5py.File(path, "r")
    try:
        named = _named(handle, Path(path))
        number = _layout(handle, named)
    except BaseException:
        handle.close()
        raise
    return handle, named, number, _branch(number)


def layout_of(path: Path) -> int:
    """The file's layout number; `LayoutUnknown` for none or one without a branch."""
    with h5py.File(path, "r") as handle:
        return _layout(handle, _named(handle, Path(path)))


def read_identity(path: Path) -> FileIdentity:
    """The file's identity record, its start and its subject: a few small reads."""
    handle, named, _number, branch = _open(path)
    with handle:
        return branch.read_identity(handle, named)


def read_session(path: Path) -> NwbSession:
    """Every table wl-xeval reads, and the sample series' shapes, but no samples."""
    handle, named, _number, branch = _open(path)
    with handle:
        return branch.read_session(handle, named)


def read_series(path: Path, name: str, start_s: float | None = None, stop_s: float | None = None) -> Series:
    """One sample series (`pupil_left`, `pupil_right`), whole, or its samples
    at or after `start_s` and before `stop_s` (session seconds)."""
    handle, named, _number, branch = _open(path)
    with handle:
        return branch.read_series(handle, named, name, start_s, stop_s)
