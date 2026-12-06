"""Automatic reclamation (design spec `2026-12-06-auto-reclaim-design.md`):
who the daemon may free, and the record of who freed. Subjects checked
unclaimed across `tests/` on 2026-12-06 (`subject` is varchar(8))."""

from __future__ import annotations

import datetime

import pytest

from tests.archive.test_reclaim import _archive_and_verify, _hold, _timing

NOW = datetime.datetime(2027, 6, 1, 12, 0)


@pytest.fixture
def ready(dj_conn, prefix):
    """Factory: a session every reclamation condition passes for, its
    canonical published `days_ago`, and anything `extra` names (a tier, a
    hold, a force, a re-publication). Deleted afterwards."""
    from wl_xpreproc.nwb.publish import record_change
    from wl_xpreproc.schema import archive, core, pipeline, request, timebase
    from wl_xpreproc.schema import nwb as nwb_schema

    keys = []

    def make(subject: str, days_ago: float, *, tier: str = "A", hold: str | None = None,
             republished_days_ago: float | None = None) -> dict:
        archive.activate(prefix=prefix)
        timebase.activate(prefix=prefix)
        request.activate(prefix=prefix)
        nwb_schema.activate(prefix=prefix)
        pipeline.lab.Lab.insert1({"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
                                 skip_duplicates=True)
        pipeline.subject.Subject.insert1({"subject": subject, "sex": "M", "subject_birth_date": datetime.date(2020, 1, 1),
                                          "subject_description": ""}, skip_duplicates=True)
        key = {"subject": subject, "session_datetime": datetime.datetime(2027, 5, 1, 9, 0)}
        pipeline.Session.insert1(key, skip_duplicates=True)
        keys.append(key)
        _archive_and_verify(key, n_files=2)
        _timing(key, tier=tier)
        if hold is not None:
            _hold(key, verdict=hold)
        core.Montage.insert1({**key, "montage_id": 0, "start_s": 0.0, "end_s": 10.0})
        activation = {**key, "montage_id": 0, "activation_id": 0}
        request.Request.insert1({"idempotency_key": f"{subject}-k", "task_type": "neural", "origin": "wl_works",
                                 "payload": {}, "requested_at": NOW})
        request.Activation.insert1({**activation, "role": "canonical", "request_key": f"{subject}-k",
                                    "created_at": NOW})
        nwb_schema.NwbFile.insert1({**activation, "status": "written", "built_at": NOW})
        placement = {"tier": "slow", "host": "wl-serv-nas0", "share": "hdd", "path": f"nwb/{subject}.nwb",
                     "n_bytes": 1}
        for ago in (days_ago, republished_days_ago):
            if ago is None:
                continue
            # Dated `ago` days before NOW, as a publication then would be.
            seq = record_change(activation, "published", placement)
            nwb_schema.NwbChange.update1({"change_seq": seq, "changed_at": NOW - datetime.timedelta(days=ago)})
        return key

    yield make
    for key in keys:
        (nwb_schema.NwbFile & key).delete(prompt=False)
        (pipeline.Session & key).delete(prompt=False)
        (request.Request & {"idempotency_key": f"{key['subject']}-k"}).delete(prompt=False)


def _eligible(prefix, **kwargs):
    from wl_xpreproc.archive.auto_reclaim import eligible

    return [key["subject"] for key in eligible(NOW, prefix=prefix, **kwargs)]


def test_a_session_published_past_its_grace_is_eligible_and_one_inside_is_not(ready, prefix):
    ready("ar1old", 8)
    ready("ar1new", 6)
    got = _eligible(prefix)
    assert "ar1old" in got and "ar1new" not in got


def test_a_re_publication_inside_the_grace_restarts_it(ready, prefix):
    """Review Focus 2: the latest publication counts."""
    ready("ar2rep", 10, republished_days_ago=2)
    assert "ar2rep" not in _eligible(prefix)


@pytest.mark.parametrize(("subject", "extra"), [("ar3tier", {"tier": "D"}), ("ar3hold", {"hold": "hold"}),
                                                 ("ar3force", {"tier": "D", "hold": "force"}),
                                                 # The final review's M1: a force alone, every condition passing.
                                                 ("ar3forca", {"hold": "force"})])
def test_tier_d_held_and_forced_stay_manual(ready, prefix, subject, extra):
    """The requester's ruling of 2026-11-21; Review Focus 1: a force clears
    tier D for a person's `wlxpp reclaim`, never for the daemon."""
    ready(subject, 8, **extra)
    assert subject not in _eligible(prefix)


def test_at_most_five_a_pass_the_longest_published_first(ready, prefix):
    for n, days in enumerate((8, 20, 9, 30, 15, 12, 11)):
        ready(f"ar4s{n}", days)
    got = [subject for subject in _eligible(prefix) if subject.startswith("ar4s")]
    assert got == ["ar4s3", "ar4s1", "ar4s4", "ar4s5", "ar4s6"]


def test_free_session_records_who_freed():
    """`ScratchReclamation.freed_by`, `person` unless the daemon frees."""
    import inspect

    from wl_xpreproc.archive.scratch import free_session
    from wl_xpreproc.schema import archive

    assert inspect.signature(free_session).parameters["freed_by"].default == "person"
    assert "freed_by" in archive.ScratchReclamation.heading.secondary_attributes


def test_auto_reclaim_frees_through_free_session_and_leaves_a_refusal(monkeypatch, tmp_path):
    """Review Focus 3: a session `free_session` refuses is a line and is left;
    the others are still freed, recorded as the daemon's."""
    from wl_xpreproc.archive import auto_reclaim, scratch

    first = {"subject": "ar6a", "session_datetime": NOW}
    second = {"subject": "ar6b", "session_datetime": NOW}
    calls = []

    def free(session_dir, key, nas_root, *, prefix, freed_by):
        calls.append((key["subject"], freed_by))
        if key is first:
            raise scratch.Refused("a file changed on scratch since archiving")
        return 1234

    monkeypatch.setattr(auto_reclaim, "eligible", lambda now, prefix, limit: [first, second])
    monkeypatch.setattr("wl_xpreproc.archive.stage.share_unreachable", lambda root: None)
    recorded = []
    monkeypatch.setattr(auto_reclaim, "_record_refusal", lambda key, now, reason: recorded.append(key["subject"]))
    monkeypatch.setattr(scratch, "free_session", free)
    monkeypatch.setattr(scratch, "recorded_session_dir", lambda key, prefix: tmp_path / key["subject"])
    freed, errors = auto_reclaim.auto_reclaim(tmp_path, prefix="x", now=NOW)
    assert calls == [("ar6a", "daemon"), ("ar6b", "daemon")]
    assert freed == [{**second, "bytes_freed": 1234}]
    assert recorded == ["ar6a"]
    assert errors == [f"auto-reclaim ar6a {NOW}: refused: a file changed on scratch since archiving"]


def test_a_session_inside_its_grace_is_waiting_with_the_day_it_becomes_free(ready, prefix):
    from wl_xpreproc.archive.auto_reclaim import waiting

    ready("ar7wait", 3)
    found = {key["subject"]: free_on for key, free_on in waiting(NOW, prefix=prefix)}
    assert found["ar7wait"] == NOW - datetime.timedelta(days=3) + datetime.timedelta(days=7)


def test_the_report_lines_say_what_was_freed_and_what_waits():
    from wl_xpreproc.archive.auto_reclaim import report_lines

    freed = [{"subject": "pico", "session_datetime": datetime.datetime(2027, 5, 1, 9, 0),
              "reclaimed_at": datetime.datetime(2027, 6, 1, 3, 0), "bytes_freed": 3 * 1024**3}]
    waiting = [({"subject": "nano", "session_datetime": datetime.datetime(2027, 5, 20, 9, 0)},
                datetime.datetime(2027, 6, 4, 10, 0))]
    assert report_lines(freed, waiting) == [
        "## Freed automatically (24 h) — 1", "",
        "- `pico` @ 2027-05-01 09:00 — 3.0 GiB, at 2027-06-01 03:00",
        "", "## Waiting on the grace before automatic freeing — 1", "",
        "- `nano` @ 2027-05-20 09:00 — free from 2027-06-04"]
    assert report_lines([], []) == ["## Freed automatically (24 h) — 0", "", "- none", "",
                                    "## Waiting on the grace before automatic freeing — 0", "", "- none"]



def test_a_refused_session_is_recorded_skipped_for_its_grace_and_others_freed(monkeypatch, tmp_path, ready, prefix):
    """The final review's I1: a session `free_session` refuses is recorded
    and skipped for a grace, so it never holds the queue, and the pass walks
    on until five are freed."""
    from wl_xpreproc.archive import auto_reclaim, scratch
    from wl_xpreproc.schema import archive

    for n, days in enumerate((30, 20, 10)):
        ready(f"ar8s{n}", days)
    calls = []

    def free(session_dir, key, nas_root, *, prefix, freed_by):
        calls.append(key["subject"])
        if key["subject"] == "ar8s0":
            raise scratch.Refused("a file changed on scratch since archiving")
        return 1

    monkeypatch.setattr(scratch, "free_session", free)
    monkeypatch.setattr(scratch, "recorded_session_dir", lambda key, prefix: tmp_path / key["subject"])
    monkeypatch.setattr("wl_xpreproc.archive.stage.share_unreachable", lambda root: None)
    freed, errors = auto_reclaim.auto_reclaim(tmp_path, prefix=prefix, now=NOW, limit=1)
    assert [c for c in calls if c.startswith("ar8s")] == ["ar8s0", "ar8s1"]
    assert [row["subject"] for row in freed] == ["ar8s1"] and len(errors) == 1
    assert len(archive.AutoReclaimRefusal & {"subject": "ar8s0"}) == 1
    assert "ar8s0" not in [k["subject"] for k in auto_reclaim.eligible(NOW, prefix=prefix)]


def test_an_unreachable_share_frees_nothing_and_says_so(monkeypatch, tmp_path):
    """The final review's M5: as `_archive_stage` does."""
    from wl_xpreproc.archive import auto_reclaim

    monkeypatch.setattr("wl_xpreproc.archive.stage.share_unreachable", lambda root: "the share is not mounted")
    monkeypatch.setattr(auto_reclaim, "eligible", lambda *a, **k: pytest.fail("nothing is read"))
    assert auto_reclaim.auto_reclaim(tmp_path, prefix="x", now=NOW) == (
        [], ["auto-reclaim: the share is not mounted; nothing freed"])


def test_the_daemons_stage_is_off_unless_asked_and_never_sinks_the_pass(monkeypatch, tmp_path):
    """The final review's I4 and M3: off, or without a NAS root, nothing runs
    and the count is None; on, it frees; a failure is an error line, never an
    exception out of the pass."""
    from wl_xpreproc import daemon
    from wl_xpreproc.archive import auto_reclaim

    monkeypatch.setattr(auto_reclaim, "auto_reclaim", lambda root, *, prefix: ([{"subject": "a"}], ["one refused"]))
    assert daemon._auto_reclaim_stage(tmp_path, enabled=False, prefix="x") == (None, [])
    assert daemon._auto_reclaim_stage(None, enabled=True, prefix="x") == (None, [])
    assert daemon._auto_reclaim_stage(tmp_path, enabled=True, prefix="x") == (1, ["one refused"])

    def broken(root, *, prefix):
        raise RuntimeError("the database went away")

    monkeypatch.setattr(auto_reclaim, "auto_reclaim", broken)
    assert daemon._auto_reclaim_stage(tmp_path, enabled=True, prefix="x") == (
        0, ["auto-reclaim: RuntimeError: the database went away"])
