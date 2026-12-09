"""The graft (design spec `2026-12-08-nwb-reader-design.md` section 7): a
session folder wl-xcon wrote, played onto a synthetic recording so it lands
and builds like a production session.

The session's code words, read from its `xcon/words.jsonl` in the file's
order, are played onto a synthetic sync box log and NI recording, timed by
the sync box (the lab owner's ruling of 2026-10-18: the sync box always runs).
A synthetic eye-tracker recording on the same clock gives the detectors
something to detect. wl-xcon's own `xcon/` folder then replaces `synth`'s
stand-in record, byte for byte: the record is never altered."""

from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

from wl_sync.session import SessionId

from wl_xpreproc.contracts.animals import same_animal
from wl_xpreproc.contracts.paths import SessionLayout
from wl_xpreproc.synth import rhs
from wl_xpreproc.synth.recipe import EYE_RECIPE, BlockSpec, MontageSpec, SessionRecipe, SyntheticTask
from wl_xpreproc.synth.session import generate_session
from wl_xpreproc.synth.truth import GroundTruth

#: Words sharing an instant (a fuzzed session stamps many alike), or closer
#: than this, are spread in order this far apart, as a rig's strobes are, so
#: no two pulses touch.
STROBE_SPACING_S = 2 * rhs.STROBE_WIDTH_S

#: How long the synthetic recording runs past the record's last word.
TAIL_S = 2.0

#: The synthetic session's trials, which only the eye recording follows: the
#: record's own trials are the words'.
_TRIAL_S = 5.0

#: `EYE_RECIPE`'s systems and probe; no stand-in rig record, since the real
#: one replaces it.
GRAFT_RECIPE = SessionRecipe.model_validate({**EYE_RECIPE.model_dump(), "rig_record": None, "seed": 20261208})


def words_of(xcon_dir: Path) -> list[tuple[float, int]]:
    """`xcon_dir/words.jsonl`'s words in file order, in seconds from the
    first word, each at least `STROBE_SPACING_S` after the one before."""
    out: list[tuple[float, int]] = []
    first = None
    for line in (Path(xcon_dir) / "words.jsonl").read_text("utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        first = row["at"] if first is None else first
        time_s = row["at"] - first
        if out and time_s < out[-1][0] + STROBE_SPACING_S:
            time_s = out[-1][0] + STROBE_SPACING_S
        out.append((time_s, int(row["word"])))
    return out


def subject_of(xcon_dir: Path) -> str | None:
    """The animal the record names (`config.json`'s `subject`), or None for a
    record that names none."""
    try:
        config = json.loads((Path(xcon_dir) / "config.json").read_text("utf-8"))
    except FileNotFoundError:
        return None
    return config.get("subject") if isinstance(config, dict) else None


def _covering(recipe: SessionRecipe, end_s: float) -> SessionRecipe:
    """`recipe` with one block of trials, and one montage, running to at
    least `end_s`."""
    n_trials = max(1, math.ceil(end_s / _TRIAL_S))
    blocks = [BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=n_trials, trial_duration_s=_TRIAL_S).model_dump()]
    return SessionRecipe.model_validate({
        **recipe.model_dump(), "blocks": blocks, "trial_waits_s": (),
        "montages": [MontageSpec(start_s=0.0, end_s=n_trials * _TRIAL_S).model_dump()]})


def graft(xcon_dir: Path, root: Path, recipe: SessionRecipe) -> GroundTruth:
    """The session `recipe` names, under `root`, carrying `xcon_dir`'s words
    and, as its `xcon/`, a byte-for-byte copy of `xcon_dir`. The synthetic
    task file goes: a real session has none (`test_nwb_trials._no_task_file`).

    The recipe's subject must be the animal the record names, its folder
    spelling or its ID (`contracts/animals.py`): landing reads another
    animal's record as none (`rigruns.read_rig_runs`), and the record
    is never altered to fit. Its folder may take any session id: nothing
    reads the record's own."""
    named = subject_of(xcon_dir)
    if named is not None and not (isinstance(named, str) and same_animal(named, recipe.subject)):
        raise ValueError(f"{xcon_dir}'s record names subject {named!r}, and the recipe {recipe.subject!r}: a graft "
                         "lands under the record's own animal")
    words = words_of(xcon_dir)
    recipe = _covering(recipe, (words[-1][0] if words else 0.0) + TAIL_S)
    truth = generate_session(root, recipe, code_words=tuple(words))
    layout = SessionLayout(root, SessionId.parse(recipe.session_id))
    shutil.rmtree(layout.xcon_dir)
    shutil.copytree(xcon_dir, layout.xcon_dir)
    (layout.system_dir("syncbox") / "task.json").unlink(missing_ok=True)
    return truth
