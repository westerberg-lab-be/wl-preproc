"""The layout declaration's checker, on small files written here with h5py
(design spec `2026-12-08-nwb-reader-design.md` section 6)."""

from __future__ import annotations

import h5py
import numpy as np
import pytest

TEXT = h5py.string_dtype()

DECLARATION = {
    "layout": 1,
    "placeholders": {"trace": "left|right|conjunction"},
    "objects": {
        "/": {"kind": "group", "datasets": {"identifier": {"kind": "str", "means": "the file's identifier"}}},
        "/intervals": {"kind": "group"},
        "/intervals/x": {"kind": "table", "covered": True,
                         "required": {"start_time": {"kind": "float", "means": "session s"},
                                      "label": {"kind": "str", "means": "a label"}},
                         "optional": {"n": {"kind": "number", "means": "a count, NaN if unknown"},
                                      "setting_{key}": {"kind": "json", "means": "a setting"}}},
        "/intervals/{detector}_{trace}": {"kind": "table", "when": "only for a computed trace",
                                          "required": {"start_time": {"kind": "float", "means": "session s"}}},
        "/series": {"kind": "series", "dtype": "float32", "shape": [None, 2], "unit": "degrees", "means": "gaze"},
    },
}


def _table(group, columns: dict) -> None:
    names = []
    for name, values in columns.items():
        group.create_dataset(name, data=values)
        names.append(name)
    group.create_dataset("id", data=np.arange(len(next(iter(columns.values())))))
    group.attrs["colnames"] = np.array(names, dtype=object)
    group.attrs["neurodata_type"] = "TimeIntervals"


def _write(path, columns=None, detection=None, series_dtype="float32", series_unit="degrees", extra=None):
    with h5py.File(path, "w") as handle:
        handle.create_dataset("identifier", data="f.1", dtype=TEXT)
        handle.attrs["neurodata_type"] = "NWBFile"
        intervals = handle.create_group("intervals")
        _table(intervals.create_group("x"), columns or {
            "start_time": np.array([0.5, 1.0]), "label": np.array(["a", "b"], dtype=object),
            "n": np.array([1, 2])})
        if detection:
            _table(intervals.create_group(detection), {"start_time": np.array([0.1])})
        series = handle.create_group("series")
        series.attrs["neurodata_type"] = "SpatialSeries"
        data = series.create_dataset("data", data=np.zeros((3, 2), dtype=series_dtype))
        data.attrs["unit"] = series_unit
        series.create_dataset("timestamps", data=np.arange(3.0))
        if extra:
            extra(handle)
    return path


def _findings(path):
    from wl_xpreproc.nwb.read_layouts.declared import findings

    return findings(path, DECLARATION)


def test_a_conforming_file_has_no_findings(tmp_path):
    assert _findings(_write(tmp_path / "f.nwb", detection="engbert_kliegl_conjunction")) == []


def test_an_undeclared_column_is_named(tmp_path):
    path = _write(tmp_path / "f.nwb", columns={"start_time": np.array([0.5]), "label": np.array(["a"], dtype=object),
                                               "extra": np.array([1])})

    assert _findings(path) == ["/intervals/x: column 'extra' is not declared"]


def test_a_pattern_column_is_declared(tmp_path):
    path = _write(tmp_path / "f.nwb", columns={"start_time": np.array([0.5]), "label": np.array(["a"], dtype=object),
                                               "setting_size": np.array(["1"], dtype=object)})

    assert _findings(path) == []


def test_a_missing_required_column_is_named(tmp_path):
    path = _write(tmp_path / "f.nwb", columns={"start_time": np.array([0.5])})

    assert _findings(path) == ["/intervals/x: required column 'label' is missing"]


def test_a_wrong_kind_is_named(tmp_path):
    path = _write(tmp_path / "f.nwb", columns={"start_time": np.array([0.5]), "label": np.array([3])})

    assert _findings(path) == ["/intervals/x: column 'label' is int, declared str"]


def test_number_admits_float_and_an_empty_column_may_be_float64(tmp_path):
    path = _write(tmp_path / "f.nwb", columns={"start_time": np.array([], dtype=float),
                                               "label": np.array([], dtype=float), "n": np.array([], dtype=float)})

    assert _findings(path) == []


def test_an_undeclared_object_is_named(tmp_path):
    path = _write(tmp_path / "f.nwb", extra=lambda handle: handle.create_group("processing"))

    assert _findings(path) == ["/processing: not declared"]


def test_a_placeholder_admits_only_its_values(tmp_path):
    path = _write(tmp_path / "f.nwb", detection="engbert_kliegl_both")

    assert _findings(path) == ["/intervals/engbert_kliegl_both: not declared"]


def test_a_series_is_held_to_its_dtype_and_unit(tmp_path):
    path = _write(tmp_path / "f.nwb", series_dtype="float64", series_unit="pixels")

    assert _findings(path) == ["/series: data is float64, declared float32",
                               "/series: unit is 'pixels', declared 'degrees'"]


def test_a_required_object_that_is_missing_is_named(tmp_path):
    path = tmp_path / "f.nwb"
    _write(path)
    with h5py.File(path, "a") as handle:
        del handle["series"]

    assert _findings(path) == ["/series: required, missing"]


def test_load_reads_the_layout_from_the_repository():
    from wl_xpreproc.nwb.read_layouts.declared import load

    with pytest.raises(FileNotFoundError):
        load(999)


def test_a_union_kind_admits_either(tmp_path):
    from wl_xpreproc.nwb.read_layouts.declared import findings

    declaration = {**DECLARATION, "objects": {**DECLARATION["objects"], "/intervals/x": {
        **DECLARATION["objects"]["/intervals/x"],
        "optional": {"setting_{key}": {"kind": "float|json", "means": "a setting"}}}}}
    numeric = _write(tmp_path / "a.nwb", columns={"start_time": np.array([0.5]), "label": np.array(["a"], dtype=object),
                                                  "setting_size": np.array([1.5])})
    text = _write(tmp_path / "b.nwb", columns={"start_time": np.array([0.5]), "label": np.array(["a"], dtype=object),
                                               "setting_size": np.array(['{"a": 1}'], dtype=object)})
    wrong = _write(tmp_path / "c.nwb", columns={"start_time": np.array([0.5]), "label": np.array(["a"], dtype=object),
                                                "setting_size": np.array([True])})

    assert findings(numeric, declaration) == findings(text, declaration) == []
    assert findings(wrong, declaration) == ["/intervals/x: column 'setting_size' is bool, declared float|json"]


def test_an_empty_table_without_column_names_is_read_by_its_datasets(tmp_path):
    def empty(handle):
        group = handle["intervals"].create_group("engbert_kliegl_left")
        group.create_dataset("start_time", data=np.array([], dtype=float))
        group.create_dataset("id", data=np.array([], dtype=int))
        group.attrs["colnames"] = np.array([], dtype=float)
        group.attrs["neurodata_type"] = "TimeIntervals"

    assert _findings(_write(tmp_path / "f.nwb", extra=empty)) == []


def test_a_series_may_declare_more_datasets(tmp_path):
    from wl_xpreproc.nwb.read_layouts.declared import findings

    def frame(handle):
        handle["series"].create_dataset("reference_frame", data="the screen's centre", dtype=TEXT)

    path = _write(tmp_path / "f.nwb", extra=frame)
    declared = {**DECLARATION, "objects": {**DECLARATION["objects"], "/series": {
        **DECLARATION["objects"]["/series"], "datasets": {"reference_frame": {"kind": "str", "means": "its frame"}}}}}

    assert _findings(path) == ["/series: 'reference_frame' is not part of a declared series"]
    assert findings(path, declared) == []
