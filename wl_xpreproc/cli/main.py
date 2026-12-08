"""wlxpp entry point.

`wlxpp schemas export` writes JSON Schema for every frozen contract. wl.works
builds its half of the protocol against these, and its 18b tests run against a
fake wl-xpreproc — which is only possible if the contract is machine-readable.
The behaviour-camera project builds against the sidecar schema the same way.

The sync box log header is re-exported from wl-sync rather than redefined, so
there is one place to fetch every contract and only one definition of each.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import traceback
from pathlib import Path

from pydantic import BaseModel
from wl_sync.log import SyncBoxLogHeader

from wl_xpreproc.contracts.done import DoneMarker
from wl_xpreproc.contracts.manifest import SessionManifest
from wl_xpreproc.contracts.nwb_description import NwbDescription
from wl_xpreproc.contracts.protocol import (
    ActiveSetRequest,
    BehaviourRequest,
    BehaviourResults,
    HealthResponse,
    JobRequest,
    NwbListing,
    PositionsRequest,
    SessionListing,
)
from wl_xpreproc.contracts.sidecar import BehaviorCameraSidecar

# `wl_xpreproc.schema.__init__` is deliberately import-cheap (a constant and
# nothing else), so this costs no datajoint import for `wlxpp schemas export`.
from wl_xpreproc.schema import DEFAULT_PREFIX

EXPORTED_MODELS: dict[str, type[BaseModel]] = {
    "session_manifest": SessionManifest,
    "done_marker": DoneMarker,
    "behavior_camera_sidecar": BehaviorCameraSidecar,
    "syncbox_log_header": SyncBoxLogHeader,
    "health_response": HealthResponse,
    "job_request": JobRequest,
    "nwb_description": NwbDescription,
    "active_set_request": ActiveSetRequest,
    "nwb_listing": NwbListing,
    "session_listing": SessionListing,
    "positions_request": PositionsRequest,
    "behaviour_request": BehaviourRequest,
    "behaviour_results": BehaviourResults,
}


def export_schemas(out_dir: Path) -> list[Path]:
    """Write one JSON Schema per contract. Deterministic: sorted keys and a
    stable indent, so a committed export does not churn between runs."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, model in EXPORTED_MODELS.items():
        path = out_dir / f"{name}.json"
        schema = model.model_json_schema()
        schema.setdefault("title", model.__name__)
        path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written.append(path)
    return written


def tcp_port(value: str) -> int:
    """`--port`'s `type=`: an int in 0-65535, refused by argparse at parse
    time if it is not.

    Named `tcp_port` because argparse puts a `type=` callable's `__name__`
    into its own message for a non-integer ("invalid tcp_port value: 'x'").

    Without this, `--port 99999` and `--port -1` both reached
    `socket.bind()` four frames inside `socketserver` and came out as
    `OverflowError: bind(): port must be 0-65535.` plus a traceback and exit
    1 — a plausible typo in the very systemd unit the `--port`-required
    ruling exists to protect, answered with an interpreter dump. `0` stays
    legal: it asks the OS for an ephemeral port, which is what the responder
    tests bind with.
    """
    port = int(value)  # argparse turns a ValueError here into its own message
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"{value} is not a TCP port (must be 0-65535)")
    return port


def _session_key_from_dir(session_dir: Path) -> dict:
    """`(subject, session_datetime)` for the session at `session_dir`, read
    from its own manifest.

    `--session` names a session DIRECTORY for `archive`, `reclaim` and `hold`
    alike, the same thing `archive_session`'s own first parameter takes --
    not a bare id. `wl_sync.session.SessionId` (what a bare id like
    "2027-03-14_01" parses to) carries only a date and an index, never a
    subject or a time-of-day, so a string in that shape alone cannot resolve
    to the `(subject, session_datetime)` a database row is keyed on; the
    directory's manifest already carries both.

    Built through `manifest_session_key` -- the identical derivation
    `ingest/landing.py::land_session` uses to write the `pipeline.Session`
    row in the first place -- rather than re-deriving the two fields here, so
    a session identified this way and one already landed by `wlxpp ingest`
    resolve to the exact same row rather than two keys that merely look
    alike.
    """
    from wl_xpreproc.contracts.manifest import SessionManifest
    from wl_xpreproc.contracts.paths import MANIFEST_FILENAME
    from wl_xpreproc.ingest.landing import manifest_session_key

    manifest = SessionManifest.from_yaml(
        (session_dir / MANIFEST_FILENAME).read_text(encoding="utf-8")
    )
    return manifest_session_key(manifest)


def _staged_entries(
    prefix: str = DEFAULT_PREFIX, nas_root: Path | None = None
) -> list[TapeEntry] | None:
    """Verified artifacts, shaped for `staging_manifest`.

    The "every file verified" predicate this wraps is NOT re-derived here --
    it lives once, at `cli/report.py::_verified_archives`, which this design
    spec section 3.2's report section and this command both need identically
    (a session `tape-manifest` stages for a cartridge and a session whose rig
    may clear its copy are the same fact, read for two different audiences).
    `main.py` already imports from `report.py` for the `report` subcommand
    below, so this adds no new edge, just a second name crossing it.

    Returns `None`, not `[]`, when `nas_root` is not given -- propagated
    straight from `_verified_archives`' own fail-closed contract (Task 10
    whole-branch review, BLOCKING fix 2: the completion sentinel could not
    be confirmed on the NAS for anything, so nothing is "verified" here
    either). The `tape-manifest` dispatch below prints this distinctly from
    `staging_manifest([])`'s own "No sessions are staged for tape." --
    "not checked" and "checked, genuinely zero" must never read the same.
    """
    from wl_xpreproc.archive.tape import TapeEntry
    from wl_xpreproc.cli.report import _verified_archives

    verified = _verified_archives(prefix=prefix, nas_root=nas_root)
    if verified is None:
        return None
    return [
        TapeEntry(
            session_id=f"{row['subject']} @ {row['session_datetime']:%Y-%m-%d %H:%M:%S}",
            artifact_path=row["archive_path"],
            bytes=row["compressed_bytes"],
            manifest_digest=row["manifest_digest"],
        )
        for row in verified
    ]


def _add_nidq_timezone(subparser: argparse.ArgumentParser) -> None:
    """`--nidq-timezone`: the lab's NI machine's time zone, which SpikeGLX's
    `fileCreateTime` is local time in (design spec
    `2026-10-18-training-records-and-backup-clock-design.md`, amendment 46).
    Unset, an NI-timed file's t = 0 never comes from it. Taken by the
    daemon's pass, which works each session's t = 0 out once with it and
    stores it (`timebase.ClockReference`). Not by `wlxpp nwb build`, which
    reads the stored value and could do nothing with a zone (the
    controller's ruling P9): re-timing a session is deleting its row and
    running a pass with the zone (`docs/ops/lab-host-protocol.md`)."""
    subparser.add_argument("--nidq-timezone", default=None, metavar="IANA_NAME",
                           help="the NI machine's time zone, such as America/New_York, with which this pass "
                                "stores each new session's t = 0; a session already stored keeps its own")


def _set_nidq_timezone(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """`--nidq-timezone` given, set as the session clock's zone before
    anything else runs; an unknown zone exits 2, naming it."""
    if args.nidq_timezone is None:
        return
    from wl_xpreproc.timebase.clock import set_nidq_timezone

    try:
        set_nidq_timezone(args.nidq_timezone)
    except ValueError as error:
        parser.error(f"--nidq-timezone: {error}")


def _add_with_detector(subparser: argparse.ArgumentParser) -> None:
    """`--with-detector`, an opt-in detector run in this process (scaling
    design spec section 5, amendment 6; BMD is off by default). Its name is
    checked once parsed (`_request_detectors`), so a command that runs no
    detector never imports the registry (the older minors' b9)."""
    subparser.add_argument("--with-detector", action="append", default=[], metavar="NAME",
                           help="also run this opt-in detector")


def _request_detectors(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """The opt-in detectors asked for, requested for this process; one that is
    not opt-in exits 2, naming it."""
    from wl_xpreproc.eye.detect import registry

    try:
        registry.request(args.with_detector)
    except ValueError as error:
        parser.error(f"--with-detector: {error}")


def absolute_path(text: str) -> Path:
    """An NWB root, absolute: a file's recorded path must not depend on where
    the command was run (the older minors' b42)."""
    return Path(text).resolve()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wlxpp")
    subparsers = parser.add_subparsers(dest="group", required=True)

    schemas = subparsers.add_parser("schemas", help="contract schema tools")
    schemas_sub = schemas.add_subparsers(dest="action", required=True)
    export = schemas_sub.add_parser("export", help="write JSON Schema for every contract")
    export.add_argument("--out", default="docs/schemas", type=Path)

    synth = subparsers.add_parser("synth", help="synthetic session tools")
    synth_sub = synth.add_subparsers(dest="action", required=True)
    generate = synth_sub.add_parser("generate", help="write a synthetic session")
    generate.add_argument("--out", required=True, type=Path)
    # Choices come from RECIPES, not a literal list. They were two copies until
    # Phase 1c-4, and they drifted the moment a fourth recipe was added: "eye"
    # existed, `generate_session` handled it, and the CLI rejected it as an
    # invalid choice. Importing here costs an import of `recipe` at parser
    # construction, which is pydantic but not NumPy — the lazy import below is
    # what keeps the generator's real weight off `wlxpp schemas export`.
    from wl_xpreproc.synth.recipe import RECIPES

    generate.add_argument("--profile", choices=sorted(RECIPES), default="ci")

    # The detector request is per process, so `doctor` and `nwb build` take
    # it too (the older minors' b10).
    _add_with_detector(subparsers.add_parser("doctor", help="check this host's readiness"))

    delete = subparsers.add_parser("delete", help="delete a session's rows from a stage down")
    delete.add_argument("--session", required=True)
    delete.add_argument("--from-stage", required=True)
    delete.add_argument("--no-dry-run", action="store_true")
    delete.add_argument("--confirm", default=None)

    daemon_p = subparsers.add_parser("daemon", help="run the populate daemon once")
    # DEFAULT_PREFIX, not a second literal: the prefix carries its own
    # separator and a copy here is exactly how `wlxpplab` would come back.
    daemon_p.add_argument("--prefix", default=DEFAULT_PREFIX)
    # All three OPTIONAL, unlike `archive_p`'s own `--nas-root`/`--host`/
    # `--share` below -- Controller ruling F. `archive_session` needs all
    # three to publish anywhere, but the NAS this would publish to does not
    # exist yet: a daemon stage that REQUIRED them would make `wlxpp daemon`
    # unrunnable today, which is worse than the stage not existing. Absent,
    # `run_once` skips the archival stage entirely and says so in its
    # returned dict -- see the `daemon` dispatch below. `type=Path`, not a
    # bare string, for the identical reason `archive_p.add_argument
    # ("--nas-root", ..., type=Path)` already uses it: every caller
    # downstream (`nas_root_for_subject`, `record_archive_outcome`) does path
    # arithmetic on it.
    daemon_p.add_argument("--nas-root", type=Path, default=None)
    # Automatic reclamation (design spec `2026-12-06-auto-reclaim-design.md`):
    # off by default; frees at most 5 sessions a pass, each 7 days after its
    # canonical was published, through `free_session`.
    daemon_p.add_argument("--auto-reclaim", action="store_true",
                          help="free sessions whose every reclamation check passes, 7 days after publication")
    daemon_p.add_argument("--host", default=None)
    daemon_p.add_argument("--share", default=None)
    # The behaviour job (design spec `2026-12-07-behaviour-job-design.md`
    # section 5.1): absent, the stage is skipped and says so. Auto analysis
    # is off unless asked, and needs the root.
    daemon_p.add_argument("--behaviour-root", type=absolute_path, default=None,
                          help="run behaviour jobs, keeping clones, environments and results here")
    daemon_p.add_argument("--auto-analyse", action="store_true",
                          help="queue a behaviour job for every written, placed canonical file")
    daemon_p.add_argument("--behaviour-timeout", type=float, default=1800.0,
                          help="seconds wlxe may run before it is killed (default 1800)")
    # Optional like `--nas-root`: absent, the NWB builder stage is skipped
    # and says so (design spec `2026-09-28-nwb-builder-design.md` section 2).
    daemon_p.add_argument("--nwb-root", type=absolute_path, default=None)
    # Publishing (design spec `2026-09-29-nwb-publishing-design.md` section
    # 3): each share as where it is mounted here and its name, the NAS named
    # by `--host`. Without the slow share, publishing is skipped.
    daemon_p.add_argument("--nwb-slow-root", type=absolute_path, default=None)
    daemon_p.add_argument("--nwb-slow-share", default=None)
    daemon_p.add_argument("--nwb-fast-root", type=absolute_path, default=None)
    daemon_p.add_argument("--nwb-fast-share", default=None)
    # Free space moves to the fast share leave; unset, a tenth of the share.
    daemon_p.add_argument("--nwb-fast-headroom-gb", type=float, default=None)
    _add_with_detector(daemon_p)
    _add_nidq_timezone(daemon_p)

    nwb_p = subparsers.add_parser("nwb", help="NWB export")
    nwb_sub = nwb_p.add_subparsers(dest="action", required=True)
    nwb_build = nwb_sub.add_parser("build", help="build one activation's NWB file and record it")
    _add_with_detector(nwb_build)
    nwb_build.add_argument("--subject", required=True)
    nwb_build.add_argument("--session-datetime", required=True, type=datetime.datetime.fromisoformat)
    nwb_build.add_argument("--montage-id", required=True, type=int)
    nwb_build.add_argument("--activation-id", required=True, type=int)
    nwb_build.add_argument("--nwb-root", required=True, type=absolute_path)
    nwb_build.add_argument("--prefix", default=DEFAULT_PREFIX)

    ingest_parser = subparsers.add_parser("ingest", help="scan a storage root once")
    ingest_parser.add_argument("--root", required=True, help="directory holding session dirs")
    ingest_parser.add_argument("--prefix", default=DEFAULT_PREFIX)
    ingest_parser.add_argument(
        "--no-verify",
        action="store_true",
        help="skip checksum verification; records integrity as 'skipped' rather than "
        "claiming a check that did not run",
    )

    report_parser = subparsers.add_parser("report", help="write the daily status report")
    report_parser.add_argument("--root", required=True, help="directory holding session dirs")
    report_parser.add_argument("--out", default="/var/lib/wlxpp/reports")
    report_parser.add_argument("--prefix", default=DEFAULT_PREFIX)
    # Optional, matching `wlxpp daemon`'s own `--nas-root` (Controller ruling
    # F) for the identical reason: the NAS does not exist yet, so a report
    # that REQUIRED it would be unrunnable today. Absent, `_verified_archives`
    # cannot confirm the completion sentinel for anything and fails closed
    # (Task 10 whole-branch review, BLOCKING fix 2) -- "Sessions whose rig
    # may clear its copy" prints "not checked" rather than a fabricated zero.
    report_parser.add_argument("--nas-root", type=Path, default=None)

    # No section citation in the help string itself, deliberately (Task 10
    # whole-branch review, round 3): "parent spec section 8/9" was wrong --
    # neither §8 (NWB export and archival) nor §9 (Testing strategy) mentions
    # the responder at all. The real citation is parent spec §11
    # ("Integration with wl.works"), named directly by its own §3.1
    # component table (row 4, "Responder" ... "(§11)") -- verified by
    # reading §11 itself, not merely trusted from that cross-reference. A
    # wrong section number shipped in `--help` output is worse than none,
    # and this specific string has now been wrong twice; dropping the
    # reference here removes the citation-staleness risk from this one
    # user-facing string rather than re-deriving a number a future edit to
    # either document can silently break again. The full protocol reasoning
    # lives in §11 for anyone who goes looking, and in the protocol
    # document itself (Task 10).
    responder_parser = subparsers.add_parser(
        "responder", help="run the HTTP responder wl.works polls"
    )
    # No default -- controller ruling for Task 9: the port must be stated
    # identically in the systemd unit, the protocol document (Task 10) and
    # whatever wl.works is configured with, and a default invites two of
    # those three to disagree silently.
    # `type=tcp_port`, not `type=int`: see that function. An out-of-range
    # port is refused here, by argparse, in argparse's own words -- not
    # forty lines later as an OverflowError traceback out of socketserver.
    responder_parser.add_argument(
        "--port", required=True, type=tcp_port, help="TCP port to bind (0-65535)"
    )
    responder_parser.add_argument("--root", required=True, help="directory holding session dirs")
    responder_parser.add_argument("--prefix", default=DEFAULT_PREFIX)
    responder_parser.add_argument("--behaviour-root", type=absolute_path, default=None,
                                  help="the behaviour job's root: serve its results and publish its action")

    behaviour_p = subparsers.add_parser("behaviour", help="the behaviour job")
    behaviour_sub = behaviour_p.add_subparsers(dest="behaviour_command", required=True)
    rerun_p = behaviour_sub.add_parser("rerun", help="queue one more behaviour job for a file")
    rerun_p.add_argument("subject")
    rerun_p.add_argument("session_datetime", help="the session's start, as ISO 8601")
    rerun_p.add_argument("montage_id", type=int)
    rerun_p.add_argument("activation_id", type=int)
    rerun_p.add_argument("--prefix", default=DEFAULT_PREFIX)

    archive_p = subparsers.add_parser("archive", help="compress and verify a session")
    archive_p.add_argument("--session", required=True, help="path to the session directory")
    archive_p.add_argument("--nas-root", required=True, type=Path)
    archive_p.add_argument("--host", required=True)
    archive_p.add_argument("--share", required=True)
    archive_p.add_argument("--prefix", default=DEFAULT_PREFIX)

    reclaim_p = subparsers.add_parser(
        "reclaim", help="preview, or perform, freeing a session's scratch copy"
    )
    reclaim_p.add_argument("--session", required=True, help="path to the session directory")
    # `--no-dry-run` + `--confirm`, not the brief's own `--dry-run` (Controller
    # ruling B): `--dry-run store_true default=True` can never be turned off
    # -- passing the flag sets True, omitting it leaves the default True.
    # This is the same shape `delete` already uses (cli/main.py, `delete`
    # parser above) so the two guardrails teach one convention, not two.
    reclaim_p.add_argument("--no-dry-run", action="store_true")
    reclaim_p.add_argument("--confirm", default=None)
    # Required with --no-dry-run, ignored otherwise: the preview stays cheap
    # and never reads the NAS, and a real reclamation proves the NAS copy
    # before it deletes anything (2026-09-26 rehydration design, section 3).
    reclaim_p.add_argument("--nas-root", type=Path, default=None)
    reclaim_p.add_argument("--prefix", default=DEFAULT_PREFIX)

    without_p = subparsers.add_parser(
        "land-without", help="land a stalled session without a system whose transfer never finished"
    )
    without_p.add_argument("--session", required=True, help="path to the session directory")
    without_p.add_argument("--system", required=True, help="a listed system, or xcon for the rig's record")
    without_p.add_argument("--actor", required=True)
    without_p.add_argument("--reason", required=True)
    without_p.add_argument("--prefix", default=DEFAULT_PREFIX)

    hold_p = subparsers.add_parser("hold", help="block or force reclamation")
    hold_p.add_argument("--session", required=True, help="path to the session directory")
    hold_p.add_argument("--verdict", choices=("hold", "force"), required=True)
    hold_p.add_argument("--actor", required=True)
    hold_p.add_argument("--reason", required=True)
    hold_p.add_argument("--prefix", default=DEFAULT_PREFIX)
    # As for `rehydrate`: only when two landed sessions were recorded at one
    # path, which can happen once one of them is freed.
    hold_p.add_argument("--subject", default=None)
    hold_p.add_argument(
        "--session-datetime", default=None, type=datetime.datetime.fromisoformat,
        help="with --subject, when one subject has two sessions at the path",
    )

    rehydrate_p = subparsers.add_parser(
        "rehydrate", help="restore a reclaimed session from its NAS artifact"
    )
    rehydrate_p.add_argument(
        "--session", required=True,
        help="the session directory, exactly as ingest recorded it",
    )
    rehydrate_p.add_argument("--nas-root", required=True, type=Path)
    rehydrate_p.add_argument("--prefix", default=DEFAULT_PREFIX)
    # Only needed when two landed sessions were recorded at one path -- which
    # freeing makes possible; the refusal names both when it is.
    rehydrate_p.add_argument("--subject", default=None)
    rehydrate_p.add_argument(
        "--session-datetime", default=None, type=datetime.datetime.fromisoformat,
        help="with --subject, when one subject has two sessions at the path",
    )

    clocks_p = subparsers.add_parser("clocks", help="each session's clock")
    clocks_sub = clocks_p.add_subparsers(dest="action", required=True)
    # Amendment 48: once, at part 3b-1's deploy.
    backfill_p = clocks_sub.add_parser(
        "backfill", help="give the sync box's clock to every session timed before its clock was recorded (once)")
    backfill_p.add_argument("--prefix", default=DEFAULT_PREFIX)

    tape_p = subparsers.add_parser("tape-manifest", help="list sessions staged for tape")
    # Absent from the brief's own Step 3 snippet, which reads `args.prefix`
    # in the `tape-manifest` dispatch branch with no `add_argument` for it
    # anywhere -- the identical `AttributeError`-on-first-run shape
    # Controller ruling C names for `archive`'s `--nas-root`/`--host`/
    # `--share`, just not one of the five rulings that already lists it.
    tape_p.add_argument("--prefix", default=DEFAULT_PREFIX)
    # Optional, matching `wlxpp report`'s own `--nas-root` and for the
    # identical reason (Controller ruling F's pattern): absent,
    # `_staged_entries` cannot confirm the completion sentinel on the NAS
    # for anything and fails closed (Task 10 whole-branch review, BLOCKING
    # fix 2).
    tape_p.add_argument("--nas-root", type=Path, default=None)

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # `exc.code or 2` was wrong for the one status argparse raises that is
        # not a failure: `--help` and `--version` exit 0, and `0 or 2` is 2, so
        # EVERY subcommand's --help returned 2. Enough to fail a wrapper or a CI
        # step written as `wlxpp --help || exit 1`, and enough to make the
        # protocol document's exit-code table describe a bug. `None` (a bare
        # `raise SystemExit`) still means 2; argparse's own usage errors already
        # carry 2 themselves.
        return 2 if exc.code is None else int(exc.code)
    # An opt-in detector asked for is requested once parsed, before anything
    # runs, and a name that is not one is a usage error like any other: 2.
    if hasattr(args, "with_detector"):
        try:
            _request_detectors(parser, args)
        except SystemExit as exc:
            return 2 if exc.code is None else int(exc.code)

    if args.group == "schemas" and args.action == "export":
        for path in export_schemas(args.out):
            print(path)
        return 0

    if args.group == "synth" and args.action == "generate":
        # Imported lazily: the generator pulls in NumPy, and `wlxpp schemas
        # export` has no reason to pay for it.
        from wl_xpreproc.synth.recipe import RECIPES
        from wl_xpreproc.synth.session import generate_session

        recipe = RECIPES[args.profile]
        args.out.mkdir(parents=True, exist_ok=True)
        truth = generate_session(args.out, recipe)
        print(f"{args.out / recipe.session_id}: {len(truth.trials)} trials")
        return 0

    if args.group == "doctor":
        from wl_xpreproc.cli.doctor import run_checks

        failures = run_checks()
        return 1 if failures else 0

    if args.group == "delete":
        from wl_xpreproc.cli.deleting import plan_cascade

        cascade = plan_cascade(args.session, args.from_stage)
        print(f"cascade from {args.from_stage} for session {args.session}:")
        for line in cascade:
            print(f"  {line}")
        if not args.no_dry_run:
            print("\nthis was a DRY RUN — nothing was deleted.")
            print("re-run with --no-dry-run --confirm <session-id> to proceed.")
            return 0
        if args.confirm != args.session:
            print("\nrefusing: --confirm must repeat the session id exactly.")
            return 2
        print("\nthis build never performs a real delete (see the design spec, "
              "section 10): the cascade above is preview-only.")
        return 0

    if args.group == "archive":
        from wl_xpreproc.archive.stage import (
            archive_session,
            nas_root_for_subject,
            record_archive_outcome,
            share_unreachable,
        )

        # Before anything touches the NAS or the prior archive row: an
        # unmounted share is refused, never written to.
        reason = share_unreachable(args.nas_root)
        if reason:
            print(f"refusing: {reason}.")
            return 2

        session_dir = Path(args.session)
        # Key first, before `archive_session` runs: the NAS publish path
        # below is namespaced by subject, which the CLI knows before
        # publishing happens, not only after.
        key = _session_key_from_dir(session_dir)
        outcome = archive_session(
            session_dir, nas_root_for_subject(args.nas_root, key), key, prefix=args.prefix
        )
        for verdict in outcome.verdicts:
            if not verdict.matched:
                print(f"MISMATCH {verdict.relative_path}")
        print("verified" if outcome.all_matched else "NOT verified")

        # The database bookkeeping is split across two functions in
        # `archive/stage.py` now, not inline here (corrected 2026-08-27,
        # Task 10 whole-branch review round 3: this comment used to send a
        # reader to `record_archive_outcome` for "why the delete is
        # unconditional", but that function no longer deletes anything --
        # its own docstring now opens with "Does NOT delete a stale prior
        # row itself"). `archive_session` (already called above) invalidates
        # any stale prior `ArchiveArtifact` row itself, at the exact moment
        # it is about to start mutating the NAS -- see that function's own
        # comment for the "not earlier, not later" reasoning: a fault
        # reading SCRATCH, before any NAS mutation, must leave a still-good
        # prior row alone, while anything reaching the first NAS mutation
        # must not. `record_archive_outcome` (below) then writes a fresh
        # `ArchiveArtifact` row, with its `ArchiveVerification` children,
        # only when `outcome.all_matched`. Both functions are the one shared
        # body `wl_xpreproc.daemon`'s archival stage (Task 10) also calls,
        # rather than a second, divergent implementation of the same
        # sequence.
        archive_path = record_archive_outcome(
            key, outcome, args.nas_root, args.host, args.share, prefix=args.prefix
        )

        if not outcome.all_matched:
            return 1

        print(
            f"archived: {key['subject']} @ {key['session_datetime']} -> "
            f"{args.host}:{args.share}/{archive_path}"
        )
        return 0

    if args.group == "reclaim":
        from wl_xpreproc.archive import reclaim as archive_reclaim
        from wl_xpreproc.archive.scratch import (
            Refused,
            free_session,
            refuse_leftovers,
            scratch_state,
        )
        from wl_xpreproc.archive.verify import _expected_digests

        session_dir = Path(args.session)
        # Checked BEFORE the `is_dir()` guard below, not after: an interrupted
        # removal (a commit that then fails to `rmtree` the now-empty staging
        # directory, or a rename that succeeds but the commit after it fails)
        # leaves `session_dir` gone and a staging directory holding the
        # session sitting right next to it. `is_dir()` alone cannot tell that
        # apart from a CLEAN reclamation and would refuse with "already
        # reclaimed?" -- true, but not the thing spec section 4 requires the
        # next `wlxpp reclaim` to name (Task 5 review, finding 1).
        try:
            refuse_leftovers(session_dir)
        except Refused as exc:
            print(f"refusing: {exc}")
            return 1
        if not session_dir.is_dir():
            print(
                f"refusing: {session_dir} is not a directory -- already reclaimed? "
                f"`wlxpp rehydrate --session {session_dir} --nas-root <mount>` brings "
                "a reclaimed session back."
            )
            return 1
        key = _session_key_from_dir(session_dir)
        # `_expected_digests` (package-internal, underscored) rather than a
        # second walk of the DONE markers: it is the one place this
        # repository counts a session's expected files (`archive/verify.py`),
        # and re-deriving the count a second way here risks silently
        # disagreeing with what `verify_store` itself checked against.
        from wl_xpreproc.ingest.landing import waived_systems

        expected_file_count = len(_expected_digests(session_dir, waived_systems(key, prefix=args.prefix)))
        predicate = archive_reclaim.reclaim_conditions(
            key, expected_file_count, prefix=args.prefix
        )

        print(f"reclaim preview for session {key['subject']} @ {key['session_datetime']}:")
        # Every condition, not merely the blocking ones -- design spec
        # section 5.2's own words: "A named list, not a boolean." (Review
        # round: an earlier version of this comment misquoted this as "a
        # NAMED LIST, not a verdict", a quotation that appears in no source
        # -- exactly the falsehood class this project's own CLAUDE.md
        # already names once.) The same reason `blocking()` alone is not
        # enough for `wlxpp reclaim`'s own preview: a reader must be able to
        # tell "this passed" from "this was never evaluated", which only
        # printing every row can show.
        for condition in predicate.conditions:
            if condition.passed:
                status = "OK"
            elif condition.overridable and predicate.forced:
                # Failed, and a person overrode it on the record -- which is
                # not the same thing as passing, so it must not print as OK
                # (2026-09-26 rehydration design, section 2).
                status = "OVERRIDDEN by force"
            else:
                status = "BLOCKED"
            detail = f" -- {condition.detail}" if condition.detail else ""
            print(f"  [{status}] {condition.name}{detail}")

        would_free = sum(p.stat().st_size for p in session_dir.rglob("*") if p.is_file())
        verdict = "reclaimable" if archive_reclaim.reclaimable(predicate) else "NOT reclaimable"
        print(f"\n{verdict} -- would free {would_free} bytes from {session_dir} if it were.")

        if not args.no_dry_run:
            print("\nthis was a DRY RUN — nothing was freed.")
            print(
                "the NAS proof (sentinel, digest, every file rebuilt) runs only on "
                "a real reclamation."
            )
            print("re-run with --no-dry-run --confirm <session> --nas-root <mount> to proceed.")
            return 0
        if args.confirm != args.session:
            # "session path", not "session id": `--session` names a
            # directory here (this file's own `--session` help text says so),
            # never a bare id -- review round: an earlier version of this
            # message copied `wlxpp delete`'s wording verbatim, which is
            # accurate for THAT command's own `--session` but not this one's.
            print("\nrefusing: --confirm must repeat the session path exactly.")
            return 2
        if args.nas_root is None:
            print(
                "\nrefusing: a real reclamation needs --nas-root, to prove the "
                "archive before deleting anything."
            )
            return 2
        # A person frees scratch here; the daemon frees only with
        # --auto-reclaim, only what every condition clears unforced, and
        # through the same `free_session` (design spec
        # `2026-12-06-auto-reclaim-design.md`). Everything that must be
        # true before deleting is checked inside `free_session`, not here, so
        # no caller can skip it.
        try:
            freed = free_session(session_dir, key, args.nas_root, prefix=args.prefix)
        except Refused as exc:
            print(f"\nrefusing: {exc}")
            return 1
        except Exception:
            # Failed after the checks passed -- in the record-and-rename, or
            # removing the staged copy. Say what is on disk now, then the
            # details; never a bare traceback an operator has to decode.
            print(
                f"\nfailed part-way; the NAS copy was only read. {scratch_state(session_dir)} "
                "Details follow."
            )
            traceback.print_exc()
            return 1
        print(
            f"\nfreed {freed} bytes: {session_dir} is gone. "
            f"`wlxpp rehydrate --session {session_dir} --nas-root <mount>` brings it back."
        )
        return 0

    if args.group == "rehydrate":
        from wl_xpreproc.archive.rehydrate import (
            NotRestored,
            RestoredButUnrecorded,
            rehydrate_session,
        )
        from wl_xpreproc.archive.scratch import Refused, scratch_state

        try:
            outcome = rehydrate_session(
                Path(args.session),
                args.nas_root,
                prefix=args.prefix,
                subject=args.subject,
                session_datetime=args.session_datetime,
            )
        except Refused as exc:
            print(f"refusing: {exc}")
            return 1
        except NotRestored as exc:
            # The same line `wlxpp archive` prints per failing file.
            for verdict in exc.verdicts:
                print(f"MISMATCH {verdict.relative_path}")
            # What is left on scratch is read from the disk, not assumed: the
            # staging directory is removed with `ignore_errors=True`, which can
            # fail silently.
            print(
                "NOT restored -- the NAS artifact is untouched. "
                f"{scratch_state(Path(args.session))}"
            )
            return 1
        except RestoredButUnrecorded as exc:
            print(
                f"restored but NOT recorded: {exc.session_path} holds the verified files, "
                "but the `ScratchRehydration` row did not commit, so the daemon still "
                "treats the session as freed and skips it. To record it: move that "
                "directory OUT of the scratch root (inside it, the watcher would take it "
                "for a new session), run `wlxpp rehydrate` again, and delete the moved "
                "copy once that reports success. Details follow."
            )
            traceback.print_exc()
            return 1
        except Exception:
            print(
                "failed part-way; the NAS artifact is untouched. "
                f"{scratch_state(Path(args.session))} Details follow."
            )
            traceback.print_exc()
            return 1
        print(f"rehydrated: {outcome.session_dir} ({outcome.bytes_written} bytes)")
        return 0

    if args.group == "land-without":
        # Design spec `2026-10-18-training-records-and-backup-clock-design.md`
        # section 5, decision 10: one command, recorded with who and why.
        from wl_xpreproc.ingest.without import Refused, land_without

        try:
            outcome = land_without(Path(args.session), args.system, actor=args.actor, reason=args.reason,
                                   prefix=args.prefix)
        except Refused as exc:
            print(f"refusing: {exc}")
            return 1
        print(f"{args.session}: landing without {args.system}, by {args.actor}: {outcome}")
        return 0

    if args.group == "hold":
        from wl_xpreproc.ingest import landing
        from wl_xpreproc.schema import archive as archive_schema

        session_dir = Path(args.session)
        if session_dir.is_dir():
            key = _session_key_from_dir(session_dir)
        else:
            # A freed session has no manifest on scratch to read its key
            # from, and a hold or force on one is meaningful: the latest
            # verdict still governs after it is rehydrated. Found by the path
            # ingest recorded, as `wlxpp rehydrate` finds it (the rehydration
            # handoff's parked follow-up 6).
            from wl_xpreproc.archive.rehydrate import session_for_path
            from wl_xpreproc.archive.scratch import Refused

            try:
                key = session_for_path(
                    session_dir,
                    prefix=args.prefix,
                    subject=args.subject,
                    session_datetime=args.session_datetime,
                )
            except Refused as exc:
                print(f"refusing: {exc}")
                return 1
        archive_schema.activate(prefix=args.prefix)
        held_at = landing.to_naive_utc(datetime.datetime.now(datetime.UTC))
        archive_schema.ReclamationHold.insert1(
            {
                **key,
                "held_at": held_at,
                "actor": args.actor,
                "verdict": args.verdict,
                "reason": args.reason,
            }
        )
        print(
            f"{args.verdict}: {key['subject']} @ {key['session_datetime']} "
            f"recorded by {args.actor} at {held_at:%Y-%m-%d %H:%M:%S} -- {args.reason}"
        )
        return 0

    if args.group == "clocks" and args.action == "backfill":
        from wl_xpreproc.daemon import activate_all
        from wl_xpreproc.schema import timebase

        activate_all(prefix=args.prefix)
        count = timebase.backfill_session_clocks()
        print(f"{count} session{'' if count == 1 else 's'} given the sync box's clock (amendment 48's back-fill)")
        return 0

    if args.group == "tape-manifest":
        from wl_xpreproc.archive.tape import staging_manifest

        entries = _staged_entries(prefix=args.prefix, nas_root=args.nas_root)
        if entries is None:
            print(
                "not checked: no --nas-root given; the completion sentinel "
                "could not be confirmed on the NAS for any session, so "
                "nothing is listed as staged until it can be."
            )
            return 0
        print(staging_manifest(entries))
        return 0

    if args.group == "nwb" and args.action == "build":
        from wl_xpreproc.daemon import activate_all
        from wl_xpreproc.nwb.build import build, record
        from wl_xpreproc.schema import nwb as nwb_schema

        from wl_xpreproc.archive import scratch
        from wl_xpreproc.nwb.gather import readiness
        from wl_xpreproc.nwb.lock import Busy, exclusive
        from wl_xpreproc.schema import request as request_schema

        activate_all(prefix=args.prefix)
        # Under the daemon's NWB lock (`nwb/lock.py`): a build beside a pass
        # would record the same activation twice.
        try:
            with exclusive(args.prefix):
                key = {"subject": args.subject, "session_datetime": args.session_datetime,
                       "montage_id": args.montage_id, "activation_id": args.activation_id}
                if nwb_schema.NwbFile & key:
                    print(f"already recorded: {(nwb_schema.NwbFile & key).fetch1('status')}; delete the row to rebuild")
                    return 1
                # As the stage never builds one (the canonical lifecycle
                # design, section 4; the 2b final review's M8).
                successor = request_schema.superseded_by(key)
                if successor is not None:
                    print(f"superseded by activation {successor}: a superseded activation is not built")
                    return 1
                # As the stage never builds one (reopen-positions spec
                # 2026-11-28 section 4.3; plan decision D13).
                retired = request_schema.retired_by(key)
                if retired is not None:
                    print(f"retired by the positions correction at seq {retired}: an activation of a retired "
                          "montage is not built")
                    return 1
                # As the daemon's stage skips them: a freed session's files are gone
                # from scratch, and another session may have landed at its path.
                if {"subject": args.subject, "session_datetime": args.session_datetime} in scratch.currently_freed(
                        prefix=args.prefix):
                    print("freed: rehydrate the session first (wlxpp rehydrate)")
                    return 1
                waiting = readiness(key)
                if waiting is not None:
                    print(f"not ready: {waiting}")
                    return 1
                result = build(key, args.nwb_root)
                record(key, result)
                print(f"{result.status}: {result.path or result.reason}")
                return 0 if result.status == "written" else 1
        except Busy as busy:
            print(f"{busy}; try again when it finishes")
            return 1

    if args.group == "daemon":
        from wl_xpreproc.daemon import run_once
        from wl_xpreproc.nwb.publish import Share

        _set_nidq_timezone(parser, args)
        if args.auto_reclaim and args.nas_root is None:
            # It frees only what the NAS's artifact is proven to hold.
            parser.error("--auto-reclaim needs --nas-root: a session is freed only from its proven archive")
        if args.auto_analyse and args.behaviour_root is None:
            parser.error("--auto-analyse needs --behaviour-root: a job keeps its code and results there")
        if args.behaviour_timeout <= 0:
            parser.error("--behaviour-timeout must be positive")
        shares = {}
        if args.nwb_fast_headroom_gb is not None and args.nwb_fast_headroom_gb < 0:
            parser.error("--nwb-fast-headroom-gb cannot be negative")
        for tier in ("slow", "fast"):
            root, name = getattr(args, f"nwb_{tier}_root"), getattr(args, f"nwb_{tier}_share")
            if (root is None) != (name is None) or (root is not None and args.host is None):
                parser.error(f"--nwb-{tier}-root needs --nwb-{tier}-share and --host, and the reverse")
            if root is not None:
                headroom = 0 if tier == "slow" else (
                    None if args.nwb_fast_headroom_gb is None else int(args.nwb_fast_headroom_gb * 1e9))
                shares[tier] = Share(tier=tier, mount=root, host=args.host, name=name, headroom_bytes=headroom)
        if "fast" in shares and "slow" not in shares:
            parser.error("--nwb-fast-root needs --nwb-slow-root: the slow share is every file's long-term home")
        from wl_xpreproc.eye.detect import registry

        # A registered detector without its libraries errors on every job,
        # quietly, and every NWB then waits on it for ever (the U'n'Eye
        # review's minor 3). A half-installed host is stopped before a pass,
        # with the install that fixes it, rather than left to run around it.
        unavailable = registry.unavailable_detectors()
        if unavailable:
            for name, why in unavailable.items():
                print(f"refusing to run: {name}: {why}")
            return 1
        behaviour_config = None
        if args.behaviour_root is not None:
            from wl_xpreproc.behaviour.code import BehaviourConfig

            behaviour_config = BehaviourConfig(root=args.behaviour_root, timeout_s=args.behaviour_timeout,
                                               slow=shares.get("slow"), fast=shares.get("fast"))
        report = run_once(
            prefix=args.prefix, nas_root=args.nas_root, host=args.host, share=args.share,
            nwb_root=args.nwb_root, nwb_slow=shares.get("slow"), nwb_fast=shares.get("fast"),
            auto_reclaim=args.auto_reclaim,
            behaviour=behaviour_config, auto_analyse=args.auto_analyse,
        )
        print(f"populated: {report['populated']}")
        print(f"stale jobs reaped: {report['stale_jobs_reaped']}")
        print(f"freed sessions skipped: {report['freed_skipped']}")
        if report.get("auto_reclaimed") is not None:
            print(f"freed automatically: {report['auto_reclaimed']}")
        # `None`, not `0`: `run_once` returns `None` specifically when
        # archival was never configured, so this is never collapsed into the
        # same line a genuinely-ran-and-found-nothing pass would print --
        # Controller ruling F's own words, "a stage that silently does
        # nothing is the shape this project has already been bitten by."
        if report["archived"] is None:
            print("archived: skipped (no --nas-root/--host/--share)")
        else:
            print(f"archived: {report['archived']}")
        if report["nwb"] is None:
            print("nwb: skipped (no --nwb-root)")
        else:
            print(f"nwb: {report['nwb']}")
        if report["nwb_published"] is None:
            print("nwb published: skipped (no --nwb-slow-root)")
        else:
            print(f"nwb published: {report['nwb_published']}")
        if report["nwb_moved"] is None:
            print("nwb moved: skipped (no --nwb-fast-root)")
        else:
            print(f"nwb moved: {report['nwb_moved']}")
        if report["nwb_corrected"] is None:
            print("nwb corrected: skipped (no --nwb-root or --nwb-slow-root)")
        else:
            print(f"nwb corrected: {report['nwb_corrected']}")
        if report.get("behaviour") is None:
            print("behaviour results: skipped (no --behaviour-root)")
        else:
            print(f"behaviour results: {report['behaviour']}")
        if report.get("behaviour_queued") is not None:
            print(f"behaviour jobs queued: {report['behaviour_queued']}")
        if report["errors"]:
            print("errors:")
            for err in report["errors"]:
                print(f"  {err}")
        else:
            print("errors: none")
        return 0

    if args.group == "behaviour":
        # `wlxpp behaviour rerun` (design spec section 5.5): one more `auto`
        # job for a file; the daemon's behaviour stage runs it.
        import datetime as _datetime

        from wl_xpreproc.behaviour.stage import rerun

        # Every stored time is naive UTC (minor 10): a time given with an
        # offset is converted, never read as if it had none.
        when = _datetime.datetime.fromisoformat(args.session_datetime)
        if when.tzinfo is not None:
            when = when.astimezone(_datetime.timezone.utc).replace(tzinfo=None)
        activation = {"subject": args.subject,
                      "session_datetime": when,
                      "montage_id": args.montage_id, "activation_id": args.activation_id}
        try:
            job_id = rerun(activation, prefix=args.prefix)
        except ValueError as exc:
            print(f"error: {exc}")
            return 1
        print(f"queued behaviour job {job_id}; the daemon's behaviour stage runs it")
        return 0

    if args.group == "ingest":
        # `Path` is not re-imported here: it is already a module-level import
        # above (line 17), used unconditionally by `schemas export`'s own
        # `--out` argument. A second `from pathlib import Path` inside this
        # branch would make the compiler treat `Path` as local to the whole
        # `main()` function rather than shadowing it only here -- Python
        # decides a name's scope for an entire function from every assignment
        # anywhere in its body, not per-branch -- which raises
        # `UnboundLocalError` on the *earlier*, unconditional
        # `export.add_argument("--out", ..., type=Path)` call before this
        # branch is ever reached, for every subcommand, not just `ingest`.
        # Found by running the full suite after adding this branch: every CLI
        # guardrail test failed with exactly that traceback.
        from wl_xpreproc.ingest.watcher import Outcome, scan_once

        result = scan_once(Path(args.root), prefix=args.prefix, verify=not args.no_verify)
        # Outcomes are printed FIRST, unconditionally, before root_error is
        # even inspected: a mid-walk fault (root.iterdir()'s own next() call
        # raising after already yielding some children -- see
        # _candidate_dirs) still leaves scan_once processing every candidate
        # collected before the fault, real Ingestion/Quarantine rows and
        # all. Returning early on root_error used to discard every one of
        # those from this report -- real work that happened, silently
        # dropped from the one place an operator would see it.
        for session_dir, outcome in sorted(result.outcomes.items()):
            print(f"  [{outcome}] {session_dir}")
        # A refused scan WITH WAITING SESSIONS admitted nothing at all --
        # every one of them was turned away by scratch headroom
        # (watcher.refuses_new_sessions), never evaluated -- and exiting 0
        # here would read exactly like a scan that ingested cleanly to
        # anything watching this command's exit code (a cron wrapper, a
        # systemd unit). Checked independently of root_error below: the two
        # name different faults (tight scratch vs. an unreadable root), and
        # either one, or both at once, must be non-zero.
        #
        # A root with NO waiting candidates stays quiet here on purpose,
        # even when scratch is tight: `outcomes` is then empty regardless of
        # `refuses_new_sessions`, so there is nothing to report turning
        # away, and `responder/health.py` already surfaces low headroom as
        # `degraded` on every wl.works poll (parent spec section 8.4's "and
        # alerts" half) -- a second alerting path here would be a second
        # definition of "is this host degraded", which `_featured_key`'s own
        # docstring says this project has already found in four separate
        # shapes.
        refused = Outcome.REFUSED in result.outcomes.values()
        if refused:
            print(
                f"error: {args.root} was not scanned: scratch headroom is below the "
                "floor or could not be measured; refusing new sessions"
            )
        if result.root_error is not None:
            # An unreadable, missing, or mistyped --root produces the same
            # empty outcomes dict a genuinely empty root does -- exit 0, no
            # output either way, unless this is checked. A typo, an
            # unmounted NAS, or an ACL slip on the storage root silently
            # reporting success is exactly "a session simply never appears"
            # arriving through the front door instead of a stalled transfer.
            print(f"error: {args.root} was not fully scanned: {result.root_error}")
        if refused or result.root_error is not None:
            return 1
        return 0

    if args.group == "report":
        # `Path` is not re-imported here, for the identical reason the
        # `ingest` branch above states in full: it is already a module-level
        # import (line 17), used unconditionally by `schemas export`'s own
        # `--out` argument, and a second `from pathlib import Path` anywhere
        # in main()'s body would make the compiler treat `Path` as local to
        # the WHOLE function rather than just this branch -- raising
        # UnboundLocalError at the earlier, unconditional
        # `export.add_argument("--out", ..., type=Path)` call for every
        # subcommand, not just `report`. This is exactly the defect Task 8
        # found and fixed for `ingest`; the brief for this task repeated it.
        from wl_xpreproc.cli.report import write_report

        path = write_report(
            Path(args.out), Path(args.root), prefix=args.prefix, nas_root=args.nas_root
        )
        print(path.read_text(), end="")
        return 0

    if args.group == "responder":
        # `Path` is not re-imported here, for the identical reason the
        # `ingest` and `report` branches above both state in full: it is
        # already a module-level import (line 17 now that `os` was added
        # above it), used unconditionally by `schemas export`'s own
        # `--out` argument. A second `from pathlib import Path` anywhere in
        # main()'s body makes the compiler treat `Path` as local to the
        # WHOLE function rather than just this branch, raising
        # `UnboundLocalError` at that earlier, unconditional call for every
        # subcommand, not just this one. That bug has already been
        # introduced twice in this project (Task 8's `ingest`, then
        # `report`); this branch does not add a third instance.
        #
        # `os.environ` is read HERE, at dispatch time, not at module import
        # time: a module-scope read would make the token unsettable by a
        # test, and by a systemd unit that sets it only after this module
        # has already been imported.
        token = os.environ.get("WLXPP_RESPONDER_TOKEN")
        if not token:
            # `if not token`, never `if token is None`. `os.environ.get`
            # returns `""` for `WLXPP_RESPONDER_TOKEN=` in a systemd unit --
            # a realistic way to get here -- and an empty string passes
            # `str.isascii()` exactly like any other ASCII string, so
            # `token is None` would let it through into a responder that
            # then 401s every request, including the correct one, for as
            # long as the process runs. One message covers both an unset
            # and an empty variable, naming it exactly once.
            print(
                "error: WLXPP_RESPONDER_TOKEN is not set (or is empty); "
                "refusing to start a responder with no token -- there is "
                "no default."
            )
            return 2

        # Fix round 2: `build_health` (via `gather_readings`) only reads
        # `root` on the request path, never at startup, so a typo'd --root
        # used to bind the port and serve happily -- failing per request,
        # forever, rather than once here. Same principle already applied to
        # the token and the port above: refuse to start rather than run
        # broken. `Path.is_dir()` is `False` for both a missing path and a
        # path that names a file, so this one check covers both -- and
        # Task 10 has just shipped a document telling an operator to write a
        # --root into a systemd unit, where a typo is exactly this mistake.
        #
        # Fix round 3: `not args.root` FIRST, and it is not redundant with
        # `is_dir()`. `Path("")` is `PosixPath('.')`, whose `.is_dir()` is
        # `True`, so `--root=` passed this check and served the working
        # DIRECTORY OF THE PROCESS -- measured: exit 1 (it reached `serve()`
        # and failed on the port), root handed to `serve()` == cwd. That is
        # the identical trap the token check three statements above exists
        # for and names in full: `ExecStart=... --root=${WLXPP_ROOT}` with
        # `WLXPP_ROOT` unset expands to exactly `--root=`, in the systemd
        # unit Task 10 shipped. An empty root is an unconfigured root, not
        # the working directory.
        #
        # `.` and `./` are legitimate and stay legitimate -- `not args.root`
        # is false for both, and `test_responder_accepts_a_relative_root`
        # pins that. `--root " "` was already correctly refused: a directory
        # named " " does not exist.
        root = Path(args.root)
        if not args.root or not root.is_dir():
            print(
                f"error: --root {args.root!r} does not exist or is not a "
                "directory; refusing to start a responder with a broken "
                "storage root."
            )
            return 2

        # Imported here, not at module level, for the same reason `daemon`/
        # `ingest`/`report`/`synth generate` above all do it locally:
        # `wl_xpreproc.responder.server` imports `wl_xpreproc.responder.jobs`,
        # which imports the schema layer and therefore DataJoint
        # transitively -- a cost `wlxpp schemas export` has no reason to pay.
        from wl_xpreproc.responder.server import serve

        try:
            serve(args.port, token, root, prefix=args.prefix, behaviour_root=args.behaviour_root)
        except ValueError as exc:
            # `serve()` raises `ValueError` from inside `make_handler` for a
            # non-ASCII token, before any socket is bound (responder/
            # server.py's own docstring, "The configured token must be
            # ASCII") -- a real refusal, just not yet shaped like a CLI
            # error message. Caught here rather than left to propagate: an
            # operator reading a systemd journal gets this line, not a
            # traceback ending in a raise deep inside make_handler.
            print(f"error: refusing to start: {exc}")
            return 2
        except OSError as exc:
            # `OSError`, not just the `ValueError` above, because "a
            # ValueError traceback is not a CLI error message" (controller
            # override 3) is a principle and not a list of one exception
            # type -- and the commonest responder restart failure there is
            # lands here: `[Errno 48] Address already in use`, a systemd
            # restart racing the old process's socket, previously a raw
            # traceback ending in `socketserver.TCPServer.server_bind`. A
            # privileged port with no capability to bind it arrives the
            # same way.
            #
            # Exit 1, not the 2 the refusals above use: 2 in this CLI means
            # "refusing -- the invocation or configuration is wrong", and a
            # correct invocation hits this when something ELSE holds the
            # port. It tried and failed, which is `doctor`'s exit 1. The
            # port is named because it is what an operator has to go free.
            #
            # Fix round 2: the message below no longer claims "bind",
            # although in practice a bind failure is overwhelmingly what
            # reaches here. This `try` spans the whole of `serve()`, not
            # just `ThreadingHTTPServer.__init__`, and the rest of `serve()`
            # is not entirely inert: `socketserver.BaseServer.
            # _handle_request_noblock` does catch `OSError` from
            # `get_request()` and return, so a per-request accept failure
            # never reaches here, but `serve_forever()`'s own
            # `selector.select()` call is NOT similarly guarded -- an
            # `OSError` there (a listening socket's file descriptor going
            # bad from outside this process, say, after months of uptime)
            # would reach this handler too, long after any bind, and "could
            # not bind port N" would be a false description of it. Narrowing
            # the `try` to just the constructor would fix that precisely,
            # but costs a distinct exception type out of `serve()` or a
            # split in the CLI -- more surface than a very-low-probability
            # wrong noun deserves. The message says only what is true on
            # both paths: this port, the OS's own error text (errno
            # included), exit 1.
            print(f"error: responder failed on port {args.port}: {exc}")
            return 1
        # Reached only if `serve_forever()` returns, which it does only on an
        # explicit `shutdown()` no caller here issues; in practice this
        # process ends on a signal instead.
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
