"""The frozen files' cases (design spec `2026-12-08-nwb-reader-design.md`
section 7), and how each is built on a test database. The freeze
(`tests/schema/test_nwb_freeze.py`, run by `tools/freeze_nwb_fixtures.py`)
and guard test 4 (`test_nwb_frozen_rebuild.py`) both build through
`build_cases`, the freeze from `tests/fixtures/xcon/`, the rebuild from each
case's own `inputs/`, so a rebuild is built exactly as its file was.

Each case's identity is fixed here, so no other test lands its animal on its
day: wl-xcon's own animals for a graft (`A`, `testmonk`), and animals of the
frozen set's own for the synthetic sessions. Every day is in the past:
nwbinspector refuses a session that starts in the future, and a graft's day
is ours to choose (nothing reads the record's own)."""

from __future__ import annotations

import datetime
from pathlib import Path

XCON_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "xcon"

#: Each case, in build order: a case another depends on comes first.
CASES: dict[str, dict] = {
    "fuzz-blfo8er8": {"kind": "graft", "source": "fuzz-blfo8er8", "session_id": "2026-11-14_01"},
    "fuzz-dmpt52j8": {"kind": "graft", "source": "fuzz-dmpt52j8", "session_id": "2026-11-15_01"},
    "fuzz-mqar0dl2": {"kind": "graft", "source": "fuzz-mqar0dl2", "session_id": "2026-11-16_01"},
    "reference": {"kind": "graft", "source": "reference", "session_id": "2026-12-07_01"},
    "reference-replaced": {"kind": "replacement", "of": "reference"},
    "eye": {"kind": "eye", "subject": "frzeye01", "session_id": "2024-02-01_01", "seed": 1208},
    "demo": {"kind": "demo", "subject": "frzdemo1", "session_id": "2024-02-02_01"},
    "two-montages-m1": {"kind": "montages", "subject": "frzmont1", "session_id": "2024-02-03_01", "montage_id": 1},
    "two-montages-m2": {"kind": "montages", "subject": "frzmont1", "session_id": "2024-02-03_01", "montage_id": 2},
}

#: What each kind is, for `inputs.json`.
KINDS = {
    "graft": "a wl-xcon session folder grafted onto a synthetic sync-box session (wl_xpreproc/synth/graft.py, "
             "GRAFT_RECIPE), landed and built canonical over montage 1",
    "replacement": "a second canonical over the same session and montage, superseding the first",
    "eye": "a synthetic eye session with every detector: tests/schema/test_detect_populate.py's stepped session, "
           "two runs of 3 and 2 trials (guard test 1's eye case), canonical over montage 0",
    "demo": "a synthetic session the rig marked a demo (rig_record {'demo': true}), canonical over montage 1",
    "montages": "a synthetic session whose SpikeGLX restarts at 4 s inside run 1 with bank 1: two montages, "
                "canonical over each (tests/schema/test_nwb_probes.py's bank change)",
}


def _day(session_id: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(session_id[:10]).replace(hour=9)


def _graft(daemon_module, prefix, tmp_path_factory, case, spec, source: Path):
    from tests.schema.test_eye_populate import _land
    from tests.schema.test_nwb_probes import _canonical, _position_each_probe
    from wl_xpreproc.synth.graft import GRAFT_RECIPE, graft, subject_of
    from wl_xpreproc.synth.recipe import SessionRecipe

    recipe = SessionRecipe.model_validate(
        {**GRAFT_RECIPE.model_dump(), "subject": subject_of(source), "session_id": spec["session_id"]})
    root = tmp_path_factory.mktemp(f"frozen-{case}")
    graft(source, root, recipe)
    key = _land(root, recipe, _day(spec["session_id"]), acquisition_systems=recipe.systems)
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    return key, _canonical(daemon_module, prefix, key, f"frozen-{case}", [])


def _eye(daemon_module, prefix, tmp_path_factory, case, spec):
    from tests.schema.test_detect_populate import TRIAL_DURATION_S, _build_stepped_session
    from tests.schema.test_nwb_build import _montage, _request
    from wl_xpreproc.responder.jobs import accept
    from wl_xpreproc.schema import core
    from wl_xpreproc.synth.recipe import SyntheticTask

    split = [{"task_type": SyntheticTask.RF_MAP, "n_trials": n, "trial_duration_s": TRIAL_DURATION_S} for n in (3, 2)]
    key, _segment, _onsets = _build_stepped_session(
        tmp_path_factory, dirname=f"frozen-{case}", session_id=spec["session_id"], subject=spec["subject"],
        session_datetime=_day(spec["session_id"]), seed=spec["seed"], recipe_update={"runs": True, "blocks": split})
    daemon_module.run_once(prefix=prefix)
    runs = [{"run_number": row["run_number"], "start_s": row["run_start_time"], "end_s": row["run_stop_time"],
             "works_run_id": f"wr-{row['run_number']}"}
            for row in (core.Run & key).to_dicts(order_by="run_number")]
    activation = accept(_request(key, f"frozen-{case}", _montage(runs), runs), prefix=prefix)
    daemon_module.run_once(prefix=prefix)
    return key, activation


def _demo(daemon_module, prefix, tmp_path_factory, case, spec):
    from tests.schema.test_nwb_probes import _canonical, _position_each_probe
    from tests.schema.test_spikeglx_restart import _session

    _recipe, key = _session(tmp_path_factory, None, runs=True, subject=spec["subject"],
                            session_id=spec["session_id"], session_datetime=_day(spec["session_id"]),
                            rig_record={"demo": True})
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    return key, _canonical(daemon_module, prefix, key, f"frozen-{case}", [])


def _montages(daemon_module, prefix, tmp_path_factory, spec):
    from tests.identities import new_serial
    from tests.positions import before_t0
    from tests.schema.test_nwb_probes import _position, _positioned
    from tests.schema.test_nwb_probes import _session as _probe_session
    from tests.schema.test_spikeglx_restart import RESTART

    serial = new_serial()
    _recipe, key = _probe_session(tmp_path_factory, None, subject=spec["subject"], session_id=spec["session_id"],
                                  session_datetime=_day(spec["session_id"]), probe_serial=serial,
                                  spikeglx_restart={**RESTART, "at_s": 4.0, "probe_bank": 1})
    daemon_module.run_once(prefix=prefix)
    _positioned(daemon_module, prefix, key, [_position(serial, 1, before_t0(key))])
    return key


def build_cases(daemon_module, prefix, tmp_path_factory, names, source_of) -> dict:
    """Each case in `names` (in `CASES`' order, with what it depends on),
    built: case -> (BuildResult, the activation it was built for).
    `source_of(case)` is a graft's `xcon/` folder."""
    from tests.schema.test_nwb_probes import _canonical
    from wl_xpreproc.nwb.build import build

    wanted = set(names) | {CASES[name]["of"] for name in names if "of" in CASES[name]}
    sessions, activations, out = {}, {}, {}
    for case, spec in CASES.items():
        if case not in wanted:
            continue
        kind = spec["kind"]
        if kind == "graft":
            key, activation = _graft(daemon_module, prefix, tmp_path_factory, case, spec, source_of(case))
        elif kind == "replacement":
            key = sessions[spec["of"]]
            activation = _canonical(daemon_module, prefix, key, f"frozen-{case}", [],
                                    selection_extra={"role": "canonical",
                                                     "supersedes_activation_id": activations[spec["of"]]["activation_id"]})
        elif kind == "eye":
            key, activation = _eye(daemon_module, prefix, tmp_path_factory, case, spec)
        elif kind == "demo":
            key, activation = _demo(daemon_module, prefix, tmp_path_factory, case, spec)
        else:
            shared = (spec["subject"], spec["session_id"])
            key = sessions.get(shared) or _montages(daemon_module, prefix, tmp_path_factory, spec)
            sessions[shared] = key
            activation = _canonical(daemon_module, prefix, key, f"frozen-{case}", [], montage_id=spec["montage_id"])
        sessions[case], activations[case] = key, activation
        out[case] = (build(activation, tmp_path_factory.mktemp(f"frozen-nwb-{case}")), activation)
    return {case: out[case] for case in names}
