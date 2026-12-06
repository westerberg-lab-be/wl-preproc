"""The files of a montage a positions reopen retired (reopen-positions design
spec `2026-11-28-reopen-positions-design.md` section 4.3; plan decisions D13
and D19): each built one is kept where it is, readable, and marked in
`GET /nwb` as superseded by the correction, once; an activation of a retired
montage that was never built is never built; and the reopen's reason reaches
no file.

The session is `tests/positions.py::reopen_moved_probe`'s, taken in its two
halves so its two canonicals are built and recorded between them, as the NWB
stage would have before the correction arrived: the reopen at seq 2 keeps
montage 1, retires montage 2 (its canonical built, its derivative not) and
group 1, and places montage 3."""

from __future__ import annotations

import contextlib

import pytest

from tests.positions import fired_moved_probe, job, passed, reopen_serial_moved
from tests.schema.test_nwb_build import _command

_REASON = "serial moved after run 1 too"  # reopen_serial_moved's


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


def _build_and_record(key, root):
    from wl_xpreproc.nwb.build import build, record
    from wl_xpreproc.nwb.gather import readiness

    assert readiness(key) is None
    record(key, build(key, root))


def _last_change_seq() -> int:
    from wl_xpreproc.schema import nwb as nwb_schema

    seqs = nwb_schema.NwbChange.to_arrays("change_seq")
    return int(max(seqs)) if len(seqs) else 0


def _superseded_changes(key) -> list[dict]:
    from wl_xpreproc.schema import nwb as nwb_schema

    return (nwb_schema.NwbChange & key & {"kind": "superseded"}).to_dicts(order_by="change_seq")


def _listed(prefix, since=None) -> dict:
    """`GET /nwb`'s files by activation."""
    from wl_xpreproc.nwb.publish import activation_tuple
    from wl_xpreproc.responder.nwb import list_files

    return {activation_tuple({**entry["activation"]}): entry for entry in list_files(since, prefix=prefix)["files"]}


def _tuple(key) -> tuple:
    from wl_xpreproc.nwb.publish import activation_tuple

    return activation_tuple(key)


@contextlib.contextmanager
def _birth_unknown(subject: str):
    """The subject's date of birth unknown for the block, as
    `test_nwb_build.py`'s invalid-file tests make it: a file built inside is
    `invalid`, and its details are stale once the date is back."""
    from wl_xpreproc.ingest.landing import SUBJECT_BIRTH_DATE_UNKNOWN
    from wl_xpreproc.schema import pipeline

    where = {"subject": subject}
    birth = (pipeline.subject.Subject & where).fetch1("subject_birth_date")
    pipeline.subject.Subject.update1({**where, "subject_birth_date": SUBJECT_BIRTH_DATE_UNKNOWN})
    try:
        yield
    finally:
        pipeline.subject.Subject.update1({**where, "subject_birth_date": birth})


@pytest.fixture(scope="module")
def reopened(daemon_module, prefix, tmp_path_factory):
    """`fired_moved_probe`, a pass, both canonicals built and recorded
    (montage 2's with the subject's date of birth unknown, so it is
    `invalid` with stale details), the derivative on montage 2 left unbuilt; then `reopen_serial_moved`, and
    montage 3's canonical accepted and built after it. Anything the shared
    database had left to note superseded is noted before the reopen, and the
    cursor taken there."""
    from wl_xpreproc.nwb.build import note_superseded
    from wl_xpreproc.responder.jobs import accept

    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key = fired["key"]
    passed(daemon_module, prefix, key)  # computes what the runs add
    root = tmp_path_factory.mktemp("nwb-reopen")
    _build_and_record(fired["canonicals"][1], root)
    with _birth_unknown(key["subject"]):
        _build_and_record(fired["canonicals"][2], root)
    note_superseded()
    cursor = _last_change_seq()

    reopen_serial_moved(daemon_module, prefix, fired)

    successor = accept(job(key, f"{key['subject']}-canonical-3", 3), prefix=prefix)
    passed(daemon_module, prefix, key)
    _build_and_record(successor, root)
    return {**fired, "root": root, "cursor": cursor, "successor": successor}


@pytest.fixture(scope="module")
def noted(reopened):
    """`note_superseded()` twice after the reopen: what each recorded."""
    from wl_xpreproc.nwb.build import note_superseded

    return note_superseded(), note_superseded()


def test_a_retired_montages_file_is_superseded_by_the_correction(reopened, noted, prefix):
    """Spec section 4.3: montage 2's canonical is superseded by the
    correction at seq 2, and by no replacement; montage 1's, kept, is not.
    The file stays where it is."""
    from pathlib import Path

    from wl_xpreproc.schema import nwb as nwb_schema

    listed = _listed(prefix)
    retired, kept = reopened["canonicals"][2], reopened["canonicals"][1]
    assert (listed[_tuple(retired)]["superseded_by_positions_seq"], listed[_tuple(retired)]["superseded_by"]) == (
        2, None)
    assert (listed[_tuple(kept)]["superseded_by_positions_seq"], listed[_tuple(kept)]["superseded_by"]) == (
        None, None)
    assert listed[_tuple(reopened["successor"])]["superseded_by_positions_seq"] is None
    path = Path((nwb_schema.NwbFile & retired).fetch1("path"))
    assert path.is_file() and path.stat().st_size > 0


def test_the_correction_is_noted_once(reopened, noted, prefix):
    """D13: one `superseded` change for montage 2's one built activation, and
    none the second time; `GET /nwb` from the cursor taken before the reopen
    carries it."""
    assert noted == (1, 0)
    retired, kept = reopened["canonicals"][2], reopened["canonicals"][1]
    assert len(_superseded_changes(retired)) == 1
    assert not _superseded_changes(kept)
    since = _listed(prefix, reopened["cursor"])
    assert since[_tuple(retired)]["superseded_by_positions_seq"] == 2
    assert _tuple(kept) not in since


def test_an_activation_of_a_retired_montage_is_never_built(reopened, noted, tmp_path_factory):
    """Spec section 4.3: the derivative on montage 2, ready but never built
    before the correction, is not built by the stage, and no error names it."""
    from wl_xpreproc.nwb.build import run_stage
    from wl_xpreproc.nwb.gather import readiness
    from wl_xpreproc.schema import nwb as nwb_schema

    derivative = reopened["derivative"]
    assert readiness(derivative) is None
    _recorded, errors = run_stage(tmp_path_factory.mktemp("nwb-reopen-stage"))
    assert not nwb_schema.NwbFile & derivative
    assert not [error for error in errors if reopened["key"]["subject"] in error], errors


def test_the_cli_will_not_build_it(reopened, noted, prefix, tmp_path_factory, capsys):
    from wl_xpreproc.cli.main import main
    from wl_xpreproc.schema import nwb as nwb_schema

    derivative = reopened["derivative"]
    assert main(_command(derivative, tmp_path_factory.mktemp("nwb-reopen-command"), prefix)) == 1
    assert ("retired by the positions correction at seq 2: an activation of a retired montage is not built"
            in capsys.readouterr().out)
    assert not nwb_schema.NwbFile & derivative


@pytest.fixture(scope="module")
def replaced_then_reopened(noted, daemon_module, prefix, tmp_path_factory):
    """Another `fired_moved_probe` session: montage 2's canonical built, then
    replaced, the replacement built and the canonical noted superseded by it;
    then `reopen_serial_moved`. After `noted`, so that fixture counts only
    `reopened`'s session."""
    from wl_xpreproc.nwb.build import note_superseded
    from wl_xpreproc.responder.jobs import accept

    fired = fired_moved_probe(daemon_module, prefix, tmp_path_factory)
    key, canonical = fired["key"], fired["canonicals"][2]
    passed(daemon_module, prefix, key)
    root = tmp_path_factory.mktemp("nwb-reopen-replaced")
    _build_and_record(canonical, root)
    replacement = accept(job(key, f"{key['subject']}-replacement-2", 2, role="canonical",
                             supersedes_activation_id=canonical["activation_id"]), prefix=prefix)
    passed(daemon_module, prefix, key)
    _build_and_record(replacement, root)
    note_superseded()
    assert len(_superseded_changes(canonical)) == 1
    reopen_serial_moved(daemon_module, prefix, fired)
    return {**fired, "replacement": replacement}


def test_a_superseded_and_then_retired_file_is_noted_again(replaced_then_reopened, prefix):
    """D13: the canonical's first `superseded` change came before the
    retirement, so the correction records a second; the replacement, also
    of montage 2, gets its first. Both marks are listed."""
    from wl_xpreproc.nwb.build import note_superseded
    from wl_xpreproc.schema import core

    canonical = replaced_then_reopened["canonicals"][2]
    replacement = replaced_then_reopened["replacement"]
    assert note_superseded() == 2
    assert note_superseded() == 0
    retired_at = (core.RetiredMontage & {**replaced_then_reopened["key"], "montage_id": 2}).fetch1("retired_at")
    first, second = _superseded_changes(canonical)
    assert first["changed_at"] < retired_at <= second["changed_at"]
    assert len(_superseded_changes(replacement)) == 1
    listed = _listed(prefix)
    assert (listed[_tuple(canonical)]["superseded_by"],
            listed[_tuple(canonical)]["superseded_by_positions_seq"]) == (replacement["activation_id"], 2)
    assert (listed[_tuple(replacement)]["superseded_by"],
            listed[_tuple(replacement)]["superseded_by_positions_seq"]) == (None, 2)


def _text(item) -> str:
    return item.decode("utf-8", "replace") if isinstance(item, bytes) else str(item)


def _texts(value) -> list[str]:
    """Every piece of text `value`, an HDF5 attribute's or dataset's, holds:
    each string, and each compound row or object as it prints."""
    import numpy as np

    if isinstance(value, (bytes, str)):
        return [_text(value)]
    array = np.asarray(value)
    return [_text(item) for item in array.ravel().tolist()] if array.dtype.kind in "SOUV" else []


def _holding(path, text) -> list[str]:
    """The datasets and attributes of the file at `path` holding `text`."""
    import h5py

    found = []

    def visit(name, item):
        for attribute, value in item.attrs.items():
            if any(text in each for each in _texts(value)):
                found.append(f"{name}@{attribute}")
        if isinstance(item, h5py.Dataset) and item.dtype.kind in "SOUV":
            if any(text in each for each in _texts(item[()])):
                found.append(name)

    with h5py.File(path, "r") as handle:
        visit("/", handle)
        handle.visititems(visit)
    return found


def test_no_reason_reaches_the_file(reopened, noted, prefix):
    """D19: the reopen's reason is in no dataset or attribute of any built
    canonical of the session, montage 3's built after the reopen among them,
    and in nothing `GET /nwb` lists for them."""
    from wl_xpreproc.schema import nwb as nwb_schema

    activations = [*reopened["canonicals"].values(), reopened["successor"]]
    listed = _listed(prefix)
    for activation in activations:
        path = (nwb_schema.NwbFile & activation).fetch1("path")
        assert not _holding(path, _REASON), (activation, _holding(path, _REASON))
        assert _REASON not in repr(listed[_tuple(activation)])


def test_a_kept_canonicals_file_stays_true_after_the_correction(reopened, noted, prefix):
    """Spec section 4.3, amended (D14): montage 1's canonical, built while
    group 1 touched it, ends its description with the fixed sentence, which
    names no group. The reopen retires group 1 and keeps the file: no new
    change, and no superseded mark."""
    from wl_xpreproc.schema import nwb as nwb_schema
    from tests.schema.test_nwb_probes import _shared_sentence

    kept = reopened["canonicals"][1]
    path = (nwb_schema.NwbFile & kept).fetch1("path")
    assert _holding(path, _shared_sentence().strip())
    assert not _holding(path, "group 1")
    assert not (nwb_schema.NwbChange & kept & f"change_seq > {reopened['cursor']}")
    assert _listed(prefix)[_tuple(kept)]["superseded_by_positions_seq"] is None


def _session(reopened) -> dict:
    return {"subject": reopened["key"]["subject"], "session_datetime": reopened["key"]["session_datetime"]}


def test_a_freed_sessions_retired_activation_asks_for_no_rehydration(reopened, noted, tmp_path_factory):
    """D13: in a freed session the stage asks for a rehydration only to
    build what it would build; the derivative on retired montage 2 is never
    built, so no error names it, and nothing is recorded for it."""
    from wl_xpreproc.nwb.build import run_stage
    from wl_xpreproc.schema import nwb as nwb_schema

    derivative = reopened["derivative"]
    _recorded, errors = run_stage(tmp_path_factory.mktemp("nwb-reopen-freed"), freed=[_session(reopened)])
    assert not [error for error in errors if reopened["key"]["subject"] in error], errors
    assert not nwb_schema.NwbFile & derivative


def test_a_retired_montages_invalid_file_survives_its_details_arriving(reopened, noted, tmp_path_factory):
    """Spec section 4.3 (the requester's rule: nothing is deleted): montage
    2's canonical was built `invalid` without a date of birth, which has
    since arrived. The stage discards an invalid file only when it rebuilds
    it, and it never rebuilds an activation of a retired montage, so the row
    and the file stay as they were."""
    from pathlib import Path

    from wl_xpreproc.nwb.build import resolved_invalid, run_stage
    from wl_xpreproc.nwb.publish import activation_tuple
    from wl_xpreproc.schema import nwb as nwb_schema

    retired = reopened["canonicals"][2]
    before = (nwb_schema.NwbFile & retired).fetch1()
    assert before["status"] == "invalid"
    assert activation_tuple(retired) in {activation_tuple(key) for key in resolved_invalid()}
    run_stage(tmp_path_factory.mktemp("nwb-reopen-invalid"))
    after = (nwb_schema.NwbFile & retired).to_dicts()
    assert after and (after[0]["status"], after[0]["built_at"], after[0]["path"]) == (
        "invalid", before["built_at"], before["path"])
    assert Path(before["path"]).is_file()


def test_a_reopened_session_passes_the_canonical_check_on_its_current_montages(reopened, prefix, monkeypatch):
    """Final review I1: reclaim counts a session's CURRENT montages only. Montage 2, retired by the correction,
    holds a canonical whose file is `invalid`; it must not block the session for good, while montages 1 and 3 have
    their canonicals written and (as the publish stage would have left them) placed."""
    from wl_xpreproc.archive.reclaim import _canonical_nwb
    from wl_xpreproc.schema import core

    key = reopened["key"]
    assert (core.RetiredMontage & key).to_arrays("montage_id").tolist() == [2]
    monkeypatch.setattr("wl_xpreproc.nwb.publish.current_placement", lambda activation: {"tier": "fast"})
    assert _canonical_nwb(key, prefix) == (True, "")
