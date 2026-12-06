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
    from wl_preproc.nwb.publish import record_change
    from wl_preproc.schema import archive, core, pipeline, request, timebase
    from wl_preproc.schema import nwb as nwb_schema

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


def _eligible(prefix, **kwargs):
    from wl_preproc.archive.auto_reclaim import eligible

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
                                                 ("ar3force", {"tier": "D", "hold": "force"})])
def test_tier_d_held_and_forced_stay_manual(ready, prefix, subject, extra):
    """The requester's ruling of 2026-11-21; Review Focus 1: a force clears
    tier D for a person's `wlpp reclaim`, never for the daemon."""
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

    from wl_preproc.archive.scratch import free_session
    from wl_preproc.schema import archive

    assert inspect.signature(free_session).parameters["freed_by"].default == "person"
    assert "freed_by" in archive.ScratchReclamation.heading.secondary_attributes
