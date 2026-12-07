"""What session to generate. Declarative, so a fixture is data rather than a
call with thirty keyword arguments."""

from __future__ import annotations

import datetime
from collections.abc import Callable
from enum import Enum, IntEnum
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError
from wl_sync.log import LOSS_SHAPES, Loss

from wl_xpreproc.contracts.paths import SYSTEMS
from wl_xpreproc.ephys.geometry import UnknownProbeType, electrode_rows
from wl_xpreproc.synth.stim import STIM_GUARD_S, STIM_PULSE_DURATION_S

# The synthetic package's one fixed "session started" instant. peripherals.py
# stamps it into the manifest's started_at, syncbox.py into the log header's
# written_at, and session.py derives the DONE marker's transfer_finished_at
# from it plus a recipe's own duration_s. Defined once and imported by all
# three for the reason synth/rhs.py and synth/spikeglx.py both call
# waveforms.render_traces rather than each defining their own spike physics:
# a second copy free to drift from this one would eventually describe a
# transfer that finishes before the session it is transferring even starts,
# and nothing would catch that.
SYNTH_EPOCH = datetime.datetime(2027, 3, 14, 9, 0, tzinfo=datetime.timezone.utc)



class SyntheticTask(IntEnum):
    """The synthetic rig's task kinds and the codes its runs strobe (the
    paradigms piece). Codes 1-7 were retired from `contracts.events` on
    2026-12-03, and a real task's code is wl-xtasks' to allocate, 100-255;
    these live only here, never mirrored in `contracts`, and a synthetic
    session is marked simulated and names its task in its run record.
    `GAZE_CALIBRATION` stands in for the gaze-calibration task's code, which
    a test sets as `contracts.events.GAZE_CALIBRATION_TASK_CODE` for its
    pass."""

    RF_MAP = 200
    RESTING_DARK = 201
    GAZE_CALIBRATION = 202

class Fault(str, Enum):
    """Deliberate pathology. Each corresponds to a real failure the pipeline
    must survive, and each is a test that would otherwise wait for a bad day in
    the lab to write itself (spec section 9.1)."""

    CLOCK_DRIFT = "clock_drift"
    DROPPED_BARCODES = "dropped_barcodes"
    SHORT_SEGMENT = "short_segment"
    MID_SESSION_RESTART = "mid_session_restart"
    STOP_MID_TRIAL = "stop_mid_trial"
    DROPPED_CAMERA_FRAMES = "dropped_camera_frames"
    MISSING_DEVICE = "missing_device"
    TRIAL_COUNT_MISMATCH = "trial_count_mismatch"
    TRUNCATED_FILE = "truncated_file"
    MISMATCHED_RIG_LINE = "mismatched_rig_line"


class ChannelSpec(BaseModel):
    """One recorded channel's identity, in device-neutral terms.

    Name and impedance are things any acquisition system has. Intan's wiring
    bookkeeping — chip channel, command and board stream, spike-scope defaults —
    is deliberately absent: it is one vendor's internal model, and this recipe
    also describes Neuropixels sessions. The RHS header writer derives those.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    impedance_ohms: float = Field(default=1_000_000.0, gt=0.0)
    impedance_phase_deg: float = 0.0
    enabled: bool = True


class BlockSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task_type: SyntheticTask

    # `ge=1`, not a bare `int`: a zero-trial block has zero duration, and
    # `timeline.py` still emits its `BLOCK_START` payload and its `BLOCK_END`
    # for it, so the block's MEASURED boundary lands several code-word slots
    # away from a nominal `(0.0, 0.0)` and displaces the block after it. That
    # once quarantined a clean session at tier D through
    # `TimingProvenance.block_agreement`, retired since (design spec
    # `2026-10-01-session-listing-and-run-requests-design.md` section 5); the
    # generator's block timing still assumes a trial, and a recipe is the only
    # place a zero-trial block can be described at all, so it is refused here.
    n_trials: int = Field(ge=1)
    trial_duration_s: float
    stim_per_trial: int = 0

    @property
    def duration_s(self) -> float:
        return self.n_trials * self.trial_duration_s


class EyeFixationSpec(BaseModel):
    """One held gaze position, in session time and raw Purkinje units.

    **Why this exists.** The generator's ordinary eye signal is a slow
    two-frequency drift -- a free-viewing trace, and the right default. It
    cannot represent a CALIBRATION session, where the animal holds a spread of
    known target positions, and that gap is not cosmetic: sampled window means
    from a smooth drift all lie on a curve, and points on a curve sit close
    enough to a conic that the quadratic design matrix is near rank-deficient.
    Measured directly against `synth/ohdpi.py`'s own signal, searching 40,000
    window placements across sessions from 27 s to 120 s, the best quadratic
    conditioning reachable was **0.0739** -- below `MIN_CONDITIONING`'s 0.10,
    so no generated session could reach the second-order rung at all, and the
    rung had no end-to-end test it could pass.

    That is the fixture contradicting the design rather than the threshold
    being wrong: nine points strung along a smooth curve genuinely cannot pin
    twelve parameters, and the guard refusing them is the guard working.

    `x_px`/`y_px` are the P1 - P4 rotation term this eye is held at -- raw
    Purkinje units, which is exactly the feature
    `eye/gaze.py::purkinje_vector` computes, so a fixture states the raw
    signal it wants and lets the calibration under test discover the map.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    start_s: float
    end_s: float
    x_px: float
    y_px: float

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> EyeFixationSpec:
        if self.end_s <= self.start_s:
            raise ValueError(
                f"eye fixation ends at {self.end_s} s, at or before its own "
                f"{self.start_s} s start; a zero-length hold contributes no "
                "frames and would silently leave the drift in place"
            )
        return self


class MontageSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    start_s: float
    end_s: float


class ProbeSpec(BaseModel):
    """A further probe in the same SpikeGLX run: `imec1`, `imec2`, ... in the
    order given. It records the session's `n_ap_channels` channels, noise
    only; planted units stay on `imec0`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    serial: str
    part_number: str = "NP1000"
    bank: int = Field(default=0, ge=0)

    def sites(self, n_channels: int) -> list[dict]:
        """The electrodes `n_channels` channels record at this bank, in channel
        order (NP 1.0's imroTbl: electrode = bank * 384 + channel)."""
        first = self.bank * 384
        return electrode_rows(self.part_number)[first : first + n_channels]


class RestartSpec(BaseModel):
    """SpikeGLX stopped at `at_s` (session time) and started again `gap_s`
    later, so the run after it is a second run, `<session_id>_g1_t0`, with
    every stream in it. `probe_bank`, when given, is `imec0`'s bank after the
    restart: a bank change needs one (parent spec section 5.2.1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at_s: float = Field(gt=0)
    gap_s: float = Field(default=0.5, ge=0)
    probe_bank: int | None = Field(default=None, ge=0)


class SyncBoxRestartSpec(BaseModel):
    """The sync box's process stopped at `at_s` (session time) and ran again
    `gap_s` later, resuming into the open session's folder as its second
    segment, on a clock that starts again (wl-sync's `segment.py`; design spec
    `2026-10-22-syncbox-records-and-segments-design.md` section 4). It emits no
    barcode while down, so no device records one then."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at_s: float = Field(gt=0)
    gap_s: float = Field(default=1.2, ge=0)


class SyncBoxRollSpec(BaseModel):
    """The sync box's process closed its segment at `at_s` (session time) and
    went on in the next one, in the same folder, the same process on the same
    clock (design spec `2026-11-04-syncbox-header-design.md` sections 1 and 10).
    With `gap_s` 0 it is the roll in place at NTP's first sync: the frame grid
    is placed again, and the value of the first frame due after it is never
    emitted, so the barcode steps by two across it. With `gap_s` above 0 the
    box recorded elsewhere for that long and came back: it emitted barcodes
    throughout, which every device records, but its records of that stretch
    are not in this folder."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at_s: float = Field(gt=0)
    gap_s: float = Field(default=0.0, ge=0)


class SyncBoxLossSpec(BaseModel):
    """One `L` record the synthetic box writes: its `cause`, from wl-sync's
    closed set, its `count`, its window in session time, `from_s` to `to_s`,
    either end None for open, and `gpio`, the line an edge cause names. Built
    through wl-sync's own `Loss` (`record`), so a fixture cannot write one the
    format does not define."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cause: str
    count: int = Field(default=1, ge=1)
    from_s: float | None = None
    to_s: float | None = None
    gpio: int | None = None

    @property
    def at_s(self) -> float:
        """Where the record sits in its path's stream: at its window's end, or
        at its start where the window has no end (a `desync`'s)."""
        if self.to_s is None and self.from_s is None:
            raise ValueError("a sync box loss needs an end of its window, which places its record")
        return self.to_s if self.to_s is not None else self.from_s

    def record(self, tick: Callable[[float], int]) -> Loss:
        """The record, its session times converted to ticks by `tick`."""
        if self.cause not in LOSS_SHAPES:
            raise ValueError(f"a sync box loss's cause is one of {sorted(LOSS_SHAPES)}, got {self.cause!r}")
        shape = LOSS_SHAPES[self.cause]
        before = None if self.from_s is None else tick(self.from_s)
        after = None if self.to_s is None else tick(self.to_s)
        return Loss(tick_us=tick(self.at_s), path=shape.path, gpio=self.gpio, count=self.count, bound=shape.bound,
                    cause=self.cause, before_us=before, after_us=after)


class RigWarningSpec(BaseModel):
    """One warning the synthetic session accepted, as wl-xcon's
    `record.py::SessionRecord.warning` writes it: `run` is wl-xcon's 0-based
    run, `None` for one accepted at the session's open; `by` its actor map,
    or `None` for nobody."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    run: int | None = None
    how: str = "open"
    by: dict | None = Field(default_factory=lambda: {"kind": "box", "name": "synth"})


class RigChangeSpec(BaseModel):
    """One live change the synthetic rig applied, as wl-xcon's
    `record.py::SessionRecord.parameter_change` writes it, in trial `trial`
    (from 1, across the session). Its code is strobed mid-trial unless
    `event_code` is None. 4130 is `PARAM_CHANGED`'s number in wl-xcon's
    reference allocation (its `tasks/allocation.py`): a synthetic choice,
    since nothing in the pipeline reads a number's meaning (design spec
    `2026-10-18-training-records-and-backup-clock-design.md`, amendment 2)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    trial: int = Field(ge=1)
    name: str = "reward_ml"
    was: Any = 0.2
    now: Any = 0.25
    event_code: int | None = 4130
    by: dict = Field(default_factory=lambda: {"kind": "box", "name": "synth"})
    # Its kind, as wl-xcon's engine build C3 writes it (design spec
    # `2026-11-07-rig-record-fields-design.md` section 7), written only by a
    # record with `fields`; a clear or a switch strobes nothing.
    kind: str = "set"
    # Its act's id where it shares one, as a revert's rows do (None: an act of
    # its own, numbered by its place), and its kind's own fields, written as
    # given (`wl_xcon/record.py`'s change row, read at engine-c3 `7ea7913`):
    # a hand-back's `to`, a range's `from` and `block`, a revert's `moment`, a
    # clear's and a switch's control fields. Written only with `fields`.
    change: int | None = Field(default=None, ge=1)
    detail: dict = Field(default_factory=dict)


class RigControlSpec(BaseModel):
    """One console control on the synthetic rig, as wl-xcon's
    `record.py::SessionRecord.control` writes it, in trial `trial` (from 1,
    across the session): its kind, the code its act strobed (None for one
    that strobed nothing, a note or a schedule; 4131 is `PAUSE`'s number in
    the reference allocation), its own fields, and who sent it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    trial: int = Field(ge=1)
    kind: str = "pause"
    event_code: int | None = 4131
    detail: dict = Field(default_factory=dict)
    by: dict | None = Field(default_factory=lambda: {"kind": "box", "name": "synth"})


class RigRecordSpec(BaseModel):
    """What wl-xcon's engine build B adds to a session's record (design spec
    `2026-10-14-session-kind-and-warnings-design.md` section 1): the kind,
    the display calibration the session and each run ran against (`None`:
    the rig's record would not load), and the warnings accepted; and its
    training records, the changes it applied and the controls it was sent
    (design spec `2026-10-18-training-records-and-backup-clock-design.md`
    section 3). None of the latter by default, so every existing profile is
    byte-identical in them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    session_kind: str = "training"
    calibration_id: str | None = "rig-synth-2027-03-01"
    warnings: tuple[RigWarningSpec, ...] = ()
    changes: tuple[RigChangeSpec, ...] = ()
    controls: tuple[RigControlSpec, ...] = ()
    # Write each trial line and run row with what wl-xcon's engine builds
    # C2a, C2b and C3 and its XC-399 add, and each change row in C3's shape
    # (design spec `2026-11-07-rig-record-fields-design.md` section 10). Off
    # by default, so every existing profile is byte-identical.
    fields: bool = False
    # Write each run's start and end rows in wl-xcon's paradigm build's form
    # (design spec `2026-12-03-paradigms-design.md` goal 8; wl-xcon's
    # paradigm design section 5.9): run 1 from the `standard` config with a
    # changed setting at each end, every other run from no config. Off by
    # default, so every existing profile is byte-identical.
    paradigms: bool = False
    # Write wl-xcon's `demo` into `config.json`, as its `Demo.as_record`
    # does for a demo session (the demo marking). Off by default.
    demo: bool = False
    # Add wl-xcon's console settings shapes to C3's (design spec
    # `2026-11-28-console-settings-reader-design.md`, decision D5): each trial
    # line's training switch and each look's size, window and drawn
    # chromaticity, each run's color sets, a block the switch ended and a
    # size scaled. Off by default, so every record without it is byte-identical.
    console: bool = False

    @model_validator(mode="after")
    def _console_needs_fields(self):
        if self.console and not self.fields:
            raise PydanticCustomError(
                "console_needs_fields",
                "console adds wl-xcon's console settings shapes to C3's, so it needs fields")
        return self


class EyeCopy(BaseModel):
    """The eye tracker's analog copy on the NI's analog inputs (design spec
    `2026-10-18-training-records-and-backup-clock-design.md`, amendments 77-84).

    `n_channels` XA channels precede the NI file's digital words; `channel`
    carries the copy and the others independent noise of `noise_v`. The copy of
    frame k is held from `frame_time_k + lag_s + jitter` to the next frame's.
    `stall` is `(start_s, stop_s, extra_lag_s)`, session time: frames inside it
    are late by the extra as well. `source` says what `channel` carries: the
    eye ("eye"), noise alone, or `offset_v` held flat."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    channel: int = Field(ge=0)
    n_channels: int = Field(default=16, ge=1)
    lag_s: float = Field(default=0.005, ge=0)
    gain_v: float = 0.004
    offset_v: float = 0.3
    noise_v: float = Field(default=0.002, ge=0)
    smoothing_samples: int = Field(default=30, ge=1)
    jitter: bool = True
    stall: tuple[float, float, float] | None = None
    clip_v: float = Field(default=5.0, gt=0)
    source: Literal["eye", "noise", "flat"] = "eye"

    @model_validator(mode="after")
    def _channel_exists(self) -> EyeCopy:
        if self.channel >= self.n_channels:
            raise ValueError(f"channel {self.channel} is not among the {self.n_channels} analog channels")
        return self


class SessionRecipe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: str
    subject: str
    rig: str
    systems: tuple[str, ...]
    blocks: tuple[BlockSpec, ...]
    montages: tuple[MontageSpec, ...]
    n_ap_channels: int

    # Which probe this session was recorded through, as a probeinterface part
    # number. Defaulted to NP1000 (Neuropixels 1.0) because every recipe
    # predating Phase 2b-2 described one implicitly -- `_meta_text` hardcoded
    # `imDatPrb_pn=NP1000`. It is a field rather than a constant because this
    # lab's probe is NP1032, whose columns sit 103 um apart, and spec section 7
    # turns on a fixture being able to say so.
    probe_part_number: str = "NP1000"
    # The probe's serial, as SpikeGLX writes it (`imDatPrb_sn`): wl.works'
    # report of an insertion names the probe by it (design spec
    # `2026-09-30-nwb-probes-design.md` section 2). Eleven digits, as IMEC's are.
    probe_serial: str = "19011110001"
    # What the first field of every imec `.meta`'s `~imroTbl` header names:
    # the probe's type, as SpikeGLX wrote it before 20260115, or its part
    # number, as SpikeGLX 20260115 and later write it (SpikeGLX commit 8635f61;
    # design spec `2026-11-19-spikeglx-pn-header-design.md`). One SpikeGLX
    # writes every stream of a run, so it is the session's, not a probe's. The
    # old form is the default, so every profile written before it keeps its
    # meaning.
    imro_header: Literal["type", "part_number"] = "type"
    # Which bank of 384 the recorded channels sit in (NP 1.0's imroTbl:
    # electrode = bank * 384 + channel). Nonzero is a partial bank selection,
    # the case where reading the imroTbl rather than assuming the first sites
    # is the whole point.
    probe_bank: int = Field(default=0, ge=0)
    # Further probes in the same run, and a restart. Both empty by default, so
    # every existing profile is byte-identical; the probes design's census,
    # linking and bank-change refusal need them (design spec
    # `2026-09-30-nwb-probes-design.md` section 7).
    extra_probes: tuple[ProbeSpec, ...] = ()
    spikeglx_restart: RestartSpec | None = None
    # The sync box restarting mid-session; None by default, so every existing
    # profile is byte-identical.
    syncbox_restart: SyncBoxRestartSpec | None = None
    # Further restarts, each after the one before it has resumed: a third
    # process, and so on (spec `2026-12-01-syncbox-bridges-design.md` section
    # 5.7, ruling R22). Empty by default, so every existing profile is
    # byte-identical.
    syncbox_later_restarts: tuple[SyncBoxRestartSpec, ...] = ()
    # The sync box rolling to a new segment and running on, in the same folder;
    # None by default (design spec `2026-11-04-syncbox-header-design.md`
    # section 10).
    syncbox_roll: SyncBoxRollSpec | None = None
    # The sync box stopping for good at this session time, as a Pi that lost
    # power: no device carries a barcode from then on, and its log holds the
    # records before it and no trailer. None by default, so every existing
    # profile is byte-identical.
    syncbox_stop_s: float | None = None
    # What the box's header says of its clocks, and its measured barcode delay:
    # "fake", the test backend its unit runs until bench acceptance, and
    # unmeasured, by default.
    syncbox_timebase: str = "fake"
    syncbox_barcode_delay_us: int | None = Field(default=None, ge=0)
    # The `L` records the box writes; none by default.
    syncbox_losses: tuple[SyncBoxLossSpec, ...] = ()
    # wl-xcon's fault shapes (design spec `2026-10-01-runs-and-trials-design.md`
    # section 7), both empty by default so every existing profile is
    # byte-identical. `unclosed_blocks`: block numbers (from 1) whose BLOCK_END
    # is never sent, as a run that faults sends none. `faulted_trials`: trial
    # positions (from 1, across the session) that send their TRIAL_START and
    # number and then nothing -- no outcome, no TRIAL_END -- and leave no line
    # in the rig's record.
    unclosed_blocks: tuple[int, ...] = ()
    faulted_trials: tuple[int, ...] = ()
    # Each trial's strobed TRIAL_NUMBER, in order, when given; otherwise 1, 2,
    # 3, ... A fixture uses it to repeat a number, as a crash and restart
    # without wl-xcon's XC-026 would, or to exceed element-event's smallint.
    trial_numbers: tuple[int, ...] = ()
    # The wait before each trial, by position across the session, in seconds;
    # empty by default, so trials run back to back and every existing profile
    # is byte-identical. The rig's trials start on the animal, so their strobes
    # are irregular; back-to-back fixed lengths are a strictly periodic stream,
    # which cannot anchor one clock on another (part 3b-2, decision 7).
    trial_waits_s: tuple[float, ...] = ()
    # Wrap each block in its own run, as wl-xcon sends them: the run's start
    # (escape 0x8006, its number and task) before the block, and its end
    # (marker 4) after the block's end. Off by default, so every existing
    # profile is byte-identical.
    runs: bool = False
    # What wl-xcon's engine build B adds to the run record: the session's kind,
    # its display calibration and the warnings it accepted. Written with the
    # runs', so it needs them. Off by default, so every existing profile is
    # byte-identical.
    rig_record: RigRecordSpec | None = None
    # Whether `config.json` records the display setup, as wl-xcon's has since
    # 2026-09-29 (`peripherals.RIG_SETUP`; design spec
    # `2026-11-06-eye-lost-data-and-region-design.md` section 7). On by
    # default, so every synthetic session with runs is masked at its field.
    setup_recorded: bool = True
    # Write wl-xcon's timed event log and clock pairs (`xcon/words.jsonl`,
    # `xcon/clock.jsonl`, at its `7c0845b6`), every code of the timeline on
    # the rig's anchored clock: lab time's inputs (part 4a). Off by default,
    # so every existing profile is byte-identical.
    lab_time: bool = False
    # Seconds added to the synthetic rig's anchored clock and its host clock
    # (`peripherals.rig_clock`, `write_lab_time`): under lab time the rig's
    # open is the file's start, which nwbinspector calls critical when it is
    # in the future, as `SYNTH_EPOCH` is. Zero by default, so every existing
    # profile is byte-identical.
    rig_clock_shift_s: float = 0.0

    # How many neurons this session contains. Zero is legal and is what every
    # timing-only fixture wants: Phase 1c's recipes care about barcodes and
    # event codes, and paying for template rendering to validate a barcode is
    # waste. The spatial recipes below set it deliberately.
    n_units: int = Field(default=0, ge=0)
    channels: tuple[ChannelSpec, ...] = ()

    # Gaze held at a known raw position for a stated window, overriding the
    # ordinary drift there. Empty by default, so every existing profile's eye
    # signal is unchanged; see `EyeFixationSpec` for why a calibration fixture
    # needs it and free viewing cannot substitute.
    eye_fixations: tuple[EyeFixationSpec, ...] = ()
    # **Fixational drift across the whole session, per frame**: the standard
    # deviation of one step of a random walk added to the eye's rotation term,
    # holds and free signal alike. Zero -- the default -- keeps every existing
    # fixture byte-identical. Detection fixtures set it to `synth/ohdpi.py::
    # FIXATIONAL_DRIFT_PX_PER_SQRT_FRAME`, measured from the reference
    # recording: no real eye holds still between movements, a detector that
    # models drift (BMD, design spec `2026-09-27-bmd-design.md`) splits one
    # movement into several on an eye that does, and a real eye drifts the
    # same way through a whole session, so the drift is not confined to the
    # detection trial.
    fixational_drift_px_per_sqrt_frame: float = 0.0

    # Which ROW indices `write_ohdpi` omits from the eye recording, leaving the
    # camera's frame-number sequence with a hole where they were. Empty by
    # default, so every profile predating it is byte-identical; built by
    # `faults.drop_ohdpi_frames`, which is where the reasoning about placement
    # lives.
    #
    # Carried here rather than threaded through `generate_session` as a
    # parameter, and NOT a `Fault` enum member: `Fault.DROPPED_CAMERA_FRAMES`
    # is the BEHAVIOUR camera's, whose frames are sync-box triggered so a drop
    # costs samples and shifts nothing, and a recipe field is what lets a
    # fixture say WHERE the gap goes. Where it goes is the whole question --
    # a gap in the idle between barcode words costs nothing and one inside a
    # word destroys it (design spec sections 2 and 3), and a randomly-placed
    # drop cannot express either case on purpose.
    ohdpi_dropped_frames: tuple[int, ...] = ()

    # The eye tracker's analog copy on the NI (`EyeCopy`). None writes the NI
    # file as before, byte for byte.
    eye_copy: EyeCopy | None = None
    ap_sample_rate_hz: float
    seed: int
    # The zone the synthetic NI machine's clock is set to: SpikeGLX writes
    # `fileCreateTime` as "the local date and time on the recording machine",
    # with no zone.
    nidq_timezone: str = "America/New_York"
    faults: tuple[Fault, ...] = ()

    # How fast each device's clock runs RELATIVE TO SESSION TIME. The sync box
    # is exempt by definition and not by exception: session time IS its
    # timeline, t=0 at its first barcode (spec section 4.5), so its drift
    # against itself is zero and `session.py` passes it 0.0 explicitly.
    #
    # This was a per-session number applied to every emitter INCLUDING the sync
    # box until Phase 1c-4, which made it cancel exactly: every fixture in the
    # repo had zero relative drift, so the rate fit -- the thing this whole
    # phase exists to do -- had nothing to fit. It was never noticed because
    # every shipped recipe left it at 0.0, where the bug is invisible.
    drift_ppm: float = 0.0

    # Per-system override, for the systems named. Real clocks differ from each
    # other, not just from the reference, and a session where every device
    # drifts identically cannot distinguish a per-system fit from one global
    # constant applied five times.
    system_drift_ppm: tuple[tuple[str, float], ...] = ()

    @property
    def duration_s(self) -> float:
        return sum(block.duration_s for block in self.blocks) + sum(self.trial_waits_s)

    @property
    def syncbox_restarts(self) -> tuple[SyncBoxRestartSpec, ...]:
        """Every restart of the sync box, in order: `syncbox_restart`, then
        `syncbox_later_restarts`; or none."""
        if self.syncbox_restart is None:
            return ()
        return (self.syncbox_restart, *self.syncbox_later_restarts)

    def probes(self) -> tuple[ProbeSpec, ...]:
        """Every probe in the run, `imec0` first."""
        first = ProbeSpec(serial=self.probe_serial, part_number=self.probe_part_number, bank=self.probe_bank)
        return (first, *self.extra_probes)

    def recorded_sites(self) -> list[dict]:
        """The electrodes `imec0`'s channels record, in channel order:
        `probe_bank`'s 384, from its first."""
        return self.probes()[0].sites(self.n_ap_channels)

    # There is deliberately no resolved_channels() here. Defaulting the names was
    # tried on this object and put Intan's Port A convention on a device-neutral
    # recipe: CI_RECIPE has no `rhs` system and got A-000 anyway. Each emitter
    # owns its own convention — write_rhs_header defaults to Port A, write_spikeglx
    # names AP0..APn without consulting this field at all — and `channels` stays
    # here as the override, which is the seam that makes a deliberately wrong
    # channel map expressible for spec section 11.6.

    @model_validator(mode="after")
    def _coherent(self) -> SessionRecipe:
        unknown = [s for s in self.systems if s not in SYSTEMS]
        if unknown:
            raise ValueError(f"unknown systems: {unknown}")
        drifting = [system for system, _ppm in self.system_drift_ppm]
        absent = [system for system in drifting if system not in self.systems]
        if absent:
            raise ValueError(
                f"system_drift_ppm names {absent}, which this session does not "
                "record; a drift for an absent device is a silent no-op"
            )
        if len(set(drifting)) != len(drifting):
            raise ValueError(
                f"system_drift_ppm names a system twice: {drifting}; the second "
                "entry would silently win"
            )
        if "syncbox" in drifting:
            raise ValueError(
                "syncbox cannot drift: session time is defined as its own "
                "timeline (spec section 4.5), so its drift against itself is "
                "zero by construction rather than by choice"
            )
        if self.eye_copy is not None and not {"spikeglx", "ohdpi"} <= set(self.systems):
            raise ValueError("eye_copy needs spikeglx (the NI it is written on) and ohdpi (the eye it copies)")
        if self.rig_record is not None and not self.runs:
            raise ValueError("rig_record needs runs: it is written with the run record")
        if self.rig_record is not None:
            n_trials = sum(block.n_trials for block in self.blocks)
            late = sorted(act.trial for act in (*self.rig_record.changes, *self.rig_record.controls)
                          if act.trial > n_trials)
            if late:
                raise ValueError(f"rig_record acts in trials {late}, past the session's {n_trials}")
        # Before the montage check, which reads duration_s and so the waits.
        n_waited = sum(block.n_trials for block in self.blocks)
        if self.trial_waits_s and len(self.trial_waits_s) != n_waited:
            raise ValueError(f"trial_waits_s names {len(self.trial_waits_s)} trials, and the session has {n_waited}")
        # `not wait >= 0` refuses a NaN too, which `wait < 0` let through (the
        # older minors' b20).
        if any(not wait >= 0 for wait in self.trial_waits_s):
            raise ValueError("trial_waits_s holds a negative wait or one that is not a number")
        covered = sum(m.end_s - m.start_s for m in self.montages)
        if abs(covered - self.duration_s) > 1e-6:
            raise ValueError(
                f"montages must cover the session: {covered}s of {self.duration_s}s"
            )
        for block_index, block in enumerate(self.blocks, start=1):
            if block.stim_per_trial < 0:
                raise ValueError(
                    f"block {block_index} ({block.task_type.name}): stim_per_trial "
                    f"must not be negative, got {block.stim_per_trial}"
                )
            if block.stim_per_trial == 0:
                continue
            if block.trial_duration_s <= 2 * STIM_GUARD_S:
                raise ValueError(
                    f"block {block_index} ({block.task_type.name}): "
                    f"trial_duration_s={block.trial_duration_s}s leaves no room for "
                    f"the {STIM_GUARD_S}s guard band required at each end"
                )
            span = block.trial_duration_s - 2 * STIM_GUARD_S
            if span / block.stim_per_trial <= STIM_PULSE_DURATION_S:
                raise ValueError(
                    f"block {block_index} ({block.task_type.name}): "
                    f"stim_per_trial={block.stim_per_trial} packs pulses tighter "
                    f"than STIM_PULSE_DURATION_S={STIM_PULSE_DURATION_S}s within "
                    f"the {span}s available after guard bands"
                )
        if self.channels and len(self.channels) != self.n_ap_channels:
            raise ValueError(
                f"channels declares {len(self.channels)} channels but "
                f"n_ap_channels is {self.n_ap_channels}; a header describing a "
                f"different array than amplifier.dat contains is unreadable"
            )
        try:
            available = len(electrode_rows(self.probe_part_number))
        except UnknownProbeType as exc:
            raise ValueError(str(exc)) from exc
        if self.probe_bank * 384 + self.n_ap_channels > available and self.n_ap_channels <= available:
            raise ValueError(
                f"probe_bank {self.probe_bank} with {self.n_ap_channels} channels needs electrodes up to "
                f"{self.probe_bank * 384 + self.n_ap_channels - 1}, but {self.probe_part_number} has {available} sites"
            )
        if self.n_ap_channels > available:
            raise ValueError(
                f"n_ap_channels is {self.n_ap_channels} but "
                f"{self.probe_part_number} has {available} sites; a recording "
                "cannot have more channels than the probe has electrodes"
            )
        if (self.extra_probes or self.spikeglx_restart) and "spikeglx" not in self.systems:
            raise ValueError("extra_probes and spikeglx_restart describe a SpikeGLX run, and this session "
                             "records no spikeglx")
        serials = [probe.serial for probe in self.probes()]
        duplicated = sorted({serial for serial in serials if serials.count(serial) > 1})
        if duplicated:
            raise ValueError(f"the run names serial {duplicated[0]} twice; one probe cannot be two streams")
        for block in self.unclosed_blocks:
            if not 1 <= block <= len(self.blocks):
                raise ValueError(f"unclosed_blocks names block {block}, and the session has {len(self.blocks)}")
        n_trials = sum(block.n_trials for block in self.blocks)
        for trial in self.faulted_trials:
            if not 1 <= trial <= n_trials:
                raise ValueError(f"faulted_trials names trial {trial}, and the session has {n_trials}")
        if self.trial_numbers and len(self.trial_numbers) != n_trials:
            raise ValueError(f"trial_numbers names {len(self.trial_numbers)} trials, and the session has {n_trials}")
        if any(not 0 <= number < 2**32 for number in self.trial_numbers):
            raise ValueError("trial_numbers must fit TRIAL_NUMBER's uint32")
        restart = self.spikeglx_restart
        banks = [(probe.part_number, probe.bank) for probe in self.extra_probes]
        if restart is not None and restart.probe_bank is not None:
            banks.append((self.probe_part_number, restart.probe_bank))
        for part_number, bank in banks:
            try:
                sites = len(electrode_rows(part_number))
            except UnknownProbeType as exc:
                raise ValueError(str(exc)) from exc
            if bank * 384 + self.n_ap_channels > sites:
                raise ValueError(f"bank {bank} with {self.n_ap_channels} channels needs electrodes up to "
                                 f"{bank * 384 + self.n_ap_channels - 1}, but {part_number} has {sites} sites")
        if restart is not None:
            if restart.at_s + restart.gap_s >= self.duration_s:
                raise ValueError(f"the restart resumes at {restart.at_s + restart.gap_s} s, at or after the "
                                 f"session ends at {self.duration_s} s; the second run would record nothing")
            if restart.probe_bank not in (None, self.probe_bank) and self.n_units:
                raise ValueError("a restart that changes bank with planted units would leave the units on the "
                                 "first bank's sites while the second run's .meta names others")
            if Fault.TRUNCATED_FILE in self.faults:
                raise ValueError("TRUNCATED_FILE and a restart together: which run's file is cut is undefined")
        # The sync box's own changes (part 1's deferred finding: nothing
        # checked its restart).
        if self.syncbox_later_restarts and self.syncbox_restart is None:
            raise ValueError("syncbox_later_restarts needs syncbox_restart: a later restart follows a first")
        if self.syncbox_restart is not None and self.syncbox_roll is not None:
            raise ValueError("syncbox_restart and syncbox_roll together: which process the second segment is "
                             "would be undefined")
        restarts = [("syncbox_restart", self.syncbox_restart),
                    *((f"syncbox_later_restarts[{k}]", later) for k, later in enumerate(self.syncbox_later_restarts))]
        for (_, before), (name, restart) in zip(restarts, restarts[1:]):
            if restart.at_s <= before.at_s + before.gap_s:
                raise ValueError(f"{name} at {restart.at_s} s lies at or before the restart before it has resumed, "
                                 f"at {before.at_s + before.gap_s} s; each restart follows the one before it")
        for name, change in (*restarts, ("syncbox_roll", self.syncbox_roll)):
            if change is not None and change.at_s + change.gap_s >= self.duration_s:
                raise ValueError(f"{name} resumes at {change.at_s + change.gap_s} s, at or after the session ends "
                                 f"at {self.duration_s} s; its next segment would record nothing")
        if self.syncbox_stop_s is not None:
            if "syncbox" not in self.systems:
                raise ValueError("syncbox_stop_s needs the sync box in systems: nothing else stops")
            for name, change in (("syncbox_restart", self.syncbox_restart), ("syncbox_roll", self.syncbox_roll)):
                if change is not None:
                    raise ValueError(f"syncbox_stop_s and {name} together: a box that has stopped for good "
                                     f"does not resume")
            if not 0.0 < self.syncbox_stop_s < self.duration_s:
                raise ValueError(f"syncbox_stop_s {self.syncbox_stop_s} s lies outside the session's "
                                 f"{self.duration_s} s; the box would record all of it or none")
        for loss in self.syncbox_losses:
            if any(time_s is not None and not 0.0 <= time_s < self.duration_s for time_s in (loss.from_s, loss.to_s)):
                raise ValueError(f"a sync box loss's window, {loss.from_s} to {loss.to_s} s, lies outside the "
                                 f"session's {self.duration_s} s")
            loss.record(lambda time_s: round((time_s + 1.0) * 1e6))
        return self


CI_RECIPE = SessionRecipe(
    session_id="2027-03-14_01",
    subject="pico",
    rig="rig-a",
    systems=("syncbox", "spikeglx", "bcam"),
    blocks=(
        BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=3, trial_duration_s=3.0),
        BlockSpec(task_type=SyntheticTask.RESTING_DARK, n_trials=1, trial_duration_s=6.0),
    ),
    montages=(MontageSpec(start_s=0.0, end_s=15.0),),
    n_ap_channels=4,
    ap_sample_rate_hz=30_000.0,
    seed=20270314,
)

BENCHMARK_RECIPE = SessionRecipe(
    session_id="2027-03-14_02",
    subject="pico",
    rig="rig-a",
    systems=("syncbox", "spikeglx", "bcam"),
    blocks=(BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=1200, trial_duration_s=3.0),),
    montages=(MontageSpec(start_s=0.0, end_s=3600.0),),
    n_ap_channels=384,
    ap_sample_rate_hz=30_000.0,
    seed=20270314,
)

STIM_RECIPE = SessionRecipe(
    session_id="2027-03-14_03",
    subject="pico",
    rig="rig-a",
    # Standalone Intan: no NI, no SpikeGLX. Tier B provenance — Pi codes plus an
    # Intan strobe witness (spec section 4.7).
    systems=("syncbox", "rhs"),
    blocks=(
        BlockSpec(
            task_type=SyntheticTask.RF_MAP,
            n_trials=4,
            trial_duration_s=3.0,
            stim_per_trial=2,
        ),
    ),
    montages=(MontageSpec(start_s=0.0, end_s=12.0),),
    n_ap_channels=4,
    # Non-zero, unlike CI_RECIPE: rhs.py's own comment on the spike-planting
    # loop says artifact removal needs "planted signal whose survival can be
    # asserted underneath the artifacts" -- true only if a unit exists to fire
    # it. n_units's own default of 0 would silently stop planting any.
    n_units=3,
    ap_sample_rate_hz=30_000.0,
    seed=7,
)

EYE_RECIPE = SessionRecipe(
    session_id="2027-03-14_04",
    subject="pico",
    rig="rig-a",
    # The eye-tracker topology: `ohdpi` had no profile at all before Phase
    # 1c-4, so nothing could generate a session containing it. SpikeGLX is
    # present because the interesting case is a 500 Hz system aligned beside a
    # 30 kHz one — design spec section 3.1's 2 ms edge quantisation is only
    # visible against a system that does not have it.
    systems=("syncbox", "spikeglx", "ohdpi"),
    blocks=(
        BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=4, trial_duration_s=3.0),
    ),
    montages=(MontageSpec(start_s=0.0, end_s=12.0),),
    n_ap_channels=4,
    ap_sample_rate_hz=30_000.0,
    seed=20270315,
)

DRIFT_RECIPE = SessionRecipe(
    session_id="2027-03-14_05",
    subject="pico",
    rig="rig-a",
    # Every system at once, which no other profile does — the alignment stage
    # is the first thing in this pipeline whose job is to relate them, so it is
    # the first thing that needs them all in one session.
    systems=("syncbox", "spikeglx", "rhs", "ohdpi", "bcam"),
    blocks=(
        BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=5, trial_duration_s=3.0),
    ),
    montages=(MontageSpec(start_s=0.0, end_s=15.0),),
    n_ap_channels=4,
    ap_sample_rate_hz=30_000.0,
    seed=20270316,
    # Four different clocks, none of them the reference's, and all four
    # distinct — a fit that mixed two systems up must produce a number that is
    # wrong rather than one that still matches.
    #
    # THE TWO CAMERA MAGNITUDES ARE NOT REALISTIC CRYSTAL NUMBERS, and that is
    # deliberate. A rate fit resolves drift only down to about one sample
    # period divided by the barcode span: at 30 kHz over this session's 14 s
    # that is 2.4 ppm, so tens of ppm are comfortably measurable — but at
    # 500 Hz it is 143 ppm, and a realistic 50 ppm camera is quantised away
    # entirely. Measured: at 47 ppm the ohdpi fixture fitted 0.000 ppm with a
    # zero residual, because every barcode landed in the frame it would have
    # occupied with no drift at all.
    #
    # So a realistic number here would buy a camera test that cannot fail. The
    # honest alternatives were a session long enough to resolve one (hundreds
    # of seconds, and tens of megabytes per generation, in a unit test) or a
    # magnitude this rate can actually see. The second is cheaper and states
    # its own artificiality; parent spec 4.5's "well under 1 ppm" remains a
    # claim about a full session, which this is not.
    system_drift_ppm=(
        ("spikeglx", 18.0),
        ("rhs", -31.0),
        ("ohdpi", 900.0),
        ("bcam", -750.0),
    ),
)

SPATIAL_RECIPE = SessionRecipe(
    session_id="2027-03-14_06",
    subject="pico",
    rig="rig-a",
    systems=("syncbox", "spikeglx"),
    blocks=(BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=2, trial_duration_s=3.0),),
    montages=(MontageSpec(start_s=0.0, end_s=6.0),),
    # NP1032 because its columns sit 103 um apart, which is what makes spec
    # section 7's Kilosort default reproducible. 64 sites span 640 um of shank
    # -- enough for a footprint to decay inside the recorded window, and small
    # enough that a rendered trace matrix stays a few tens of megabytes.
    probe_part_number="NP1032",
    n_ap_channels=64,
    n_units=12,
    ap_sample_rate_hz=30_000.0,
    seed=20270317,
)

def animal_paced_waits(n_trials: int, mean_s: float, seed: int) -> tuple[float, ...]:
    """A wait before each of `n_trials` trials, as an animal starts them: 0.2 s
    and an exponential tail, to the millisecond, repeatable from `seed`."""
    draws = np.random.default_rng(seed).exponential(mean_s, n_trials)
    return tuple(round(0.2 + float(draw), 3) for draw in draws)


# The NI keeps time: no sync box, so no barcode on any device (part 3b-1).
NI_CLOCK_RECIPE = SessionRecipe(
    **{
        **CI_RECIPE.model_dump(),
        "systems": ("spikeglx",),
        "runs": True,
        "session_id": "2027-03-14_07",
        "seed": 20270319,
    }
)

# The NI keeps time and Intan is placed on it by its strobes (part 3b-2). The
# trials wait on the animal, since back-to-back strobes cannot anchor a clock.
_NI_INTAN_WAITS = animal_paced_waits(4, 1.0, 20270320)
NI_INTAN_RECIPE = SessionRecipe(
    **{
        **NI_CLOCK_RECIPE.model_dump(),
        "systems": ("spikeglx", "rhs"),
        "session_id": "2027-03-14_08",
        "seed": 20270320,
        "trial_waits_s": _NI_INTAN_WAITS,
        "system_drift_ppm": (("spikeglx", 18.0), ("rhs", -40.0)),
        "montages": (MontageSpec(start_s=0.0, end_s=15.0 + sum(_NI_INTAN_WAITS)),),
    }
)

# Lab time keeps time (part 4a): no sync box and no NI, the rig's own timed
# event log and clock pairs.
LAB_TIME_RECIPE = SessionRecipe(
    **{
        **CI_RECIPE.model_dump(),
        "systems": (),
        "runs": True,
        "rig_record": RigRecordSpec().model_dump(),
        "lab_time": True,
        # The rig opens 800 days before SYNTH_EPOCH, in the past.
        "rig_clock_shift_s": -800 * 86400.0,
        "session_id": "2027-03-14_21",
        "seed": 20270321,
    }
)

# Recipes keyed by the CLI's own --profile name (wl_xpreproc/cli/main.py), so
# a caller that wants "the ci recipe" or "the stim recipe" has one place to
# look it up by name rather than importing three constants and building the
# mapping itself. Phase 1c-4 adds "eye" here once an ohdpi fixture exists.
RECIPES: dict[str, SessionRecipe] = {
    "ci": CI_RECIPE,
    "benchmark": BENCHMARK_RECIPE,
    "stim": STIM_RECIPE,
    "eye": EYE_RECIPE,
    "drift": DRIFT_RECIPE,
    "spatial": SPATIAL_RECIPE,
    "ni-clock": NI_CLOCK_RECIPE,
    "ni-intan": NI_INTAN_RECIPE,
    "lab-time": LAB_TIME_RECIPE,
}
