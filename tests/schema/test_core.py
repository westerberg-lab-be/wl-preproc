# tests/schema/test_core.py
import datetime

import pytest

from wl_xpreproc.contracts.paths import SYSTEMS


@pytest.fixture(scope="module")
def core(dj_conn, prefix):
    from wl_xpreproc.schema import core, pipeline

    pipeline.activate(prefix=prefix)
    core.activate(prefix=prefix)
    return core


@pytest.fixture(scope="module")
def a_session(core):
    from wl_xpreproc.schema import pipeline

    pipeline.lab.Lab.insert1(
        {"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
        skip_duplicates=True,
    )
    pipeline.subject.Subject.insert1(
        {
            "subject": "pico",
            "sex": "M",
            "subject_birth_date": datetime.date(2020, 1, 1),
            "subject_description": "",
        },
        skip_duplicates=True,
    )
    key = {"subject": "pico", "session_datetime": datetime.datetime(2027, 3, 14, 9, 0)}
    pipeline.Session.insert1(key, skip_duplicates=True)
    return key


def test_every_table_declares_and_documents_its_key(core):
    for table in (
        core.Montage,
        core.AcquisitionSystem,
        core.Segment,
        core.RejectedSegment,
        core.RunAssertion,
    ):
        assert table.primary_key, table.__name__
        assert table.definition.strip().startswith("#"), (
            f"{table.__name__} has no in-schema comment; section 10 requires keys "
            "to be documented where they are declared"
        )


def test_montage_is_keyed_under_session(core):
    assert set(core.Montage.primary_key) == {"subject", "session_datetime", "montage_id"}


def test_segment_is_keyed_on_system_and_path(core):
    assert set(core.Segment.primary_key) == {
        "subject",
        "session_datetime",
        "system",
        "segment_id",
    }


def _segment_row(a_session, **overrides):
    """A complete Segment row.

    Every attribute is named because Segment became `dj.Computed` in 1c-4 and
    gained the five that make the transform reversible (spec 4.5). A helper
    rather than a literal per test: two copies of this dict would let one grow
    an attribute the other lacks, and the failure is an insert error in an
    unrelated test -- exactly what happened here when Task 4 gave the table
    three more required columns (`n_frame_gaps`, `n_frames_missing`,
    `n_barcodes_dropped`), none with a database default by design (see
    `core.py`'s own `Segment.definition`), and every test below started
    failing with `MissingAttributeError` until this helper grew to match.
    All three are 0 here: this file's rows are hand-built round-trip
    fixtures, not gap fixtures -- `tests/schema/test_segment_populate.py` is
    where a real gap gets scanned and counted.
    """
    row = {
        **a_session,
        "system": "spikeglx",
        "segment_id": "2027-03-14_01.nidq.bin",
        "start_s": 0.0,
        "end_s": 12.0,
        "n_samples": 360_000,
        "first_sample": 0,
        "offset_s": -0.7,
        "residual_us": 4.2,
        "n_barcodes": 12,
        "n_frame_gaps": 0,
        "n_frames_missing": 0,
        "n_barcodes_dropped": 0,
    }
    row.update(overrides)
    return row


def _insert_segment(core, row):
    """Insert into a Computed table from a test, saying why that is allowed.

    `allow_direct_insert` is DataJoint's documented override and exists for
    exactly this: asserting what a table STORES, separately from what its
    `make()` decides to store. The tests that prove `make()` writes only what it
    should are in `tests/timebase/`, and they populate rather than insert.
    """
    core.Segment.insert1(row, skip_duplicates=True, allow_direct_insert=True)


def test_a_segment_round_trips(core, a_session):
    core.AcquisitionSystem.insert1({**a_session, "system": "spikeglx"}, skip_duplicates=True)
    row = _segment_row(a_session)
    _insert_segment(core, row)
    got = (core.Segment & {k: row[k] for k in core.Segment.primary_key}).fetch1()
    assert got["segment_id"] == "2027-03-14_01.nidq.bin"
    assert got["start_s"] == pytest.approx(0.0)
    assert got["end_s"] == pytest.approx(12.0)
    assert got["n_samples"] == 360_000


def test_a_segment_retains_what_makes_its_transform_reversible(core, a_session):
    """Spec 4.5 requires fit parameters, residuals and native stream timestamps
    be retained so every transform is reversible. Round-tripping them is what
    makes that a property of the data rather than a promise in a document — and
    a `double` that silently became a `float` would lose exactly the digits an
    offset in seconds needs to stay microsecond-faithful."""
    core.AcquisitionSystem.insert1({**a_session, "system": "spikeglx"}, skip_duplicates=True)
    row = _segment_row(
        a_session,
        segment_id="2027-03-14_02.nidq.bin",
        first_sample=21_000,
        offset_s=-0.700_123_456,
        residual_us=4.25,
        n_barcodes=12,
    )
    _insert_segment(core, row)

    got = (core.Segment & {k: row[k] for k in core.Segment.primary_key}).fetch1()

    assert got["segment_id"] == row["segment_id"]
    assert got["first_sample"] == 21_000
    assert got["offset_s"] == pytest.approx(-0.700_123_456, abs=1e-12)
    assert got["residual_us"] == pytest.approx(4.25)
    assert got["n_barcodes"] == 12


def test_segment_id_holds_a_path_of_the_full_column_width(core, a_session):
    """segment_id : varchar(255), the file's path within its system's folder.
    A path at the column's full width round-trips intact, and the key is text,
    not the 32-bit counter it replaced."""
    core.AcquisitionSystem.insert1({**a_session, "system": "spikeglx"}, skip_duplicates=True)
    path = "deep/" * 40 + "x" * 46 + ".nidq.bin"
    assert len(path) == 255
    row = _segment_row(a_session, segment_id=path, end_s=1.0, n_samples=30_000)
    _insert_segment(core, row)
    got = (core.Segment & {k: row[k] for k in core.Segment.primary_key}).fetch1()
    assert got["segment_id"] == path
    assert core.Segment.heading["segment_id"].type == "varchar(255)"


def test_only_known_systems_are_accepted(core, a_session):
    """`system` is an enum over SYSTEMS, so a typo fails at insert rather than
    creating a silent third acquisition system.

    Raises pymysql.err.DataError, not dj.DataJointError: DataJoint 2.3.2's MySQL
    error translator (datajoint.adapters.mysql.MySQLAdapter.translate_error) maps
    a fixed set of MySQL errnos to DataJointError subclasses (1062, 1217/1451/
    1452/3730, 1064, 1146, 1364, 1054, plus the connection-loss codes) and passes
    everything else through unchanged. Errno 1265 ("Data truncated for column"),
    MySQL strict mode's response to an out-of-range enum value, is not in that
    set, so the raw pymysql exception propagates. Verified against a real
    MySQL 8.0 container, not assumed.
    """
    import pymysql

    with pytest.raises(pymysql.err.DataError):
        core.AcquisitionSystem.insert1({**a_session, "system": "spikeglex"})


def test_system_enum_matches_the_frozen_contract(core, enum_values):
    """SYSTEMS is a frozen interface (section 3.5, directory layout). The schema
    must not drift from it — in either direction.

    The enum is parsed and compared as a SET. Until 2026-08-14 this looped
    `assert system in declared` over the raw declaration string, which is a
    substring test wearing an exactness claim: `enum('spikeglxx','rhs')` would
    have passed it, and so would a schema carrying a third acquisition system
    the frozen contract no longer names. Neither is a hypothetical — a typo in
    the enum and a stale value left behind after a contract edit are the two
    ways this drifts.
    """
    declared = core.AcquisitionSystem.heading["system"].type
    assert enum_values(declared) == set(SYSTEMS), (
        f"the schema's enum {enum_values(declared)} and the frozen SYSTEMS "
        f"contract {set(SYSTEMS)} have drifted apart"
    )


def test_rejected_segment_records_why(core, a_session):
    core.AcquisitionSystem.insert1({**a_session, "system": "rhs"}, skip_duplicates=True)
    core.RejectedSegment.insert1(
        {
            **a_session,
            "system": "rhs",
            "file_path": "rhs/2027-03-14_03_rhs/amplifier.dat",
            "reason": "no decodable barcode",
        },
        skip_duplicates=True,
    )
    assert len(core.RejectedSegment & a_session) == 1
    got = (
        core.RejectedSegment
        & {**a_session, "system": "rhs", "file_path": "rhs/2027-03-14_03_rhs/amplifier.dat"}
    ).fetch1()
    assert got["reason"] == "no decodable barcode"


def test_a_run_assertion_is_keyed_on_its_measured_run_and_round_trips(core, a_session):
    session = a_session
    """wl.works' id for a measured run, and the times it holds for it (design
    spec `2026-10-01-session-listing-and-run-requests-design.md` section 3.3)."""
    assert set(core.RunAssertion.primary_key) == {"subject", "session_datetime", "run_number"}
    core.Run.insert1({**session, "run_number": 1, "task_type": 0, "run_start_time": 1.0, "run_stop_time": 9.0,
                      "closed": 1}, skip_duplicates=True)
    row = {**session, "run_number": 1, "works_run_id": "asr-77", "start_s": 1.0, "end_s": 9.0}
    core.RunAssertion.insert1(row)
    try:
        assert (core.RunAssertion & session).fetch1() == row
    finally:
        (core.RunAssertion & session).delete_quick()


def test_what_runs_replaced_is_retired(dj_conn, prefix):
    """Design spec `2026-10-01-session-listing-and-run-requests-design.md`
    section 5: `core.Block` and `request.ActivationBlock` gave way to
    `core.RunAssertion` and `request.ActivationRun`, `BlockCoverage` to
    `RunCoverage`, and `TimingProvenance.block_agreement` -- computed before
    any request existed, so it never ran in wl.works' flow -- to the run check
    on arrival."""
    from wl_xpreproc.events import agreement
    from wl_xpreproc.schema import core as core_tables
    from wl_xpreproc.schema import coverage, request, timebase

    timebase.activate(prefix=prefix)
    assert not hasattr(core_tables, "Block") and not hasattr(request, "ActivationBlock")
    assert not hasattr(coverage, "BlockCoverage")
    assert "block_agreement" not in timebase.TimingProvenance.heading.names
    assert "block_agreement" not in agreement.TierInputs.__dataclass_fields__
