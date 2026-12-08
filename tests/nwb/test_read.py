"""wl-xeval's reader (design spec `2026-12-08-nwb-reader-design.md` section
5): built files read back as plain data, and a file the reader cannot vouch
for refused by name. The files are guard test 1's (`tests/schema/
test_nwb_layout.py`): an eye session with every detector, a session whose rig
wrote every field, and a two-montage session with neither eye nor console."""

from __future__ import annotations

import datetime
import json
import re
import shutil

import h5py
import numpy as np
import pytest

_UTC = datetime.timezone.utc


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


@pytest.fixture(scope="module")
def files(daemon_module, prefix, tmp_path_factory):
    """Each case's built file, copied out of the builder's folder, with the
    description the build gave it."""
    from tests.schema.test_nwb_layout import _eye_file, _montage_files, _rig_file

    built = {"eye": _eye_file(daemon_module, prefix, tmp_path_factory)[0],
             "rig": _rig_file(daemon_module, prefix, tmp_path_factory)[0]}
    built["montage-1"], built["montage-2"] = _montage_files(daemon_module, prefix, tmp_path_factory)
    out, folder = {}, tmp_path_factory.mktemp("read")
    for case, result in built.items():
        assert result.status == "written", (case, result.reason, result.findings)
        path = folder / f"{case}.nwb"
        shutil.copyfile(result.path, path)
        out[case] = (path, result.description)
    return out


def _copy(files, case, tmp_path):
    path = tmp_path / f"{case}-copy.nwb"
    shutil.copyfile(files[case][0], path)
    return path


def _identifier(path) -> str:
    with h5py.File(path, "r") as handle:
        return handle["identifier"][()].decode()


def _instant(value) -> datetime.datetime:
    if isinstance(value, str):
        value = datetime.datetime.fromisoformat(value)
    return value.replace(tzinfo=_UTC) if value.tzinfo is None else value.astimezone(_UTC)


def _covered_tables() -> list[str]:
    from wl_xpreproc.nwb.read_layouts.declared import load

    return [key for key, spec in load(1)["objects"].items() if spec.get("covered") and spec["kind"] == "table"]


def _session_table(session, path: str):
    """The reader's table for the file's table at `path`; `...` for the
    identity record, which is read into `identity`."""
    from wl_xpreproc.nwb.read_layouts import v1

    if path == "/processing/wl_xpreproc/file_identity":
        return ...
    if path.startswith("/intervals/"):
        return getattr(session, path.rsplit("/", 1)[1])
    if path.startswith("/processing/rig_record/"):
        return getattr(session, path.rsplit("/", 1)[1])
    if path == "/processing/behavior/conditions":
        return session.conditions
    if path.startswith("/processing/behavior/eye_validity_"):
        return session.validity[path.rsplit("_", 1)[1]]
    name = path.rsplit("/", 1)[1]
    if name == "detector_agreement":
        return session.agreement
    if name.endswith("_source"):
        return session.sources[name[:-len("_source")]]
    detector, trace = name.rsplit("_", 1)
    assert detector in v1.DETECTORS
    return session.detections[(detector, trace)]


def _present(path) -> dict[str, h5py.Group]:
    """Every covered table the file holds, by HDF5 path, as (its covered
    declaration key, its row count)."""
    from wl_xpreproc.nwb.read_layouts.declared import load, match_name

    declaration = load(1)
    covered = {key: declaration["objects"][key] for key in _covered_tables()}
    out = {}
    with h5py.File(path, "r") as handle:
        def visit(name, item):
            if isinstance(item, h5py.Group) and match_name(f"/{name}", covered, declaration["placeholders"]):
                key = next(k for k in covered if match_name(f"/{name}", {k: covered[k]}, declaration["placeholders"]))
                out[f"/{name}"] = (key, len(item["id"]))
        handle.visititems(visit)
    return out


def _rows(table: dict) -> int:
    return len(next(iter(table.values())))


def _file_values(dataset: h5py.Dataset) -> np.ndarray:
    values = dataset[()]
    if values.dtype.kind in "OS":
        return np.array([v.decode() if isinstance(v, bytes) else str(v) for v in values], dtype=str)
    return values


def test_read_identity_matches_the_description(files):
    from wl_xpreproc.nwb.read import read_identity

    for case, (path, description) in files.items():
        identity, said = read_identity(path), description["identity"]

        assert identity.layout == 1
        assert identity.identifier == said["identifier"] == _identifier(path)
        assert identity.subject == said["subject"]
        assert identity.session_id == said["session_id"]
        assert identity.session_datetime == _instant(said["session_datetime"])
        assert identity.session_datetime.tzinfo is not None
        assert identity.rig == said["rig"]
        assert identity.montage_id == str(said["montage_id"])
        assert identity.role == said["role"]
        assert identity.activation_id == said["activation_id"]
        assert identity.supersedes_activation_id == said["supersedes_activation_id"]
        assert identity.demo == description["demo"]
        assert identity.subject_details["subject_id"] == said["subject"]
        with h5py.File(path, "r") as handle:
            assert identity.session_start_time == _instant(handle["session_start_time"][()].decode())


def test_layout_of_reads_the_number(files):
    from wl_xpreproc.nwb.read import layout_of

    assert {layout_of(path) for path, _description in files.values()} == {1}


def test_read_session_returns_every_covered_table(files):
    from wl_xpreproc.nwb.read import read_session

    seen = set()
    for case, (path, _description) in files.items():
        session = read_session(path)
        assert session.layout == 1
        for where, (key, n_rows) in _present(path).items():
            table = _session_table(session, where)
            if table is ...:
                continue
            assert table is not None, (case, where)
            assert _rows(table) == n_rows, (case, where)
            seen.add(key)
    # Every covered table but the identity record is in some built file.
    assert seen == set(_covered_tables()) - {"/processing/wl_xpreproc/file_identity"}


def test_the_tables_hold_what_the_file_holds(files):
    from wl_xpreproc.nwb.read import read_session

    for case, (path, _description) in files.items():
        session = read_session(path)
        with h5py.File(path, "r") as handle:
            for where in _present(path):
                table = _session_table(session, where)
                if table is ...:
                    continue
                group = handle[where]
                names = [str(n) for n in group.attrs["colnames"]] or [n for n in group if n != "id"]
                assert list(table) == names, (case, where)
                for name in names:
                    got, want = table[name], _file_values(group[name])
                    if want.dtype.kind in "fiub":
                        np.testing.assert_array_equal(got, want, err_msg=f"{case} {where} {name}")
                    else:
                        assert got.dtype.kind == "U", (case, where, name)
                        assert got.tolist() == want.tolist(), (case, where, name)


def test_number_columns_come_back_as_floats(files):
    from wl_xpreproc.nwb.read import read_session

    session = read_session(files["eye"][0])
    for table in session.detections.values():
        assert table["n_lost"].dtype == np.float64
        assert table["flagged"].dtype == np.float64


def test_detections_are_keyed_by_detector_and_trace(files):
    from wl_xpreproc.nwb.read import read_session

    session = read_session(files["eye"][0])

    assert ("engbert_kliegl", "conjunction") in session.detections
    assert ("otero_millan", "left") in session.detections
    assert not any(trace == "source" or detector.endswith("source") for detector, trace in session.detections)
    assert "engbert_kliegl" in session.sources
    assert session.agreement is not None
    assert set(session.validity) == {"left", "right"}


def test_read_session_reads_no_samples(files, monkeypatch):
    from wl_xpreproc.nwb.read import read_session

    read = []
    original = h5py.Dataset.__getitem__

    def recording(self, key):
        read.append(self.name)
        return original(self, key)

    monkeypatch.setattr(h5py.Dataset, "__getitem__", recording)
    session = read_session(files["eye"][0])

    assert read
    assert not [name for name in read if "PupilTracking" in name or "EyeTracking" in name]
    assert set(session.series) == {"pupil_left", "pupil_right"}
    with h5py.File(files["eye"][0], "r") as handle:
        n = handle["/processing/behavior/PupilTracking/pupil_left/data"].shape[0]
    info = session.series["pupil_left"]
    assert info.n_samples == n
    assert info.columns == ("PupilX", "PupilY", "PupilWidth", "PupilHeight", "PupilAngle")
    assert info.units == ("pixels",) * 4 + ("degrees",)


def test_read_series_returns_times_values_and_units(files):
    from wl_xpreproc.nwb.read import read_series

    path = files["eye"][0]
    series = read_series(path, "pupil_right")
    with h5py.File(path, "r") as handle:
        group = handle["/processing/behavior/PupilTracking/pupil_right"]
        np.testing.assert_array_equal(series.times, group["timestamps"][()])
        np.testing.assert_array_equal(series.values, group["data"][()])

    assert series.name == "pupil_right"
    assert series.columns == ("PupilX", "PupilY", "PupilWidth", "PupilHeight", "PupilAngle")
    assert series.units == ("pixels",) * 4 + ("degrees",)


def test_read_series_between_two_times(files):
    from wl_xpreproc.nwb.read import read_series

    path = files["eye"][0]
    whole = read_series(path, "pupil_left")
    start, stop = float(whole.times[100]), float(whole.times[200])
    part = read_series(path, "pupil_left", start, stop)
    inside = (whole.times >= start) & (whole.times < stop)

    assert len(part.times) == inside.sum() == 100
    assert ((part.times >= start) & (part.times < stop)).all()
    np.testing.assert_array_equal(part.values, whole.values[inside])


def test_a_window_reads_only_its_own_samples(files, monkeypatch):
    """A 12-hour session's timestamps are hundreds of MB: a window bisects on
    them, reading a few points, and reads only its own slice (the final
    review's finding 2)."""
    from wl_xpreproc.nwb.read import read_series

    path = files["eye"][0]
    whole = read_series(path, "pupil_left")
    lo, hi = whole.times[100], whole.times[150]
    elements = []
    original = h5py.Dataset.__getitem__

    def recording(self, key):
        out = original(self, key)
        if "PupilTracking" in self.name:
            elements.append(np.asarray(out).shape[0] if np.ndim(out) else 1)
        return out

    monkeypatch.setattr(h5py.Dataset, "__getitem__", recording)
    window = read_series(path, "pupil_left", lo, hi)

    np.testing.assert_array_equal(window.times, whole.times[100:150])
    np.testing.assert_array_equal(window.values, whole.values[100:150])
    assert sum(elements) < 2 * 50 + 2 * 64, f"read {sum(elements)} elements of {len(whole.times)}"


def test_a_window_at_and_past_the_ends(files):
    from wl_xpreproc.nwb.read import read_series

    path = files["eye"][0]
    whole = read_series(path, "pupil_left")
    t = whole.times

    for start, stop, want in [(None, None, slice(None)), (t[0] - 1, t[5], slice(0, 5)),
                              (t[-3], t[-1] + 1, slice(len(t) - 3, None)), (t[-1] + 1, None, slice(0, 0)),
                              (None, t[0], slice(0, 0)), (t[10], t[5], slice(0, 0)),
                              (t[10] + 1e-9, t[12], slice(11, 12))]:
        window = read_series(path, "pupil_left", start, stop)
        np.testing.assert_array_equal(window.times, t[want])
        assert window.values.shape[0] == window.times.shape[0]


def test_read_series_refuses_a_series_it_does_not_cover(files):
    from wl_xpreproc.nwb.read import PartMissing, read_series

    path = files["eye"][0]
    with pytest.raises(PartMissing, match=re.escape(_identifier(path))):
        read_series(path, "gaze_left")
    with pytest.raises(PartMissing, match="pupil_left"):
        read_series(files["montage-1"][0], "pupil_left")


def test_a_file_without_eye_or_rig_record(files):
    from wl_xpreproc.nwb.read import read_session

    session = read_session(files["montage-1"][0])

    assert session.detections == {}
    assert session.sources == {}
    assert session.agreement is None
    assert session.validity == {}
    assert session.series == {}
    assert session.controls is None
    assert session.parameter_changes is None
    assert session.stimuli is None
    assert session.stimulus_objects is None


def test_an_empty_detection_table_reads_as_text(files, tmp_path):
    from wl_xpreproc.nwb.read import read_session

    path = _copy(files, "eye", tmp_path)
    where = "/processing/eye_events/engbert_kliegl_left"
    with h5py.File(path, "r+") as handle:
        group = handle[where]
        names = [str(n) for n in group.attrs["colnames"]]
        for name in [*names, "id"]:
            del group[name]
            # hdmf writes an empty column plain, as float64, and no colnames.
            group.create_dataset(name, data=np.array([], dtype=int if name == "id" else float))
        group.attrs["colnames"] = np.array([], dtype=float)

    table = read_session(path).detections[("engbert_kliegl", "left")]

    assert table["label"].dtype.kind == "U"
    assert len(table["label"]) == 0
    assert table["start_time"].dtype == np.float64
    assert table["n_lost"].dtype == np.float64


def test_an_unstamped_file_is_refused_by_name(files, tmp_path):
    from wl_xpreproc.nwb.read import LayoutUnknown, layout_of, read_identity, read_session

    path = _copy(files, "rig", tmp_path)
    with h5py.File(path, "r+") as handle:
        del handle["/processing/wl_xpreproc"]

    for read in (layout_of, read_identity, read_session):
        with pytest.raises(LayoutUnknown, match=re.escape(_identifier(path))):
            read(path)


def test_an_unknown_layout_is_refused(files, tmp_path):
    from wl_xpreproc.nwb.read import LayoutUnknown, ReadRefused, read_session

    path = _copy(files, "rig", tmp_path)
    with h5py.File(path, "r+") as handle:
        handle["/processing/wl_xpreproc/file_identity/layout"][0] = 99

    with pytest.raises(LayoutUnknown, match="99") as raised:
        read_session(path)
    assert isinstance(raised.value, ReadRefused)
    assert _identifier(path) in str(raised.value)


def test_a_missing_covered_table_is_refused(files, tmp_path):
    from wl_xpreproc.nwb.read import PartMissing, read_session

    path = _copy(files, "rig", tmp_path)
    with h5py.File(path, "r+") as handle:
        del handle["/intervals/trials"]

    with pytest.raises(PartMissing, match="/intervals/trials") as raised:
        read_session(path)
    assert _identifier(path) in str(raised.value)


def test_a_missing_required_column_is_refused(files, tmp_path):
    from wl_xpreproc.nwb.read import PartMissing, read_session

    path = _copy(files, "rig", tmp_path)
    with h5py.File(path, "r+") as handle:
        group = handle["/intervals/runs"]
        del group["run_number"]
        group.attrs.create("colnames", [n for n in group.attrs["colnames"] if n != "run_number"],
                           dtype=h5py.string_dtype())

    with pytest.raises(PartMissing, match="run_number"):
        read_session(path)


def test_an_unknown_column_is_refused(files, tmp_path):
    from wl_xpreproc.nwb.read import ColumnUnknown, read_session

    path = _copy(files, "rig", tmp_path)
    with h5py.File(path, "r+") as handle:
        group = handle["/intervals/runs"]
        group.create_dataset("extra", data=np.zeros(len(group["id"])))
        group.attrs.create("colnames", [*group.attrs["colnames"], "extra"], dtype=h5py.string_dtype())

    with pytest.raises(ColumnUnknown, match="extra") as raised:
        read_session(path)
    assert "/intervals/runs" in str(raised.value)
    assert _identifier(path) in str(raised.value)


def test_a_wrong_kind_is_refused(files, tmp_path):
    from wl_xpreproc.nwb.read import KindWrong, read_session

    path = _copy(files, "rig", tmp_path)
    with h5py.File(path, "r+") as handle:
        group = handle["/intervals/runs"]
        n = len(group["run_number"])
        del group["run_number"]
        group.create_dataset("run_number", data=np.array(["1"] * n, dtype=object), dtype=h5py.string_dtype())

    with pytest.raises(KindWrong, match="run_number"):
        read_session(path)


def test_the_reader_holds_no_handle(files, tmp_path):
    from wl_xpreproc.nwb.read import read_identity, read_series, read_session

    path = _copy(files, "eye", tmp_path)
    before = h5py.h5f.get_obj_count(h5py.h5f.OBJ_ALL, h5py.h5f.OBJ_FILE)
    # Held, so that anything in them still tied to the file keeps it open.
    held = [read_identity(path), read_session(path), read_series(path, "pupil_left", 0.0, 1.0)]

    assert h5py.h5f.get_obj_count(h5py.h5f.OBJ_ALL, h5py.h5f.OBJ_FILE) == before
    session = held[1]
    tables = [session.runs, session.trials, session.task_events, *session.detections.values(),
              *session.sources.values(), *session.validity.values()]
    # Plain arrays, not h5py datasets, which die with the file.
    assert {type(values) for table in tables for values in table.values()} == {np.ndarray}
    assert type(held[2].values) is np.ndarray


def test_v1_reads_what_its_declaration_covers():
    """Guard test 3: v1's column lists are its declaration's covered ones."""
    from wl_xpreproc.nwb.read_layouts import v1
    from wl_xpreproc.nwb.read_layouts.declared import load

    declaration = load(1)
    objects = declaration["objects"]
    covered = set(_covered_tables())

    assert set(v1.TABLES) == covered
    assert v1.ALWAYS == {key for key in covered if "when" not in objects[key]}
    for key in covered:
        spec = objects[key]
        assert v1.TABLES[key] == ({c: s["kind"] for c, s in spec["required"].items()},
                                  {c: s["kind"] for c, s in spec.get("optional", {}).items()}), key
    for key, (required, optional) in (("/", v1.ROOT), ("/general/subject", v1.SUBJECT)):
        assert objects[key]["covered"]
        assert required == {c: s["kind"] for c, s in objects[key]["datasets"].items()}, key
        assert optional == {c: s["kind"] for c, s in objects[key].get("optional_datasets", {}).items()}, key
    pupil = objects["/processing/behavior/PupilTracking/pupil_{eye}"]
    assert pupil["covered"]
    assert (v1.PUPIL_DTYPE, len(v1.PUPIL_COLUMNS), v1.PUPIL_UNIT) == (pupil["dtype"], pupil["shape"][1],
                                                                      pupil["unit"])
    placeholders = declaration["placeholders"]
    assert "|".join(v1.DETECTORS) == placeholders["detector"]
    assert "|".join(v1.TRACES) == placeholders["trace"]
    assert "|".join(v1.EYES) == placeholders["eye"]
    assert sum(1 for spec in objects.values() if spec.get("covered")) == len(covered) + 3


def test_the_identity_record_s_demo_is_parsed(files, tmp_path):
    from wl_xpreproc.nwb.read import read_identity

    path = _copy(files, "rig", tmp_path)
    demo = {"gaze": "mouse", "noise_deg": 0.02}
    with h5py.File(path, "r+") as handle:
        handle["/processing/wl_xpreproc/file_identity/demo"][0] = json.dumps(demo)
        handle["/processing/wl_xpreproc/file_identity/supersedes_activation_id"][0] = 4
        handle["/processing/wl_xpreproc/file_identity/rig"][0] = ""

    identity = read_identity(path)

    assert identity.demo == demo
    assert identity.supersedes_activation_id == 4
    assert identity.rig is None
