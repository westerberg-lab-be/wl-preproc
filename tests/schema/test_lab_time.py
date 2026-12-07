"""A session timed by lab time, end to end (the plan `2026-12-05-lab-time.md`,
Tasks 4 and 5; design spec
`2026-10-18-training-records-and-backup-clock-design.md` amendments 21-24):
no sync box and no NI, the rig's timed event log and clock pairs."""

from __future__ import annotations

import json

import pytest

from tests.identities import new_animal


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


# Every session landed here, deleted once the module ends: a later module's
# unrestricted reads (every timing row, say) must not meet them.
_LANDED: list[dict] = []


@pytest.fixture(scope="module", autouse=True)
def _delete_the_sessions(daemon_module):
    yield
    from wl_xpreproc.schema import pipeline

    for key in _LANDED:
        (pipeline.Session & key).delete(prompt=False)


def _land(daemon_module, prefix, tmp_path_factory, mutate=None):
    """`LAB_TIME_RECIPE` for a new animal, generated, `mutate`d, landed by hand
    and passed; returns `(recipe, truth, key, session_dir)`."""
    from tests.schema.test_eye_populate import _land as land
    from wl_xpreproc.synth.recipe import LAB_TIME_RECIPE
    from wl_xpreproc.synth.session import generate_session

    session = new_animal().session()
    recipe = LAB_TIME_RECIPE.model_copy(update={"subject": session.subject, "session_id": session.session_id})
    root = tmp_path_factory.mktemp(session.subject)
    truth = generate_session(root, recipe)
    if mutate is not None:
        mutate(root / recipe.session_id)
    key = land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems)
    _LANDED.append(key)
    daemon_module.run_once(prefix=prefix)
    return recipe, truth, key, root / recipe.session_id


@pytest.fixture(scope="module")
def lab(daemon_module, prefix, tmp_path_factory):
    return _land(daemon_module, prefix, tmp_path_factory)


def test_lab_time_keeps_the_session(lab):
    from wl_xpreproc.schema import timebase

    _recipe, _truth, key, _dir = lab
    source, reason = (timebase.SessionClock & key).fetch1("source", "reason")
    assert source == "lab"
    assert reason == ("lab time: the sync box recorded no log, and there is no NI recording; the rig's timed event "
                      "log keeps time")


def test_its_trials_are_assembled_at_the_timelines_times(lab):
    """The timeline's own code stream, assembled, against the stored trials,
    within 5 ms: lab time is the rig's clock, which runs 20 ppm off the
    timeline's over the session (amendment 20: behaviour, to milliseconds).
    A trial starts at its marker word, a few words after its planned start,
    as under every clock."""
    from wl_xpreproc.contracts.events import decode_stream
    from wl_xpreproc.events.assemble import assemble
    from wl_xpreproc.schema import core

    _recipe, truth, key, _dir = lab
    planted = {trial.trial_id: trial.start_s for trial in assemble(decode_stream(list(truth.code_words))).trials}
    stored = {row["trial_id"]: row["start_s"] for row in core.measured_trials(key)}
    assert stored.keys() == planted.keys() and len(stored) == len(truth.trials)
    assert [stored[t] for t in sorted(stored)] == pytest.approx([planted[t] for t in sorted(planted)], abs=0.005)


def test_it_is_tier_l(lab):
    from wl_xpreproc.schema import timebase

    _recipe, _truth, key, _dir = lab
    assert (timebase.TimingProvenance & key).fetch1("tier") == "L"


def test_its_wall_clock_t0_is_the_rigs_open(lab):
    import datetime

    from wl_xpreproc.schema import timebase
    from wl_xpreproc.synth.peripherals import RIG_CLOCK_LEAD_S
    from wl_xpreproc.synth.recipe import SYNTH_EPOCH

    _recipe, _truth, key, _dir = lab
    reference_time, source = (timebase.ClockReference & key).fetch1("reference_time", "reference_source")
    from wl_xpreproc.synth.recipe import LAB_TIME_RECIPE

    shift = LAB_TIME_RECIPE.rig_clock_shift_s
    expected = (SYNTH_EPOCH + datetime.timedelta(seconds=RIG_CLOCK_LEAD_S + shift)).replace(tzinfo=None)
    assert source == "lab_time"
    assert abs((reference_time - expected).total_seconds()) < 1e-3


def test_the_listing_says_lab_time_and_tier_l(lab):
    from wl_xpreproc.listing.entry import session_entry

    _recipe, _truth, key, _dir = lab
    entry = session_entry(key)
    assert (entry["clock"], entry["tier"]) == ("lab", "L")


def test_a_loss_in_the_log_is_tier_d(daemon_module, prefix, tmp_path_factory):
    """Any loss sends the session to D, as a sync box's lost words in a
    measured run do (the plan's Global Constraints)."""
    from wl_xpreproc.schema import timebase

    def lose(session_dir):
        path = session_dir / "xcon" / "words.jsonl"
        rows = path.read_text().splitlines()
        rows.insert(10, json.dumps({"after_n": 9, "lost": 1, "process": 0}, sort_keys=True))
        path.write_text("\n".join(rows) + "\n")

    from wl_xpreproc.schema import core

    _recipe, _truth, key, _dir = _land(daemon_module, prefix, tmp_path_factory, mutate=lose)
    assert (timebase.SessionClock & key).fetch1("source") == "lab"
    assert (timebase.TimingProvenance & key).fetch1("tier") == "D"
    # The final review's I2: the loss is said, in the session's record
    # problems, which the listing flags.
    problems = (core.RunRecordProblem & key).fetch("problem").tolist()
    assert "xcon/words.jsonl: process 0 lost 1 word(s) after word 9" in problems


def test_a_sync_box_that_recorded_part_is_tier_d_until_its_cross_check(daemon_module, prefix, tmp_path_factory):
    """Decision 8: lab time keeps the whole session, and the box's part is a
    cross-check, part 4b; until it is built the session is tier D, and its
    clock's reason says so (the plan's scope)."""
    from tests.identities import new_animal as animal
    from tests.schema.test_eye_populate import _land as land
    from tests.timebase.test_clock import _cut_the_sync_box_log
    from wl_xpreproc.schema import timebase
    from wl_xpreproc.synth.recipe import LAB_TIME_RECIPE
    from wl_xpreproc.synth.session import generate_session

    session = animal().session()
    recipe = LAB_TIME_RECIPE.model_copy(update={"subject": session.subject, "session_id": session.session_id,
                                                "systems": ("syncbox",)})
    root = tmp_path_factory.mktemp(session.subject)
    generate_session(root, recipe)
    _cut_the_sync_box_log(root / recipe.session_id, 5.0)
    key = land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems)
    _LANDED.append(key)
    daemon_module.run_once(prefix=prefix)
    source, reason = (timebase.SessionClock & key).fetch1("source", "reason")
    assert source == "lab" and reason.startswith("tier D until part 4b checks the sync box's part against the log; ")
    assert (timebase.TimingProvenance & key).fetch1("tier") == "D"


@pytest.fixture(scope="module")
def built(daemon_module, prefix, lab, tmp_path_factory):
    """The lab-time session's canonical, built: no probe, so its montage
    needs no positions (`not_needed`) and is the session's (Task 5)."""
    from tests.schema.test_nwb_probes import _canonical
    from wl_xpreproc.nwb.build import build

    _recipe, _truth, key, _dir = lab
    canonical = _canonical(daemon_module, prefix, key, f"{key['subject']}-lab-k1", [])
    return build(canonical, tmp_path_factory.mktemp("nwb-lab"))


def test_its_file_is_written_on_lab_time(built, lab):
    import datetime

    from pynwb import NWBHDF5IO

    from wl_xpreproc.synth.peripherals import RIG_CLOCK_LEAD_S
    from wl_xpreproc.synth.recipe import SYNTH_EPOCH

    assert built.status == "written", (built.reason, built.findings)
    with NWBHDF5IO(str(built.path), "r") as handle:
        nwb = handle.read()
        start = nwb.session_start_time
        module = nwb.processing["timebase"].description
        source = nwb.processing["timebase"]["clock_reference"].to_dataframe()["source"].tolist()
    from wl_xpreproc.synth.recipe import LAB_TIME_RECIPE

    expected = SYNTH_EPOCH + datetime.timedelta(seconds=RIG_CLOCK_LEAD_S + LAB_TIME_RECIPE.rig_clock_shift_s)
    assert abs((start - expected).total_seconds()) < 1e-3
    assert "lab time" in module and "the rig's open" in module
    assert source == ["lab_time"]
    assert built.description["quality"]["clock"] == "lab"
    assert built.description["quality"]["reference_source"] == "lab_time"
    assert built.description["quality"]["timing_tier"] == "L"


def test_its_eye_tracker_and_camera_are_left_out_named_and_hold_it_at_d(daemon_module, prefix, tmp_path_factory):
    """The final review's C2, and the requester's ruling of 2026-12-06: no
    system is placed on lab time (the cameras' host stamps are part 4c), so a
    lab-time session's eye tracker and camera, with no sync box log, are each
    left out and named (`not_on_lab_time`), no job errs, and the session is
    tier D until part 4c can place them, as the NI's unplaceable devices are
    (amendment 51); its clock's reason says so first."""
    from tests.identities import new_animal as animal
    from tests.schema.test_eye_populate import _land as land
    from wl_xpreproc.schema import core, timebase
    from wl_xpreproc.synth.recipe import LAB_TIME_RECIPE
    from wl_xpreproc.synth.session import generate_session

    session = animal().session()
    recipe = LAB_TIME_RECIPE.model_copy(update={"subject": session.subject, "session_id": session.session_id,
                                                "systems": ("ohdpi", "bcam")})
    root = tmp_path_factory.mktemp(session.subject)
    generate_session(root, recipe)
    key = land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems)
    _LANDED.append(key)
    report = daemon_module.run_once(prefix=prefix)
    assert not [error for error in report["errors"] if key["subject"] in str(error)]
    assert (timebase.SessionClock & key).fetch1("source") == "lab"
    reasons = {(row["system"], row["reason"]) for row in (core.RejectedSegment & key).to_dicts()}
    assert {system for system, _ in reasons} == {"ohdpi", "bcam"}
    assert {reason for _, reason in reasons} == {"not_on_lab_time"}
    assert (timebase.TimingProvenance & key).fetch1("tier") == "D"
    assert (timebase.SessionClock & key).fetch1("reason").startswith(
        "tier D until part 4c places its devices (bcam, ohdpi) on lab time; ")
