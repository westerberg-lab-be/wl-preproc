"""Layout 1's branch of the reader (design spec
`2026-12-08-nwb-reader-design.md` section 5.2).

**Frozen once a layout 1 file is published** (`docs/fixtures/nwb/v1/`): a
later layout gets its own module, which may import from this one but never
changes how this one reads. Its column lists are its declaration's covered
ones (`docs/fixtures/nwb/layout-1.json`); `tests/nwb/test_read.py`'s guard
test 3 holds the two equal.

Reads by explicit HDF5 paths. Text comes back as `str`; a column declared
`number`, which the writer stores as an int or a float by its values, comes
back float64; an empty column, which hdmf stores as float64, comes back in
its declared kind."""

from __future__ import annotations

import datetime
import json

import h5py
import numpy as np

from wl_xpreproc.nwb.read import (
    ColumnUnknown, FileIdentity, KindWrong, NwbSession, PartMissing, Series, SeriesInfo, Table)
from wl_xpreproc.nwb.read_layouts.declared import admits, column_names, kind_of, match_name

LAYOUT = 1

DETECTORS = ("engbert_kliegl", "otero_millan", "nystrom_holmqvist", "remodnav", "nslr", "uneye", "bmd")
TRACES = ("left", "right", "conjunction")
EYES = ("left", "right")

IDENTITY = "/processing/wl_xpreproc/file_identity"
EYE_EVENTS = "/processing/eye_events"
PUPIL = "/processing/behavior/PupilTracking/pupil_{eye}"
PUPIL_COLUMNS = ("PupilX", "PupilY", "PupilWidth", "PupilHeight", "PupilAngle")
PUPIL_UNITS = ("pixels",) * 4 + ("degrees",)
PUPIL_DTYPE = "float32"
#: The series' own unit attribute, which says pixels for all five columns.
PUPIL_UNIT = "pixels"

#: Each covered table, by its declaration's key: its required and optional
#: columns, each with its kind.
TABLES: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    '/intervals/blocks': (
        {'start_time': 'float', 'stop_time': 'float', 'block_number': 'int', 'run_number': 'int',
         'block_in_run': 'int', 'block_type': 'str', 'closed': 'int', 'n_trials': 'int'},
        {'ended': 'str', 'ended_by': 'str', 'after_trial': 'int', 'position': 'int', 'passed_at': 'int',
         'varied': 'json', 'planned': 'json', 'counts': 'json'},
    ),
    '/intervals/runs': (
        {'start_time': 'float', 'stop_time': 'float', 'run_number': 'int', 'works_run_id': 'str', 'task_code': 'int',
         'task': 'str', 'closed': 'bool', 'calibration': 'str', 'marked_bad': 'bool', 'bad_reason': 'str'},
        {'plan': 'str', 'plan_form': 'json', 'color_sets': 'json', 'specials': 'json', 'end_reason': 'str',
         'rig_trials': 'int', 'rig_presentations': 'int', 'task_hash': 'str', 'seed': 'str', 'draws': 'json',
         'generated': 'json', 'task_file': 'str', 'paradigm_home': 'str', 'paradigm_also_in': 'json',
         'config': 'str', 'config_version': 'str', 'config_settings': 'json', 'config_changed_at_start': 'json',
         'config_changed_at_end': 'json', 'paradigm_versions': 'json', 'part_versions': 'json', 'stop_kind': 'str',
         'stopped_because': 'str', 'start_block': 'str', 'stages_left': 'json', 'coverage_{system}': 'str',
         'covered_s_{system}': 'float'},
    ),
    '/intervals/task_events': (
        {'start_time': 'float', 'stop_time': 'float', 'event_type': 'str', 'trial_id': 'int', 'block_id': 'int',
         'condition': 'str', 'code': 'int', 'in_trial': 'int', 'stream_index': 'int'},
        {},
    ),
    '/intervals/trials': (
        {'start_time': 'float', 'stop_time': 'float', 'trial_id': 'int', 'outcome': 'str', 'block_id': 'int',
         'run_number': 'int', 'condition': 'str'},
        {'setting_{key}': 'float|json', 'trial_kind': 'str', 'stepped': 'int', 'counting': 'str', 'shown': 'int',
         'repeat_of': 'int', 'at_once': 'int', 'previous': 'str', 'drummed': 'int', 'drumming': 'str', 'aids': 'str',
         'structure': 'str', 'overridden': 'str', 'drawn': 'json', 'live': 'str', 'eased': 'str', 'shaping': 'str',
         'fluid_ml': 'float', 'planned_cycle': 'int', 'planned_position': 'int', 'planned_lead_in': 'int',
         'planned_run': 'int', 'planned_switch': 'int', 'planned_value': 'json', 'rig_outcome': 'str',
         'color_realized': 'json', 'coverage_{system}': 'str', 'covered_s_{system}': 'float'},
    ),
    '/processing/behavior/conditions': (
        {'condition': 'str', 'code': 'int', 'settings': 'json', 'varying': 'json', 'n_trials': 'int'},
        {'drawn': 'json', 'live': 'json', 'n_eased': 'int'},
    ),
    '/processing/behavior/eye_validity_{eye}': (
        {'label': 'str', 'start_time': 'float', 'stop_time': 'float'},
        {},
    ),
    '/processing/eye_events/detector_agreement': (
        {'detector_a': 'str', 'detector_b': 'str', 'trace': 'str', 'metric': 'str', 'vocabulary': 'str',
         'pso_as': 'str', 'value': 'float', 'n_samples_compared': 'int'},
        {},
    ),
    '/processing/eye_events/{detector}_source': (
        {'start_time': 'float', 'stop_time': 'float', 'source': 'str'},
        {},
    ),
    '/processing/eye_events/{detector}_{trace}': (
        {'start_time': 'float', 'stop_time': 'float', 'label': 'str', 'amplitude_deg': 'float',
         'peak_velocity_deg_s': 'float', 'start_x_deg': 'float', 'start_y_deg': 'float', 'end_x_deg': 'float',
         'end_y_deg': 'float', 'direction_deg': 'float', 'start_eccentricity_deg': 'float',
         'start_polar_deg': 'float', 'end_eccentricity_deg': 'float', 'end_polar_deg': 'float',
         'reliability': 'float', 'n_lost': 'number', 'flagged': 'number'},
        {},
    ),
    '/processing/rig_record/controls': (
        {'session_time': 'float', 'time_source': 'str', 'rig_at': 'float', 'kind': 'str', 'run_number': 'int',
         'trial_index': 'int', 'detail': 'json', 'by_kind': 'str'},
        {},
    ),
    '/processing/rig_record/parameter_changes': (
        {'session_time': 'float', 'run_number': 'int', 'setting': 'str', 'was': 'json', 'now': 'json',
         'sequence': 'int', 'by_kind': 'str', 'kind': 'str', 'staged_by_kind': 'str', 'change': 'int',
         'trial_id': 'int', 'went': 'str', 'step': 'float', 'to': 'str', 'from_draw': 'str', 'block': 'str',
         'moment': 'int', 'time_source': 'str', 'detail': 'json'},
        {},
    ),
    '/processing/rig_record/stimuli': (
        {'trial_id': 'int', 'entry': 'int', 'stimulus': 'str', 'kind': 'str', 'frame': 'int', 'off': 'int',
         'changed': 'str', 'unresolved': 'str', 'x_deg': 'float', 'y_deg': 'float', 'eccentricity_deg': 'float',
         'polar_deg': 'float', 'target': 'int', 'n_objects': 'int', 'left': 'json', 'right': 'str'},
        {'found_by': 'str', 'odd_place': 'int', 'drawn': 'int', 'light_xy': 'float[2]', 'size_deg': 'float',
         'light_xyz_cd_m2': 'float[3]'},
    ),
    '/processing/rig_record/stimulus_objects': (
        {'trial_id': 'int', 'entry': 'int', 'eye': 'str', 'object': 'int', 'x_deg': 'float', 'y_deg': 'float',
         'eccentricity_deg': 'float', 'polar_deg': 'float'},
        {'drawn': 'int', 'light_xy': 'float[2]', 'size_deg': 'float', 'light_xyz_cd_m2': 'float[3]',
         'window_deg': 'float'},
    ),
    '/processing/wl_xpreproc/file_identity': (
        {'layout': 'int', 'identifier': 'str', 'subject': 'str', 'session_id': 'str', 'session_datetime': 'str',
         'rig': 'str', 'montage_id': 'str', 'role': 'str', 'activation_id': 'int', 'supersedes_activation_id': 'int',
         'demo': 'json'},
        {},
    ),
}
#: /'s datasets layout 1 reads: required, optional.
ROOT = (
    {'identifier': 'str', 'session_description': 'str', 'session_start_time': 'str',
     'timestamps_reference_time': 'str', 'file_create_date': 'str'},
    {},
)
#: /general/subject's datasets layout 1 reads: required, optional.
SUBJECT = (
    {'subject_id': 'str', 'sex': 'str', 'description': 'str'},
    {'species': 'str', 'date_of_birth': 'str'},
)

#: The covered tables every layout 1 file holds.
ALWAYS = {"/intervals/runs", "/intervals/trials", "/intervals/task_events", IDENTITY}

_UTC = datetime.timezone.utc


def _text(values: np.ndarray) -> np.ndarray:
    return np.array([v.decode() if isinstance(v, bytes) else str(v) for v in values], dtype=str)


def _empty(kind: str, dataset: h5py.Dataset) -> np.ndarray:
    """An empty column in its declared kind."""
    if kind in ("str", "json"):
        return np.array([], dtype=str)
    if kind == "int":
        return np.array([], dtype=np.int64)
    if kind == "bool":
        return np.array([], dtype=bool)
    if kind.startswith("float["):
        return np.empty((0, int(kind[6:-1])), dtype=np.float64)
    return np.array([], dtype=np.float64)


def _column(named: str, where: str, name: str, dataset: h5py.Dataset, kind: str) -> np.ndarray:
    found = kind_of(dataset)
    empty = dataset.shape[:1] == (0,)
    if not admits(kind, found, empty):
        raise KindWrong(f"{named}: {where}: column '{name}' is {found}; layout 1 has it {kind}")
    if empty:
        return _empty(kind, dataset)
    values = dataset[()]
    if found == "str":
        return _text(values)
    if kind == "number":
        return values.astype(np.float64)
    return values


def _table(handle: h5py.File, named: str, where: str, key: str | None = None) -> Table | None:
    """The table at `where`, read by its declaration `key` (`where` itself
    by default); None where the file has none and layout 1 allows that."""
    key = key or where
    group = handle.get(where)
    if not isinstance(group, h5py.Group):
        if key in ALWAYS:
            raise PartMissing(f"{named}: {where} is missing; layout 1 requires it")
        return None
    required, optional = TABLES[key]
    names = column_names(group)
    stray = [name for name in group
             if name not in names and name != "id" and isinstance(group.get(name), h5py.Dataset)]
    for name in [*names, *stray]:
        if match_name(name, required, {}) is None and match_name(name, optional, {}) is None:
            raise ColumnUnknown(f"{named}: {where} holds column '{name}', which layout 1 does not list")
    for name in required:
        if name not in names:
            raise PartMissing(f"{named}: {where} lacks column '{name}', which layout 1 requires")
    return {name: _column(named, where, name, group[name],
                          match_name(name, required, {}) or match_name(name, optional, {})) for name in names}


def _instant(text: str) -> datetime.datetime:
    value = datetime.datetime.fromisoformat(text)
    return value.replace(tzinfo=_UTC) if value.tzinfo is None else value.astimezone(_UTC)


def _datasets(handle: h5py.File, named: str, where: str, declared: tuple[dict, dict]) -> dict[str, str]:
    """A plain group's text datasets, held to `declared` (required, optional)."""
    group = handle.get(where)
    if not isinstance(group, h5py.Group):
        raise PartMissing(f"{named}: {where} is missing; layout 1 requires it")
    required, optional = declared
    out = {}
    for name in required:
        if not isinstance(group.get(name), h5py.Dataset):
            raise PartMissing(f"{named}: {where} lacks '{name}', which layout 1 requires")
    for name in [*required, *optional]:
        dataset = group.get(name)
        if not isinstance(dataset, h5py.Dataset):
            continue
        kind = (required | optional)[name]
        if not admits(kind, kind_of(dataset), False):
            raise KindWrong(f"{named}: {where}/{name} is {kind_of(dataset)}; layout 1 has it {kind}")
        value = dataset[()]
        if dataset.shape:  # NWB keeps `experimenter` and `file_create_date` as lists
            value = value[0]
        out[name] = value.decode() if isinstance(value, bytes) else str(value)
    return out


def read_identity(handle: h5py.File, named: str) -> FileIdentity:
    """The identity record, `/session_start_time` and `/general/subject`."""
    table = _table(handle, named, IDENTITY)
    if len(table["layout"]) != 1:
        raise PartMissing(f"{named}: {IDENTITY} holds {len(table['layout'])} rows; layout 1 has one")
    row = {name: values[0] for name, values in table.items()}
    root = _datasets(handle, named, "/", ROOT)
    subject = _datasets(handle, named, "/general/subject", SUBJECT)
    replaced = int(row["supersedes_activation_id"])
    return FileIdentity(
        layout=int(row["layout"]), identifier=str(row["identifier"]), subject=str(row["subject"]),
        session_id=str(row["session_id"]), session_datetime=_instant(str(row["session_datetime"])),
        rig=str(row["rig"]) or None, montage_id=str(row["montage_id"]), role=str(row["role"]),
        activation_id=int(row["activation_id"]), supersedes_activation_id=None if replaced == -1 else replaced,
        demo=json.loads(row["demo"]) if str(row["demo"]) else None,
        session_start_time=_instant(root["session_start_time"]), subject_details=subject)


def _series_group(handle: h5py.File, named: str, name: str) -> h5py.Group | None:
    """The pupil series `name`, its data held to layout 1, without reading a
    sample; None where the file has none."""
    eye = name.removeprefix("pupil_")
    if not name.startswith("pupil_") or eye not in EYES:
        raise PartMissing(f"{named}: '{name}' is no series layout 1 reads (it reads "
                          f"{', '.join(f'pupil_{e}' for e in EYES)})")
    where = PUPIL.format(eye=eye)
    group = handle.get(where)
    if not isinstance(group, h5py.Group):
        return None
    data, times = group.get("data"), group.get("timestamps")
    if not isinstance(data, h5py.Dataset) or not isinstance(times, h5py.Dataset):
        raise PartMissing(f"{named}: {where} lacks its data or its timestamps")
    unit = data.attrs.get("unit")
    unit = unit.decode() if isinstance(unit, bytes) else unit
    if (data.dtype.name != PUPIL_DTYPE or data.ndim != 2 or data.shape[1] != len(PUPIL_COLUMNS)
            or unit != PUPIL_UNIT or times.shape != data.shape[:1]):
        raise KindWrong(f"{named}: {where} is {data.dtype.name} {list(data.shape)} in {unit!r} with "
                        f"{list(times.shape)} times; layout 1 has it {PUPIL_DTYPE} [n, {len(PUPIL_COLUMNS)}] in "
                        f"{PUPIL_UNIT!r} with n times")
    return group


def _eye_events(handle: h5py.File, named: str):
    """Detections by (detector, trace), sources by detector, and the agreement."""
    detections, sources, agreement = {}, {}, None
    group = handle.get(EYE_EVENTS)
    if not isinstance(group, h5py.Group):
        return detections, sources, agreement
    for name in group:
        where = f"{EYE_EVENTS}/{name}"
        if name == "detector_agreement":
            agreement = _table(handle, named, where)
            continue
        if name.endswith("_source") and name.removesuffix("_source") in DETECTORS:
            sources[name.removesuffix("_source")] = _table(handle, named, where, f"{EYE_EVENTS}/{{detector}}_source")
            continue
        detector, _, trace = name.rpartition("_")
        if detector not in DETECTORS or trace not in TRACES:
            raise PartMissing(f"{named}: {where} is no table layout 1 reads: not a detector's trace, a detector's "
                              "source or the agreement")
        detections[(detector, trace)] = _table(handle, named, where, f"{EYE_EVENTS}/{{detector}}_{{trace}}")
    return detections, sources, agreement


def read_session(handle: h5py.File, named: str) -> NwbSession:
    """Every covered table, and the pupil series' shapes."""
    detections, sources, agreement = _eye_events(handle, named)
    validity = {}
    for eye in EYES:
        table = _table(handle, named, f"/processing/behavior/eye_validity_{eye}",
                       "/processing/behavior/eye_validity_{eye}")
        if table is not None:
            validity[eye] = table
    series = {}
    for eye in EYES:
        name = f"pupil_{eye}"
        group = _series_group(handle, named, name)
        if group is not None:
            series[name] = SeriesInfo(name=name, columns=PUPIL_COLUMNS, units=PUPIL_UNITS,
                                      n_samples=int(group["data"].shape[0]))
    rig = {name: _table(handle, named, f"/processing/rig_record/{name}")
           for name in ("controls", "parameter_changes", "stimuli", "stimulus_objects")}
    return NwbSession(
        layout=LAYOUT, identity=read_identity(handle, named),
        runs=_table(handle, named, "/intervals/runs"), trials=_table(handle, named, "/intervals/trials"),
        task_events=_table(handle, named, "/intervals/task_events"), blocks=_table(handle, named, "/intervals/blocks"),
        conditions=_table(handle, named, "/processing/behavior/conditions"), **rig,
        detections=detections, sources=sources, agreement=agreement, validity=validity, series=series)


def read_series(handle: h5py.File, named: str, name: str, start_s: float | None, stop_s: float | None) -> Series:
    """The pupil series `name`'s samples at or after `start_s` and before `stop_s`."""
    group = _series_group(handle, named, name)
    if group is None:
        raise PartMissing(f"{named}: has no series '{name}'")
    stamps = group["timestamps"]
    n = stamps.shape[0]
    first = 0 if start_s is None else _first_at_or_after(stamps, n, start_s)
    last = n if stop_s is None else _first_at_or_after(stamps, n, stop_s)
    last = max(first, last)
    return Series(name=name, times=stamps[first:last], values=group["data"][first:last], columns=PUPIL_COLUMNS,
                  units=PUPIL_UNITS, layout=LAYOUT)


def _first_at_or_after(stamps: h5py.Dataset, n: int, time_s: float) -> int:
    """The index of the first of the (sorted) `stamps` at or after `time_s`,
    found by bisecting on the dataset itself: a 12-hour session's timestamps
    are hundreds of MB, and a window reads a few dozen of them, not all."""
    low, high = 0, n
    while low < high:
        middle = (low + high) // 2
        if stamps[middle] < time_s:
            low = middle + 1
        else:
            high = middle
    return low
