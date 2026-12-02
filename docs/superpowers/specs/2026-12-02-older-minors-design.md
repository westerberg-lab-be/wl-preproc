# The older minors: design

**Status:** approved by the requester 2026-12-02 for scope ("Confirmed text + defects"). This is a short design.

## Intent

The deferred minors from three months of pieces have collected in the handoffs and in CHECKPOINT. The requester chose,
on 2026-12-02, to take in one branch every one of them that was re-read at `e5960b7` and found still open. There are 35:
- 16 are published texts that are false or misleading (class a);
- 19 are behaviour defects (class b).

wl-xcon's XC-565 wording joins them. Since its main `02ad4b34`, a ring (`Annulus`) or a `Bar` drawn in a colour set's
light writes `light_xy` and `light_xyz_cd_m2`. So the null cases our texts name hold only for recordings made before
that commit, and must name the bar too.

The 29 (a)/(b) items that were not re-read line by line, and every test-only (c) and style (d) item, stay listed for a
later pass. The survey is kept outside the repository; its rows are copied in the appendix below.

## Goals

1. **Each of the 35 rows below is fixed as its "fix" column says, test-first wherever there is behaviour.** A row whose
   premise turns out false when the code is read is reported and left as it is. It is not fixed by a guess.
2. **XC-565:** the four `light_xy` / `light_xyz_cd_m2` descriptions (both stimulus tables) and the comments beside them
   say that, before wl-xcon's XC-565 (2026-12-01), a ring or a bar drawn in a colour set's light wrote both null. A ring
   or bar in a fixed colour still writes both null. This is row a6, widened to the bar.
3. **b-rows that touch the manifest go through `wl-check`.** The undeclared `h5py` and `hdmf` go into `pyproject.toml`
   and `wl.yaml`'s `third_party` as floors, not ceilings. Any pin carries a `why`.

## Non-goals

- The 29 rows marked R, and every (c) and (d) row. They stay in the survey for a later pass.
- Any behaviour change beyond what a row's fix states.

## Approach

There is one sensible way. Group the rows by the module they touch into a handful of tasks, each with its own tests.
Fix texts in place. Fix behaviour test-first. Records: a handoff listing each row's fate (fixed, or left with why), and
the wl.works and wl-xcon notices if any published text they read changes.

## The 35 rows (copied from the survey, status V = re-read at `e5960b7` and still open)

| id | status | where | what | fix | size |
|---|---|---|---|---|---|
| a6 | V | nwb/rig_record.py:97-111 and :122-136 (four texts: light_xy and light_xyz_cd_m2 in both tables); also the comments at rigrecords/rigtrials.py:169 and rig_record.py:58-62 (light-xyz minor) | say a ring drawn in a color set's light is one 'the rig does not record yet'; false since wl-xcon's XC-565 (2026-12-01), which writes ring AND bar | reword to 'before XC-565 (2026-12-01), a ring or bar drawn in a color set's light'; name the bar (CHECKPOINT line 282's TODO) | S |
| a7 | V | nwb/eye.py:119,124 | the NWB validity table's description says 'withheld' and its label column 'blink or invalid'; `lost` is now a label | say blink, invalid or lost, and that a lost stretch was carried, not withheld | S |
| a1 | V | events/rigrecords.py:274 | a change row with a null or empty `kind` is published as '' and no note says so, though the column description says each '' is said | count such rows and add a note beside the unknown-kind one | S |
| a2 | V | events/rigtiming.py:142-151 | when neither clock fit holds only the session's own reason is given; the change rows' miss (which can show a clock step) is said nowhere | name both reasons in the problem sentence | S |
| a3 | V | nwb/rig_record.py:81 | a per-eye array's `target` indexes each eye's objects while `n_objects` counts both eyes'; the description does not say so | one sentence in the `target` description | S |
| a4 | V | nwb/run_record.py:162 | a block ended three times gets two identical notes, each saying 'twice' | count ends, say 'N times' once per block | S |
| a5 | V | events/rigtiming.py:127 | a rig clock fit over instants that are all one float passes `scale <= 0.0` (rate ~1e-22) and reports a miss of ~1e15 s instead of 'its instants do not advance'; the fit fails either way, only its sentence is wrong (found by wl-xcon, ~1 in 4) | test the instants' spread before the divide, or `scale <= 1e-9` | S |
| a10 | V | nwb/gather.py:640 | the unmeasured lag's note says 'of the order of 4-5 ms'; it is 4-5 ms plus the filter, 7.1 ms in all on the synthetic copy, so it understates | say 'about 7 ms' once hardware check 17 measures it | S |
| a11 | V | timebase/analog_copy.py:603-607, schema/timebase.py:765 | `dropped_stretches` is cut at 255 characters mid-number ('130.0-14…') | cut at the last whole stretch and append 'and N more' | S |
| a12 | V | schema/core.py:580 against the NWB text | `first_sample` holds an eye row; the column comment says native index, the NWB text says row (M2) | correct the column comment | S |
| a13 | V | timebase/analog_copy.py:294 | `NoCopy`'s message says 'in the first N s' even when its windows start at `eye_from_s` (aimed) | say the aimed stretch when aimed | S |
| a22 | V | docs/ops/lab-host-protocol.md:1008 | the protocol names `timebase/clock_reference`'s `reference_datetime`, the NWB-side name; the table's column is `reference_time` | name both | S |
| a25 | V | wl.yaml:601, pyproject.toml:173 | both say the builder writes NWB schema 2.10 files; pynwb 4.2 on 3.13 writes 2.11.0 | say '2.10 or later' or the version written | S |
| a26 | V | nwb/session.py:28-30 | `Subject.description` says 'As wl.works' job request stated it' even for a field wl.works did not send | say which fields were sent | S |
| a27 | V | nwb/probes.py:74 | a probe whose `.meta` names a serial but no part number is described as 'as wl.works' report names it' | word the serial-only case | S |
| a28 | V | nwb/probes.py:87 | `rel_x`/`rel_y` are micrometres and nothing in the file says so | name the unit in the electrodes table description | S |
| b8 | V | events/rigsession.py (no demo key anywhere) | wl-xcon's XC-502 demo key (accepted 2026-11-14; ruling: demos are processed and marked as demos) is not read or marked | read the key, store it, mark the file and the listing | M |
| b1 | V | eye/detect/validity.py:410-424 | `fill_lost`'s `keep` lets a row whose velocity spans a dropped frame keep its position when that position is a lost reflection or NaN | drop `keep` where the sample is lost | S |
| b7 | V | nwb/conditions.py:43-60 | a rig line joining no stream trial is dropped with no note, and with it the only `color_realized` of every later trial at that luminance (second review M4) | count lines left unjoined and say so | M |
| b9 | V | cli/main.py:249 | every `wlpp` command imports the detector registry to build `--with-detector`'s choices (~0.8 s) | validate the choice after parsing | S |
| b10 | V | cli/main.py:251,262,835 | the BMD request is per process; `wlpp nwb build` and `wlpp doctor` take no `--with-detector` | add the option to both and call `registry.request` | S |
| b11 | V | contracts/sidecar.py:113-122 | spec 4.4's 'the report says which YAML loader, once' is not built | one report line from `_SAFE_LOADER` | S |
| b12 | V | timebase/clock.py:544 | an ambiguous (fall-back) local `fileCreateTime` takes `fold=0`, up to 3600 s off, and drops safely to the manifest | try both folds, take the one nearer the manifest | S |
| b13 | V | schema/timebase.py:169-177 | an error other than `NoClock` in `SessionClock.make_compute` parks the job, and the events stage then says 'not recorded yet' on every pass (final review M6) | catch, record a refusal, log | S |
| b14 | V | schema/core.py:575 | `segment_id` is varchar(255) and compares case-insensitively under MySQL's default collation, so two files differing only in case collide (M7) | declare the column with a binary collation | M |
| b15 | V | timebase/clock.py:133-143 | `nidq_files`' last tie-break is the name, so two runs both named `_g0_t0` order alphabetically, not by time (M8, for 3c) | order by `fileCreateTime` or `firstSample` | S |
| b20 | V | synth/recipe.py:601 | `wait < 0` lets NaN through (synthetic recipe validation) | `not wait >= 0` | S |
| b21 | V | timebase/intan.py:101 | `intan_matched[0]` IndexErrors on an empty match (unreachable: `match_strobes` refuses below 10) | guard | S |
| b26 | V | timebase/analog_copy.py:~470-480 (`_next`) | a band-edge shoulder can give a pair up to 50 ms off; it is dropped but spends the drop budget and names a false stretch (M1) | reject a band-edge peak unless it is a local maximum | S |
| b34 | V | montage/edges.py:104-109, :42-52 | `gap_name` raises IndexError for empty runs; `window()` does not check `widen_s` is finite; with overlapping runs gap 1 has inverted bounds | guard each | S |
| b36 | V | responder/jobs.py:483-489 | `probe_runs` sent as [] gets the wrong message | use `if not probe_runs` and the 'names at least one' text | S |
| b29 | V | timebase/bridges.py:567,593 | the two catch-all WARNINGs print `str(error)` only | add the exception type or `exc_info` | S |
| b42 | V | cli/main.py:237,262 | a relative `--nwb-root` is stored relative | `.resolve()` it | S |
| b43 | V | nwb/session.py:41 | `sex` defaults to 'U', so a request that omits it overwrites a known sex | keep the stored sex when the request has none | S |
| b44 | V | pyproject.toml, wl.yaml third_party | `h5py` and `hdmf` are imported (nwb/checksums.py:19, columns.py:13) but declared nowhere, so `wlo stack` builds a workstation without naming them | declare both in `dependencies` and `third_party` | S |
