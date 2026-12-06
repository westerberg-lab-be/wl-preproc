"""Shared helpers for tests that store probe positions (`PUT /positions`)."""

from __future__ import annotations

import datetime

_MINUTE = datetime.timedelta(minutes=1)


def put(key: dict, positions: list[dict], seq: int = 1, prefix: str = "t_", reopen: str | None = None) -> dict:
    """`responder.positions.put_positions` for the session `key`, sending `positions` at `seq`, with `reopen`'s
    reason when given one."""
    from wl_xpreproc.contracts.protocol import PositionsRequest
    from wl_xpreproc.responder.positions import put_positions

    body = {"subject": key["subject"], "session_datetime": key["session_datetime"], "positions_seq": seq,
            "positions": positions}
    if reopen is not None:
        body["reopen"] = {"reason": reopen}
    request = PositionsRequest.model_validate(body)
    return put_positions(request, prefix=prefix)


def seed_montage(key: dict, montage: dict, probes: list[dict] = (), status: str = "placed") -> None:
    """Store `montage` ({montage_id, start_s, end_s}) for the session `key` as the montage stage would list it:
    its `core.Montage` row, a `MontageProbe` and its `MontageSortableRun` rows for each of `probes` ({serial,
    insertion_number, sortable_runs, and optionally electrode_config_hash and probe_type}), and the session's
    `MontageDerivation` at `status`, inserted or updated, derived from the stored positions when there are some: its
    `positions_seq` theirs, and its `derived_seq` their `set_seq`.
    A montage row already stored is kept.

    Call it after the session's last daemon pass and its last `PUT /positions` before `accept()`: until a request
    is accepted, a pass derives the session again and replaces whatever does not match its own result, this
    montage with it."""
    from wl_xpreproc.responder.positions import stored_positions
    from wl_xpreproc.schema import core

    session = {"subject": key["subject"], "session_datetime": key["session_datetime"]}
    derivation = {**session, "positions_status": status,
                  "derived_at": datetime.datetime.now(datetime.UTC).replace(tzinfo=None)}
    positions = stored_positions(session)
    if positions is not None:
        derivation["positions_seq"], derivation["derived_seq"] = positions[0], positions[2]
    if core.MontageDerivation & session:
        core.MontageDerivation.update1(derivation)
    else:
        core.MontageDerivation.insert1(derivation)
    where = {**session, "montage_id": montage["montage_id"]}
    core.Montage.insert1({**where, "start_s": montage["start_s"], "end_s": montage["end_s"]}, skip_duplicates=True)
    core.MontageProbe.insert([
        {**where, "probe_serial": probe["serial"], "insertion_number": probe["insertion_number"],
         "electrode_config_hash": probe.get("electrode_config_hash"), "probe_type": probe.get("probe_type")}
        for probe in probes], skip_duplicates=True)
    core.MontageSortableRun.insert([{**where, "probe_serial": probe["serial"], "run_number": run}
                                    for probe in probes for run in probe["sortable_runs"]], skip_duplicates=True)


def listed_seq(key: dict) -> int | None:
    """The `positions_seq` the session's stored derivation lists (`GET /sessions`), which a request built from that
    listing names in `selection.positions_seq` (reopen-positions spec section 4.5); None with no derivation, or one
    derived with no positions. `key`'s `session_datetime` may be aware, or an ISO-8601 string, as a request carries
    it."""
    from wl_xpreproc.ingest import landing
    from wl_xpreproc.schema import core

    when = key["session_datetime"]
    if isinstance(when, str):
        when = datetime.datetime.fromisoformat(when)
    session = {"subject": key["subject"], "session_datetime": landing.to_naive_utc(when)}
    rows = (core.MontageDerivation & session).to_dicts()
    return None if not rows or rows[0]["positions_seq"] is None else int(rows[0]["positions_seq"])


def seed_group(key: dict, group: dict) -> None:
    """Store `group` ({group_id, serial, insertion_number, montage_ids, sortable_runs, and optionally
    electrode_config_hash, probe_type and n_electrodes}) for the session `key` as the montage stage would list it:
    its `core.SharedGroup` row, a `Member` for each of `montage_ids` and a `SortableRun` for each of
    `sortable_runs`. Its montages are seeded first (`seed_montage`), whose derivation lists it."""
    from wl_xpreproc.schema import core

    where = {"subject": key["subject"], "session_datetime": key["session_datetime"], "group_id": group["group_id"]}
    core.SharedGroup.insert1({**where, "probe_serial": group["serial"], "insertion_number": group["insertion_number"],
                              "electrode_config_hash": group.get("electrode_config_hash"),
                              "probe_type": group.get("probe_type"), "n_electrodes": group.get("n_electrodes")})
    core.SharedGroup.Member.insert([{**where, "montage_id": montage_id} for montage_id in group["montage_ids"]])
    core.SharedGroup.SortableRun.insert([{**where, "run_number": run} for run in group["sortable_runs"]])


def before_t0(key: dict, minutes: int = 10) -> datetime.datetime:
    """The session's stored `ClockReference.reference_time`, floored to its minute, less `minutes` (naive UTC)."""
    from wl_xpreproc.schema import timebase

    reference = (timebase.ClockReference & key).fetch1("reference_time")
    return reference.replace(second=0, microsecond=0) - minutes * _MINUTE


def land(tmp_path_factory, *, systems: tuple[str, ...], **update) -> dict:
    """`tests/schema/test_spikeglx_restart.py::_session` with `runs=True`, recording and landing `systems`
    (`("syncbox",)` for a session without ephys). `update` edits the CI recipe, and may name the
    `session_datetime` to land at (else 09:00 on the `session_id`'s date). Returns the session key."""
    from tests.schema.test_eye_populate import _land
    from wl_xpreproc.synth.recipe import CI_RECIPE, SessionRecipe
    from wl_xpreproc.synth.session import generate_session

    when = update.pop("session_datetime", None)
    recipe = SessionRecipe.model_validate(
        {**CI_RECIPE.model_dump(), "systems": list(systems), "runs": True, **update})
    root = tmp_path_factory.mktemp(recipe.subject)
    generate_session(root, recipe)
    when = when or datetime.datetime.fromisoformat(recipe.session_id[:10]).replace(hour=9)
    return _land(root, recipe, when, acquisition_systems=tuple(systems))


def passed(daemon, prefix: str, key: dict) -> dict:
    """One daemon pass, with no error naming the session's subject."""
    report = daemon.run_once(prefix=prefix)
    mine = [error for error in report["errors"] if key["subject"] in error]
    assert not mine, mine
    return report


def job(key: dict, idempotency_key: str, montage_id: int, **selection):
    """wl.works' request naming `montage_id`, asserting every run, with no probes: a canonical, or with
    `run_numbers` a derivative. It names the seq the session lists now (`listed_seq`) unless `selection` names
    another."""
    from wl_xpreproc.contracts.protocol import JobRequest, MetadataBundle
    from wl_xpreproc.schema import core

    runs = [{"run_number": row["run_number"], "start_s": row["run_start_time"], "end_s": row["run_stop_time"],
             "works_run_id": f"wr-{row['run_number']}"} for row in (core.Run & key).to_dicts(order_by="run_number")]
    return JobRequest(
        domain="neural", parameters={}, idempotency_key=idempotency_key,
        selection={"session_datetime": key["session_datetime"].replace(tzinfo=datetime.UTC),
                   "montage_id": montage_id, "positions_seq": listed_seq(key), **selection},
        metadata=MetadataBundle(runs=runs, probes=[], experimenter="jw", subject=key["subject"], task_types=[]))


def moved_probe_positions(key: dict, serial: str, other: str, *, serial_moved: bool = False) -> list[dict]:
    """`other` moves after run 1 (insertions 2 and 3) and `serial` stays in (insertion 1); with `serial_moved`,
    `serial` ends `moved` after run 1 too and insertion 4 starts after it. t = 0's minute touches every gap of these
    short sessions (`tests/schema/test_montage_stage.py`'s docstring), so each edge there names its gap."""
    t0 = before_t0(key, 0)
    positions = [
        {"serial": serial, "insertion_number": 1, "inserted_at": before_t0(key)},
        {"serial": other, "insertion_number": 2, "inserted_at": before_t0(key), "ended_at": t0, "end_kind": "moved",
         "ended_after_run": 1},
        {"serial": other, "insertion_number": 3, "inserted_at": t0, "inserted_after_run": 1},
    ]
    if serial_moved:
        positions[0] = {**positions[0], "ended_at": t0, "end_kind": "moved", "ended_after_run": 1}
        positions.append({"serial": serial, "insertion_number": 4, "inserted_at": t0, "inserted_after_run": 1})
    return positions


def fired_moved_probe(daemon, prefix: str, tmp_path_factory) -> dict:
    """A session of two probes, `other` moved after run 1 (`moved_probe_positions`), placed at `positions_seq` 1:
    montages 1 and 2, and group 1 over (1, 2) for `serial`. Canonicals are accepted on both montages and a
    derivative on montage 2 over run 2; nothing is built. Returns `{"key", "serial", "other", "canonicals":
    {1: activation key, 2: activation key}, "derivative": activation key}`."""
    from tests.identities import new_animal, new_serial
    from wl_xpreproc.responder.jobs import accept
    from wl_xpreproc.schema import core

    session = new_animal().session()
    serial, other = new_serial(), new_serial()
    key = land(tmp_path_factory, systems=("syncbox", "spikeglx"), subject=session.subject,
               session_id=session.session_id, session_datetime=session.session_datetime, probe_serial=serial,
               extra_probes=[{"serial": other, "part_number": "NP1032", "bank": 1}])
    passed(daemon, prefix, key)
    put(key, moved_probe_positions(key, serial, other), seq=1, prefix=prefix)
    passed(daemon, prefix, key)
    assert (core.MontageDerivation & key).fetch1("positions_status", "positions_seq") == ("placed", 1)
    assert sorted(int(i) for i in (core.Montage & key).to_arrays("montage_id")) == [1, 2]
    assert sorted(int(i) for i in (core.SharedGroup & key).to_arrays("group_id")) == [1]

    subject = key["subject"]
    canonicals = {montage_id: accept(job(key, f"{subject}-canonical-{montage_id}", montage_id), prefix=prefix)
                  for montage_id in (1, 2)}
    derivative = accept(job(key, f"{subject}-derivative-2", 2, run_numbers=[2]), prefix=prefix)
    return {"key": key, "serial": serial, "other": other, "canonicals": canonicals, "derivative": derivative}


def reopen_serial_moved(daemon, prefix: str, fired: dict) -> None:
    """`fired_moved_probe`'s session corrected: a reopen at seq 2 ("serial moved after run 1 too") with
    `moved_probe_positions(serial_moved=True)`, then one pass."""
    key = fired["key"]
    assert put(key, moved_probe_positions(key, fired["serial"], fired["other"], serial_moved=True), seq=2,
               prefix=prefix, reopen="serial moved after run 1 too") == {"positions_seq": 2, "changed": True}
    passed(daemon, prefix, key)


def reopen_moved_probe(daemon, prefix: str, tmp_path_factory) -> dict:
    """`fired_moved_probe`, then `reopen_serial_moved`. Returns `fired_moved_probe`'s dict."""
    fired = fired_moved_probe(daemon, prefix, tmp_path_factory)
    reopen_serial_moved(daemon, prefix, fired)
    return fired
