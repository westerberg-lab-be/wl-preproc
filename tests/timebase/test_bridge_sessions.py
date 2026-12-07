"""A session's bridges, read from its files (spec 2026-12-01 §5.1 to §5.6).

`bridges.py`'s pure core is wired here to a synthetic session's devices and
the rig's record: no database. Every session is `generate_session`'s, and the
restart is `SyncBoxRestartSpec`'s.
"""

from __future__ import annotations

import json
import logging
import os

import pytest

from wl_xpreproc.synth.recipe import SyntheticTask
from wl_xpreproc.events.rigtiming import RIG_CLOCK_LIMIT_S
from wl_xpreproc.synth.recipe import CI_RECIPE, BlockSpec, MontageSpec, SyncBoxRestartSpec
from wl_xpreproc.synth.session import generate_session
from wl_xpreproc.timebase import bridges, clock, segments
from wl_xpreproc.timebase.bridges import (
    BRIDGE_DEVICE,
    BRIDGE_NONE,
    BRIDGE_TASK_PC,
    FILL_NO_LINE,
    FILL_NO_NI,
    NO_DEVICE_NO_RIG,
    NO_DEVICE_RIG_UNFITTED,
    NO_DEVICE_TOO_FEW,
    THROUGH_BCAM,
    THROUGH_INTAN,
    THROUGH_NIDQ,
    THROUGH_OHDPI,
    THROUGH_TASK_PC,
    bridged_session,
    device_recordings,
    place_clocks,
)
from wl_xpreproc.timebase.strobes import RESIDUAL_LIMIT_S

RESTART = CI_RECIPE.model_copy(update={"syncbox_restart": SyncBoxRestartSpec(at_s=7.5, gap_s=1.2)})


@pytest.fixture(autouse=True)
def _fresh_cache():
    """Each test reads its own folder; the cache is cleared so a monkeypatched
    reader is reached."""
    bridges._bridged.cache_clear()
    yield
    bridges._bridged.cache_clear()


def _generated(tmp_path, **update):
    recipe = CI_RECIPE.model_copy(update=update)
    truth = generate_session(tmp_path, recipe)
    return tmp_path / recipe.session_id, truth


def _task_pc_session(tmp_path, **update):
    """Only the box and the rig: six runs of one 3 s trial each, the box down
    from 10.0 s for 1.2 s, so five run rows fall on the later clock.

    The rig's clock is fitted on session time's clock alone, and its stamps
    jitter by 5 ms either side (`synth/peripherals.py::RIG_STAMP_JITTER_S`).
    Seven instants over 9 s measure its rate within `RIG_CLOCK_DRIFT_LIMIT_PPM`
    on every seed tried; three over 3 s, a restart at 4.0 s, measured
    +1,352 ppm on this seed and were rightly refused."""
    return _generated(
        tmp_path,
        systems=("syncbox",),
        runs=True,
        blocks=tuple(BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=1, trial_duration_s=3.0) for _ in range(6)),
        montages=(MontageSpec(start_s=0.0, end_s=18.0),),
        syncbox_restart=SyncBoxRestartSpec(at_s=10.0, gap_s=1.2),
        **update,
    )


def _first_barcodes(session_dir) -> set[int]:
    """Each process's first barcode, which goes out late and places nothing."""
    firsts: dict[str, int] = {}
    for log in segments.syncbox_logs(session_dir):
        if log.barcodes:
            firsts.setdefault(log.process_uuid, log.barcodes[0][0])
    return set(firsts.values())


def test_a_restart_the_ni_recorded_through_is_placed_by_the_ni(tmp_path):
    session_dir, truth = _generated(tmp_path, syncbox_restart=RESTART.syncbox_restart)
    (placement,) = place_clocks(session_dir)
    assert (placement.clock, placement.bridge, placement.through) == (1, BRIDGE_DEVICE, THROUGH_NIDQ)
    assert placement.n_pairs == 5
    assert placement.residual_ms_max < 0.1

    firsts = _first_barcodes(session_dir)
    assert len(firsts) == 2
    want = {value: start_s for value, start_s in truth.barcodes if value not in firsts}
    assert bridged_session(session_dir).reference() == pytest.approx(want, abs=1e-4)


def test_the_ni_fills_a_downtime_that_held_code_words(tmp_path):
    session_dir, truth = _generated(tmp_path, runs=True, syncbox_restart=SyncBoxRestartSpec(at_s=8.5, gap_s=1.2))
    session = bridged_session(session_dir)
    (fill,) = session.fills
    want = [word for time_s, word in truth.code_words if 8.5 <= time_s < 9.7]
    assert len(want) == 17
    assert fill.filled and [word for _, word in fill.words] == want

    codes = session.codes()
    assert [word for _, word in codes] == [word for _, word in truth.code_words]
    assert [time_s for time_s, _ in codes] == pytest.approx([time_s for time_s, _ in truth.code_words], abs=1e-4)


def test_with_no_ni_a_camera_places_it_and_the_downtime_is_not_filled(tmp_path):
    session_dir, _truth = _generated(tmp_path, systems=("syncbox", "bcam"),
                                     syncbox_restart=SyncBoxRestartSpec(at_s=8.5))
    session = bridged_session(session_dir)
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_DEVICE, THROUGH_BCAM)
    assert placement.residual_ms_max <= 2.0
    (fill,) = session.fills
    assert not fill.filled and fill.why == FILL_NO_NI


def test_with_no_device_the_task_pc_places_it(tmp_path):
    session_dir, _truth = _task_pc_session(tmp_path)
    (placement,) = place_clocks(session_dir)
    assert (placement.bridge, placement.through) == (BRIDGE_TASK_PC, THROUGH_TASK_PC)
    assert placement.n_pairs == 5
    assert placement.residual_ms_max < RIG_CLOCK_LIMIT_S * 1e3


def test_with_one_coded_moment_after_the_restart_nothing_places_it(tmp_path):
    session_dir, _truth = _generated(tmp_path, systems=("syncbox",), runs=True,
                                     syncbox_restart=SyncBoxRestartSpec(at_s=10.0))
    session = bridged_session(session_dir)
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_NONE, NO_DEVICE_TOO_FEW)
    assert segments.session_reference(session_dir) == session.reference()


def test_a_session_with_no_restart_reads_no_device(tmp_path, monkeypatch):
    """Spec §4: a session with one clock is part 1's, and nothing is statted
    or decoded to find that out."""
    session_dir, _truth = _generated(tmp_path)

    def refuse(*args, **kwargs):
        raise AssertionError("a session with one clock read a device")

    monkeypatch.setattr(segments, "scan_recording", refuse)
    monkeypatch.setattr(clock, "_ni_barcodes", refuse)
    monkeypatch.setattr(bridges, "placement_inputs", refuse)
    session = bridged_session(session_dir)
    assert session == segments.read_syncbox_session(session_dir)
    assert session.placements == () and session.fills == ()


def test_an_unreadable_device_is_skipped_and_the_next_places_it(tmp_path, monkeypatch, caplog):
    session_dir, _truth = _generated(tmp_path, syncbox_restart=RESTART.syncbox_restart)
    (ni_file,) = clock.nidq_files(session_dir)

    def unreadable(path, size, mtime_ns):
        raise ValueError(f"{path}: not a SpikeGLX file")

    monkeypatch.setattr(clock, "_ni_barcodes", unreadable)
    with caplog.at_level(logging.WARNING, logger=bridges.__name__):
        session = bridged_session(session_dir)
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_DEVICE, THROUGH_BCAM)
    assert any(record.levelno == logging.WARNING and str(ni_file) in record.getMessage()
               for record in caplog.records)
    # There is no NI record to fill from.
    (fill,) = session.fills
    assert not fill.filled and fill.why == FILL_NO_NI


def test_an_ni_file_whose_reader_raises_any_error_is_left_out_and_no_stage_errors(tmp_path, monkeypatch, caplog):
    """Review Focus 3: an NI reader's error need not be a ValueError or an
    OSError; a header's missing key is a KeyError. The file is left out as
    an unreadable one is, with a WARNING that names it, so the next device
    places the clock and there is no NI record to fill from."""
    session_dir, _truth = _generated(tmp_path, syncbox_restart=RESTART.syncbox_restart)
    (ni_file,) = clock.nidq_files(session_dir)

    def unreadable(path, size, mtime_ns):
        raise KeyError("niSampRate")

    monkeypatch.setattr(clock, "_ni_barcodes", unreadable)
    with caplog.at_level(logging.WARNING, logger=bridges.__name__):
        session = bridged_session(session_dir)
        reference = segments.session_reference(session_dir)
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_DEVICE, THROUGH_BCAM)
    assert reference == session.reference()
    (fill,) = session.fills
    assert not fill.filled and fill.why == FILL_NO_NI
    assert any(record.levelno == logging.WARNING and str(ni_file) in record.getMessage()
               and "KeyError" in record.getMessage()
               for record in caplog.records)


def test_a_truncated_camera_sidecar_is_skipped_and_no_stage_errors(tmp_path, caplog):
    """Review Focus 3: a behaviour-camera sidecar cut off mid-write is not
    YAML, and yaml's error is not a ValueError. The camera is left out with
    a WARNING that names the file; the NI still places the clock, and
    neither the bridged session nor the reference raises."""
    session_dir, _truth = _generated(tmp_path, syncbox_restart=RESTART.syncbox_restart)
    (sidecar,) = sorted((session_dir / "bcam").glob("*.yaml"))
    text = sidecar.read_text(encoding="utf-8")
    sidecar.write_text(text[:text.index("dropped_frame_ids") + len("dropped_fr")], encoding="utf-8")

    with caplog.at_level(logging.WARNING, logger=bridges.__name__):
        session = bridged_session(session_dir)
        reference = segments.session_reference(session_dir)
    assert THROUGH_BCAM not in {device.through for device in device_recordings(session_dir)}
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_DEVICE, THROUGH_NIDQ)
    assert reference == session.reference()
    assert any(record.levelno == logging.WARNING and str(sidecar) in record.getMessage()
               for record in caplog.records)


def test_an_ni_file_whose_code_words_cannot_be_read_is_left_out_as_unreadable(tmp_path, monkeypatch, caplog):
    """Review Focus 3: its barcodes read, its words raise, and no stage
    errors. That NI bridges nothing and fills nothing; the next device in
    order places the clock."""
    session_dir, _truth = _generated(tmp_path, runs=True, syncbox_restart=SyncBoxRestartSpec(at_s=8.5, gap_s=1.2))
    (ni_file,) = clock.nidq_files(session_dir)

    def unreadable(path):
        raise ValueError(f"{path}: its digital word cannot be read")

    monkeypatch.setattr(clock, "nidq_codes", unreadable)
    with caplog.at_level(logging.WARNING, logger=bridges.__name__):
        session = bridged_session(session_dir)
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_DEVICE, THROUGH_BCAM)
    (fill,) = session.fills
    assert not fill.filled and fill.why == FILL_NO_NI
    assert any(record.levelno == logging.WARNING and str(ni_file) in record.getMessage()
               for record in caplog.records)


def test_an_ni_whose_rate_cannot_be_fitted_has_no_line(tmp_path, monkeypatch, caplog):
    """A readable NI whose every barcode value is foreign to the box's shares
    too few to fit a rate, so nothing places its first file: `FILL_NO_LINE`,
    not `FILL_NO_NI`, and the WARNING says the rate is what failed."""
    session_dir, _truth = _generated(tmp_path, runs=True, syncbox_restart=SyncBoxRestartSpec(at_s=8.5, gap_s=1.2))
    real = clock._ni_barcodes
    monkeypatch.setattr(clock, "_ni_barcodes", lambda path, size, mtime_ns: tuple(
        (value + 50_000_000, seconds) for value, seconds in real(path, size, mtime_ns)))
    with caplog.at_level(logging.WARNING, logger=bridges.__name__):
        session = bridged_session(session_dir)
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_DEVICE, THROUGH_BCAM)
    (fill,) = session.fills
    assert not fill.filled and fill.why == FILL_NO_LINE
    messages = [record.getMessage() for record in caplog.records if "is not filled" in record.getMessage()]
    assert len(messages) == 1 and "rate cannot be fitted" in messages[0]


def test_an_ni_first_file_that_shares_no_barcode_has_no_line(tmp_path, monkeypatch, caplog):
    """SpikeGLX restarted at 3.0 s: its second file fits the NI's rate and
    places the box's restart, and its first, every value foreign, shares no
    barcode with session time, so the fill has no line for it."""
    from wl_xpreproc.synth.recipe import RestartSpec

    session_dir, _truth = _generated(tmp_path, runs=True, spikeglx_restart=RestartSpec(at_s=3.0),
                                     syncbox_restart=SyncBoxRestartSpec(at_s=8.5, gap_s=1.2))
    first, _second = clock.nidq_files(session_dir)
    real = clock._ni_barcodes

    def first_foreign(path, size, mtime_ns):
        read = real(path, size, mtime_ns)
        return tuple((value + 50_000_000, seconds) for value, seconds in read) if path == str(first) else read

    monkeypatch.setattr(clock, "_ni_barcodes", first_foreign)
    with caplog.at_level(logging.WARNING, logger=bridges.__name__):
        session = bridged_session(session_dir)
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_DEVICE, THROUGH_NIDQ)
    (fill,) = session.fills
    assert not fill.filled and fill.why == FILL_NO_LINE
    messages = [record.getMessage() for record in caplog.records if "is not filled" in record.getMessage()]
    assert len(messages) == 1 and "shares no barcode" in messages[0] and str(first) in messages[0]


def test_an_intan_recording_places_a_restart_to_its_own_limit(tmp_path):
    """R2 and §5.3: with no NI, Intan is tried before a camera, held to
    `strobes.RESIDUAL_LIMIT_S` and not to a frame period."""
    session_dir, _truth = _generated(tmp_path, systems=("syncbox", "rhs", "bcam"),
                                     syncbox_restart=RESTART.syncbox_restart)
    intan, camera = device_recordings(session_dir)
    assert (intan.through, camera.through) == (THROUGH_INTAN, THROUGH_BCAM)
    assert intan.limit_s == RESIDUAL_LIMIT_S
    assert camera.limit_s == pytest.approx(1 / camera.nominal_rate_hz)
    (placement,) = place_clocks(session_dir)
    assert (placement.bridge, placement.through, placement.n_pairs) == (BRIDGE_DEVICE, THROUGH_INTAN, 5)
    assert placement.residual_ms_max <= RESIDUAL_LIMIT_S * 1e3


def test_the_eye_tracker_places_a_restart_before_the_behaviour_camera(tmp_path):
    """R2 and R3: the eye tracker comes before the behaviour camera, each
    held to one of its own frame periods."""
    session_dir, _truth = _generated(tmp_path, systems=("syncbox", "ohdpi", "bcam"),
                                     syncbox_restart=RESTART.syncbox_restart)
    eye, camera = device_recordings(session_dir)
    assert (eye.through, camera.through) == (THROUGH_OHDPI, THROUGH_BCAM)
    assert eye.limit_s == pytest.approx(1 / eye.nominal_rate_hz)
    (placement,) = place_clocks(session_dir)
    assert (placement.bridge, placement.through, placement.n_pairs) == (BRIDGE_DEVICE, THROUGH_OHDPI, 5)


def test_another_subjects_rig_record_gives_the_task_pc_nothing(tmp_path):
    session_dir, _truth = _task_pc_session(tmp_path)
    config = session_dir / "xcon" / "config.json"
    config.write_text(json.dumps({**json.loads(config.read_text()), "subject": "another"}), encoding="utf-8")
    (placement,) = place_clocks(session_dir)
    assert (placement.bridge, placement.through) == (BRIDGE_NONE, NO_DEVICE_RIG_UNFITTED)


def test_the_files_are_read_once_per_timing(tmp_path, monkeypatch):
    session_dir, _truth = _generated(tmp_path, syncbox_restart=RESTART.syncbox_restart)
    scans = []
    real = segments.scan_recording
    monkeypatch.setattr(segments, "scan_recording",
                        lambda system, path: scans.append(path) or real(system, path))
    first = bridged_session(session_dir)
    assert scans
    read = len(scans)
    assert bridged_session(session_dir) is first
    assert len(scans) == read

    log = segments.syncbox_logs(session_dir)[0].path
    status = log.stat()
    os.utime(log, ns=(status.st_atime_ns, status.st_mtime_ns + 1_000_000))
    bridged_session(session_dir)
    assert len(scans) > read


def test_a_manifest_that_cannot_be_read_leaves_the_task_pc_no_rig_record(tmp_path):
    """R14: the subject `read_rig_runs` needs is the manifest's."""
    session_dir, _truth = _task_pc_session(tmp_path)
    (session_dir / "session_manifest.yaml").write_text("subject: [", encoding="utf-8")
    (placement,) = place_clocks(session_dir)
    assert (placement.bridge, placement.through) == (BRIDGE_NONE, NO_DEVICE_NO_RIG)


def test_the_digest_changes_with_each_kind_of_file_the_bridges_read(tmp_path):
    session_dir, _truth = _generated(tmp_path, runs=True, systems=("syncbox", "spikeglx", "rhs", "ohdpi", "bcam"),
                                     syncbox_restart=RESTART.syncbox_restart)
    (ni_file,) = clock.nidq_files(session_dir)
    (intan,) = (path for path in (session_dir / "rhs").iterdir() if path.is_dir())
    (eye,) = sorted((session_dir / "ohdpi").glob("*.txt"))
    for path in (session_dir / "session_manifest.yaml", session_dir / "xcon" / "config.json",
                 ni_file, ni_file.with_suffix(".meta"), intan / "digitalin.dat", intan / "info.rhs", eye,
                 *sorted((session_dir / "bcam").glob("*.yaml"))):
        before = bridges.placement_inputs(session_dir)
        status = path.stat()
        os.utime(path, ns=(status.st_atime_ns, status.st_mtime_ns + 1_000_000))
        assert bridges.placement_inputs(session_dir) != before, path.name


def test_an_unreadable_first_ni_file_fills_nothing_though_a_later_one_places_the_clock(tmp_path, monkeypatch):
    """SpikeGLX restarted at 3.0 s, so its second file records through the
    box's restart and places it. The fill reads the first file alone (R7),
    and an unreadable one leaves no NI record to fill from: `FILL_NO_NI`."""
    from wl_xpreproc.synth.recipe import RestartSpec

    session_dir, _truth = _generated(tmp_path, runs=True, spikeglx_restart=RestartSpec(at_s=3.0),
                                     syncbox_restart=SyncBoxRestartSpec(at_s=8.5, gap_s=1.2))
    first, _second = clock.nidq_files(session_dir)
    real = clock._ni_barcodes

    def first_unreadable(path, size, mtime_ns):
        if path == str(first):
            raise ValueError(f"{path}: not a SpikeGLX file")
        return real(path, size, mtime_ns)

    monkeypatch.setattr(clock, "_ni_barcodes", first_unreadable)
    session = bridged_session(session_dir)
    (placement,) = session.placements
    assert (placement.bridge, placement.through) == (BRIDGE_DEVICE, THROUGH_NIDQ)
    (fill,) = session.fills
    assert not fill.filled and fill.why == FILL_NO_NI


# §5.7's fixture check: what each bridge rests on, as the synthetic devices
# record it through a restart.


def test_every_device_records_the_barcodes_the_box_emits_after_its_restart(tmp_path):
    """The NI, Intan, the eye tracker and the behaviour camera each render
    every barcode the box emits, the ones after its restart included."""
    from wl_xpreproc.timebase.extract import find_recordings

    session_dir, truth = _generated(tmp_path, systems=("syncbox", "spikeglx", "rhs", "ohdpi", "bcam"),
                                    syncbox_restart=RESTART.syncbox_restart)
    assert 1_000_010 in {value for value, _ in truth.barcodes}
    recordings = {
        "spikeglx": clock.nidq_files(session_dir),
        **{system: find_recordings(system, session_dir / system) for system in ("rhs", "ohdpi", "bcam")},
    }
    for system, paths in recordings.items():
        assert paths, system
        values = {barcode.value for path in paths for barcode in segments.scan_recording(system, path).barcodes}
        assert 1_000_010 in values, system


def test_the_ni_records_the_code_words_the_box_missed_while_down(tmp_path):
    """The NI records every word the task PC sent; the box's log leaves out
    the ones sent while it was down."""
    from wl_sync.log import CodeWord, read_log

    session_dir, truth = _generated(tmp_path, runs=True, syncbox_restart=SyncBoxRestartSpec(at_s=8.5, gap_s=1.2))
    missed = [word for time_s, word in truth.code_words if 8.5 <= time_s < 9.7]
    assert len(missed) == 17

    (ni_file,) = clock.nidq_files(session_dir)
    assert [word for _, word in clock.nidq_codes(ni_file)] == [word for _, word in truth.code_words]

    logged = [record.word for log in segments.syncbox_logs(session_dir)
              for record in read_log(log.path)[1] if isinstance(record, CodeWord)]
    assert logged == [word for time_s, word in truth.code_words if not 8.5 <= time_s < 9.7]
    assert len(logged) == len(truth.code_words) - 17


def test_two_restarts_are_each_placed_directly(tmp_path):
    session_dir, truth = _generated(tmp_path, runs=True, syncbox_restart=SyncBoxRestartSpec(at_s=4.0, gap_s=1.2),
                                    syncbox_later_restarts=(SyncBoxRestartSpec(at_s=10.0, gap_s=1.2),))
    placements = place_clocks(session_dir)
    assert [(placement.clock, placement.bridge, placement.through) for placement in placements] == [
        (1, BRIDGE_DEVICE, THROUGH_NIDQ), (2, BRIDGE_DEVICE, THROUGH_NIDQ)]
    assert all(placement.residual_ms_max < RESIDUAL_LIMIT_S * 1e3 for placement in placements)

    firsts = _first_barcodes(session_dir)
    assert len(firsts) == 3
    want = {value: start_s for value, start_s in truth.barcodes if value not in firsts}
    assert bridged_session(session_dir).reference() == pytest.approx(want, abs=1e-4)
