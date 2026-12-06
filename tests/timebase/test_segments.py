"""Spec section 4.1's alignment table, and what populate writes.

The table's bounds are consequences of the DECODER requiring a preceding idle
of >=400 ms to identify a lead pulse — not of frame geometry. That correction is
recorded in the parent spec because the original numbers were right about the
format and wrong about the thing that would read it.
"""

import pytest

from wl_xpreproc.timebase.segments import classify_segment


@pytest.mark.parametrize(
    "duration_s, n_barcodes, expected",
    [
        (3.5, 2, "alignable"),  # >=3.0s: two barcodes, local rate verification
        (2.5, 1, "alignable"),  # >=2.0s: one barcode, rate inherited
        (1.5, 0, "too_short"),  # <2.0s: may contain zero
        (5.0, 0, "no_barcode"),  # long enough, but decoded nothing
    ],
)
def test_segment_classification_follows_the_alignment_table(
    duration_s, n_barcodes, expected
):
    """`no_barcode` is distinct from `too_short`: a long file that decoded
    nothing is a different fault (wrong line, wrong bit, dead cable) from a
    file that was never long enough, and collapsing them loses the diagnosis.
    """
    assert classify_segment(duration_s, n_barcodes) == expected


def test_a_short_file_that_did_decode_a_barcode_is_alignable():
    """Section 4.1's durations are GUARANTEES, not requirements: below 2.0 s a
    file *may* contain zero barcodes, not *does*. One that happens to carry one
    can be positioned, and rejecting it for being short would discard a segment
    that is in fact alignable — which is the same error in the opposite
    direction from aligning one that cannot be."""
    assert classify_segment(1.5, 1) == "alignable"


def test_the_bounds_are_derived_from_the_barcode_interval_not_written_down():
    """Parent spec section 4.1's own derivation: a 1 Hz barcode guarantees one
    complete frame in any 1.0 s window, and the decoder's required preceding
    idle means the window must ALSO contain the end of the previous frame —
    which "adds one inter-frame interval to every bound". So 2.0 s is two
    intervals, and the two-barcode bound is three.

    Derived from `INTERVAL_US` rather than written down, so a change to
    wl-sync's barcode cadence fails a test here instead of silently
    invalidating the table. These numbers were already wrong once, and the
    correction is recorded in the parent spec: they were right about the format
    and wrong about the thing that would read it.

    The literals appear only as the values the derivation must currently
    produce, exactly as `min_sample_rate_hz`'s 400.0 does.
    """
    from wl_sync.barcode import IDLE_MIN_US, INTERVAL_US

    from wl_xpreproc.timebase.segments import (
        MIN_ALIGNABLE_DURATION_S,
        MIN_LOCAL_RATE_DURATION_S,
    )

    interval_s = INTERVAL_US / 1_000_000.0
    assert MIN_ALIGNABLE_DURATION_S == pytest.approx(2 * interval_s)
    assert MIN_LOCAL_RATE_DURATION_S == pytest.approx(3 * interval_s)
    assert MIN_ALIGNABLE_DURATION_S == pytest.approx(2.0)
    assert MIN_LOCAL_RATE_DURATION_S == pytest.approx(3.0)

    # The idle is why the extra interval is there at all. If it ever exceeds an
    # interval, one extra interval stops being enough and the whole table needs
    # re-deriving rather than this constant nudging.
    assert IDLE_MIN_US < INTERVAL_US


from wl_sync.barcode import FRAME_US, Barcode

from wl_xpreproc.timebase.extract import barcode_clear_of_gaps


def test_a_word_overlapping_a_gap_is_not_clear():
    """The word under test starts 1000 us before the gap opens, so the gap
    falls inside its 200 ms extent."""
    word = Barcode(value=7, start_us=0)

    assert not barcode_clear_of_gaps(word, ((1_000, 3_000),))


def test_a_word_wholly_before_or_after_a_gap_is_clear():
    early = Barcode(value=7, start_us=0)
    late = Barcode(value=8, start_us=1_000_000)

    assert barcode_clear_of_gaps(early, ((500_000, 600_000),))
    assert barcode_clear_of_gaps(late, ((500_000, 600_000),))


def test_the_boundaries_are_half_open_at_both_ends():
    """A word ending exactly where a gap opens, or opening exactly where one
    closes, is KEPT. Both cases are sound: the sample at each gap boundary is
    a known one, so no bit of that word was reconstructed.

    Pinned because `<` and `<=` are both defensible-looking here and they
    disagree on precisely these two words."""
    ends_at_gap_start = Barcode(value=1, start_us=0)
    starts_at_gap_end = Barcode(value=2, start_us=300_000)

    assert barcode_clear_of_gaps(ends_at_gap_start, ((FRAME_US, 300_000),))
    assert barcode_clear_of_gaps(starts_at_gap_end, ((200_001, 300_000),))


def test_a_word_is_dropped_for_any_one_of_several_gaps():
    word = Barcode(value=7, start_us=0)

    assert not barcode_clear_of_gaps(word, ((900_000, 910_000), (1_000, 3_000)))


def test_a_stream_with_no_gaps_clears_every_word():
    assert barcode_clear_of_gaps(Barcode(value=7, start_us=0), ())


def test_a_scan_records_what_the_gaps_cost_it(tmp_path):
    """The counts are evidence and are carried, not discarded. A gap that cost
    nothing and a gap that cost three barcodes are different facts about a
    session, and `Segment` stores both (Task 4)."""
    from wl_xpreproc.timebase.segments import RecordingScan
    from wl_xpreproc.timebase.extract import BitStream

    stream = BitStream(
        edges=(), fs_hz=500.0, n_samples=200,
        gaps=((10_000, 14_000),), n_frames_missing=2,
    )
    scan = RecordingScan(
        path=tmp_path / "x.txt", stream=stream, barcodes=(), n_barcodes_dropped=3
    )

    assert (scan.n_frame_gaps, scan.n_frames_missing, scan.n_barcodes_dropped) == (1, 2, 3)


def test_the_gap_reason_is_in_the_documented_vocabulary():
    """`REJECTION_REASONS` states every value `RejectedSegment.reason` can
    hold. Nothing reads it today, which is exactly how it would rot: a reason
    written to the table but missing from the set is a silent lie in the one
    document a reader would trust."""
    from wl_xpreproc.timebase import segments

    assert segments.GAP_CORRUPTED in segments.REJECTION_REASONS


# --- Populate. These need a real MySQL, and a real generated session. ---

import datetime  # noqa: E402
from pathlib import Path  # noqa: E402


@pytest.fixture(scope="module")
def populated(dj_conn, prefix, tmp_path_factory):
    """A landed `drift` session, with both populates run.

    Module-scoped: generating the session and populating it is the expensive
    part, and every test below reads the same result rather than re-deriving
    it. Each test that asserts about WRITES takes its own snapshot instead.
    """
    from wl_xpreproc.schema import core, ingest, pipeline, timebase
    from wl_xpreproc.synth.recipe import RECIPES
    from wl_xpreproc.synth.session import generate_session

    timebase.activate(prefix=prefix)
    ingest.activate(prefix=prefix)

    root = tmp_path_factory.mktemp("populate")
    recipe = RECIPES["drift"]
    generate_session(root, recipe)
    session_dir = root / recipe.session_id

    pipeline.lab.Lab.insert1(
        {"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
        skip_duplicates=True,
    )
    pipeline.subject.Subject.insert1(
        {
            "subject": recipe.subject,
            "sex": "M",
            "subject_birth_date": datetime.date(2020, 1, 1),
            "subject_description": "",
        },
        skip_duplicates=True,
    )
    session_key = {
        "subject": recipe.subject,
        "session_datetime": datetime.datetime(2027, 3, 16, 9, 0),
    }
    pipeline.Session.insert1(session_key, skip_duplicates=True)
    ingest.Ingestion.insert1(
        {
            **session_key,
            "ingested_at": datetime.datetime(2027, 3, 16, 19, 0),
            "session_dir": str(session_dir),
            "integrity": "verified",
            "topology": {system: "present" for system in recipe.systems},
            "manifest_hash": "blake3:test",
        },
        skip_duplicates=True,
    )
    core.AcquisitionSystem.insert(
        [{**session_key, "system": system} for system in recipe.systems],
        skip_duplicates=True,
    )

    timebase.SystemTimebase.populate()
    core.Segment.populate()
    return session_key, recipe, session_dir


def test_every_present_system_gets_a_timebase(populated):
    """One row per system that recorded. A missing row reads as "this system
    was never aligned", so the set equality is the assertion — not a count."""
    from wl_xpreproc.schema import timebase

    session_key, recipe, _dir = populated

    rows = (timebase.SystemTimebase & session_key).to_dicts()

    assert {row["system"] for row in rows} == set(recipe.systems)


def test_each_systems_stored_drift_is_the_drift_that_was_planted(populated):
    """The populate's own end-to-end check, through the database rather than
    in memory. It is what proves `make()` reads the right files and fits the
    right reference, rather than merely that `fit_rate` works."""
    from wl_xpreproc.schema import timebase

    session_key, recipe, _dir = populated
    planted = dict(recipe.system_drift_ppm)

    for row in (timebase.SystemTimebase & session_key).to_dicts():
        if row["system"] == "syncbox":
            # Session time IS its timeline, so its fit against itself is
            # exactly identity — the truth, not a placeholder.
            assert row["drift_ppm"] == 0.0
            assert row["fitted_rate_hz"] == row["nominal_rate_hz"]
            continue
        tolerance_ppm = 2.0 * (1.0 / row["nominal_rate_hz"]) / 14.0 * 1e6
        assert row["drift_ppm"] == pytest.approx(
            planted[row["system"]], abs=tolerance_ppm
        ), f"{row['system']}: stored {row['drift_ppm']:.2f} ppm"


def test_a_segment_records_the_native_indices_that_reverse_its_transform(populated):
    """Spec 4.5: fit parameters, residuals and native stream timestamps are
    retained so every transform is reversible and auditable.

    The check is against the SYNC BOX'S LOG, not against the row itself.
    `first_sample` is the native sample index of the segment's first barcode,
    so applying the stored rate and the stored offset to it must land on that
    barcode's session time as the sync box recorded it. A row that merely
    agreed with its own arithmetic would pass any self-referential check while
    being anchored to the wrong instant.
    """
    from wl_xpreproc.schema import core, timebase
    from wl_xpreproc.timebase.segments import scan_system, session_reference

    session_key, _recipe, session_dir = populated
    reference = session_reference(session_dir)
    first_barcodes: dict[str, dict[str, int]] = {}

    rows = (core.Segment & session_key).to_dicts()
    assert rows, "no segments were populated at all"

    for row in rows:
        fit = (timebase.SystemTimebase & {**session_key, "system": row["system"]}).fetch1()
        scale = fit["fitted_rate_hz"] / fit["nominal_rate_hz"]
        native_s = row["first_sample"] / fit["nominal_rate_hz"]
        recovered_s = native_s / scale + row["offset_s"]

        system_dir = session_dir / row["system"]
        if row["system"] not in first_barcodes:
            first_barcodes[row["system"]] = {
                (str(scan.path.relative_to(system_dir)) if scan.path != system_dir else "."): scan.barcodes[0].value
                for scan in scan_system(row["system"], system_dir) if scan.barcodes}
        expected_s = reference[first_barcodes[row["system"]][row["segment_id"]]]
        # One camera sample period at 500 Hz, the coarsest system here.
        assert recovered_s == pytest.approx(expected_s, abs=2.5e-3), (
            f"{row['system']}: {row['segment_id']} recovered at "
            f"{recovered_s:.4f} s, sync box says {expected_s:.4f} s"
        )


def test_a_file_with_no_barcodes_cannot_be_inserted_into_segment(populated):
    """A file yielding zero barcodes is refused (`RejectedSegment`), never
    placed: a Segment's extent is in session time, and a file the sync box
    cannot place has none. An implementation that wants to invent a
    placeholder has found the rule, not a limitation."""
    from wl_xpreproc.schema import core

    session_key, _recipe, _dir = populated

    assert "segment_id" in core.Segment.primary_key
    for row in (core.Segment & session_key).to_dicts():
        assert row["n_barcodes"] >= 1


def test_an_unalignable_file_lands_in_rejected_segment_with_its_reason(
    dj_conn, prefix, tmp_path
):
    """Recorded rather than dropped, so "why is this session short" has an
    answer — 1c-1's own table comment states the point.

    The unalignable file is made by TRUNCATING a real recording to under the
    2.0 s bound, rather than by writing an empty file: a truncated transfer is
    the failure this actually models, and an empty file would not exercise the
    duration rule at all.
    """
    from wl_xpreproc.schema import core, ingest, pipeline, timebase
    from wl_xpreproc.synth.recipe import RECIPES
    from wl_xpreproc.synth.session import generate_session
    from wl_xpreproc.timebase.extract import find_recordings

    timebase.activate(prefix=prefix)
    ingest.activate(prefix=prefix)

    recipe = RECIPES["ci"]
    generate_session(tmp_path, recipe)
    session_dir = tmp_path / recipe.session_id

    # One second of a 500 Hz camera sidecar's digital line: under the 2.0 s
    # bound, so unalignable however many barcodes it might have held.
    import yaml

    sidecar_path = find_recordings("bcam", session_dir / "bcam")[0]
    payload = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
    keep = 500
    payload["frame_count"] = keep
    payload["digital_line"] = [0] * keep
    payload["video_files"][0]["last_frame_index"] = keep - 1
    sidecar_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    pipeline.lab.Lab.insert1(
        {"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
        skip_duplicates=True,
    )
    pipeline.subject.Subject.insert1(
        {
            "subject": recipe.subject,
            "sex": "M",
            "subject_birth_date": datetime.date(2020, 1, 1),
            "subject_description": "",
        },
        skip_duplicates=True,
    )
    session_key = {
        "subject": recipe.subject,
        "session_datetime": datetime.datetime(2027, 3, 17, 9, 0),
    }
    pipeline.Session.insert1(session_key, skip_duplicates=True)
    ingest.Ingestion.insert1(
        {
            **session_key,
            "ingested_at": datetime.datetime(2027, 3, 17, 19, 0),
            "session_dir": str(session_dir),
            "integrity": "verified",
            "topology": {system: "present" for system in recipe.systems},
            "manifest_hash": "blake3:test",
        },
        skip_duplicates=True,
    )
    core.AcquisitionSystem.insert(
        [{**session_key, "system": system} for system in recipe.systems],
        skip_duplicates=True,
    )

    timebase.SystemTimebase.populate()
    core.Segment.populate()

    rejected = (core.RejectedSegment & {**session_key, "system": "bcam"}).to_dicts()
    assert len(rejected) == 1, f"expected one rejection, got {rejected}"
    assert rejected[0]["reason"] == "too_short"
    assert rejected[0]["file_path"] == sidecar_path.name
    # And it is NOT also a segment: the two are exclusive by construction.
    assert not (core.Segment & {**session_key, "system": "bcam"})


def test_an_unknown_reason_raises_rather_than_being_written(
    dj_conn, prefix, tmp_path, monkeypatch
):
    """`REJECTION_REASONS` is documentation nothing enforced -- exactly the
    rot the constant exists to prevent. `Segment.make` now guards the one
    place that writes `RejectedSegment.reason`: forcing `classify_segment`
    to hand back a verdict outside the set must raise there, before the row
    reaches the table, rather than silently writing a reason the vocabulary
    does not document.

    `classify_segment` is broken by monkeypatch rather than by handing
    `Segment.make` a hand-built bad row, so the guard is exercised exactly
    where production would reach it -- through `populate()`, not by calling
    `make()` directly (this file's own `test_segment_populate.py` gives the
    reason: a permanently empty `key_source` would pass while proving
    nothing).
    """
    from wl_xpreproc.schema import core, ingest, pipeline, timebase
    from wl_xpreproc.synth.recipe import RECIPES
    from wl_xpreproc.synth.session import generate_session
    from wl_xpreproc.timebase import segments

    timebase.activate(prefix=prefix)
    ingest.activate(prefix=prefix)

    recipe = RECIPES["ci"]
    generate_session(tmp_path, recipe)
    session_dir = tmp_path / recipe.session_id

    pipeline.lab.Lab.insert1(
        {"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
        skip_duplicates=True,
    )
    pipeline.subject.Subject.insert1(
        {
            "subject": recipe.subject,
            "sex": "M",
            "subject_birth_date": datetime.date(2020, 1, 1),
            "subject_description": "",
        },
        skip_duplicates=True,
    )
    session_key = {
        "subject": recipe.subject,
        # 3/28: every synth recipe shares subject "pico" (`RECIPES["ci"]`
        # included), so `session_datetime` is this key's only free
        # coordinate -- checked against every literal `datetime.datetime
        # (2027, ...)` elsewhere under tests/ before picking it. 3/20
        # collided with `test_timebase.py::provenance_session`'s own
        # hardcoded date and cost fix round 1's first attempt two failures
        # there: `skip_duplicates=True` on `Ingestion.insert1` let this
        # test's 3-system `session_dir` win silently, so a LATER, unrelated
        # `Segment.populate()` for the 5-system `drift` recipe read this
        # test's directory instead of its own.
        "session_datetime": datetime.datetime(2027, 3, 28, 9, 0),
    }
    pipeline.Session.insert1(session_key, skip_duplicates=True)
    ingest.Ingestion.insert1(
        {
            **session_key,
            "ingested_at": datetime.datetime(2027, 3, 28, 19, 0),
            "session_dir": str(session_dir),
            "integrity": "verified",
            "topology": {system: "present" for system in recipe.systems},
            "manifest_hash": "blake3:test",
        },
        skip_duplicates=True,
    )
    core.AcquisitionSystem.insert(
        [{**session_key, "system": system} for system in recipe.systems],
        skip_duplicates=True,
    )

    # Fit for real first, with the real `classify_segment`: the guard under
    # test sits downstream of this, in `Segment.make`, and an unfitted
    # system would be rejected as `UNFITTED_SYSTEM` before ever asking
    # `classify_segment` for a per-file verdict.
    timebase.SystemTimebase.populate()

    # The one thing the guard exists to catch: a verdict outside
    # `REJECTION_REASONS`. Every file in every system now gets this verdict,
    # so `Segment.make` rejects all of them under a name the set does not
    # hold.
    monkeypatch.setattr(
        segments,
        "classify_segment",
        lambda duration_s, n_barcodes: "not_a_real_reason",
    )

    with pytest.raises(ValueError, match="not_a_real_reason"):
        core.Segment.populate(session_key, suppress_errors=False)

    # Raised, not filtered: nothing from this session reached either table.
    # A partial write here would mean the guard fired too late to matter.
    assert not (core.RejectedSegment & session_key)
    assert not (core.Segment & session_key)


def test_populate_writes_only_the_tables_this_phase_owns(
    populated, dj_conn, prefix, table_snapshot, deep_equal
):
    """Proven by row snapshot, NOT by `in_transaction` — which is not a
    read-only check, since DataJoint's insert() calls connection.query()
    directly and never touches the transaction machinery. This project has been
    misled by that assumption five times.

    The plan named "timebase and segment rows"; `RejectedSegment` is the third,
    because `Segment.make()` writes the negative half of its own scan. That is
    a deliberate cross-table write and is exactly the kind of thing this
    snapshot exists to catch, so it is named here rather than left implicit.
    """
    from wl_xpreproc.schema import core, coverage, ingest, pipeline, timebase

    coverage.activate(prefix=prefix)

    written = {core.Segment, core.RejectedSegment, timebase.SystemTimebase}
    others = [
        core.Montage,
        core.RunAssertion,
        core.AcquisitionSystem,
        coverage.RunCoverage,
        coverage.TrialCoverage,
        ingest.Ingestion,
        ingest.Quarantine,
        pipeline.Session,
    ]
    assert not (written & set(others))

    before = {table.table_name: table_snapshot(table) for table in others}
    timebase.SystemTimebase.populate()
    core.Segment.populate()
    after = {table.table_name: table_snapshot(table) for table in others}

    for name in before:
        assert deep_equal(before[name], after[name]), f"populate wrote to {name}"


def test_a_system_with_one_barcode_rejects_its_files_by_name(dj_conn, prefix, tmp_path):
    """Design spec section 10 names "a system with zero decodable barcodes" as
    a failure path to exercise. The nastier neighbour is ONE: the file itself
    is alignable — it decoded a barcode and could be positioned — but the
    system has no rate to hold fixed, because one point is a position and not a
    slope.

    So the reason is `unfitted_system`, not `no_barcode`: the one file that did
    carry a barcode must not be described as having none, or the diagnosis
    points at a dead cable instead of a nearly-dead one.

    This is also what proves `Segment` keys off `AcquisitionSystem` rather than
    off `SystemTimebase`. Keyed off the fit, a system with no fit would produce
    no rows at all — and the record of why would be the one thing missing.
    """
    import yaml

    from wl_xpreproc.schema import core, ingest, pipeline, timebase
    from wl_xpreproc.synth.peripherals import BCAM_PRE_ROLL_S, CAMERA_FPS
    from wl_xpreproc.synth.recipe import RECIPES
    from wl_xpreproc.synth.session import generate_session
    from wl_xpreproc.timebase.extract import find_recordings
    from wl_xpreproc.timebase.segments import MIN_ALIGNABLE_DURATION_S

    timebase.activate(prefix=prefix)
    ingest.activate(prefix=prefix)

    recipe = RECIPES["ci"]
    generate_session(tmp_path, recipe)
    session_dir = tmp_path / recipe.session_id

    # Silence the line after the first barcode, leaving the file its full
    # length so the DURATION rule cannot be what rejects it.
    #
    # The cut is the pre-roll plus `MIN_ALIGNABLE_DURATION_S` — the window
    # section 4.1 guarantees exactly one barcode in — used for precisely what
    # it means. It has to be that long: measured, silencing at 1.3 s leaves the
    # frame complete at 1.05 s and still decodes NOTHING, because the decoder
    # needs a trailing interval as well as the leading idle. That symmetry is
    # the same fact the parent spec records as adding one inter-frame interval
    # to every bound, seen from the other end.
    sidecar_path = find_recordings("bcam", session_dir / "bcam")[0]
    payload = yaml.safe_load(sidecar_path.read_text(encoding="utf-8"))
    silence_from = int((BCAM_PRE_ROLL_S + MIN_ALIGNABLE_DURATION_S) * CAMERA_FPS)
    payload["digital_line"] = payload["digital_line"][:silence_from] + [0] * (
        len(payload["digital_line"]) - silence_from
    )
    sidecar_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    pipeline.lab.Lab.insert1(
        {"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
        skip_duplicates=True,
    )
    pipeline.subject.Subject.insert1(
        {
            "subject": recipe.subject,
            "sex": "M",
            "subject_birth_date": datetime.date(2020, 1, 1),
            "subject_description": "",
        },
        skip_duplicates=True,
    )
    session_key = {
        "subject": recipe.subject,
        "session_datetime": datetime.datetime(2027, 3, 18, 9, 0),
    }
    pipeline.Session.insert1(session_key, skip_duplicates=True)
    ingest.Ingestion.insert1(
        {
            **session_key,
            "ingested_at": datetime.datetime(2027, 3, 18, 19, 0),
            "session_dir": str(session_dir),
            "integrity": "verified",
            "topology": {system: "present" for system in recipe.systems},
            "manifest_hash": "blake3:test",
        },
        skip_duplicates=True,
    )
    core.AcquisitionSystem.insert(
        [{**session_key, "system": system} for system in recipe.systems],
        skip_duplicates=True,
    )

    timebase.SystemTimebase.populate()
    core.Segment.populate()

    # The premise: exactly one barcode survived, so there is no fit.
    from wl_xpreproc.timebase import segments as segments_module

    scans = segments_module.scan_system("bcam", session_dir / "bcam")
    assert sum(len(scan.barcodes) for scan in scans) == 1, "the fixture did not bite"
    # A row exists — recording that the fit was ATTEMPTED and failed. An absent
    # row cannot distinguish that from "not reached yet", and DataJoint would
    # re-attempt the key on every pass forever.
    fit = (timebase.SystemTimebase & {**session_key, "system": "bcam"}).fetch1()
    assert fit["fit_status"] == "unfittable"
    assert fit["drift_ppm"] is None, "a zero drift is what a flawless fit looks like"
    assert fit["n_barcodes_decoded"] == 1

    rejected = (core.RejectedSegment & {**session_key, "system": "bcam"}).to_dicts()
    assert [row["reason"] for row in rejected] == ["unfitted_system"]
    assert not (core.Segment & {**session_key, "system": "bcam"})

    # The other systems are unaffected: one bad line is not a bad session.
    assert timebase.SystemTimebase & {**session_key, "system": "spikeglx"}
    assert core.Segment & {**session_key, "system": "spikeglx"}


def test_outside_is_decided_by_range_not_by_membership():
    """Ruling R14: a file sharing no barcode with the NI's reference is
    outside its span only where every value lies before its first value or
    after its last. One between them is a hole or a misdecode, and fails as
    `no_shared_barcode`, as every such file does under the sync box."""
    from wl_xpreproc.timebase.segments import NO_SHARED_BARCODE, OUTSIDE_COVERED_SPAN, unshared_reason

    reference = {100: 0.0, 101: 1.0, 102: 2.0, 107: 7.0, 108: 8.0}
    assert unshared_reason([97, 98, 99], reference, on_the_ni=True) == OUTSIDE_COVERED_SPAN
    assert unshared_reason([109, 110], reference, on_the_ni=True) == OUTSIDE_COVERED_SPAN
    assert unshared_reason([99, 109], reference, on_the_ni=True) == OUTSIDE_COVERED_SPAN
    assert unshared_reason([103, 104], reference, on_the_ni=True) == NO_SHARED_BARCODE
    assert unshared_reason([99, 104], reference, on_the_ni=True) == NO_SHARED_BARCODE
    assert unshared_reason([97, 98], reference, on_the_ni=False) == NO_SHARED_BARCODE
    assert unshared_reason([97], {}, on_the_ni=True) == NO_SHARED_BARCODE


def test_two_files_differing_only_in_case_are_named():
    """The older minors' b14: `segment_id` is a varchar under MySQL's default,
    case-insensitive collation, and DataJoint's definitions cannot declare a
    binary one; so two files of one system whose paths differ only in case
    would collide on insert. They are found here, and refused by name."""
    from wl_xpreproc.timebase.segments import case_collisions

    assert case_collisions(["a/run.bin", "b/run.bin"]) == []
    assert case_collisions(["a/Run.bin", "a/run.bin", "b/x.bin"]) == [("a/Run.bin", "a/run.bin")]
