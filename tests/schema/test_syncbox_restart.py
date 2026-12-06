"""A session whose sync box restarted partway through (design spec
`2026-10-22-syncbox-records-and-segments-design.md` section 4): its second
segment is on another clock, which a bridge places in session time (design
spec `2026-12-01-syncbox-bridges-design.md` section 5). A daemon pass places
it and completes, the other devices are timed by their own fits, and the
session earns its tier."""

from __future__ import annotations

import pytest

from tests.identities import new_animal


@pytest.fixture(scope="module")
def restarted(dj_conn, prefix, tmp_path_factory):
    """A `ci` session whose box restarted at 7.5 s for 1.2 s, landed by hand as
    `test_eye_populate.py` lands one, after one daemon pass; deleted after the
    module, so no later module's unrestricted populate meets it."""
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import pipeline
    from wl_xpreproc.synth.recipe import RECIPES, SyncBoxRestartSpec
    from wl_xpreproc.synth.session import generate_session

    from tests.schema.test_eye_populate import _land

    daemon.activate_all(prefix=prefix)
    root = tmp_path_factory.mktemp("restarted")
    session = new_animal().session()
    recipe = RECIPES["ci"].model_copy(update={"subject": session.subject, "session_id": session.session_id,
                                              "syncbox_restart": SyncBoxRestartSpec(at_s=7.5, gap_s=1.2)})
    generate_session(root, recipe)
    key = _land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems)
    report = daemon.run_once(prefix=prefix)
    yield key, root / recipe.session_id, report
    (pipeline.Session & key).delete(prompt=False)


def test_the_boxs_segment_after_a_restart_is_placed(restarted):
    """The NI recorded through the restart, so it places the later clock,
    and the box's later segment is a segment of session time."""
    from wl_xpreproc.schema import core

    key, _, _ = restarted
    assert not len(core.RejectedSegment & key)
    assert len(core.Segment & key & {"system": "syncbox", "segment_id": "seg-001.log"}) == 1


def test_the_stage_completes_and_every_device_is_timed(restarted):
    """`fit_offset` raised on a segment sharing no barcode with session time,
    and nothing caught it, so the whole stage failed instead of recording why."""
    from wl_xpreproc.schema import core

    key, _, _ = restarted
    assert not len(core.Segment.jobs & key & "status = 'error'")
    assert {(row["system"], row["segment_id"]) for row in (core.Segment & key).to_dicts()} >= {
        ("syncbox", "seg-000.log"), ("bcam", "frames.yaml")}
    assert "spikeglx" in {row["system"] for row in (core.Segment & key).to_dicts()}


def test_a_session_whose_box_restarted_earns_tier_a(restarted):
    """No word falls in the box's downtime, 7.5-8.7 s, the NI recorded every
    word, and the trial count agrees."""
    from wl_xpreproc.schema import timebase

    key, _, _ = restarted
    row = (timebase.TimingProvenance & key).fetch1()
    assert (row["tier"], row["event_code_agreement"], row["trial_count_agreement"]) == ("A", 1.0, 1)


def test_the_sync_box_counts_as_matched_the_barcodes_every_placed_clock_holds(restarted):
    """Its identity fit counts as matched the barcodes session time holds,
    which are now every placed clock's (part 1's deferred finding counted
    the later process's before anything placed them): every barcode it
    decoded, and more than session time's own clock holds."""
    from wl_xpreproc.schema import timebase
    from wl_xpreproc.timebase.segments import read_syncbox_session, session_reference

    key, session_dir, _ = restarted
    fit = (timebase.SystemTimebase & key & {"system": "syncbox"}).fetch1()
    assert fit["n_barcodes_matched"] == len(session_reference(session_dir)) == fit["n_barcodes_decoded"]
    assert fit["n_barcodes_matched"] > len(read_syncbox_session(session_dir).reference())


def test_each_segment_of_the_box_is_recorded_with_its_role(restarted):
    """`timebase.SyncBoxSegment` (section 6): what each segment's header says,
    its barcodes as the box logged them, its process's late first frame
    among them, and its role. The barcode delay is null, unmeasured and
    uncorrected, until wl-sync writes it into the header (section 5). The
    later segment's clock is placed by the NI, and its row says so (design
    spec `2026-12-01-syncbox-bridges-design.md` section 5.5)."""
    from wl_xpreproc.schema import timebase

    key, _, _ = restarted
    rows = (timebase.SyncBoxSegment & key).to_dicts(order_by="segment_index")
    assert [(row["segment_index"], row["file_path"], row["n_barcodes"], row["first_barcode"], row["last_barcode"],
             row["role"]) for row in rows] == [
        (0, "seg-000.log", 9, 999_999, 1_000_007, "session_time"),
        (1, "seg-001.log", 6, 1_000_009, 1_000_014, "bridged_by_device")]
    assert {(row["boot_id"][:5], bool(row["clock_trusted"]), row["clock_reason"], row["barcode_delay_us"])
            for row in rows} == {("synth", True, "", None)}
    later = rows[1]
    assert (later["box_clock"], later["bridge_through"], later["bridge_pairs"]) == (1, "nidq", 5)
    assert later["bridge_residual_ms_max"] < 0.1


def test_the_report_names_a_session_whose_box_restarted(restarted, prefix):
    from wl_xpreproc.cli.report import build_report

    from tests.cli.test_report import _declared_count, _line_for, _section

    key, session_dir, _ = restarted
    section = _section(build_report(session_dir.parent, prefix=prefix), "Sync box restarts")
    line = _line_for(section, key["subject"])
    assert "`seg-001.log`" in line
    assert "placed on session time by the NI's barcodes over 5 pairs" in line
    assert "its downtime, 7.000 s to 8.998 s, filled from the NI with 0 code words" in line
    assert "wait for a bridge" not in line
    assert _declared_count(section) == len([row for row in section.splitlines() if row.startswith("- ")])


def test_the_tables_role_values_are_the_segments_roles(restarted, enum_values):
    from wl_xpreproc.schema import timebase
    from wl_xpreproc.timebase.segments import SEGMENT_ROLES

    assert enum_values(timebase.SyncBoxSegment.heading.attributes["role"].type) == set(SEGMENT_ROLES)


def _land_restarted(prefix, root, *, spikeglx_restart_at_s=None, drop_first_run=False, extra_segment=None):
    """A `ci` session whose box restarted at 7.5 s for 1.2 s, as `restarted`
    lands one, with SpikeGLX restarted too when `spikeglx_restart_at_s` is
    given (its second run then begins after the box resumed), its first run
    removed when `drop_first_run`, or a further sync box segment written by
    `extra_segment(syncbox_dir)`. Returns `(key, session_dir)`."""
    from wl_xpreproc.synth.recipe import RECIPES, RestartSpec, SyncBoxRestartSpec
    from wl_xpreproc.synth.session import generate_session

    from tests.schema.test_eye_populate import _land

    session = new_animal().session()
    update = {"subject": session.subject, "session_id": session.session_id,
              "syncbox_restart": SyncBoxRestartSpec(at_s=7.5, gap_s=1.2)}
    if spikeglx_restart_at_s is not None:
        update["spikeglx_restart"] = RestartSpec(at_s=spikeglx_restart_at_s, gap_s=0.5)
    recipe = RECIPES["ci"].model_copy(update=update)
    generate_session(root, recipe)
    session_dir = root / recipe.session_id
    if drop_first_run:
        for path in (session_dir / "spikeglx").glob(f"{recipe.session_id}[._]*"):
            if "_g1_" not in path.name:
                path.unlink()
    if extra_segment is not None:
        extra_segment(session_dir / "syncbox")
    return _land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems), session_dir


@pytest.fixture(scope="module")
def later_runs(dj_conn, prefix, tmp_path_factory):
    """Two sessions whose SpikeGLX run began after the box resumed (9.7 s):
    one with SpikeGLX's first run too, one with that later run alone; after
    one daemon pass, then deleted."""
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import pipeline

    daemon.activate_all(prefix=prefix)
    both = _land_restarted(prefix, tmp_path_factory.mktemp("both"), spikeglx_restart_at_s=9.2)
    alone = _land_restarted(prefix, tmp_path_factory.mktemp("alone"), spikeglx_restart_at_s=9.2,
                            drop_first_run=True)
    report = daemon.run_once(prefix=prefix)
    yield both, alone, report
    for key, _ in (both, alone):
        (pipeline.Session & key).delete(prompt=False)


def test_a_device_recording_begun_after_the_restart_is_placed(later_runs):
    """Design spec `2026-12-01-syncbox-bridges-design.md` section 5.7: the
    camera places the box's later clock, so the SpikeGLX run begun after the
    restart shares its barcodes and is placed; the NI's first run holds
    every word, and the session earns tier A."""
    from wl_xpreproc.schema import core, timebase

    (key, _), _, report = later_runs
    assert not len(core.RejectedSegment & key)
    assert (timebase.TimingProvenance & key).fetch1("tier") == "A"
    assert not [error for error in report["errors"] if key["subject"] in str(error)]


def test_a_device_whose_only_recording_began_after_the_restart_is_placed_and_the_session_tiered(later_runs):
    """The camera places the box's later clock, so the only SpikeGLX run,
    begun after the restart, is placed too. The NI's words begin at 9.7 s,
    so its record agrees with the box's below 0.999, and the session is
    tier D."""
    from wl_xpreproc.schema import core, timebase

    _, (key, _), report = later_runs
    assert not len(core.RejectedSegment & key)
    row = (timebase.TimingProvenance & key).fetch1()
    assert row["tier"] == "D" and row["event_code_agreement"] < 0.999
    assert not [error for error in report["errors"] if key["subject"] in str(error)]


def test_the_report_names_a_restart_whose_later_segment_logged_no_barcode(dj_conn, prefix, tmp_path):
    """A box that crash-looped for the rest of a session logged no barcode
    after its restart: the report still names it (spec section 6, "a line for
    every session whose box restarted"; part 1's final review, its 7)."""
    import datetime

    from wl_sync.log import SCHEMA_VERSION, CodeWord, SyncBoxLogHeader, write_log
    from wl_sync.pins import GPIO_MAP

    from wl_xpreproc import daemon
    from wl_xpreproc.cli.report import build_report
    from wl_xpreproc.schema import pipeline, timebase
    from wl_xpreproc.timebase.bridges import NO_DEVICE_NO_RIG

    from tests.cli.test_report import _line_for, _section

    def crashed(syncbox_dir):
        header = SyncBoxLogHeader(schema_version=SCHEMA_VERSION, session_id=syncbox_dir.parent.name, rig="rig0",
                                  boot_id="b1", written_at=datetime.datetime(2027, 3, 14, 9, tzinfo=datetime.UTC),
                                  gpio_map=GPIO_MAP, segment_index=2)
        write_log(syncbox_dir / "seg-002.log", header, [CodeWord(tick_us=300_000, word=0x8001)])

    daemon.activate_all(prefix=prefix)
    key, session_dir = _land_restarted(prefix, tmp_path, extra_segment=crashed)
    try:
        timebase.SyncBoxSegment.populate(key)
        assert (timebase.SyncBoxSegment & key & {"segment_index": 2}).fetch1("bridge_through") == NO_DEVICE_NO_RIG
        section = _section(build_report(session_dir.parent, prefix=prefix), "Sync box restarts")
        assert "`seg-001.log`" in _line_for(section, f"{key['subject']}` @ {key['session_datetime']:%Y-%m-%d %H:%M} — "
                                                      "the sync box restarted: `seg-001.log`")
        assert "logged no barcode" in _line_for(section, "`seg-002.log`")
    finally:
        (pipeline.Session & key).delete(prompt=False)


def test_the_report_says_why_a_segment_that_contradicts_its_clock_is_read_as_a_restart(dj_conn, prefix, tmp_path):
    """Design spec `2026-11-04-syncbox-header-design.md` section 4: a segment
    naming the process of an earlier one whose first tick comes before that
    one's last is read as after a restart, and the report says why."""
    import datetime

    from wl_sync.log import SCHEMA_VERSION, BarcodeEmitted, SyncBoxLogHeader, write_log
    from wl_sync.pins import GPIO_MAP

    from wl_xpreproc import daemon
    from wl_xpreproc.cli.report import build_report
    from wl_xpreproc.schema import pipeline, timebase
    from wl_xpreproc.synth.recipe import RECIPES
    from wl_xpreproc.synth.syncbox import process_uuid
    from wl_xpreproc.timebase.bridges import NO_DEVICE_NO_RIG

    from tests.cli.test_report import _line_for, _section

    def contradicting(syncbox_dir):
        header = SyncBoxLogHeader(schema_version=SCHEMA_VERSION, session_id=syncbox_dir.parent.name, rig="rig0",
                                  boot_id="b1", written_at=datetime.datetime(2027, 3, 14, 9, tzinfo=datetime.UTC),
                                  gpio_map=GPIO_MAP, segment_index=2, process_uuid=process_uuid(RECIPES["ci"], 0))
        write_log(syncbox_dir / "seg-002.log", header, [BarcodeEmitted(tick_us=500_000, value=1_000_020),
                                                        BarcodeEmitted(tick_us=1_500_000, value=1_000_021)])

    daemon.activate_all(prefix=prefix)
    key, session_dir = _land_restarted(prefix, tmp_path, extra_segment=contradicting)
    try:
        timebase.SyncBoxSegment.populate(key)
        assert (timebase.SyncBoxSegment & key & {"segment_index": 2}).fetch1("role", "follows", "bridge_through") == (
            "after_restart_unbridged", "contradiction: its first tick is before the last of the segment it follows",
            NO_DEVICE_NO_RIG)
        line = _line_for(_section(build_report(session_dir.parent, prefix=prefix), "Sync box restarts"),
                         "`seg-002.log`")
        assert ("the sync box's `seg-002.log` names the process of an earlier segment, but its first tick is "
                "before the last of the segment it follows, so it is read as after a restart: resumed at barcode "
                "1000020") in line
    finally:
        (pipeline.Session & key).delete(prompt=False)
