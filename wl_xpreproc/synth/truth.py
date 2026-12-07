"""What was planted. Returned alongside the files so tests assert *recovery*.

A test that recomputes expectations from generator internals tests nothing —
it agrees with itself. Ground truth exists so the assertion crosses the boundary.
"""

from __future__ import annotations

from dataclasses import dataclass

from wl_xpreproc.synth.recipe import SyntheticTask
from wl_xpreproc.synth.stim import StimEvent
from wl_xpreproc.synth.units import UnitTruth


@dataclass(frozen=True, slots=True)
class TrialTruth:
    trial_id: int
    block_id: int
    start_s: float
    end_s: float


@dataclass(frozen=True, slots=True)
class BlockTruth:
    block_id: int
    task_type: SyntheticTask
    start_s: float
    end_s: float


@dataclass(frozen=True, slots=True)
class GroundTruth:
    barcodes: tuple[tuple[int, float], ...]      # (value, session-time seconds)
    code_words: tuple[tuple[float, int], ...]    # (session-time seconds, 16-bit word)
    trials: tuple[TrialTruth, ...]
    blocks: tuple[BlockTruth, ...]
    units: tuple[UnitTruth, ...]
    spikes: tuple[tuple[float, int], ...]        # (session-time seconds, UNIT id)
    stim_events: tuple[StimEvent, ...] = ()
    # Each of the rig's training records' acts, in session time: its code's
    # strobe, or mid-trial for one that strobed nothing; in the recipe's order.
    change_times: tuple[float, ...] = ()
    control_times: tuple[float, ...] = ()
