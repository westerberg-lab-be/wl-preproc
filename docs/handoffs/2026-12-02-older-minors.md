# The older minors: 35 re-checked rows and wl-xcon's XC-565 wording

The requester chose on 2026-12-02 to take, in one branch, every deferred minor that was re-read at `e5960b7` and
found still open: 16 published texts that were false or misleading, and 19 behaviour defects. wl-xcon's XC-565
wording joins them. Each row is fixed as the survey's "fix" column says, test-first wherever there is behaviour. A
row whose premise proved false or partial is fixed where its defect really was, and the ruling says so.

- **Spec:** `docs/superpowers/specs/2026-12-02-older-minors-design.md` (`445443d`). Its appendix holds every row.
- **Plan:** `docs/superpowers/plans/2026-12-02-older-minors.md` (`91f57f2`), six tasks, native.
- **Branch:** `feat/older-minors`, from main at `04c3b30`.

## Each row's fate

| Row | Fate | Commit |
|---|---|---|
| a6 | Fixed: a ring or a bar in a color set's light lacks its light only before wl-xcon's XC-565 (2026-12-01); the bar is named | `4d12be2` |
| a1 | Fixed: a null or empty change `kind` is counted in one note | `4981292` |
| a2 | Fixed: where neither clock fit holds, the change rows' own miss is said beside the session's | `4981292` |
| a3 | Fixed: a per-eye array's `target` indexes each eye's objects | `4981292` |
| a4 | Fixed: a block ended N times is one note saying N | `4981292` |
| a5 | Fixed: rig instants that are all one float do not advance (a case found by search) | `4981292` |
| b7 | Fixed: a rig line joining no trial of the session is said, with any `color_realized` it took (the final review's C1: first written against the file's trials) | `e99df51`, fix pass |
| b8 | **Left:** XC-502's demo marking changes the session listing wl.works pins; wl-xcon's backlog records it ships in a branch of its own. Queued as its own piece | — |
| a7 | Fixed: the validity table says a lost stretch is a label, carried | `bd307c1` |
| a10 | Fixed: the unmeasured lag is about 7 ms with the copy's filter, until hardware check 17 | `bd307c1` |
| a12 | Fixed: `first_sample`'s comment says an eye row | `bd307c1` |
| a26 | Fixed: the subject says which fields wl.works' requests stated | `bd307c1` |
| a27 | Fixed in part of its premise: a probe its `.meta` names without a part number is the `.meta`'s; an Intan probe's serial is wl.works' report's, as before | `bd307c1` |
| a28 | Fixed: `rel_x` and `rel_y` are micrometres | `bd307c1` |
| b43 | Fixed where it really was: `responder/jobs.py` wrote the request's default `U` over a known sex | `bd307c1` |
| a11 | Fixed: `dropped_stretches` is cut at a whole stretch with how many more | `a39d8d7` |
| a13 | Fixed: an aimed copy search names the stretch it searched | `a39d8d7` |
| b1 | **Half fixed:** a dropped frame's neighbour whose position is NaN is filled; one whose reflection was lost stays kept, since the per-sample criterion is not stored where `fill_lost` runs | `a39d8d7` |
| b21 | Fixed: an empty Intan match is a plain refusal (unreachable today; no test) | `a39d8d7` |
| b29 | Fixed: the bridges' catch-all WARNINGs name the error's type | `a39d8d7` |
| b12 | Fixed: an ambiguous `fileCreateTime` takes the fold nearer the manifest | `c6a59e5` |
| b13 | Fixed: an error other than `NoClock` choosing a clock is a recorded refusal, its traceback logged | `c6a59e5` |
| b15 | Fixed: NI files of one gate and trigger order by their creation time | `c6a59e5` |
| b26 | Fixed: a band-edge peak below its outside neighbour is no peak | `c6a59e5` |
| b9 | Fixed: `--with-detector` is checked after parsing, so most commands no longer import every detector | `c6bcaf1` |
| b10 | Fixed: `wlpp nwb build` and `wlpp doctor` take `--with-detector` | `c6bcaf1` |
| b11 | Fixed: the daily report says which YAML loader parses camera sidecars | `c6bcaf1` |
| b20 | Fixed: a NaN trial wait is refused | `c6bcaf1` |
| b34 | Fixed as guards: no runs and a non-finite widening are refused; overlapping runs' gap stays wl.works' `place()` | `c6bcaf1` |
| b36 | Fixed: an empty `probe_runs` says no probe's runs are given | `c6bcaf1` |
| b42 | Fixed: every NWB root option is stored absolute | `c6bcaf1` |
| b14 | Fixed as a refusal: DataJoint cannot declare a binary collation, so files differing only in case are refused by name | `f6c0b7b` |
| b44 | Fixed: `h5py` and `hdmf` declared as floors in `pyproject.toml` and `wl.yaml` (`wl-check` clean) | `f6c0b7b` |
| a25 | Fixed: the builder writes NWB 2.10 or later (pynwb 4.2 writes 2.11) | `f6c0b7b` |
| a22 | Fixed: the protocol names `ClockReference`'s `reference_time` and the NWB timebase table's `reference_datetime` | `f6c0b7b` |

## Rulings and choices

In the order made, each with what it costs if wrong. Copied from the ledger.

- Task 1: Ruling: b8 (XC-502's demo key) is not fixed here — wl-xcon's own backlog records the demo marking "ships in a later branch of its own"; it marks the NWB description and the session listing, a schema wl.works pins, so it is a piece with a notice, not a minor; queued after this branch (the requester ruled 2026-11-14 demos are processed and marked) — cost if wrong: demos keep reading as any REFERENCE session until then, as today.
- Task 2: Ruling: b43's premise sat in the wrong place — nwb/session.py only displays the stored sex; the overwrite is responder/jobs.py::_record_subject_details writing the request's default 'U'; fixed there (sex written only when the request states it, an explicit 'U' still is) — cost: none.
- Task 2: Ruling: a27's premise was half true — an Intan probe's serial is wl.works' report's (gather adds it from the report alone), so the old text was right for Intan; the probe entry now records named_by ("meta" or "report") and only a .meta-named probe with no part number gets the new text — cost: one field in an in-memory dict.
- Task 2: Ruling: a10's "about 7 ms" is stated as the synthetic copy's, until hardware check 17 measures it (the row's own condition) — cost: none.
- Task 3: Ruling: b1 is fixed for a position that is not a number (fill_lost keeps a dropped frame's neighbour only where its position is finite); a lost REFLECTION at such a row stays kept, since the per-sample feature_lost criterion is not stored where fill_lost runs (schema/detect.py rebuilds the offer from stored labels) — that half needs the criterion carried to the detect stage, left listed — cost if wrong: a row beside a dropped frame whose reflection was lost keeps its finite but untrustworthy position.
- Task 3: Ruling: b21's guard (no strobe matched) gets no test: unreachable while match_strobes refuses below its minimum — cost: none.
- Task 4: Ruling: b34 adds only the guards (no runs, a non-finite widen_s); gap bounds with overlapping runs stay as wl.works' place() computes them, since montage/edges.py reproduces it exactly — cost if wrong: overlapping runs, which measured runs never are, name an inverted gap.
- Task 5: Ruling: b14 cannot declare a binary collation (DataJoint 2.3's type patterns end at the closing parenthesis, so 'varchar(255) COLLATE ...' does not parse); Segment.make instead refuses, by name, two files of one system whose segment_ids differ only in case — Review Focus 2's 'refused loudly' — cost if wrong: such a session's system stops with an error until a person renames one file.

### The requester's choices

- **2026-12-02, the scope:** the 35 re-checked text and behaviour rows ("Confirmed text + defects"); the unconfirmed
  rows and every test-only and style row stay for a later pass.
- **2026-12-02, the design and execution:** approved; native.

## The whole-branch review

An Opus whole-branch review over `04c3b30..70ee218`: **with fixes**, one Critical, one Important, nine Minor.
- **Critical, fixed (`5ee725c`):** b7's note counted every line of another file's runs as joining no trial, so every
  file of some runs would have published it falsely. `join` now takes the session's trial ids; a one-run build
  test failed first.
- **Important, fixed (`5ee725c`):** the protocol still quoted the subject's old description and said an omitted sex
  is overwritten; corrected, with an amendments block for wl.works.
- **Minors taken with the pass:** a fold tie takes the first reading; a2's note names both misses; a1's plural;
  `named_by` required; how to clear a `ClockRefusal` row is written where it is caught.

## Deferred minors

- b14's `casefold` misses MySQL's accent-insensitive and PAD SPACE equalities, and `Segment.make`'s refusal itself
  has no test.
- b42's `.resolve()` records a symlinked root's target, not the configured mount.
- b10: `nwb build --with-detector` does not refuse a host missing the detector's libraries, as the daemon does.
- b43: the stored request payload cannot tell an omitted sex from a stated `U`.
- `stretches_text` with nothing shown starts with a comma (unreachable at 255).

## The suite

At `5ee725c`, every reference set: 3932 passed and 1 failed on 3.11 (2 skipped, 1 xfailed); 3932 passed and 1
failed on 3.13 (3 skipped, 1 xfailed). The one failure, the same on both, was `test_daemon_takes_with_detector`:
b9's check after parsing raised past `main` instead of returning 2. Fixed test-first in `907e911`; `tests/cli`,
`test_opt_in_detectors` and the guardrails then gave 212 passed on each.

## Deploy

- **Dependencies:** `h5py>=3.16` and `hdmf>=6.1` are now declared; both were already installed through pynwb.
- **No table or key changes.** Two column comments changed (`core.Segment`'s `first_sample`, a12;
  `timebase.ClockRefusal`'s `reason`, the final review). No schema file under `docs/schemas` changed.

## Still open

- **b8, the demo marking (XC-502),** as its own piece, after the paradigms piece the requester ordered next.
- **b1's other half:** a lost reflection beside a dropped frame needs the per-sample `feature_lost` criterion carried
  to the detect stage.
- **The survey's 29 unconfirmed rows and its test-only and style rows,** in its table (kept outside the repository).

## Told to

Nobody yet. At the merge:
- **wl-xcon:** the XC-565 wording (a6) and the rig-record texts.
- **wl.works:** the amendments block "the older minors" — a known sex is kept (b43), the subject's new description
  (a26), the protocol's column name (a22). No pinned shape changed.
