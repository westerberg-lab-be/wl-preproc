# wl_xpreproc/schema/request.py
"""The protocol boundary, and the activations it fans into.

Both entry points — the ingest watcher (1c-2) and the responder (1c-3) — call
``submit()``. Neither computes: section 11.3 says the responder "inserts a
Manual-tier request row and the daemon picks it up, exactly as the ingest
watcher does", and the daemon's picking-up means populating everything
downstream of ``Activation``, not materialising ``Activation`` itself.

**One door, including the automatic one.** Section 8.3 describes canonical
activations as automatic and derivatives as requested, which reads like two
mechanisms. Section 5.4 forbids that outright — "there is no 'manual mode' that
behaves differently from automatic mode" — so the 12-hour canonical trigger
submits a request with ``origin='auto'`` like everything else. It also gives
section 8.3.1's re-fire requirement somewhere to live: re-firing is re-submitting.

**Dedupe is structural, not a lock, with one narrow exception.** Nothing here
asks whether a run is in flight as its primary mechanism. Two requests naming
the same selection resolve to the same ``Activation`` key; the second insert
is skipped because the selection already has an activation — *not* because
the idempotency keys matched, which they do not have to — and ``populate()``
then computes that key exactly once. The idempotency key distinguishes a
network retry from a new request, which is its documented job, and is *not*
what prevents a second run. Reusing one for a different request is refused
rather than absorbed; see ``_reject_key_reuse``. The exception:
``submit_derivative``'s retry loop takes a real, single-row lock on an exact
primary key when recovering from a genuine allocation collision, to tell a
rival's identical selection from a different one for real under concurrent
submission — see ``_locking_read_one``. That lock exists only to make the
structural lookup trustworthy when two submissions genuinely overlap in
time; it is not how dedupe works in the common, sequential case, which
remains a lookup.

**``submit()`` only ever produces canonical activations.** The dedupe above
returns on any existing CANONICAL ``Activation`` row for the selection, so a
second ``activation_id`` is never allocated — every activation this function
writes is ``activation_id=0``. That is correct for a canonical activation
(parent spec section 8.3: exactly one current per (session, montage)) and
wrong for a derivative (section 8.3: "any hand-picked subset… unbounded,
additive"), which needs a real allocator and a run set to key on.
``submit()``'s selection carries no run set, so it has no way to form a
derivative — accepting a ``role`` parameter here would silently hand back the
canonical activation's key for any caller that asked for a derivative. So the
parameter is gone rather than half-supported; making derivatives real belongs
to the responder (design spec section 9.1), once it can supply a run set —
which is what ``submit_derivative``, below, does. Because a derivative can
now exist on a selection with no canonical yet, the dedupe's own query is
scoped to ``role="canonical"`` (added alongside ``submit_derivative`` —
before it existed, every ``Activation`` row sharing a selection was
necessarily a canonical, so the scope was implicit rather than written down).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Literal

import datajoint as dj

from wl_xpreproc.schema import DEFAULT_PREFIX, core, pipeline

schema = dj.Schema()

_ORIGIN_ENUM = "enum('ingest','wl_works','cli','auto')"


class SupersedeConflict(dj.DataJointError):
    """A replacement naming an activation that is not its montage's current
    canonical: wl.works and this host disagree about which file is current
    (design spec `2026-09-30-canonical-lifecycle-design.md` section 3, case
    5). Like `KeyReuseError`, a disagreement resending cannot fix, so the
    responder answers it `409`."""


class KeyReuseError(dj.DataJointError):
    """An idempotency key reused for materially different content — see
    ``_reject_key_reuse``, this module's only raiser. A caller's mistake that
    resending cannot fix: the remedy is a NEW key, which is outside any retry
    loop's power to produce (wl.works' Plan 10 section 6.1 mints one key per
    accepted confirmation dialog and reuses it across every retry of that
    intent, by design).

    A dedicated subclass, not a bare ``dj.DataJointError``, for the same
    reason ``paramset.ContentionExhausted`` is one: ``DataJointError`` is the
    *root* of DataJoint's entire error tree — ``LostConnectionError``,
    ``AccessError``, ``MissingTableError``, ``IntegrityError`` and
    ``ThreadSafetyError`` all derive from it (confirmed against the installed
    2.3.2 package). ``responder/server.py::_translate_accept_errors`` turns
    exactly this type, and ``SupersedeConflict``, into the responder's
    ``409``; catching the root there
    instead also answered ``409`` for a MySQL restart or a LAN blip mid-POST
    (``LostConnectionError``, raised on the production write path, inside
    ``submit()``'s transaction), telling wl.works to stop retrying and
    escalate to a human for a fault their retry loop would have cleared on
    its own. Every other ``dj.DataJointError`` this module raises is an
    internal-invariant or infrastructure fault whose honest signal is ``500``.

    Subclassing ``dj.DataJointError`` rather than ``Exception`` is equally
    deliberate: every existing ``except dj.DataJointError`` — the ingest
    watcher's, and ``tests/schema/test_request.py``'s NINE
    ``pytest.raises(dj.DataJointError, match=...)`` assertions that land on
    this raise site (lines 283, 291, 293, 335, 359, 384, 702, 732, 767; the
    other seven in that file are not key reuse) — keeps catching it
    unchanged, so narrowing the responder's seam changes nothing downstream
    of it. Verified both ways: all nine pass with this type, and all nine
    also pass with the raise reverted to the base class, which is exactly
    why the responder needed its own end-to-end test rather than relying on
    these.
    """


@schema
class Request(dj.Manual):
    definition = f"""
    # What was asked, exactly as received. Append-only; the protocol boundary.
    # Key: (idempotency_key) — supplied by wl.works, or minted locally.
    idempotency_key : varchar(64)
    ---
    task_type    : varchar(32)     # a domain from the published action list
    origin       : {_ORIGIN_ENUM}
    payload      : <blob>          # the request as received, kept as evidence
    requested_by = null : varchar(64)  # null for machine origins; see item 12
    requested_at : datetime
    """


@schema
class Activation(dj.Manual):
    definition = """
    # One NWB's worth of work: what will be computed over. Manual, not Computed —
    # a computed table inherits its parents' primary key, which would drag
    # idempotency_key into this key and contradict section 5.2.
    # Key: (subject, session_datetime, montage_id, activation_id).
    -> core.Montage
    activation_id : int
    ---
    role        : enum('canonical','derivative')
    # Provenance: which request produced this. A projected foreign key, and
    # deliberately BELOW the divider -- a plain `-> Request` would drag
    # idempotency_key into this table's primary key and contradict section 5.2
    # exactly the way making Activation `Computed` would. Declared as a bare
    # `varchar(64)` until 2026-08-14, which made section 4.3's provenance claim
    # a convention rather than a constraint: an Activation could name a Request
    # that does not exist, verified. Confirmed on DataJoint 2.3.2 that this form
    # declares below the divider and leaves the primary key untouched.
    -> Request.proj(request_key='idempotency_key')
    created_at  : datetime
    supersedes = null : int     # a regenerated canonical points at the old one
    # Null for a canonical activation, whose identity is (session, montage)
    # per section 8.3. Set for a derivative, whose identity is its run set --
    # which is why section 11.3's "a request whose (selection, task type) is
    # already in flight returns the running one" is a lookup here in the
    # common, uncontested case. The one exception: submit_derivative's
    # concurrent-collision retry takes a real, single-row lock on the exact
    # colliding activation_id to compare this column for real (see
    # _locking_read_one) -- that lock exists to make the lookup trustworthy
    # under real concurrency, not as the dedupe mechanism itself. 1c-1
    # deferred this column to 1c-3 on the grounds that both are pre-data and
    # adding it later is equally cheap; 1c-2 then recorded a residual this
    # column narrows but does not fully close -- it lets a reused key be
    # compared on selection when THAT key's own submission produced the
    # activation being compared against, but not when the key's first
    # submission instead deduped onto a pre-existing activation created
    # under a different key, in which case no row names the key at all and
    # there is nothing to compare the hash against. Corrected 2026-08-15 by
    # review: an earlier version of this comment claimed full closure,
    # disproven with three sequential calls and no race; see
    # _reject_key_reuse's docstring for the full account.
    selection_hash = null : varchar(64)
    """


@schema
class ActivationRun(dj.Manual):
    definition = """
    # The runs this activation's file holds (design spec
    # 2026-10-01-session-listing-and-run-requests-design.md section 3.3): a
    # canonical's are its montage's measured runs, a derivative's the runs it
    # names. Key: (subject, session_datetime, montage_id, activation_id,
    # run_number).
    -> Activation
    -> core.Run
    """


@schema
class ActivationProbeRun(dj.Manual):
    definition = """
    # The runs one probe's sort covers in this activation: a canonical's run
    # set minus the runs wl.works marked bad on that probe, stated in full by
    # the request (design spec 2026-10-01-session-listing-and-run-requests-design.md
    # section 3.1); a derivative's, its whole run set for every probe its
    # request names (amendment 25). The sorter reads it; a probe with no row
    # sorts nothing.
    # Key: (subject, session_datetime, montage_id, activation_id,
    # probe_serial, run_number).
    -> Activation
    probe_serial : varchar(32)
    -> core.Run
    """


@schema
class PositionSet(dj.Manual):
    definition = """
    # One session's probe positions as wl.works last sent them (`PUT /positions`;
    # design spec 2026-11-24-montages-design.md section 4.1): stored as received,
    # nothing derived. The highest `positions_seq` wins until the session's first
    # accepted request, and after it only with a reopen, or while one is pending
    # (reopen-positions spec 2026-11-28 sections 4.1-4.2; plan decision D1).
    # Key: (subject, session_datetime).
    -> pipeline.Session
    ---
    positions_seq : int unsigned  # the latest seq recorded, a same-set seq included
    set_seq       : int unsigned  # the seq at which the stored set last changed
    received_at   : datetime(6)  # naive UTC, when this host stored the seq
    """

    class Position(dj.Part):
        definition = """
        # One insertion of one probe, in naive UTC wall time. `*_after_run` names
        # a gap between runs (0 is the gap before the first run), as wl.works
        # chose it. Key: (subject, session_datetime, insertion_number).
        -> master
        insertion_number : tinyint unsigned
        ---
        probe_serial : varchar(32)
        inserted_at : datetime(6)
        ended_at = null : datetime(6)
        end_kind = null : enum('withdrawn','moved')
        inserted_after_run = null : smallint
        ended_after_run = null : smallint
        """

    class PositionReopen(dj.Part):
        definition = """
        # A changed set sent with `reopen` after the session's first accepted
        # request (reopen-positions spec 2026-11-28 section 4.1; plan decision
        # D1): its seq, wl.works' account of the change and when it arrived. Pending
        # while `placed_at` is null; only the montage pass that places it sets
        # that (spec section 4.2). The reason is listed in `GET /sessions` and
        # never written to an NWB file (D19).
        # Key: (subject, session_datetime, positions_seq).
        -> master
        positions_seq : int unsigned
        ---
        reason : varchar(1000)
        received_at : datetime(6)  # naive UTC
        placed_at = null : datetime(6)  # naive UTC, when a pass placed it
        """


@schema
class SharedActivation(dj.Manual):
    definition = """
    # A shared group's request (design spec 2026-11-24-montages-design.md
    # section 4.6; plan decision D11): one per group, deduped as a canonical
    # is, never superseded, so activation_id is always 0. Its build waits on
    # sorting (Phase 2b): nothing builds it now, and `GET /nwb` lists nothing
    # for it. Its sort, when it exists, is keyed on this row, over the group's
    # one probe and its minted intersection.
    # Key: (subject, session_datetime, group_id, activation_id).
    -> core.SharedGroup
    activation_id : int
    ---
    -> Request.proj(request_key='idempotency_key')
    created_at : datetime
    """

    class ProbeRun(dj.Part):
        definition = """
        # A run the group's one probe is sorted on, as the request named it in
        # `selection.probe_runs` (plan decision D12): among the group's
        # sortable runs. Key: (subject, session_datetime, group_id,
        # activation_id, run_number).
        -> master
        -> core.Run
        """


def first_accepted_request(session_key: dict) -> str | None:
    """The `request_key` of the session's earliest accepted request by
    `created_at`, a montage's `Activation` or a group's `SharedActivation`, or
    None when no request has been accepted for it."""
    key = {k: session_key[k] for k in ("subject", "session_datetime")}
    rows = [((r["created_at"], 0, r["montage_id"], r["activation_id"]), r["request_key"])
            for r in (Activation & key).to_dicts()]
    rows += [((r["created_at"], 1, r["group_id"], r["activation_id"]), r["request_key"])
             for r in (SharedActivation & key).to_dicts()]
    if not rows:
        return None
    return min(rows)[1]


def pending_reopens(session_key: dict) -> list[int]:
    """The seqs of the session's reopens no pass has placed yet (`placed_at`
    null), ascending; empty when none is pending (plan decision D1)."""
    key = {k: session_key[k] for k in ("subject", "session_datetime")}
    pending = PositionSet.PositionReopen & key & "placed_at IS NULL"
    return sorted(int(seq) for seq in pending.to_arrays("positions_seq"))


def selection_hash(task_type: str, run_numbers: list[int] | tuple[int, ...]) -> str:
    """Content hash of a derivative's identity: its task type and run set
    (design spec `2026-10-01-session-listing-and-run-requests-design.md`
    section 3.3; its block set until then).

    Sorted and de-duplicated first, because the run set is a *set*: two
    requests naming the same runs in a different order, or naming the same
    run twice, are the same selection, and hashing them differently would
    start a second run for work already in flight (section 11.3). `set(...)`
    is what collapses a repeat; `sorted()` alone would not, since `[1, 1, 2]`
    is already sorted and stays three elements long.

    Same primitive and digest size as `paramset.content_hash` -- blake2b at
    digest_size=16 -- and the same canonicalisation,
    `json.dumps(..., sort_keys=True, separators=(",", ":"))`, read from that
    function rather than assumed: this project has already spent a review
    round on a digest-size claim that drifted from the code it described.

    **These two functions are deliberately NOT merged, and the drift that
    creates is asymmetric. Read this before changing `digest_size`.**
    `ingest/params.py` refuses the same merge by name, one level up: it
    calls `paramset.content_hash(declared.params)` rather than
    reimplementing `json.dumps`'s argument list, precisely so the two cannot
    drift. Here they are two functions hashing two different things --
    a parameter mapping there, a `(task_type, run_numbers)` pair here -- so
    one function taking both shapes would be a worse abstraction than two
    that happen to agree. What they must keep agreeing on is `digest_size`,
    and the columns they land in do not make that symmetrical:

    | | column | at digest_size=16 | at digest_size=32 |
    |---|---|---|---|
    | `paramset.content_hash` | `ParamSet.param_hash` `varchar(32)` | 32 hex chars, exactly full | 64 chars -- **raises** |
    | `selection_hash` (here) | `Activation.selection_hash` `varchar(64)` | 32 chars, half empty | 64 chars -- fits |

    Measured against a live MySQL 8 (`sql_mode` includes `STRICT_ALL_TABLES`
    by default, and this project's containers run that default): the
    over-long value raises `pymysql.err.DataError (1406, "Data too long for
    column 'param_hash' at row 1")`. It does **not** truncate silently --
    that would need strict mode off, which nothing here turns off.

    So a `digest_size` bump breaks the two sides in opposite ways, and the
    quiet one is this one. `paramset.register` starts raising 1406 at every
    call: loud, immediate, impossible to miss. `submit_derivative` keeps
    working -- and every hash it computes stops matching the 32-char hashes
    already on file, so the dedupe above ("an existing `Activation` already
    carrying that hash ... is returned as-is") silently stops finding them
    and allocates a SECOND activation for a selection already in flight,
    which is exactly the outcome section 11.3 exists to prevent. Changing
    `digest_size` therefore means widening `param_hash` AND deciding what
    happens to existing `selection_hash` rows; it is not a one-line edit in
    either function.
    """
    selected = {"task_type": task_type, "run_numbers": sorted(set(run_numbers))}
    payload = json.dumps(selected, sort_keys=True, separators=(",", ":"))
    return hashlib.blake2b(payload.encode("utf-8"), digest_size=16).hexdigest()


def _record_assertions(run_assertions) -> None:
    """What the request asserts, insert-if-absent, inside the submission's own
    transaction: wl.works' id and copy of each run (`core.RunAssertion`,
    built and checked by `responder/jobs.py::_check_runs`). A request refused
    there, by key reuse or a stale supersede, records none of them (Plan B's
    final review, M1, and the leftovers' review). *It recorded wl.works'
    montage boundaries (`core.Montage`) too, until this host derived them
    (design spec `2026-11-24-montages-design.md` section 4.6).*"""
    if run_assertions:
        core.RunAssertion.insert(list(run_assertions), skip_duplicates=True)


def _record_run_sets(key: dict, run_numbers, probe_runs: dict[str, list[int]] | None) -> None:
    """The activation's runs, and the runs each probe's sort covers (design
    spec `2026-10-01-session-listing-and-run-requests-design.md` section 3.3),
    written in the activation's own transaction."""
    if run_numbers:
        ActivationRun.insert([{**key, "run_number": number} for number in sorted(set(run_numbers))],
                             skip_duplicates=True)
    rows = [{**key, "probe_serial": serial, "run_number": number}
            for serial, numbers in sorted((probe_runs or {}).items()) for number in sorted(set(numbers))]
    if rows:
        ActivationProbeRun.insert(rows, skip_duplicates=True)


def _canonicalise(value):
    """`value` with every dict's keys in sorted order, at every depth.

    `datajoint.blob.pack` serialises a dict in *insertion* order, so two
    payloads that differ in nothing but key order pack to different bytes.
    This is the same canonicalisation `paramset.content_hash` performs with
    `json.dumps(..., sort_keys=True)` and for the same reason, including the
    depth: `sort_keys` sorts at every level, not just the top, because a
    payload's nested dicts were built in whatever order their producer chose
    too. Lists and tuples keep their type and their order — order is meaning
    there, not incidental.
    """
    if isinstance(value, dict):
        return {key: _canonicalise(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_canonicalise(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_canonicalise(item) for item in value)
    return value


def _payload_differs(stored, given) -> bool:
    """True if two `<blob>` payloads are not the same value.

    `stored != given` is the right comparison for the JSON-shaped payloads
    this boundary actually carries — two dicts built in different key orders
    are the same request, and `!=` says so where a serialized-bytes comparison
    would not. But `!=` on a payload containing a numpy array returns an array
    rather than a bool, and `bool()` of that raises, so the fallback compares
    exactly what the column would store.

    The fallback canonicalises key order first, because `pack` is key-order
    sensitive. Without that it contradicted the paragraph above for precisely
    the payloads that reach it: a genuine retry carrying a numpy array, whose
    dict happened to be built in a different order, packed to different bytes
    and was refused as a different request — the inverse of the defect
    `_reject_key_reuse` exists to fix, and unreachable by the `!=` path that
    documents the intended behaviour.
    """
    try:
        return bool(stored != given)
    except (ValueError, TypeError):
        from datajoint.blob import pack

        return pack(_canonicalise(stored)) != pack(_canonicalise(given))


def _content_conflicts(
    stored: dict,
    *,
    task_type: str,
    origin: str,
    payload: dict,
    requested_by: str | None,
    read_stored_payload: Callable[[dict], dict] | None = None,
) -> list[str]:
    """How the stored `Request` differs from the request given under its key: its task type, origin, requester and
    payload, each named, or none. The content half of `_reject_key_reuse`, which `answered` shares: a request is a
    retry only when this is empty."""
    conflicts = []
    if stored["task_type"] != task_type:
        conflicts.append(f"task_type {stored['task_type']!r} vs {task_type!r}")
    if stored["origin"] != origin:
        conflicts.append(f"origin {stored['origin']!r} vs {origin!r}")
    if stored["requested_by"] != requested_by:
        conflicts.append(f"requested_by {stored['requested_by']!r} vs {requested_by!r}")
    # `read_stored_payload` re-reads a payload recorded under an older contract as today's model would
    # have dumped it, so a field added with a default since is not a difference. The caller owns the
    # model; this module imports none.
    stored_payload = stored["payload"] if read_stored_payload is None else read_stored_payload(stored["payload"])
    if _payload_differs(stored_payload, payload):
        conflicts.append("payload differs from the one already recorded")
    return conflicts


def answered(
    idempotency_key: str,
    *,
    role: Literal["canonical", "derivative", "shared"],
    target: dict,
    task_type: str,
    origin: str,
    payload: dict,
    requested_by: str | None,
    run_numbers: list[int] | tuple[int, ...] = (),
    replacing_activation_id: int | None = None,
    read_stored_payload: Callable[[dict], dict] | None = None,
) -> dict | None:
    """The answer a retry under `idempotency_key` is given, or None when it is not a retry of a request on file
    (reopen-positions spec section 4.5; plan decision D12). Read before any check, so a request accepted before a
    reopen and sent again after it is answered, not refused: an idempotency key's answer never changes.

    A retry is a `Request` under the key whose task type, origin, requester and payload match
    (`_content_conflicts`, as `_reject_key_reuse` compares them). Its answer is the one `submit*()` gives it:
    - a canonical (`replacing_activation_id` None): the current canonical of `target`, the montage (`current_canonical`; the 2b
      final review's M2, kept), so the first key of a replaced canonical answers with its replacement;
    - a replacement of activation `replacing_activation_id`: the activation the key produced, matched on its stored
      `supersedes` in Python, so this read is not spelled as a write (tests/schema/test_guardrails.py);
    - a derivative: the activation of `target` with its `selection_hash` over `run_numbers`;
    - a shared request: `target` group's `SharedActivation`.

    None when the content differs or nothing is found: the caller goes on as for a new request, and key reuse is
    still `_reject_key_reuse`'s `KeyReuseError` inside `submit*()`. It only reads, and writes nothing a retry would
    write again."""
    prior = (Request & {"idempotency_key": idempotency_key}).to_dicts()
    if not prior or _content_conflicts(prior[0], task_type=task_type, origin=origin, payload=payload,
                                       requested_by=requested_by, read_stored_payload=read_stored_payload):
        return None
    if role == "shared":
        group = {k: target[k] for k in ("subject", "session_datetime", "group_id")}
        rows = (SharedActivation & group).to_dicts()
        return {k: rows[0][k] for k in SharedActivation.primary_key} if rows else None
    montage = {k: target[k] for k in ("subject", "session_datetime", "montage_id")}
    if role == "derivative":
        rows = (Activation & {**montage, "selection_hash": selection_hash(task_type, run_numbers)}).to_dicts()
    elif replacing_activation_id is None:
        current = current_canonical(montage)
        rows = [] if current is None else [current]
    else:
        rows = [row for row in (Activation & {"request_key": idempotency_key}
                                & {**montage, "role": "canonical"}).to_dicts()
                if row["supersedes"] == int(replacing_activation_id)]
    return {k: rows[0][k] for k in Activation.primary_key} if rows else None


def _reject_key_reuse(
    stored: dict,
    *,
    idempotency_key: str,
    task_type: str,
    origin: str,
    payload: dict,
    requested_by: str | None,
    selection_key: dict,
    read_stored_payload: Callable[[dict], dict] | None = None,
    produced_in=Activation,
) -> None:
    """Raise if an existing `Request` under this key is a different request.

    `produced_in` is the table the key's produced rows are read from:
    `SharedActivation` for `submit_shared`.

    `Request.insert1(..., skip_duplicates=True)` used to make a reused key a
    silent no-op *on Request only* — execution continued, so a second
    `Activation` was created naming a key whose recorded payload belongs to
    somebody else's request, and the second ask went unrecorded entirely. That
    contradicts section 4.2's "records what was asked", and both future
    consumers take keys from outside this process, which is exactly where
    reuse happens.

    **An idempotency key is caller-scoped.** `requested_by` is compared like
    any other field: the same key presented by a *different* requester is a
    collision between two people's key spaces, not one person's retry. It went
    uncompared until 2026-08-14, so the second person's ask was absorbed into
    the first person's row and went unrecorded — the same section 4.2 failure
    this whole function exists to prevent, arriving through the one field that
    identifies who asked.

    **What cannot be checked here.** The selection is compared against the
    activations this key actually produced. If the original submission deduped
    onto a pre-existing `Activation` (see
    `test_two_requests_for_one_selection_yield_one_activation`), no row names
    that request at all, so there is nothing recorded to compare a selection
    against and only `(task_type, origin, payload, requested_by)` is checked.
    Closing that needs a selection recorded on `Request` or `Activation`;
    adding a column nothing consumes was declined for 1c-1 and is equally free
    in 1c-3, which is pre-data too.

    **What this also checks — and does not — for a derivative.**
    `selection_key` is an arbitrary dict compared attribute-by-attribute
    against each produced row, so `submit_derivative` widens the check for
    free by naming one more attribute: `selection_hash`. This closes the gap
    only when the key's OWN submission is what produced the row being
    compared against — i.e., when `produced` above is non-empty because
    THIS key's earlier call inserted a fresh derivative `Activation`, rather
    than deduping onto one created under a different key. In that case, a
    later call under the same key naming a different run set is now
    caught, not just a different session or montage.

    It does **not** close the residual the previous paragraph describes. If
    the key's first submission instead deduped onto a pre-existing
    derivative created by some OTHER key, no row names this key at all —
    `produced` is empty, exactly as above — and a second call under this key
    with a *different* run set is silently accepted, allocating its own
    activation, rather than refused. That is the same hole the previous
    paragraph describes, for a derivative rather than a canonical, and this
    column alone cannot close it: closing it needs a selection recorded on
    `Request` itself, which remains out of scope here, exactly as the
    previous paragraph already says.

    `submit()`'s canonical `selection_key` never names `selection_hash` (a
    canonical's is always null — see `Activation`'s definition), so this
    paragraph is inert for canonical submissions; it only fires when a caller
    (only `submit_derivative` does) asks for it.
    """
    conflicts = _content_conflicts(stored, task_type=task_type, origin=origin, payload=payload,
                                   requested_by=requested_by, read_stored_payload=read_stored_payload)

    # .to_dicts(), not .keys(): keys() returns primary-key columns only, and
    # selection_key may now name a column outside the primary key --
    # selection_hash for submit_derivative's callers (see the docstring
    # paragraph above), and role for submit()'s own (canonical_
    # selection_key, added in review round 2's asymmetry fix). Both DEPEND
    # on the wider fetch, not merely tolerate it: verified live that
    # reverting to .keys() raises KeyError: 'role' the moment submit()
    # compares a reused key against a produced row, since role sits below
    # Activation's divider and .keys() never returns it. An earlier version
    # of this comment said the extra columns "simply go unread" for
    # submit()'s callers -- true when written, false since round 2 added
    # role, and this correction (round 3) is why it no longer says that.
    produced = (produced_in & {"request_key": idempotency_key}).to_dicts()
    if produced and not any(
        all(row[attr] == value for attr, value in selection_key.items()) for row in produced
    ):
        asked_before = [{attr: row[attr] for attr in selection_key} for row in produced]
        conflicts.append(f"selection {selection_key} vs {asked_before}")

    if conflicts:
        # KeyReuseError, not a bare dj.DataJointError -- this is the ONE site
        # in this module that raises it, and the only one that means "the
        # caller must mint a new key" rather than "this host is broken". See
        # KeyReuseError's own docstring for why the distinction has to be a
        # type: responder/server.py's seam maps exactly this, and
        # SupersedeConflict, to 409; every other raise site in this file
        # (not-activated, in_transaction, empty run_numbers, allocation
        # exhaustion, a replacement's lock) must stay 500.
        raise KeyReuseError(
            f"idempotency key {idempotency_key!r} is already recorded against a "
            "different request, so this is key reuse rather than a retry: "
            + "; ".join(conflicts)
            + ". Accepting it would leave this ask unrecorded (section 4.2: Request "
            "records what was asked) and point its Activation at the earlier ask's "
            "payload. Mint a new idempotency key."
        )


def submit(
    idempotency_key: str,
    task_type: str,
    origin: str,
    selection: dict,
    payload: dict,
    requested_by: str | None = None,
    run_numbers: list[int] | tuple[int, ...] = (),
    probe_runs: dict[str, list[int]] | None = None,
    run_assertions: list[dict] | tuple[dict, ...] = (),
    read_stored_payload: Callable[[dict], dict] | None = None,
    guard: Callable[[], None] | None = None,
) -> dict:
    """Record a request and the canonical activation it selects, atomically,
    with its runs and each probe's (`_record_run_sets`), and what the request
    asserts, its run ids (`_record_assertions`), on every path that returns.

    ``guard``, when given, is called first inside the transaction; what it
    raises refuses the request with nothing written. ``responder/jobs.py``
    takes the session's montage lock there (``_hold_derivation``).

    Returns the ``Activation`` key. Both rows land or neither does: a ``Request``
    without its ``Activation`` is an accepted request that will never run, which
    wl.works experiences as a silent hang.

    Always writes ``role='canonical'`` at ``activation_id=0`` — the only value
    the dedupe below can ever produce, since it returns early on any
    pre-existing CANONICAL ``Activation`` for the selection (a derivative on
    the same selection, with no canonical yet, does not count — see the
    dedupe's own comment). See the module docstring.

    **Never call this from inside a transaction.** DataJoint transactions do
    not nest — ``Connection.start_transaction`` raises outright if one is
    already open — and this function opens its own, because the whole point is
    that the ``Request`` and its ``Activation`` land together or not at all.
    So ``submit()`` is the outermost unit of work, and neither the ingest
    watcher (1c-2) nor the responder (1c-3) may wrap it in a transaction of
    their own to bundle it with other writes. That constraint is checked below
    rather than left to a plan, for the same reason the ``is_activated()``
    guard is: the failure otherwise surfaces from inside DataJoint as a
    connection-level complaint that says nothing about which call was wrong.

    Reusing an ``idempotency_key`` for a *different* request raises
    ``DataJointError``; an identical resubmission is a retry and returns the
    same key. A *different* ``requested_by`` under the same key counts as a
    different request: the key space is caller-scoped. See
    ``_reject_key_reuse``, including what it cannot check.
    """
    if not schema.is_activated():
        # Both future entry points (the ingest watcher and the responder) call
        # submit() as their first contact with this module. Without this
        # check, calling it before activate() fails inside the transaction
        # below with DataJoint's "Cannot declare new tables inside a
        # transaction" — true, but useless to whoever is debugging it.
        raise dj.DataJointError(
            "request.activate(prefix) must run before submit() — the "
            "Request/Activation tables are not yet bound to a database."
        )

    if dj.conn().in_transaction:
        raise dj.DataJointError(
            "submit() opens its own transaction and DataJoint transactions do "
            "not nest, so it cannot be called from inside one. Call it as its "
            "own unit of work; see submit()'s docstring."
        )

    import datetime as _dt

    selection_key = {
        k: selection[k] for k in ("subject", "session_datetime", "montage_id")
    }
    # role="canonical" added alongside the fix below (Task 4, review round 2):
    # a bare selection_key names only the three montage attributes, which a
    # derivative sharing that montage satisfies trivially. Before
    # submit_derivative existed there was nothing else a produced row could
    # be, so the gap was invisible; now, the same key used first for
    # submit_derivative() and then for submit() found its own derivative row
    # in _reject_key_reuse's `produced`, matched on those three attributes,
    # and was accepted as a retry it never was -- creating a second
    # Activation (a canonical one, at activation_id 0) under a key that had
    # already produced a derivative. `role` closes it the same way
    # submit_derivative's `selection_hash` addition closes the analogous gap
    # in the other direction: naming one more attribute in the same generic,
    # already-generic comparison. See _reject_key_reuse's docstring and
    # test_reusing_a_derivative_key_for_submit_is_refused /
    # test_reusing_a_submit_key_for_a_derivative_is_refused.
    canonical_selection_key = {**selection_key, "role": "canonical"}

    with dj.conn().transaction:
        if guard is not None:
            guard()
        # Read before writing, rather than `insert1(..., skip_duplicates=True)`:
        # skip_duplicates cannot tell a retry from key reuse, and silently chose
        # "retry" for both. See _reject_key_reuse.
        prior = Request & {"idempotency_key": idempotency_key}
        if prior:
            _reject_key_reuse(
                prior.fetch1(),
                idempotency_key=idempotency_key,
                task_type=task_type,
                origin=origin,
                payload=payload,
                requested_by=requested_by,
                selection_key=canonical_selection_key,
                read_stored_payload=read_stored_payload,
            )
        else:
            # No skip_duplicates: the only duplicate reachable here is another
            # writer inserting the same key between the read above and this
            # write, which must fail loudly and roll back the whole submission
            # rather than quietly proceed on somebody else's Request row.
            Request.insert1(
                {
                    "idempotency_key": idempotency_key,
                    "task_type": task_type,
                    "origin": origin,
                    "payload": payload,
                    "requested_by": requested_by,
                    "requested_at": _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
                }
            )

        # role="canonical" (canonical_selection_key, built above): before
        # submit_derivative existed, submit() was the only writer of
        # Activation, so every row sharing selection_key was necessarily a
        # canonical and an unscoped match could not find anything else.
        # submit_derivative can now leave a derivative on this exact
        # (subject, session_datetime, montage_id) with no canonical yet —
        # see its own docstring on why activation_id 0 is reserved for
        # exactly this reason — and an unscoped match here would fetch1()
        # that derivative and return ITS activation_id as though it were the
        # canonical result: caught live by
        # test_a_derivative_before_any_canonical_does_not_claim_activation_id_zero
        # in tests/schema/test_request.py.
        # The CURRENT canonical, not any canonical row: once a replacement
        # exists the montage has two, and a fetch1() here raised (design
        # spec `2026-09-30-canonical-lifecycle-design.md` section 3, case 2).
        _record_assertions(run_assertions)
        existing = current_canonical(selection_key)
        if existing is not None:
            return {k: existing[k] for k in Activation.primary_key}

        key = {**selection_key, "activation_id": 0}
        Activation.insert1(
            {
                **key,
                "role": "canonical",
                "request_key": idempotency_key,
                "created_at": _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
            },
            skip_duplicates=True,
        )
        _record_run_sets(key, run_numbers, probe_runs)
        return key


def submit_shared(
    idempotency_key: str,
    task_type: str,
    origin: str,
    selection: dict,
    payload: dict,
    requested_by: str | None,
    run_numbers: list[int] | tuple[int, ...],
    run_assertions: list[dict] | tuple[dict, ...] = (),
    read_stored_payload: Callable[[dict], dict] | None = None,
    guard: Callable[[], None] | None = None,
) -> dict:
    """Record a request and the shared group's activation it selects,
    atomically, with the runs its one probe is sorted on
    (`SharedActivation.ProbeRun`) and what the request asserts
    (`_record_assertions`), on every path that returns (design spec
    `2026-11-24-montages-design.md` section 4.6; plan decisions D11, D12).

    `selection` is `{subject, session_datetime, group_id}`. Returns the
    `SharedActivation` key, its `activation_id` 0. It answers as `submit()`
    does (wl.works' question Q4): the same key again is a retry, another key
    for the group returns the group's stored activation as it is, and a key
    reused for another request is a `KeyReuseError` (`_reject_key_reuse`,
    reading the rows the key produced here). ``guard``, when given, is called
    first inside the transaction, as `submit()`'s is. Never call this from
    inside a transaction (`submit()`'s docstring says why)."""
    if not schema.is_activated():
        raise dj.DataJointError(
            "request.activate(prefix) must run before submit_shared() — the "
            "Request/SharedActivation tables are not yet bound to a database."
        )
    if dj.conn().in_transaction:
        raise dj.DataJointError(
            "submit_shared() opens its own transaction and DataJoint transactions do not nest, so it cannot be "
            "called from inside one. Call it as its own unit of work; see submit()'s docstring."
        )

    import datetime as _dt

    group_key = {k: selection[k] for k in ("subject", "session_datetime", "group_id")}
    with dj.conn().transaction:
        if guard is not None:
            guard()
        prior = Request & {"idempotency_key": idempotency_key}
        if prior:
            _reject_key_reuse(
                prior.fetch1(),
                idempotency_key=idempotency_key,
                task_type=task_type,
                origin=origin,
                payload=payload,
                requested_by=requested_by,
                selection_key=group_key,
                read_stored_payload=read_stored_payload,
                produced_in=SharedActivation,
            )
        else:
            Request.insert1({
                "idempotency_key": idempotency_key,
                "task_type": task_type,
                "origin": origin,
                "payload": payload,
                "requested_by": requested_by,
                "requested_at": _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
            })
        _record_assertions(run_assertions)
        existing = (SharedActivation & group_key).to_dicts()
        if existing:
            return {k: existing[0][k] for k in SharedActivation.primary_key}

        key = {**group_key, "activation_id": 0}
        SharedActivation.insert1({**key, "request_key": idempotency_key,
                                  "created_at": _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)})
        SharedActivation.ProbeRun.insert([{**key, "run_number": number} for number in sorted(set(run_numbers))])
        return key


# submit_derivative's allocate-then-insert step reads the current max
# activation_id and writes max+1 with no lock, so concurrent derivative
# submissions on the same montage can race for the same id -- section 11.3
# expects exactly this ("concurrent runs are legitimate and expected"). A
# bounded retry resolves it, mirroring paramset.register's own retry loop;
# see submit_derivative's docstring ("2. Index allocation...") and
# _locking_read_one's for why the re-check inside that retry is an
# exact-primary-key locking read and a local increment, never a range read,
# unlike in paramset.register.
def current_canonical(montage_key: dict) -> dict | None:
    """The montage's current canonical activation: the canonical row no
    other activation supersedes (parent spec section 8.3, "exactly one
    current per (session, montage)"; design spec
    `2026-09-30-canonical-lifecycle-design.md` section 3). None when the
    montage has no canonical.

    A replacement only ever supersedes the current canonical, so the chain
    is linear and exactly one row qualifies; should a hand edit leave two,
    the latest id wins rather than raising under every stage that asks."""
    montage = {k: montage_key[k] for k in ("subject", "session_datetime", "montage_id")}
    rows = (Activation & montage).to_dicts()
    replaced = {row["supersedes"] for row in rows if row["supersedes"] is not None}
    current = [row for row in rows if row["role"] == "canonical" and row["activation_id"] not in replaced]
    return max(current, key=lambda row: row["activation_id"]) if current else None


def superseded_by(key: dict) -> int | None:
    """The activation of the same montage that supersedes this one, or None."""
    montage = {k: key[k] for k in ("subject", "session_datetime", "montage_id")}
    for row in (Activation & montage & "supersedes IS NOT NULL").to_dicts():
        if int(row["supersedes"]) == int(key["activation_id"]):
            return int(row["activation_id"])
    return None


def is_superseded(key: dict) -> bool:
    """Whether another activation of the same montage supersedes this one."""
    return superseded_by(key) is not None


def retired_by(key: dict) -> int | None:
    """The `positions_seq` of the reopen that retired this activation's
    montage (`core.RetiredMontage`), or None while the montage is current
    (reopen-positions spec 2026-11-28 section 4.3; plan decision D13). An
    activation of a retired montage is superseded by that correction and is
    never built."""
    montage = {k: key[k] for k in ("subject", "session_datetime", "montage_id")}
    rows = (core.RetiredMontage & montage).to_dicts()
    return int(rows[0]["positions_seq"]) if rows else None


# How long a replacement waits for its montage's lock before failing
# retryably. A module constant so a test can make it 0.
# How long a replacement waits for its montage's lock before failing
# retryably. Short, because the responder holds its own process-wide lock
# meanwhile and `/health` waits behind it (the 2b final review's M7); a
# module constant so a test can make it 0.
_REPLACEMENT_LOCK_WAIT_S = 2


def _replacement_lock_name(montage_key: dict, database: str | None = None) -> str:
    """One MySQL named lock per montage, for replacements, carrying the
    database -- as `nwb/lock.py`'s carries the prefix -- so a test suite's
    and a deployment's never meet. Hashed: MySQL allows 64 characters, and a
    database, a subject and a datetime can exceed that."""
    database = Activation.database if database is None else database
    montage = "|".join([database, *(str(montage_key[k]) for k in ("subject", "session_datetime", "montage_id"))])
    return "wlxpp_canonical_" + hashlib.sha256(montage.encode("utf-8")).hexdigest()[:40]


def _holds_lock(connection, name: str) -> bool:
    """Whether this database session holds the named lock. A reconnect opens
    a new session, which does not."""
    return connection.query("SELECT IS_USED_LOCK(%s) = CONNECTION_ID()", args=(name,)).fetchone()[0] == 1


def _release_lock(connection, name: str) -> None:
    connection.query("SELECT RELEASE_LOCK(%s)", args=(name,))


def submit_replacement(
    idempotency_key: str,
    task_type: str,
    origin: str,
    selection: dict,
    payload: dict,
    requested_by: str | None = None,
    *,
    supersedes_activation_id: int,
    run_numbers: list[int] | tuple[int, ...] = (),
    probe_runs: dict[str, list[int]] | None = None,
    run_assertions: list[dict] | tuple[dict, ...] = (),
    read_stored_payload: Callable[[dict], dict] | None = None,
    guard: Callable[[], None] | None = None,
) -> dict:
    """Record a request and the canonical activation that replaces the
    montage's current one, `supersedes_activation_id`: at the montage's next free
    activation id, with `supersedes` set, and its runs and each probe's
    (design spec `2026-09-30-canonical-lifecycle-design.md` section 3, case
    3). The superseded activation and its file are left exactly as they are.
    ``guard`` is `submit()`'s, called once the montage's lock is confirmed.

    A retry under the same idempotency key returns the same activation
    (case 4). Naming anything but the current canonical raises
    `SupersedeConflict` (case 5) and records nothing.

    **The one writer of `Activation.supersedes`**
    (`tests/schema/test_guardrails.py::_SUPERSEDES_WRITER`).

    **Serialised per montage by a named lock, taken BEFORE the transaction.**
    DataJoint starts every transaction `WITH CONSISTENT SNAPSHOT`
    (`datajoint/adapters/mysql.py`), so a check made inside one cannot see
    a rival replacement committed after it began: two replacements of the
    same canonical would both pass and fork the chain. Holding the lock
    before the snapshot is taken means each sees the other's commit. A
    named lock sits outside InnoDB's row locks, so it cannot deadlock with
    `submit_derivative`'s allocation in the same montage (see
    `_locking_read_one`). Held elsewhere for longer than
    `_REPLACEMENT_LOCK_WAIT_S`, it fails as an ordinary, retryable
    `DataJointError`.
    """
    if not schema.is_activated():
        raise dj.DataJointError(
            "request.activate(prefix) must run before submit_replacement() — "
            "the Request/Activation tables are not yet bound to a database."
        )
    if dj.conn().in_transaction:
        raise dj.DataJointError(
            "submit_replacement() opens its own transaction and DataJoint "
            "transactions do not nest, so it cannot be called from inside "
            "one. Call it as its own unit of work; see submit()'s docstring."
        )
    import datetime as _dt

    montage_key = {k: selection[k] for k in ("subject", "session_datetime", "montage_id")}
    selection_key = {**montage_key, "role": "canonical", "supersedes": int(supersedes_activation_id)}
    connection = dj.conn()
    lock = _replacement_lock_name(montage_key)
    if connection.query("SELECT GET_LOCK(%s, %s)", args=(lock, _REPLACEMENT_LOCK_WAIT_S)).fetchone()[0] != 1:
        raise dj.DataJointError(
            f"another replacement of montage {montage_key!r} holds its lock; try again"
        )

    def within() -> dict:
        with connection.transaction:
            # A reconnect between the lock and this transaction opens a session
            # that does not hold it: refuse rather than run unserialised (M7).
            if not _holds_lock(connection, lock):
                raise dj.DataJointError(f"lost the montage lock {lock} (a reconnect?); try again")
            if guard is not None:
                guard()
            prior = Request & {"idempotency_key": idempotency_key}
            if prior:
                _reject_key_reuse(
                    prior.fetch1(),
                    idempotency_key=idempotency_key,
                    task_type=task_type,
                    origin=origin,
                    payload=payload,
                    requested_by=requested_by,
                    selection_key=selection_key,
                    read_stored_payload=read_stored_payload,
                )
                produced = (Activation & {"request_key": idempotency_key} & selection_key).to_dicts()
                if produced:
                    return {k: produced[0][k] for k in Activation.primary_key}
            current = current_canonical(montage_key)
            if current is None or current["activation_id"] != int(supersedes_activation_id):
                named = "none" if current is None else f"activation {current['activation_id']}"
                raise SupersedeConflict(
                    f"activation {supersedes_activation_id} is not the current canonical of montage "
                    f"{montage_key['montage_id']}; the current canonical is {named}. wl.works and "
                    "this host disagree about which file is current: a person should look."
                )
            if not prior:
                Request.insert1(
                    {
                        "idempotency_key": idempotency_key,
                        "task_type": task_type,
                        "origin": origin,
                        "payload": payload,
                        "requested_by": requested_by,
                        "requested_at": _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
                    }
                )
            _record_assertions(run_assertions)
            used = (Activation & montage_key).to_arrays("activation_id")
            activation_id = int(max(used) + 1) if len(used) else 1
            for _ in range(_MAX_DERIVATIVE_ALLOCATE_ATTEMPTS):
                key = {**montage_key, "activation_id": activation_id}
                try:
                    _insert_new_derivative(
                        {
                            **key,
                            "role": "canonical",
                            "request_key": idempotency_key,
                            "created_at": _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
                            "supersedes": int(supersedes_activation_id),
                        }
                    )
                    break
                except dj.errors.DuplicateError:
                    # A derivative took this id meanwhile: the lock above
                    # serialises replacements, not derivatives.
                    activation_id += 1
            else:
                raise dj.DataJointError(
                    f"submit_replacement: exhausted {_MAX_DERIVATIVE_ALLOCATE_ATTEMPTS} "
                    f"attempts to allocate an activation_id for {montage_key!r}"
                )
            _record_run_sets(key, run_numbers, probe_runs)
            return key

    try:
        result = within()
    except BaseException:
        # The error already raised is the answer wl.works must see; a
        # release that fails too must not replace it (M7). The lock goes
        # with the session in any case.
        try:
            _release_lock(connection, lock)
        except Exception:
            pass
        raise
    _release_lock(connection, lock)
    return result


_MAX_DERIVATIVE_ALLOCATE_ATTEMPTS = 10


def _insert_new_derivative(row: dict) -> None:
    """The single write submit_derivative uses to claim a fresh activation_id.

    Split out from submit_derivative purely so tests can simulate the
    concurrent-allocation collision race by making this one call raise a
    duplicate-key error, without reaching into DataJoint's table-class
    dispatch machinery to intercept insert1 directly. Exactly
    `paramset._insert_new`'s reason for existing, and `paramset.register`'s
    own test (`test_register_recovers_from_a_concurrent_index_collision`)
    already demonstrates one way to exercise the seam it creates: a
    same-connection call that plants a rival row before calling through to
    the real insert. submit_derivative's own tests additionally use a
    genuinely separate connection for this, because the same-connection
    trick cannot exercise the locking-read fix `_locking_read_one` exists
    for — a single connection always sees its own writes regardless of
    isolation level, which is exactly what would hide a bug there. See
    test_request.py.
    """
    Activation.insert1(row, skip_duplicates=False)


def _locking_read_one(key: dict) -> dict | None:
    """The `Activation` row at the exact primary key `key`, read via
    `LOCK IN SHARE MODE` rather than DataJoint's normal (non-locking) read
    — or `None` if no such row exists.

    `key` must supply every attribute of `Activation.primary_key`: an exact
    equality match on the primary key, which InnoDB locks with a
    record-only lock (`REC_NOT_GAP`) and no gap — confirmed against
    `performance_schema.data_locks` on a live MySQL 8.0 instance.

    **This is deliberately the only shape this helper accepts, after a
    range-shaped first version of this fix deadlocked under real
    concurrency.** That version took an arbitrary `QueryExpression` and was
    called on a primary-key PREFIX — this montage's rows, unbounded on
    `activation_id` — to recompute the current max during a retry. A
    locking read that is not an exact unique-index match takes InnoDB
    next-key locks across the whole range it scans, up to and including the
    supremum pseudo-record, REGARDLESS of how selective an additional
    non-indexed filter in the same query is: `selection_hash` is not
    indexed, so filtering on it narrows what is *returned*, not what is
    *locked* — confirmed directly. Two concurrent losers each taking that
    same range lock (compatible with each other; gap locks never conflict
    with other gap locks) and then both trying to INSERT into that gap
    (which needs an insert-intention lock, which DOES conflict with a held
    gap lock) deadlock on each other. Reproduced three ways, ending in two
    genuinely concurrent OS processes: one succeeded, the other died with a
    real MySQL error 1213 ("Deadlock found"). Confirmed separately that
    `FOR UPDATE` in place of `LOCK IN SHARE MODE` does not help — gap locks
    do not conflict with each other regardless of which locking read mode
    took them, only with insert-intention, so it deadlocks identically.

    **The exception type made this worse than a slow retry.** DataJoint's
    MySQL adapter translates a fixed set of error codes into `dj.errors.*`
    — read from the adapter's own translation table
    (`datajoint/adapters/mysql.py`'s `match err:` block) rather than
    enumerated here, since a copied list is exactly the kind of claim this
    project has already found drifting from the code it described more than
    once — and lets everything else, including 1213 (deadlock) and 1205
    (lock wait timeout), pass through unchanged; confirmed directly against
    the installed 2.3.2 package that neither appears in that block. A
    deadlock here would have escaped
    as a raw `pymysql.err.OperationalError`: not caught by `except
    dj.errors.DuplicateError` in `submit_derivative`'s retry loop, and not
    recognized by any caller catching `dj.DataJointError` either — the exact
    convention this module's own guards use (see `submit_derivative`'s
    docstring on why a dedicated exception type was not borrowed from
    `paramset.ContentionExhausted` for its own exhausted-retries case). An
    untyped exception escaping from underneath section 11.3's dedupe, for
    exactly the concurrent case this retry exists to handle, would have
    defeated the whole point of adding it.

    **The fix needs no range read at all.** The exact `activation_id` that
    just collided is already known — it is what `submit_derivative` just
    tried and failed to insert — so this reads that ONE row (guaranteed to
    exist, since a `DuplicateError` on that exact key just proved it does)
    and the caller compares its `selection_hash` directly. Choosing the
    next candidate on a genuine collision is then a local `+= 1` in
    `submit_derivative`, not a re-read: every id already known to exist at
    the time of the very first allocation read is strictly less than the
    id that just collided (that is what made `max(...) + 1` equal to it),
    so incrementing past a value just proven occupied cannot re-collide
    with anything already seen, and a further collision if a THIRD
    submitter also raced for it is caught the identical way, one exact-key
    lock at a time. Verified this resolves the deadlock: the same
    concurrent-loser scenario, rebuilt against this shape, had every loser
    succeed at consecutive fresh ids, no deadlock, no lock wait timeout.

    **What this helper does NOT do.** It bypasses DataJoint's type codecs
    entirely — a raw `dj.conn().query()` cursor, not `to_dicts()` — so a
    blob column would come back as raw bytes rather than the unpacked
    value. Harmless for `Activation` today, which has no blob column, but a
    trap for a future caller who reuses this helper against a table that
    has one. Kept intentionally narrow — `Activation`-only, exact-primary-
    key-only, one row only — so a future misuse in the shape that caused
    this bug is not just documented against but structurally harder to
    reach: there is no parameter here that accepts an arbitrary query.
    """
    missing = set(Activation.primary_key) - set(key)
    if missing:
        raise ValueError(
            f"_locking_read_one needs every Activation.primary_key attribute; "
            f"missing {sorted(missing)} from the given key {sorted(key)}"
        )
    exact_key = {k: key[k] for k in Activation.primary_key}
    cursor = dj.conn().query(
        (Activation & exact_key).make_sql() + " LOCK IN SHARE MODE", as_dict=True
    )
    rows = list(cursor.fetchall())
    return rows[0] if rows else None


def submit_derivative(
    idempotency_key: str,
    task_type: str,
    origin: str,
    selection: dict,
    run_numbers: list[int] | tuple[int, ...],
    payload: dict,
    requested_by: str | None = None,
    probe_runs: dict[str, list[int]] | None = None,
    run_assertions: list[dict] | tuple[dict, ...] = (),
    read_stored_payload: Callable[[dict], dict] | None = None,
    guard: Callable[[], None] | None = None,
) -> dict:
    """Record a request and the derivative activation its run set selects.
    ``guard`` is `submit()`'s, called first inside the transaction.

    Mirrors ``submit()``'s structure — the activation guard, the no-nesting
    guard, ``_reject_key_reuse``, one transaction — and differs in exactly
    three places, below. See the module docstring's "``submit()`` only ever
    produces canonical activations" paragraph for why ``submit()`` itself
    cannot do this: its selection carries no run set, so it has nothing to
    key a derivative's identity on.

    **1. The dedupe is on the selection, not the key.**
    ``digest = selection_hash(task_type, run_numbers)`` is this derivative's
    identity (parent spec section 8.3: a derivative's identity is its run
    set -- its block set until design spec
    `2026-10-01-session-listing-and-run-requests-design.md` -- unlike a
    canonical's, which is its (session, montage)). Before
    inserting anything, an existing ``Activation`` already carrying that hash
    for this session and montage is returned as-is — section 11.3's "a
    request whose (selection, task type) is already in flight returns the
    running one instead of starting a second" — the same structural-lookup
    shape ``submit()`` uses for canonical dedupe, keyed on the hash instead
    of on (session, montage) alone.

    **2. Index allocation retries on a real collision, resolving it the way
    section 11.3 requires.** A derivative needs a real ``activation_id``
    allocator — ``submit()`` can pin ``0`` only because its dedupe returns
    early on ANY existing canonical, so it never allocates a second one.
    Here, ``activation_id`` is read as the current max for this montage and
    written as ``max + 1``, inside this same transaction, with NO
    ``skip_duplicates``: a primary-key collision must raise rather than be
    silently absorbed, the identical reasoning ``paramset.register`` documents
    at length for its own index allocation — ``skip_duplicates`` cannot tell
    "someone else already claimed this id for the same selection" from
    "someone else claimed it for a DIFFERENT one", and would discard this
    submission's row under no index at all rather than surface the collision.

    A raised collision is then handled the way ``paramset.register`` handles
    its own, bounded at ``_MAX_DERIVATIVE_ALLOCATE_ATTEMPTS`` attempts:
    re-check whether the rival that just won this id shares this exact
    selection (``selection_hash`` included). If it does, that is not
    contention — just a lost race to write something equivalent — and
    section 11.3's "returns the running one instead of starting a second"
    applies exactly as it does for the sequential case, so the rival's key
    is returned rather than raising. A previous version of this function
    stopped here and let the collision raise unconditionally, which is wrong
    for exactly this case: two researchers submitting the identical
    selection concurrently is the ordinary shape of "legitimate and
    expected" concurrent runs section 11.3 describes, not an error. If the
    rival's selection differs, this is genuine contention over the same id
    for two different asks, so the allocation retries with the next
    candidate id, so the second researcher's distinct, legitimate submission
    gets its own id rather than being destroyed outright.

    **The re-check is an exact-primary-key locking read
    (``_locking_read_one``), never a range read, and the next candidate on a
    genuine collision is a local increment, never a re-read of the max.** A
    range-shaped first version of this fix — locking-reading this montage's
    rows (``Activation & montage_key``, an unbounded primary-key prefix) to
    recheck the rival and recompute the max — passed every test in this
    file and still deadlocked under real concurrency: a locking read that
    is not an exact unique-index match takes InnoDB next-key locks across
    the whole range it scans, regardless of how selective an additional
    non-indexed filter (``selection_hash``) in the same query is. Two
    losers taking that same compatible gap lock and then both trying to
    INSERT into it — which needs an insert-intention lock, which DOES
    conflict with a held gap lock — deadlock on each other. Reproduced with
    genuinely concurrent OS processes: one succeeded, the other died with a
    real MySQL error 1213. Worse than the deadlock itself: DataJoint's
    adapter does not translate error 1213 or 1205 (lock wait timeout), so
    either would have escaped as a raw ``pymysql.err.OperationalError`` —
    caught by neither ``except dj.errors.DuplicateError`` above nor by any
    caller catching ``dj.DataJointError``, defeating section 11.3 for
    exactly the concurrent case this retry exists to handle. See
    ``_locking_read_one``'s own docstring for the full account, including
    why ``FOR UPDATE`` does not help either, and why the exact-key shape
    needs no range read at all: the id that just collided is already known,
    so the next candidate is a plain ``+= 1``, not a query — verified this
    resolves the deadlock, with every loser in the same concurrent scenario
    succeeding at a fresh id instead.

    Two differences from ``paramset.register``'s version of this loop, both
    because ``submit_derivative`` runs its whole body inside one open
    transaction and ``paramset.register`` does not. First: ``paramset.
    register``'s retries are free fresh reads — each attempt is its own
    auto-committing statement, so a plain re-read there already sees the
    latest committed state (confirmed directly, including the
    ``autocommit=False`` counterfactual — see ``paramset.py``'s own module
    docstring for that account). Here, DataJoint opens every transaction
    with ``START TRANSACTION WITH CONSISTENT SNAPSHOT`` (confirmed in the
    installed 2.3.2 package), which fixes an ordinary SELECT's view of the
    database for the whole transaction's lifetime — verified live against a
    real MySQL 8.0 instance that a plain re-read here would still show the
    pre-collision state even after a genuinely separate connection commits a
    rival row, while a locking read on the exact colliding row sees it. The
    re-check therefore goes through ``_locking_read_one`` instead of
    DataJoint's normal query interface; the same-connection trick
    ``tests/schema/test_paramset.py`` uses for ``paramset.register``'s own
    retry test could not have caught a plain re-read being wrong here (a
    single connection always sees its own writes, which is exactly what
    would hide this) — this function's own tests use a genuinely separate
    connection instead. Second: exhausting the bound raises a bare
    ``DataJointError`` here rather than a dedicated exception type, matching
    this module's own existing convention (the ``is_activated()`` and
    ``in_transaction`` guards above raise the same way) rather than
    borrowing ``paramset.ContentionExhausted``, which names a different
    module's registration path and would be a strange type for a caller of
    this function to have to catch.

    Zero is reserved for canonical even when none has been submitted yet for
    this montage: a montage with no ``Activation`` rows at all allocates its
    first derivative at ``1``, not ``0``. ``submit()`` always targets
    ``activation_id=0`` with ``skip_duplicates=True`` for its canonical row;
    if a derivative had already claimed ``0``, a later canonical submission
    would silently no-op against the derivative's row instead of inserting
    its own, and hand its caller a key that names somebody else's derivative
    under the role it asked for. Reserving ``0`` keeps that collision
    unreachable regardless of which kind of activation a montage sees first —
    a derivative may legitimately be requested before any canonical exists.

    **3. What gets written.** ``role='derivative'``, ``selection_hash=digest``,
    and one ``ActivationRun`` row per distinct run number — sorted and
    de-duplicated the same way ``selection_hash`` itself canonicalises
    ``run_numbers``, since ``ActivationRun`` carries no columns beyond its
    primary key: a run is either in the selection or it is not, and there
    is nothing multiplicity could mean here. And ``probe_runs``' rows in
    ``ActivationProbeRun``, the runs each probe's sort covers, which the
    responder states as the whole run set for every probe the request names.
    Before any of that, and on its dedupe paths too, what the request asserts
    (``_record_assertions``): its ``RunAssertion`` rows, so a refusal in this
    transaction leaves none.

    **A derivative never supersedes a canonical.** ``supersedes`` is written
    nowhere in this function, and nowhere else in this codebase. It exists on
    ``Activation`` for a regenerated canonical to point at the one it
    replaces (see ``Activation``'s definition) — a relationship that only
    ever holds between two canonicals. A derivative's provenance is fully
    carried by ``request_key`` and ``selection_hash``; it replaces nothing,
    and no code path should ever write its ``supersedes``.

    Returns the ``Activation`` key. Reusing an ``idempotency_key`` for a
    different request — now including one that names a different run set —
    raises ``DataJointError``; see ``_reject_key_reuse``.
    """
    if not schema.is_activated():
        # Same reasoning as submit()'s guard: without this, calling before
        # activate() fails inside the transaction below with DataJoint's
        # "Cannot declare new tables inside a transaction", which says
        # nothing about which call was actually wrong.
        raise dj.DataJointError(
            "request.activate(prefix) must run before submit_derivative() — "
            "the Request/Activation tables are not yet bound to a database."
        )

    if dj.conn().in_transaction:
        raise dj.DataJointError(
            "submit_derivative() opens its own transaction and DataJoint "
            "transactions do not nest, so it cannot be called from inside "
            "one. Call it as its own unit of work; see submit()'s docstring."
        )

    if not run_numbers:
        # Checked before opening the transaction, alongside the two guards
        # above: run_numbers=[] is not a smaller selection, it is not a
        # selection at all. Without this, selection_hash("neural", [])
        # still produces a stable digest, so it would silently succeed —
        # writing a role='derivative' Activation with zero ActivationRun
        # rows, a derivative covering nothing, which section 8.3's "any
        # hand-picked subset" does not describe (review round 2, Minor).
        raise dj.DataJointError(
            "submit_derivative() needs at least one run number: an empty "
            "selection would create a derivative covering nothing, which is "
            "not a valid selection."
        )

    import datetime as _dt

    montage_key = {
        k: selection[k] for k in ("subject", "session_datetime", "montage_id")
    }
    digest = selection_hash(task_type, run_numbers)
    selection_key = {**montage_key, "selection_hash": digest}

    with dj.conn().transaction:
        if guard is not None:
            guard()
        # Read before writing, rather than `insert1(..., skip_duplicates=True)`:
        # skip_duplicates cannot tell a retry from key reuse. See
        # _reject_key_reuse, including what the derivative-specific
        # selection_hash comparison closes.
        prior = Request & {"idempotency_key": idempotency_key}
        if prior:
            _reject_key_reuse(
                prior.fetch1(),
                idempotency_key=idempotency_key,
                task_type=task_type,
                origin=origin,
                payload=payload,
                requested_by=requested_by,
                selection_key=selection_key,
                read_stored_payload=read_stored_payload,
            )
        else:
            # No skip_duplicates: the only duplicate reachable here is another
            # writer inserting the same key between the read above and this
            # write, which must fail loudly and roll back the whole
            # submission rather than quietly proceed on somebody else's
            # Request row.
            Request.insert1(
                {
                    "idempotency_key": idempotency_key,
                    "task_type": task_type,
                    "origin": origin,
                    "payload": payload,
                    "requested_by": requested_by,
                    "requested_at": _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
                }
            )

        _record_assertions(run_assertions)
        existing = Activation & selection_key
        if existing:
            # One fetch1() for the whole row rather than one per key
            # attribute, matching submit()'s own dedupe branch above.
            row = existing.fetch1()
            return {k: row[k] for k in Activation.primary_key}

        # max(existing activation_id for this montage) + 1, reserving 0 for
        # canonical -- see this function's "Zero is reserved" docstring
        # paragraph. to_arrays(), not fetch(): DataJoint 2.3.2 deprecates
        # bare fetch() outright, and this project's suite must stay at zero
        # warnings -- the same reason paramset.register reads its own max
        # this way. An ordinary (non-locking) read is correct for this FIRST
        # attempt -- nothing has raced this transaction yet in the
        # overwhelmingly common case -- unlike the retry below, which reads
        # one exact row rather than a range; see _locking_read_one's
        # docstring for why a range read here deadlocks under real
        # concurrency.
        used = (Activation & montage_key).to_arrays("activation_id")
        activation_id = int(max(used) + 1) if len(used) else 1

        for _ in range(_MAX_DERIVATIVE_ALLOCATE_ATTEMPTS):
            key = {**montage_key, "activation_id": activation_id}
            try:
                _insert_new_derivative(
                    {
                        **key,
                        "role": "derivative",
                        "request_key": idempotency_key,
                        "created_at": _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None),
                        "selection_hash": digest,
                    }
                )
                break
            except dj.errors.DuplicateError:
                # See this function's docstring, "2. Index allocation
                # retries...", and _locking_read_one's own docstring for why
                # this must be an exact-primary-key locking read of the one
                # row that just collided -- never a range read over this
                # montage -- and why the next candidate below is a local
                # increment rather than a re-read of the max.
                rival = _locking_read_one(key)
                if rival is not None and rival["selection_hash"] == digest:
                    # The rival that won this id shares this exact
                    # selection: not contention, just a lost race to write
                    # something equivalent. Return their key, same as the
                    # sequential dedupe above -- section 11.3.
                    return {k: rival[k] for k in Activation.primary_key}
                # The rival claimed this id for a DIFFERENT selection (or,
                # in principle, vanished -- handled the same way either way):
                # genuine contention. Try the next id; see _locking_read_
                # one's docstring for why this is safe without a range
                # re-read of the max.
                activation_id += 1
                continue
        else:
            raise dj.DataJointError(
                f"submit_derivative: exhausted {_MAX_DERIVATIVE_ALLOCATE_ATTEMPTS} "
                f"attempts to allocate an activation_id for {montage_key!r} -- "
                "either sustained genuine contention or a stuck retry loop."
            )

        _record_run_sets(key, run_numbers, probe_runs)
        return key


def activate(prefix: str = DEFAULT_PREFIX) -> None:
    """Bind these tables to `{prefix}request`. Idempotent."""
    core.activate(prefix=prefix)
    if not schema.is_activated():
        schema.activate(f"{prefix}request", create_tables=True)
