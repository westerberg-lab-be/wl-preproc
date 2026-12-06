"""What the bridges did, as the tables store it (design spec
`2026-12-01-syncbox-bridges-design.md` section 5.5): each later sync box
clock's bridge on its segments' rows, each filled downtime in
`timebase.SyncBoxSegment.Fill`, and on `core.Segment` the box clock a
recording's barcodes fall on. A session with one clock writes none of it."""

from __future__ import annotations

import dataclasses

import pytest

from tests.identities import new_animal

#: The columns this part adds to `timebase.SyncBoxSegment`.
BRIDGE_COLUMNS = ("box_clock", "bridge_through", "bridge_offset_s", "bridge_pairs", "bridge_residual_ms_rms",
                  "bridge_residual_ms_max")


@pytest.fixture(scope="module")
def landed(dj_conn, prefix, tmp_path_factory):
    """Three `ci` sessions, landed as `test_syncbox_restart.py::restarted`
    lands one, after one daemon pass, then deleted: `restart`, the box down
    from 7.5 s for 1.2 s; `alone`, that restart with SpikeGLX's only run
    begun after it, at 9.7 s; and `plain`, with no restart."""
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import pipeline
    from wl_xpreproc.synth.recipe import RECIPES
    from wl_xpreproc.synth.session import generate_session

    from tests.schema.test_eye_populate import _land
    from tests.schema.test_syncbox_restart import _land_restarted

    daemon.activate_all(prefix=prefix)
    restart = _land_restarted(prefix, tmp_path_factory.mktemp("restart"))
    alone = _land_restarted(prefix, tmp_path_factory.mktemp("alone"), spikeglx_restart_at_s=9.2,
                            drop_first_run=True)
    root = tmp_path_factory.mktemp("plain")
    session = new_animal().session()
    recipe = RECIPES["ci"].model_copy(update={"subject": session.subject, "session_id": session.session_id})
    generate_session(root, recipe)
    plain = (_land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems),
             root / recipe.session_id)
    report = daemon.run_once(prefix=prefix)
    yield {"restart": restart, "alone": alone, "plain": plain}, report
    for key, _ in (restart, alone, plain):
        (pipeline.Session & key).delete(prompt=False)


def test_a_filled_downtime_is_recorded_at_the_clock_after_it(landed):
    """Section 5.6: the NI recorded through the downtime, from session time's
    last record at 7.0 s to the later clock's first at 8.998 s, and held no
    word inside it, so the fill is recorded with no word, on the later
    clock's first segment, and the downtime is no loss."""
    from wl_xpreproc.schema import timebase

    sessions, _ = landed
    key, _ = sessions["restart"]
    (fill,) = (timebase.SyncBoxSegment.Fill & key).to_dicts()
    assert (fill["segment_index"], fill["n_words"], fill["source"]) == (1, 0, "nidq")
    assert (fill["start_s"], fill["stop_s"]) == pytest.approx((7.0, 8.998), abs=1e-3)
    assert not len(timebase.SyncBoxSegment.Loss & key & {"cause": "restart"})


def test_a_recording_placed_through_a_bridged_clock_names_it(landed):
    """Ruling R19: SpikeGLX's only run began after the restart, so every
    barcode placing it is the later clock's, and its row names that clock;
    the box's first segment is session time's own, and names none."""
    from wl_xpreproc.schema import core

    sessions, _ = landed
    key, _ = sessions["alone"]
    spikeglx = {row["segment_id"]: row["box_clock"] for row in (core.Segment & key & {"system": "spikeglx"}).to_dicts()}
    assert spikeglx and all("_g1_" in segment_id for segment_id in spikeglx)
    assert set(spikeglx.values()) == {1}
    box = {row["segment_id"]: row["box_clock"] for row in (core.Segment & key & {"system": "syncbox"}).to_dicts()}
    assert box["seg-000.log"] is None
    assert box["seg-001.log"] == 1


def test_a_session_with_no_restart_writes_nothing_new(landed):
    """Spec section 4: a session with one clock changes in nothing."""
    from wl_xpreproc.schema import core, timebase

    sessions, _ = landed
    key, _ = sessions["plain"]
    rows = (timebase.SyncBoxSegment & key).to_dicts()
    assert rows
    assert {column: {row[column] for row in rows} for column in BRIDGE_COLUMNS} == {
        column: {None} for column in BRIDGE_COLUMNS}
    assert {row["box_clock"] for row in (core.Segment & key).to_dicts()} == {None}
    assert not len(timebase.SyncBoxSegment.Fill & key)
    assert {row["why"] for row in (timebase.SyncBoxSegment.Loss & key).to_dicts()} <= {None}


def test_a_clock_past_255_is_recorded_without_a_number(tmp_path):
    """Ruling R21: a clock above `MAX_CLOCK` is not placed, and its number
    would overflow `box_clock`, so its segments' rows hold none, and say
    why no bridge placed it. Built from a session whose later clock is
    renumbered 256, through the make's row builder: no database."""
    from wl_xpreproc.schema.timebase import _bridge_rows, _segment_rows
    from wl_xpreproc.synth.recipe import CI_RECIPE, SyncBoxRestartSpec
    from wl_xpreproc.synth.session import generate_session
    from wl_xpreproc.timebase.bridges import BRIDGE_NONE, TOO_MANY_CLOCKS, Placement
    from wl_xpreproc.timebase.segments import SEGMENT_AFTER_RESTART, read_syncbox_session

    recipe = CI_RECIPE.model_copy(update={"syncbox_restart": SyncBoxRestartSpec(at_s=7.5, gap_s=1.2)})
    generate_session(tmp_path, recipe)
    session_dir = tmp_path / recipe.session_id
    session = read_syncbox_session(session_dir)
    assert session.clocks == (0, 1)
    stub = dataclasses.replace(session, clocks=(0, 256), placements=(
        Placement(clock=256, bridge=BRIDGE_NONE, through=TOO_MANY_CLOCKS, offset_s=None, n_pairs=0,
                  residual_ms_rms=None, residual_ms_max=None),))
    key = {"subject": "s", "session_datetime": "2027-03-14 09:00:00"}
    rows, losses, fills = _segment_rows(key, session_dir, stub)
    assert [row["role"] for row in rows] == ["session_time", SEGMENT_AFTER_RESTART]
    assert {column: rows[1][column] for column in BRIDGE_COLUMNS} == {
        "box_clock": None, "bridge_through": TOO_MANY_CLOCKS, "bridge_offset_s": None, "bridge_pairs": None,
        "bridge_residual_ms_rms": None, "bridge_residual_ms_max": None}
    assert {column: rows[0][column] for column in BRIDGE_COLUMNS} == dict.fromkeys(BRIDGE_COLUMNS)
    assert (losses, fills) == ([], [])
    # `TimingProvenance.Bridge` is keyed by `box_clock`, so it holds no row
    # for a clock above 255.
    assert _bridge_rows(key, stub) == []
