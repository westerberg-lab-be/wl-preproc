"""A file held to its layout's declaration (design spec
`2026-12-08-nwb-reader-design.md` section 6).

`docs/fixtures/nwb/layout-<n>.json` declares everything the builder writes
in layout n: each group by its HDF5 path or a path pattern, as a `table`
(its columns), a `series` (its data's type, shape and unit), a `group` (its
datasets) or `nwb` (NWB's own, present and not looked into). `findings`
walks every group of a file and names each departure, so a writer change
without a new layout number fails the suite (the spec's guard test 1).

Imports only the standard library, NumPy and h5py: it is the reader's."""

from __future__ import annotations

import json
import re
from pathlib import Path

import h5py

_REPOSITORY = Path(__file__).resolve().parents[3]
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
# Datasets every table and series carries beside what is declared.
_TABLE_OWN = {"id"}
_SERIES_OWN = {"data", "timestamps"}


def load(layout: int) -> dict:
    """The declaration of `layout`, from the repository's fixtures."""
    return json.loads((_REPOSITORY / "docs" / "fixtures" / "nwb" / f"layout-{layout}.json").read_text("utf-8"))


def _pattern(name: str, placeholders: dict[str, str]) -> re.Pattern:
    """A declared name, its `{x}` placeholders matching one path component,
    or only the declared alternatives where the declaration names some."""
    parts, last = [], 0
    for match in _PLACEHOLDER.finditer(name):
        parts.append(re.escape(name[last:match.start()]))
        parts.append(f"(?:{placeholders[match.group(1)]})" if match.group(1) in placeholders else "[^/]+")
        last = match.end()
    parts.append(re.escape(name[last:]))
    return re.compile("".join(parts) + r"\Z")


def match_name(name: str, declared: dict, placeholders: dict[str, str]):
    """The declaration of `name`: an exact entry first, else the first
    pattern that matches it, in the declaration's order; None for none."""
    if name in declared:
        return declared[name]
    for key, value in declared.items():
        if "{" in key and _pattern(key, placeholders).match(name):
            return value
    return None


def kind_of(dataset: h5py.Dataset) -> str:
    """A dataset's kind as the declaration spells it."""
    dtype = dataset.dtype
    if h5py.check_string_dtype(dtype) is not None or dtype.kind in "OS":
        return "ref" if h5py.check_ref_dtype(dtype) is not None else "str"
    if dtype.kind == "b":
        return "bool"
    if dtype.kind in "iu":
        return "int"
    if dtype.kind == "f":
        return "float" if dataset.ndim <= 1 else f"float[{dataset.shape[1]}]"
    if dtype.kind == "V" and dtype.names:
        return "compound"
    return dtype.kind


def admits(declared: str, found: str, empty: bool) -> bool:
    """Whether a column declared `declared` may be stored as `found`. Text
    and JSON are both text; `number` is an int, or a float where a value may
    be NaN; an empty column is stored plain, as float64 (`columns.py`). A
    kind spelled `a|b` admits either (a setting column is a float where every
    value is a number, else JSON text)."""
    if "|" in declared:
        return any(admits(one, found, empty) for one in declared.split("|"))
    if declared == found or (declared == "json" and found == "str"):
        return True
    if declared == "number" and found in ("int", "float"):
        return True
    return empty and found == "float"


def column_names(group: h5py.Group) -> list[str]:
    """A table's columns: its `colnames`, or, for an empty table, which
    hdmf writes with `colnames` empty, its datasets but `id`."""
    names = [name.decode() if isinstance(name, bytes) else str(name) for name in group.attrs.get("colnames", [])]
    if names:
        return names
    return [name for name in group if name not in _TABLE_OWN and isinstance(group.get(name), h5py.Dataset)]


def _columns(path: str, group: h5py.Group, spec: dict, placeholders: dict, out: list[str]) -> None:
    """A table's columns against its declared ones."""
    names = column_names(group)
    required, optional = spec.get("required", {}), spec.get("optional", {})
    for name in required:
        if name not in names:
            out.append(f"{path}: required column '{name}' is missing")
    for name in names:
        column = match_name(name, required, placeholders) or match_name(name, optional, placeholders)
        if column is None:
            out.append(f"{path}: column '{name}' is not declared")
            continue
        found = kind_of(group[name])
        if not admits(column["kind"], found, group[name].shape[:1] == (0,)):
            out.append(f"{path}: column '{name}' is {found}, declared {column['kind']}")
    for name in group:
        if isinstance(group[name], h5py.Dataset) and name not in names and name not in _TABLE_OWN:
            out.append(f"{path}: dataset '{name}' is not a declared column")


def _series(path: str, group: h5py.Group, spec: dict, out: list[str]) -> None:
    """A series' data against its declared type, shape and unit."""
    data = group["data"]
    if data.dtype.name != spec["dtype"]:
        out.append(f"{path}: data is {data.dtype.name}, declared {spec['dtype']}")
    shape = spec.get("shape")
    if shape is not None and (len(shape) != data.ndim
                              or any(want is not None and want != got for want, got in zip(shape, data.shape))):
        out.append(f"{path}: data's shape is {list(data.shape)}, declared {shape}")
    unit = data.attrs.get("unit")
    unit = unit.decode() if isinstance(unit, bytes) else unit
    if "unit" in spec and unit != spec["unit"]:
        out.append(f"{path}: unit is {unit!r}, declared {spec['unit']!r}")
    for name in group:
        if name not in _SERIES_OWN and name not in spec.get("datasets", {}):
            out.append(f"{path}: '{name}' is not part of a declared series")


def _datasets(path: str, group: h5py.Group, spec: dict, placeholders: dict, out: list[str]) -> None:
    """A plain group's datasets against its declared ones."""
    required, optional = spec.get("datasets", {}), spec.get("optional_datasets", {})
    for name in required:
        if name not in group:
            out.append(f"{path}: required dataset '{name}' is missing")
    for name in group:
        item = group.get(name, getlink=True)
        if isinstance(item, h5py.SoftLink) or not isinstance(group.get(name), h5py.Dataset):
            continue
        dataset = match_name(name, required, placeholders) or match_name(name, optional, placeholders)
        if dataset is None:
            out.append(f"{path}: dataset '{name}' is not declared")
        elif not admits(dataset["kind"], kind_of(group[name]), group[name].shape[:1] == (0,)):
            out.append(f"{path}: dataset '{name}' is {kind_of(group[name])}, declared {dataset['kind']}")


def findings(path: Path, declaration: dict) -> list[str]:
    """Each departure of the file at `path` from `declaration`, one line
    each, naming the HDF5 path; [] for a file that conforms."""
    objects, placeholders = declaration["objects"], declaration.get("placeholders", {})
    out: list[str] = []
    seen: set[str] = set()
    with h5py.File(path, "r") as handle:
        def walk(name: str, group: h5py.Group) -> None:
            spec = match_name(name, objects, placeholders)
            if spec is None:
                out.append(f"{name}: not declared")
                return
            seen.add(name)
            kind = spec["kind"]
            if kind == "nwb":
                return
            if kind == "table":
                _columns(name, group, spec, placeholders, out)
                return
            if kind == "series":
                _series(name, group, spec, out)
                return
            _datasets(name, group, spec, placeholders, out)
            for child in group:
                if isinstance(group.get(child, getlink=True), h5py.SoftLink):
                    continue
                item = group.get(child)
                if isinstance(item, h5py.Group):
                    walk(f"{name.rstrip('/')}/{child}", item)

        walk("/", handle)
    for name, spec in objects.items():
        if "{" not in name and "when" not in spec and name not in seen:
            out.append(f"{name}: required, missing")
    return out
