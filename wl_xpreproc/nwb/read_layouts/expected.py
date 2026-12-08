"""A frozen file's expectation (design spec `2026-12-08-nwb-reader-design.md`
section 7): what the reader returned for it when it was frozen, small enough
to commit beside it.

`summary` gives the identity, each covered table's row count, and a digest
of each table as the reader returns it: its columns in order, floats to 9
significant digits (NaN as `"nan"`), text as read. `compare` names each table
whose count or digest moved. A table is named as `NwbSession` holds it:
`runs`, `trials`, ..., `agreement`, `detections/<detector>/<trace>`,
`sources/<detector>`, `validity/<eye>`.

Imports only the standard library and NumPy."""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import json
import math

import numpy as np

_SINGLE = ("runs", "blocks", "trials", "task_events", "conditions", "controls", "parameter_changes", "stimuli",
           "stimulus_objects", "agreement")


def _value(value):
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return "nan" if math.isnan(value) else format(float(value), ".9g")
    if isinstance(value, np.ndarray):
        return [_value(item) for item in value]
    return str(value)


def _digest(table: dict) -> str:
    canonical = [[name, str(values.dtype.kind), [_value(item) for item in values]] for name, values in table.items()]
    return hashlib.sha256(json.dumps(canonical, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def tables(session) -> dict[str, dict]:
    """Every table the session holds, by its name here."""
    out = {name: getattr(session, name) for name in _SINGLE if getattr(session, name) is not None}
    out.update({f"detections/{detector}/{trace}": table for (detector, trace), table in session.detections.items()})
    out.update({f"sources/{detector}": table for detector, table in session.sources.items()})
    out.update({f"validity/{eye}": table for eye, table in session.validity.items()})
    return dict(sorted(out.items()))


def _identity(identity) -> dict:
    return {name: value.isoformat() if isinstance(value, datetime.datetime) else value
            for name, value in dataclasses.asdict(identity).items()}


def summary(session) -> dict:
    """The expectation of a read session (`read.read_session`)."""
    held = tables(session)
    return {
        "layout": session.layout,
        "identity": _identity(session.identity),
        "rows": {name: len(next(iter(table.values()))) if table else 0 for name, table in held.items()},
        "digests": {name: _digest(table) for name, table in held.items()},
        "series": {name: info.n_samples for name, info in sorted(session.series.items())},
    }


def _family(name: str) -> str:
    return name.split("/", 1)[0]


def compare(a: dict, b: dict, tables: set[str]) -> list[str]:
    """One line per table in `tables` (a name, or a family: `detections`)
    whose row count or digest differs from `a` to `b`; with `identity` in
    `tables`, one per identity field that differs."""
    out = []
    if "identity" in tables:
        for field in sorted(set(a["identity"]) | set(b["identity"])):
            was, now = a["identity"].get(field), b["identity"].get(field)
            if was != now:
                out.append(f"identity: {field} was {was}, now {now}")
    for name in sorted(set(a["rows"]) | set(b["rows"])):
        if name not in tables and _family(name) not in tables:
            continue
        was, now = a["rows"].get(name), b["rows"].get(name)
        if was is None:
            out.append(f"{name}: absent, now {now} rows")
        elif now is None:
            out.append(f"{name}: {was} rows, now absent")
        elif was != now:
            out.append(f"{name}: {was} rows, now {now}")
        elif a["digests"][name] != b["digests"][name]:
            out.append(f"{name}: digest differs")
    return out


#: How far a float may move between a frozen file and its rebuild: a
#: rig-clock time is a fit against epoch seconds, and another BLAS moves it
#: by a fraction of a microsecond (the 3.13 suite, 2026-12-08). A change of
#: meaning (a unit, a clock, a frame) moves it by far more.
FLOAT_TOLERANCE = 1e-6


def _row_count(table: dict | None) -> int | None:
    if table is None:
        return None
    return len(next(iter(table.values()))) if table else 0


def differences(frozen, rebuilt, names: set[str]) -> list[str]:
    """One line per table in `names` (or a family: `detections`) whose
    rebuild differs from its frozen file: its row count, its columns and
    their order, or a value; floats to `FLOAT_TOLERANCE` (NaN equal to NaN),
    everything else exactly. Spec section 6: floats to a tolerance."""
    a, b = tables(frozen), tables(rebuilt)
    out = []
    for name in sorted(set(a) | set(b)):
        if name not in names and _family(name) not in names:
            continue
        was, now = a.get(name), b.get(name)
        if was is None or now is None:
            out.append(f"{name}: absent, now {_row_count(now)} rows" if was is None
                       else f"{name}: {_row_count(was)} rows, now absent")
            continue
        if list(was) != list(now):
            out.append(f"{name}: columns were {', '.join(was)}, now {', '.join(now)}")
            continue
        if _row_count(was) != _row_count(now):
            out.append(f"{name}: {_row_count(was)} rows, now {_row_count(now)}")
            continue
        for column, old in was.items():
            new = now[column]
            if old.dtype.kind == "f" and new.dtype.kind == "f":
                close = np.isclose(old, new, rtol=0, atol=FLOAT_TOLERANCE, equal_nan=True)
                if not close.all():
                    row = int(np.flatnonzero(~close)[0])
                    out.append(f"{name}: {column} differs beyond {FLOAT_TOLERANCE:g} at row {row} "
                               f"({_value_repr(old[row])}, now {_value_repr(new[row])})")
                    break
            else:
                same = [_value(x) == _value(y) for x, y in zip(old, new, strict=True)]
                if old.dtype.kind != new.dtype.kind or not all(same):
                    row = same.index(False) if not all(same) else 0
                    out.append(f"{name}: {column} differs at row {row} "
                               f"({_value_repr(old[row])}, now {_value_repr(new[row])})")
                    break
    return out


def _value_repr(value) -> str:
    if isinstance(value, (float, np.floating)):
        return repr(float(value))
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    return repr(str(value))
