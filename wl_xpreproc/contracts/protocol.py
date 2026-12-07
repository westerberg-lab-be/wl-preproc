"""wl.works <-> wl-xpreproc protocol. Frozen interface — see spec section 11.2.

Transport is pull-only: wl.works opens every connection and this host never
initiates, because the app binds only to a WireGuard interface and this machine
is on the lab LAN. Consequently everything wl-xpreproc needs from the ELN arrives
in the request payload, which is why JobRequest carries a MetadataBundle.

wl.works renders our strings as escaped plain text because a compromised host
controls its UI. We refuse to emit markup at all rather than relying on that.
"""

from __future__ import annotations

import datetime
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from pydantic_core import PydanticCustomError

SCHEMA_VERSION = 1

Verdict = Literal["ok", "degraded", "down", "unknown"]
"""The four values wl.works validates against, per its Plan 10 section 1.1.

This host emits only three of them. `unknown` is what *wl.works* records when
a host goes silent past its `stale_after_seconds` -- it is their word for our
absence, and we are never in a position to assert it about ourselves. See
`responder/health.py`.
"""

_MARKUP_RE = re.compile(r"[<>&]")


def contains_markup(text: str) -> bool:
    """True if text holds any character that could be interpreted as markup."""
    return _MARKUP_RE.search(text) is not None


# A distinct, literal substitute per character -- never one shared placeholder
# for all three. Collapsing `<`, `>` and `&` onto a single stand-in would make
# two different offending inputs (`A&B` and `A<B`) render identically once
# substituted, which is the exact rule `Reading`/`Action` themselves already
# argue from: two different facts must never render the same way. None of the
# three substitutes contains `<`, `>` or `&` itself, so applying them in any
# order cannot re-introduce the character it just removed, and they are named
# after the character rather than shaped like real markup (no leading `&` or
# trailing `;`) so a reader -- human or wl.works' own renderer -- can never
# mistake the substitute for the markup it stands in for.
_MARKUP_SUBSTITUTES = {"<": "(lt)", ">": "(gt)", "&": "(amp)"}


def plain_text(text: str) -> str:
    """`text`, safe to interpolate into a `Reading`/`Action` field that a
    producer does not fully control -- an exception message, a filesystem
    path -- where the content is a genuine fact worth reporting and simply
    dropping it on a markup collision would discard the one thing the field
    exists to carry.

    Not a fallback triggered by `_reject_markup`'s `ValidationError`: a
    fallback has to be constructible on its own, which means it has to be a
    constant, which means it cannot carry the very fault text it was
    handed -- and it would render a markup collision identically to a
    genuine defect (a mistyped f-string, a raw HTML fragment pasted into a
    label), which is the rule this module's own docstring gives for why
    markup is refused outright rather than escaped ("We refuse to emit
    markup at all rather than relying on that"). So this runs BEFORE
    construction, on the specific text a producer knows is untrusted, and
    the reading still carries the real fault -- spelled out, not hidden.

    Use on interpolated, producer-supplied VALUES only. Never on `label`:
    every `label` in this codebase is a hardcoded constant, and markup
    appearing in a constant is a real defect that must keep failing loudly
    at construction, exactly as `_reject_markup` already does for it.
    """
    for char, substitute in _MARKUP_SUBSTITUTES.items():
        text = text.replace(char, substitute)
    return text


def _reject_markup(value: str) -> str:
    if contains_markup(value):
        raise ValueError(f"markup is not permitted in rendered strings: {value!r}")
    return value


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: str
    label: str
    value: str
    featured: bool

    @field_validator("label", "value")
    @classmethod
    def _plain_text_only(cls, value: str) -> str:
        return _reject_markup(value)


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    label: str

    @field_validator("label")
    @classmethod
    def _plain_text_only(cls, value: str) -> str:
        return _reject_markup(value)


class HealthResponse(BaseModel):
    """Served at the health check URL wl.works polls.

    The host publishes its own action list, so adding a sixth job type needs no
    change on the wl.works side.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Verdict
    readings: list[Reading]
    actions: list[Action]


# Bounds that mirror a column this payload lands in, so a value that cannot be
# stored is refused on the wire rather than truncated by MySQL or raised as an
# `IntegrityError` two layers down. Each names its column: when the column
# moves, grep finds this.
_MontageId = Annotated[int, Field(ge=-128, le=127)]  # core.Montage.montage_id : tinyint
_InsertionNumber = Annotated[int, Field(ge=0, le=255)]  # ephys.ProbeInsertion : tinyint unsigned
_ProbeSerial = Annotated[str, Field(max_length=32)]  # ephys.Probe.probe_serial : varchar(32)
_TrajectoryId = Annotated[str, Field(max_length=64)]  # ephys.ProbeInsertion : varchar(64)
# `allow_inf_nan=False` does NOT survive export -- JSON Schema has no way to say
# "finite", so `docs/schemas/job_request.json` shows these as a bare `number`.
# Stated rather than left to be discovered: this is the one constraint here that
# the published artifact cannot carry, so wl.works' fake will not inherit it.
# It is still worth enforcing, because Python's own `json.loads` accepts the
# non-standard `NaN` and `Infinity` literals by default -- so a payload that no
# conforming JSON writer could produce is nonetheless one this host could parse.
_SessionSeconds = Annotated[float, Field(allow_inf_nan=False)]


class MontageBoundary(BaseModel):
    """One maximal interval with no probe movement and no bank change, as
    wl.works asserts it -- design spec section 8.3's "recording montage".
    Retired from requests with `MetadataBundle.montage_boundaries` (design
    spec `2026-11-24-montages-design.md` section 4.6): this host derives a
    session's montages. Kept so the field keeps its shape in the schema.

    Typed rather than `dict[str, Any]` because this payload is a frozen
    interface with a second implementer: section 11.2 records that wl.works'
    18b tests are contract tests against a *fake* wl-xpreproc, and a fake can
    only be built from what the contract writes down. An untyped list exports
    to `{"type": "object", "additionalProperties": true}`, which tells that
    implementer nothing at all -- while `responder/jobs.py` validated these
    fields anyway, in a module no other repository reads.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    montage_id: _MontageId
    start_s: _SessionSeconds
    end_s: _SessionSeconds


_Area = Annotated[str, Field(min_length=1, max_length=32)]  # ephys.InsertionLocation.area : varchar(32)


class InsertionTarget(BaseModel):
    """The insertion's aim, as wl.works' `item_insertion` holds it:
    `targetArea`, `atlas` and `atlasLevel`, "a copy of the plan's target"
    (its Plan 19). All three or none (design spec
    `2026-09-30-nwb-probes-design.md` section 4): an area without its atlas
    names no place."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    area: _Area
    atlas: Annotated[str, Field(min_length=1, max_length=32)]  # InsertionLocation.atlas : varchar(32)
    atlas_level: Annotated[int, Field(ge=0, le=255)]  # InsertionLocation.atlas_level : tinyint unsigned


class InsertionAreaAssignment(BaseModel):
    """The latest of wl.works' `insertion_area_assignment` rows for the
    insertion: one area, who or what assigned it, and when. Plan 19's row
    lists no atlas column, so none is carried (section 4)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    area: _Area
    source: Literal["histology", "functional_mapping", "waveform_depth", "structural_imaging", "at_rig", "other"]
    asserted_at: datetime.datetime


class ProbeEntry(BaseModel):
    """One penetration: which probe, which insertion, and which trajectory it
    ran against. Section 11.2's payload block, verbatim: *"probe serials +
    insertions, trajectory_id per insertion"*.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    serial: _ProbeSerial
    insertion_number: _InsertionNumber

    # **Optional, and the absence is not always temporary.** Ruled 2026-08-26:
    # probes are sometimes inserted along a trajectory that was never planned,
    # so at insertion time there is no trajectory resource to name -- not a
    # planned one (none was designed) and not an achieved one (no post-operative
    # scan has happened). wl-works' 2026-08-22-trajectory-identity-design.md
    # section 9 item 1 leaves this open on their side and warns against "a null
    # that means three things"; section 9 item 2 is why the case is legitimate
    # rather than an error.
    #
    # So this host records what arrived and infers nothing from its absence.
    # Null here means "no trajectory was supplied with this request" and NOT
    # which of the reasons applies -- the discipline `core.RunAssertion` keeps
    # for runs: recording an assertion is not authoring it.
    #
    # **It is not a quarantine condition, and must never be confused with one.**
    # Design spec section 8.3's "no insertion record -> no canonical" is about a
    # missing INSERTION, which leaves a probe move invisible and would have the
    # sort run straight across it. A present insertion naming no trajectory
    # hides nothing: the montage is still known, and only the electrode ->
    # CT/MR chain is unavailable for that penetration.
    trajectory_id: _TrajectoryId | None = None

    # Both optional, so requests without them stay valid (section 4). The
    # file carries both, each labelled for what it is (the requester's
    # decision 1 of 2026-09-30).
    target: InsertionTarget | None = None
    area_assignment: InsertionAreaAssignment | None = None


class SubjectDetails(BaseModel):
    """The animal, as wl.works' own record states it: what an NWB file's
    `subject` needs beyond an id (design spec
    `2026-09-28-nwb-builder-design.md` section 9, the requester's decision
    of 2026-09-28). Optional in the request; `responder/jobs.py::accept`
    writes it into element-animal's own tables, replacing the stub
    `ingest/landing.py` lands."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # A Latin name, as element-animal's `Species` prefers for NWB export.
    species: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    sex: Literal["M", "F", "U"] = "U"
    date_of_birth: datetime.date | None = None
    # What the lab calls the animal; the file's `subject.description` carries it.
    nickname: Annotated[str, Field(min_length=1, max_length=64)] | None = None

    @field_validator("nickname")
    @classmethod
    def _a_nickname_has_a_character_that_shows(cls, value: str | None) -> str | None:
        # `PydanticCustomError`, not `ValueError`, for the reason
        # `MetadataBundle._blocks_are_retired` gives.
        if value is not None and not value.strip():
            raise PydanticCustomError("blank_nickname", "nickname is only white space; leave it out or give one")
        return value


class RunEntry(BaseModel):
    """One run wl.works holds for the session: its copy of a run `GET
    /sessions` listed, measured from the recording, and its own id for it
    (design spec `2026-10-01-session-listing-and-run-requests-design.md`
    section 3.1). Checked against `core.Run` as the request arrives."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_number: Annotated[int, Field(ge=1, le=32767)]  # core.Run.run_number : smallint, from 1
    start_s: _SessionSeconds
    end_s: _SessionSeconds
    works_run_id: Annotated[str, Field(min_length=1, max_length=64)]  # core.RunAssertion : varchar(64)
    # wl.works' mark that the run is bad, and why (design spec
    # `2026-11-24-wl-works-requests-design.md` section 2). Defaults keep every
    # earlier payload valid.
    marked_bad: bool = False
    bad_reason: Annotated[str, Field(max_length=1000)] | None = None

    @model_validator(mode="after")
    def _a_mark_and_its_reason_go_together(self) -> RunEntry:
        # `PydanticCustomError`, not `ValueError`, for the reason
        # `MetadataBundle._blocks_are_retired` gives.
        if self.marked_bad and not (self.bad_reason or "").strip():
            raise PydanticCustomError(
                "bad_run_without_reason", "run {run_number}: marked_bad needs a bad_reason that is not empty",
                {"run_number": self.run_number})
        if self.bad_reason is not None and not self.marked_bad:
            raise PydanticCustomError(
                "reason_without_bad_run", "run {run_number}: bad_reason is given but marked_bad is not set",
                {"run_number": self.run_number})
        return self


class MetadataBundle(BaseModel):
    """Everything wl-xpreproc needs from the ELN, carried inbound with the request."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Retired (design spec `2026-10-01-session-listing-and-run-requests-design.md`
    # section 3.1): a request asserts runs, in `runs` below. Kept in the shape
    # only so a request still sending blocks is told what replaced them rather
    # than that the field is unknown; an empty list, which every request sent
    # while the field was required, says nothing and is accepted.
    blocks: list[dict[str, Any]] = Field(default=[], json_schema_extra={"maxItems": 0, "deprecated": True})
    # Retired as `blocks` is (design spec `2026-11-24-montages-design.md`
    # section 4.6): this host derives a session's montages from `PUT
    # /positions` and lists them in `GET /sessions`, and a request names one
    # in `selection.montage_id`. An empty list says nothing and is accepted.
    montage_boundaries: list[MontageBoundary] = Field(default=[], json_schema_extra={"maxItems": 0,
                                                                                    "deprecated": True})
    probes: list[ProbeEntry]
    experimenter: Annotated[str, Field(max_length=64)]
    subject: str
    task_types: list[str]
    subject_details: SubjectDetails | None = None
    # The ethics approval (ECD) the animal was under on the session's day, and
    # the EU Commission's public summary identifier (NTS), from wl.works'
    # register, frozen as sent; the file's `protocol` states them (design spec
    # `2026-12-03-ethics-approval-design.md`). Either may be left out.
    ethics_approval: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    nts_identifier: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    # Every run wl.works holds for the session (design spec
    # `2026-10-01-session-listing-and-run-requests-design.md` section 3.1).
    runs: list[RunEntry] = []

    @field_validator("blocks")
    @classmethod
    def _blocks_are_retired(cls, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # A `PydanticCustomError`, not a `ValueError`: pydantic keeps a
        # raised `ValueError` itself in the error's `ctx`, which the `422`
        # body (`responder/handler.py::_error_body`) cannot serialise, and
        # the refusal went out as a `500`.
        if blocks:
            raise PydanticCustomError(
                "retired_field", "metadata.blocks is retired: a request asserts its runs in metadata.runs, each "
                "with its works_run_id, as GET /sessions lists them")
        return blocks

    @field_validator("montage_boundaries", mode="before")
    @classmethod
    def _montage_boundaries_are_retired(cls, boundaries: Any) -> Any:
        # Before the items are read: a sender still sending boundaries is told
        # the field is retired, whatever its boundaries hold. A
        # `PydanticCustomError`, for the reason `_blocks_are_retired` gives.
        if isinstance(boundaries, list) and boundaries:
            raise PydanticCustomError(
                "retired_field", "metadata.montage_boundaries is retired: this host derives a session's montages "
                "from PUT /positions and lists them in GET /sessions; a request names one in selection.montage_id")
        return boundaries

    @field_validator("ethics_approval", "nts_identifier")
    @classmethod
    def _an_ethics_field_has_a_character_that_shows(cls, value: str | None, info) -> str | None:
        # `PydanticCustomError`, not `ValueError`, for the reason
        # `MetadataBundle._blocks_are_retired` gives.
        if value is not None and not value.strip():
            raise PydanticCustomError(f"blank_{info.field_name}",
                                      f"{info.field_name} is only white space; leave it out or give one")
        return value


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    domain: str
    selection: dict[str, Any]
    parameters: dict[str, Any]
    idempotency_key: Annotated[str, Field(min_length=1, max_length=64)]  # request.Request.idempotency_key : varchar(64)
    metadata: MetadataBundle


# -- NWB files: GET /nwb and PUT /nwb/active (design spec
# `2026-09-29-nwb-publishing-design.md` section 6). -------------------------


class ActivationKey(BaseModel):
    """One activation, as wl.works names it back to this host. A naive
    `session_datetime` is UTC, as every one this host issues is."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: Annotated[str, Field(min_length=1, max_length=64)]
    session_datetime: datetime.datetime
    montage_id: _MontageId
    activation_id: Annotated[int, Field(ge=0)]


# -- The behaviour job: POST /jobs with domain "behaviour", and GET
# /behaviour/results (design spec `2026-12-07-behaviour-job-design.md`
# sections 3.1 and 7). ------------------------------------------------------


class BehaviourRequest(BaseModel):
    """`POST /jobs`, `domain: "behaviour"`: run wl-xeval on one task of one
    canonical file. It carries no `metadata`, so no person's name (wl.works'
    ask 2): the file exists, and its metadata was frozen when it was
    written."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    domain: Literal["behaviour"]
    idempotency_key: Annotated[str, Field(min_length=1, max_length=64)]
    activation: ActivationKey
    # The task's declared name (wl.works' Plan 18 section 15, answer 1).
    task: Annotated[str, Field(min_length=1, max_length=255)]
    # The file's runs of that task that wl.works holds.
    run_numbers: Annotated[list[Annotated[int, Field(ge=1)]], Field(min_length=1)]


class BehaviourCommits(BaseModel):
    """The commits a result was made by; null where it never got that far."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    wl_xeval: str | None
    wl_xtasks: str | None
    wl_xcon: str | None
    wl_xpreproc: str | None


class ResultFile(BaseModel):
    """One file of a result's frozen copy, by its path inside the result."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    n_bytes: int
    sha256: str


class RefusedFile(BaseModel):
    """A file wl-xeval wrote that the copy refused whole: over its bound, a
    PNG without its signature, or a link."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    n_bytes: int
    bound: int
    reason: str


class BehaviourResultEntry(BaseModel):
    """One finished result: one (file, task), or a job's error before any
    task was read. Listed once it is finished, and never changed after."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    result_id: int
    job_id: int
    origin: Literal["wl_works", "auto"]
    # Every wl.works key the job answers; empty for "auto".
    idempotency_keys: list[str]
    activation: ActivationKey
    identifier: str
    task: str | None
    run_numbers: list[int] | None
    tree: Literal["live", "side"]
    outcome: Literal["ok", "not_analysed", "error"]
    # wl-xeval's manifest status for "not_analysed"; null otherwise.
    status: str | None
    reason: str
    commits: BehaviourCommits
    started_at: datetime.datetime | None
    finished_at: datetime.datetime
    files: list[ResultFile]
    refused: list[RefusedFile]


class BehaviourResults(BaseModel):
    """`GET /behaviour/results?since=<cursor>`: every result after the cursor,
    oldest first, and the cursor to send next time. The cursor only
    increases."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cursor: int
    results: list[BehaviourResultEntry]


class ActiveSetRequest(BaseModel):
    """`PUT /nwb/active`: the WHOLE set of activations wl.works wants on the
    fast share, every time. Sending the same set twice changes nothing."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    activations: list[ActivationKey]
    requested_by: Annotated[str, Field(min_length=1, max_length=64)] | None = None


class ActiveSetResponse(BaseModel):
    """`202`: how many activations the set holds, and which of them this
    host has no activation for yet (kept; they may be built later)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    accepted: int
    unknown: list[ActivationKey]


def as_naive_utc(value: datetime.datetime) -> datetime.datetime:
    """`value` as a naive UTC time: an aware one is converted to UTC and made
    naive, a naive one (UTC by this host's convention) is returned unchanged.
    It does not truncate; `ingest/landing.to_naive_utc` truncates to the second
    and imports DataJoint, which a contract module may not."""
    if value.tzinfo is None:
        return value
    return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)


class ProbePosition(BaseModel):
    """One insertion of one probe, in wall time, as wl.works records it.

    `insertion_number` is wl.works' identity for the position (1-255, never
    renumbered; gaps are fine). `*_after_run` names the gap between runs a
    person chose when the time alone is ambiguous: the gap after that run, `0`
    for the gap before the first run. No author is carried (O3).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    serial: Annotated[str, Field(min_length=1, max_length=32)]
    insertion_number: Annotated[int, Field(ge=1, le=255)]
    inserted_at: datetime.datetime
    ended_at: datetime.datetime | None = None
    end_kind: Literal["withdrawn", "moved"] | None = None
    inserted_after_run: Annotated[int, Field(ge=0, le=32767)] | None = None
    ended_after_run: Annotated[int, Field(ge=0, le=32767)] | None = None


    @model_validator(mode="wrap")
    @classmethod
    def _a_refusal_names_the_insertion(cls, data: Any, handler: Any) -> ProbePosition:
        """wl.works quotes our refusals to a person, so each names the field
        and the position's `insertion_number`. A field's own bound message
        does not carry it; this re-raises one that does, taking the number from
        the input. When the input's number is missing or invalid, the bound
        message stands as pydantic wrote it."""
        try:
            return handler(data)
        except ValidationError as error:
            number = data.get("insertion_number") if isinstance(data, dict) else None
            if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= 255:
                raise
            parts = []
            for item in error.errors():
                if item["type"].startswith("position_"):
                    parts.append(item["msg"])  # already names the insertion
                else:
                    field = ".".join(str(part) for part in item["loc"]) or "position"
                    parts.append(f"{field}: {item['msg']} (insertion_number {number})")
            raise PydanticCustomError(
                "position_field_invalid", "{detail}", {"detail": "; ".join(parts)}
            ) from None

    @model_validator(mode="after")
    def _an_end_comes_whole_and_in_order(self) -> ProbePosition:
        # `PydanticCustomError`, not `ValueError`, for the reason
        # `MetadataBundle._blocks_are_retired` gives.
        n = self.insertion_number
        if self.ended_at is None:
            for name in ("end_kind", "ended_after_run"):
                if getattr(self, name) is not None:
                    raise PydanticCustomError(
                        "position_end_incomplete",
                        "{name} is given without ended_at for insertion_number {n}",
                        {"name": name, "n": n},
                    )
            return self
        if self.end_kind is None:
            raise PydanticCustomError(
                "position_end_incomplete",
                "ended_at is given without end_kind for insertion_number {n}",
                {"n": n},
            )
        if as_naive_utc(self.ended_at) < as_naive_utc(self.inserted_at):
            raise PydanticCustomError(
                "position_ends_before_it_starts",
                "ended_at is before inserted_at for insertion_number {n}",
                {"n": n},
            )
        return self


class PositionsReopen(BaseModel):
    """A request to reopen a session's positions after it fired (design spec
    `2026-11-28-reopen-positions-design.md`). `reason` is wl.works' account of
    the change, which it writes itself from the correction with no typed text
    and no names (its montages adoption, answer 11, 2026-11-29): stored and
    listed in `GET /sessions`, never put in an NWB file. A refusal names the
    field, as wl.works quotes it to a person."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reason: Annotated[str, Field(min_length=1, max_length=1000)]

    @model_validator(mode="wrap")
    @classmethod
    def _a_refusal_names_the_field(cls, data: Any, handler: Any) -> PositionsReopen:
        try:
            return handler(data)
        except ValidationError as error:
            if all(item["type"] == "reopen_reason_blank" for item in error.errors()):
                raise
            parts = []
            for item in error.errors():
                field = ".".join(["reopen", *(str(part) for part in item["loc"])])
                parts.append(f"{field}: {item['msg']}")
            raise PydanticCustomError(
                "reopen_invalid", "{detail}", {"detail": "; ".join(parts)}
            ) from None

    @field_validator("reason")
    @classmethod
    def _not_only_white_space(cls, value: str) -> str:
        if not value.strip():
            # `PydanticCustomError`, not `ValueError`, for the reason
            # `MetadataBundle._blocks_are_retired` gives.
            raise PydanticCustomError(
                "reopen_reason_blank",
                "reopen.reason is only white space: say why the positions are reopened",
            )
        return value


class PositionsRequest(BaseModel):
    """`PUT /positions`: the WHOLE set of one session's probe positions, every
    time. The highest `positions_seq` wins until the session's first accepted
    job request; sending the same set twice changes nothing. No author is
    carried (O3): a person's name leaves wl.works only in a job request."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: Annotated[str, Field(min_length=1, max_length=64)]
    session_datetime: datetime.datetime
    positions_seq: Annotated[int, Field(ge=0, le=4294967295)]
    positions: list[ProbePosition]
    # Present only to reopen the session's positions after it fired, with the
    # person's reason; null in every other request.
    reopen: PositionsReopen | None = None

    @model_validator(mode="after")
    def _numbers_once_and_one_serial_at_a_time(self) -> PositionsRequest:
        seen: set[int] = set()
        for position in self.positions:
            if position.insertion_number in seen:
                raise PydanticCustomError(
                    "position_number_twice",
                    "insertion_number {n} is given twice in positions",
                    {"n": position.insertion_number},
                )
            seen.add(position.insertion_number)
        by_serial: dict[str, list[ProbePosition]] = {}
        for position in self.positions:
            by_serial.setdefault(position.serial, []).append(position)
        for serial, group in by_serial.items():
            ordered = sorted(group, key=lambda p: as_naive_utc(p.inserted_at))
            for earlier, later in zip(ordered, ordered[1:]):
                # Touching (an end equal to the next start) is not overlap;
                # an open end runs on without limit.
                if earlier.ended_at is None or as_naive_utc(earlier.ended_at) > as_naive_utc(later.inserted_at):
                    raise PydanticCustomError(
                        "positions_overlap",
                        "positions of serial {serial} overlap: insertion_number {a} and insertion_number {b}",
                        {
                            "serial": serial,
                            "a": earlier.insertion_number,
                            "b": later.insertion_number,
                        },
                    )
        return self


class PositionsResponse(BaseModel):
    """`200`: the seq this host now holds, and whether the set changed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    positions_seq: int
    changed: bool


class Placement(BaseModel):
    """Where a published file is: wl.works' location triple (its Plan 23
    section 10.1), the path relative to the share, and which share tier."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tier: Literal["slow", "fast"]
    host: str
    share: str
    path: str
    n_bytes: int


class NwbListingEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    activation: ActivationKey
    identifier: str
    status: Literal["written", "invalid", "refused"]
    reason: str
    placement: Placement | None
    # `contracts/nwb_description.py::NwbDescription`, exported on its own as
    # `nwb_description.json`; null for a refused activation.
    description: dict[str, Any] | None
    # The replacement canonical that supersedes this activation, or null
    # (design spec `2026-09-30-canonical-lifecycle-design.md` section 4).
    superseded_by: int | None
    # The `positions_seq` of the reopened positions that replaced the montage
    # this file was built for, or null (reopen-positions design spec).
    superseded_by_positions_seq: int | None = None


class NwbListing(BaseModel):
    """`GET /nwb?since=<cursor>`: every file whose record changed after the
    cursor, and the cursor to send next time. The cursor only increases."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cursor: int
    files: list[NwbListingEntry]


# -- Landed sessions: GET /sessions (design spec
# `2026-10-01-session-listing-and-run-requests-design.md` section 2). --------

ListedFlagCode = Literal[
    "waiting_for_run_markers",
    "repeated_run_number",
    "repeated_block_number",
    "run_without_block",
    "bank_change_in_run",
    "block_type_unknown",
    "task_unknown",
    "block_outside_runs",
    "rig_record_problem",
    "ends_before_start",
    "position_edge_ambiguous",
    "position_edge_inside_run",
    "probe_without_position",
]


class ListedFlag(BaseModel):
    """A fact wl.works shows beside the session as a hint. None blocks
    anything here. `run_number` and `block_number` say where, when it is one
    run or one block; `segment_id` when it is one SpikeGLX file.

    `ends_before_start` is the one flag that means something was withheld: a
    run, block or file whose end comes before its start is left out of the
    entry, and this flag names it, with both its times, in its stead (design
    spec `2026-11-24-wl-works-requests-design.md` section 4.5)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: ListedFlagCode
    message: str
    run_number: int | None = None
    block_number: int | None = None
    segment_id: str | None = None
    # The position and edge a position flag is about (`position_edge_*`).
    serial: str | None = None
    insertion_number: int | None = None
    edge: Literal["start", "end"] | None = None


def _in_order(item: str, start_s: float, end_s: float) -> None:
    """The backstop behind `listing/entry.py::build_entry`, which leaves out
    what ends before it starts by `listing/order.py`'s same rule, so this
    cannot fire from it. Equal start and end is allowed. A
    `PydanticCustomError`, for the reason `MetadataBundle._blocks_are_retired`
    gives."""
    if end_s < start_s:
        raise PydanticCustomError(
            "ends_before_start", "{item} ends at {end_s} s, before its start at {start_s} s",
            {"item": item, "start_s": start_s, "end_s": end_s})


class ListedProbe(BaseModel):
    """One probe in one SpikeGLX segment, from `ephys.ProbeCensus`. Two
    segments with the same `electrode_config_hash` for a serial share a bank
    setting. `electrodes` are SpikeGLX electrode numbers (bank x 384 +
    channel for the NP1.0 family), the saved channels only; `imro_table` is
    the segment's `~imroTbl`, verbatim."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    stream: str
    serial: str | None
    part_number: str | None
    probe_type: str | None
    electrode_config_hash: str | None
    n_electrodes: int | None
    electrodes: list[int] | None
    imro_table: str | None
    problem: str


class ListedSegment(BaseModel):
    """One SpikeGLX file's extent on the recording's clock, and its probes:
    null until the probe census has read it, which is not the same as a run
    that recorded no probe (`[]`)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    segment_id: str  # the file's path within its system's folder
    start_s: float
    end_s: float
    probes: list[ListedProbe] | None

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> ListedSegment:
        _in_order(f"file {self.segment_id}", self.start_s, self.end_s)
        return self


class ListedBlock(BaseModel):
    """A measured block: consecutive trials under one block type, inside a
    run. `block_number` is its number in the session, as `BLOCK_START`
    strobes it; `block_in_run` its order in its run, from 1. `closed` is
    null when it was never recorded: a session event-staged before
    2026-10-01 kept no block closure."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    block_number: int
    block_in_run: int
    block_type: str | None
    start_s: float
    end_s: float
    closed: bool | None
    n_trials: int

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> ListedBlock:
        _in_order(f"block {self.block_number}", self.start_s, self.end_s)
        return self


class ListedRun(BaseModel):
    """A measured run (`core.Run`) with the rig's record of it
    (`core.RunRecord`). `segments` names, by `segment_id`, the SpikeGLX segments
    it spans; each is listed once, in the session's `segments`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_number: int
    task_code: int
    task: str | None
    # The content hash of the task file the run ran (`sha256:` and its digest),
    # from its start row; null where the rig named none, or named a path.
    task_hash: str | None = None
    start_s: float
    end_s: float
    closed: bool
    stopped_because: str | None
    stop_kind: str | None
    # The display calibration the run ran against, from its start row; null
    # where the rig's record names none (design spec
    # `2026-10-14-session-kind-and-warnings-design.md` section 4).
    calibration: str | None
    segments: list[str]
    blocks: list[ListedBlock]
    # The run's paradigm and config, from its start and end rows (design spec
    # `2026-12-03-paradigms-design.md` goal 6; wl-xcon's paradigm design
    # section 5.9). `task_file` null means not recorded: a run recorded before
    # wl-xcon's paradigm build, and then every field here is null. `task_file` set and `config` null means the run started
    # from no config. Neither is ever filled from the other. Each
    # `config_changed_*` item is {name, config, run}: a setting whose value
    # differed from the config's at the run's start, and at its end (null
    # there with no config, or for a run with no end row).
    task_file: str | None = None
    paradigm_home: str | None = None
    paradigm_also_in: list[str] | None = None
    config: str | None = None
    config_version: str | None = None
    config_settings: dict | None = None
    config_changed_at_start: list[dict] | None = None
    config_changed_at_end: list[dict] | None = None
    paradigm_versions: dict | None = None
    part_versions: dict | None = None

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> ListedRun:
        _in_order(f"run {self.run_number}", self.start_s, self.end_s)
        return self


class ListedCalibration(BaseModel):
    """The display calibration the session opened with, as wl-xcon's
    `config.json` names it: its id, whether it is the sRGB standard nobody
    measured, and the day it was measured (empty for the standard)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str | None
    standard: bool | None
    measured_on: str | None


class ListedActor(BaseModel):
    """Who accepted a warning: `box` (a name typed at the rig, no account), `member`
    (a wl.works member, by name and wl.works account) or `system` (the rig itself,
    by its process's name, no account). Never the token's id or its issuer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: str | None
    name: str | None
    account: str | None


class ListedWarning(BaseModel):
    """One warning the session accepted, from wl-xcon's `warnings.jsonl`:
    its code and sentence, the session kinds it is acceptable in, how it was
    accepted (`open`, `start` or `--accept-warnings`), the measured run it
    was accepted for (null at the open, or when the run was not measured),
    and the rig's local time, its bookkeeping rather than a time on the
    recording's clock."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    detail: str | None
    accepted_in: list[str]
    how: str | None
    run_number: int | None
    at_local: str | None
    by: ListedActor | None


class ListedTrainingRecords(BaseModel):
    """How many of wl-xcon's training records the session has: its live
    parameter changes, and of its console controls the pauses and the manual
    rewards. `pauses` are a person's (a row with no actor included); `system_pauses` are the rig's own,
    sent when its display process died (`by_kind` "system"). The rows are in the database and the NWB file, not here (design
    spec `2026-10-18-training-records-and-backup-clock-design.md` section 3.4).
    Since 2026-11-07 `parameter_changes` counts a person's acts on a setting,
    one per act among a set, a hand-back, a range edit and a revert, since
    2026-11-28 a form too; a clear and a switch are not counted (design spec
    `2026-11-07-rig-record-fields-design.md` section 7)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    parameter_changes: int
    pauses: int
    manual_rewards: int
    system_pauses: int = 0


class RejectedFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    system: str
    file_path: str
    reason: str


class ListedMontageProbe(BaseModel):
    """One probe in one montage: its position's `insertion_number` (wl.works'),
    the site map it records there (null for a probe this host reads no channel
    map for), and the montage's runs sortable for it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    serial: str
    insertion_number: int
    electrode_config_hash: str | None
    sortable_runs: list[int]


class ListedMontage(BaseModel):
    """A span of the session over which every probe holds one position and
    one selection (design spec `2026-11-24-montages-design.md` section 4.5).
    `run_numbers` are the runs whose start lies in `[start_s, end_s)`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    montage_id: int
    start_s: float
    end_s: float
    run_numbers: list[int]
    probes: list[ListedMontageProbe]


class ListedSharedGroup(BaseModel):
    """The montages in which one probe held one electrode selection at one
    position. `electrodes` and `n_electrodes` are null for a probe this host
    reads no channel map for."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    group_id: int
    serial: str
    insertion_number: int
    montage_ids: list[int]
    n_electrodes: int | None
    electrodes: list[int] | None
    sortable_runs: list[int]


class ListedRetiredMontage(BaseModel):
    """A montage a reopen retired, and every accepted activation the retirement superseded, built or not (design
    spec `2026-11-28-reopen-positions-design.md`)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    montage_id: int
    positions_seq: int
    activation_ids: list[int]


class ListedRetiredGroup(BaseModel):
    """A shared group a reopen retired, and every accepted activation the retirement superseded, built or not."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    group_id: int
    positions_seq: int
    activation_ids: list[int]


class ListedReopen(BaseModel):
    """One reopen of the session's positions: the seq it opened at, wl.works'
    account of the change, and when."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    positions_seq: int
    reason: str
    at: datetime.datetime


class ListedDemo(BaseModel):
    """A demo session's record of what it is (wl-xcon's XC-502; design spec
    `2026-12-05-demo-marking-design.md` goal 3): what stood in for the eye
    (`gaze`, e.g. `mouse`), the noise added to each of its samples in
    degrees, and whether the field's light sensors' housings were stand-ins;
    each null where it could not be read."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    gaze: str | None
    noise_deg: float | None
    stand_in_housings: bool | None


class SessionEntry(BaseModel):
    """One landed session, as it stands now. A naive `session_datetime` is
    UTC, as every one this host issues is. `tier` is the timing tier, null
    until it is computed; D is quarantined, not published automatically."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: str
    session_datetime: datetime.datetime
    session_name: str
    tier: Literal["A", "B", "C", "D", "N", "L"] | None
    rejected_segments: list[RejectedFile]
    runs: list[ListedRun]
    segments: list[ListedSegment]
    probes: list[str]
    flags: list[ListedFlag]
    # What wl-xcon's record says the session was (design spec
    # `2026-10-14-session-kind-and-warnings-design.md` section 4): carried,
    # never acted on here. Null, null and empty for a session wl-xcon did not
    # run, or whose record predates its engine build B.
    session_kind: Literal["training", "piloting", "recording"] | None
    calibration: ListedCalibration | None
    accepted_warnings: list[ListedWarning]
    # A demo: someone testing the chain end to end, a mouse standing in for
    # the eye; processed as any session, and never an animal's data. Null for
    # a session that is not a demo (the demo marking, wl-xcon's XC-502).
    demo: ListedDemo | None = None
    # Its training records' counts, null for a session wl-xcon did not run;
    # and the clock that kept its time, null until chosen (design spec
    # `2026-10-18-training-records-and-backup-clock-design.md` sections 3.4
    # and 4.1).
    training_records: ListedTrainingRecords | None
    clock: Literal["syncbox", "nidq", "lab"] | None
    # The wall-clock time of session t = 0, naive UTC to the microsecond, as
    # `timebase.ClockReference` stored it, and where it came from: what
    # places a time of day between runs, where `session_datetime` (the
    # manifest's started_at) may be up to 60 s off it. Null until stored (the
    # requester's choice of 2026-11-24).
    t0_datetime: datetime.datetime | None = None
    t0_source: Literal["barcode", "rig_clock", "nidq_meta", "manifest", "lab_time"] | None = None
    # The montages and shared groups the stored derivation made from the
    # positions at `positions_seq`: null unless `positions_status` is `placed`
    # or `not_needed` (design spec `2026-11-24-montages-design.md` section 4.5).
    montages: list[ListedMontage] | None = None
    shared_groups: list[ListedSharedGroup] | None = None
    positions_status: Literal["not_needed", "waiting", "placed", "ambiguous", "reopening"] = "waiting"
    positions_seq: int | None = None
    retired_montages: list[ListedRetiredMontage] = []
    retired_groups: list[ListedRetiredGroup] = []
    reopens: list[ListedReopen] = []


class SessionListing(BaseModel):
    """`GET /sessions?since=<cursor>`: every session whose entry changed after
    the cursor, as it stands now, and the cursor to send next time. The
    cursor only increases."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cursor: int
    sessions: list[SessionEntry]
