# Reopening a session's positions after it fires: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A probe position corrected in wl.works after a session's first accepted request reaches the montages
through one explicit act, `PUT /positions` with `reopen`. The next pass re-derives the session, keeps every montage
and group it does not change, retires the rest under never-reused ids, and marks every activation of a retired
montage. A request names the positions seq it was built from, and a retry is answered before any check. The same
merge carries the flag edge fields and the split-rule fix owed to wl.works.

**Architecture:** `PUT /positions` stores a reopen (`request.PositionReopen`, pending until a pass places it) and
marks the derivation `reopening`. The montage stage derives a fired session only while a reopen is pending. A pure
`montage/rematch.py` matches the new derivation to the stored montages and groups. `montage/stored.py` writes the
result: it inserts new rows, keeps kept and retired rows, and records retirements in `core.RetiredMontage` and
`core.RetiredGroup`. `accept()` answers a retry first. It then refuses retired montages and pending reopens, and
checks `selection.positions_seq` against the derivation's seq range, with a stable `code` on each new 422. The NWB
side skips and marks retired activations. A canonical's description names no group by id, so a kept montage's file
stays true as built.

**Tech Stack:** Python 3.11/3.13, pydantic 2, DataJoint 2 on MySQL (testcontainer), pynwb/h5py.

**Spec:** `docs/superpowers/specs/2026-11-28-reopen-positions-design.md` at `c715005` (wl.works' review at `96b85b6`:
422 codes, a reopen pending until placed, retired entries name their activations; then `c715005`: a canonical names
no shared group by id). It builds on
`docs/superpowers/specs/2026-11-24-montages-design.md`. The spec is binding. Where this plan decides something the
spec leaves open, the decision is named `D1`-`D21` below and cited where it is used.

## Global Constraints

From the spec, §5:
- Montage and group ids are never reused, and an unchanged montage keeps its id across any number of reopens.
- The stage, `accept()` and `put_positions` keep the derivation lock order the montages piece settled (the
  derivation's row, then `PositionSet`).
- wl.works pins at this merge: `positions_request.json`, `job_request.json`, `session_listing.json` and
  `nwb_listing` (wherever `NwbListingEntry` is exported). Development databases are rebuilt.

For the build:
- Interpreters: 3.11 is `.venv/bin/python`, 3.13 is `~/.cache/wl-preproc-venv313/bin/python`. Run them one after the
  other, never in parallel; they share the test database. Use targeted tests during tasks, and both interpreters on
  the touched test files at each task's end.
- pytest is run with `-o faulthandler_timeout=1800 -p no:cacheprovider`. Below, `PYTEST` stands for
  `.venv/bin/python -m pytest -q -p no:cacheprovider -o faulthandler_timeout=1800`. "Both interpreters" means the
  same command again with `~/.cache/wl-preproc-venv313/bin/python`, after the first finishes.
- `REFS` stands for the reference environment:
  `R=~/.cache/wl-preproc-references; WLPP_NSLR_REFERENCE=$R WLPP_BMD_REFERENCE=$R/bmd/BMD
  WLPP_BMD_BOOST_INCLUDE=$R/bmd/boost_1_86_0 WLPP_ANDERSSON_DATA=$R/andersson
  WLPP_OHDPI_REFERENCE=$R/OpenIris-2024Jul31-114628.txt`.
- Schema export: `.venv/bin/wlpp schemas export --out docs/schemas`. Regenerate in the task that changes a contract
  model, and commit only the JSON that changed.
- Every field listed in `SessionEntry`, `ListedFlag`, `NwbListingEntry` and the request models must be named in
  `docs/ops/lab-host-protocol.md` (`tests/responder/test_protocol_document.py`).
- Refusals in pydantic validators raise `PydanticCustomError`, never `ValueError`. Every 422 message from
  `PUT /positions` names the field and the position's `insertion_number` where there is one (wl.works quotes them).
- Every contract model stays `extra="forbid"`. A field added to an existing model has a default.
- Stage files by name. A stray `wl-preproc` symlink at the repo root must stay out. The commit trailer is
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01HzkMmyxfPZxnrtSqNEictD`.
- A fixture that contradicts the design is corrected, never answered with a code fallback.
- When a task changes what `accept()`, `submit*` or a shared fixture helper requires, it lists every test file that
  reaches it, indirect callers and reference-gated files included, and runs them all under `REFS`.
- No name ever reaches a published artifact. A reopen's `reason` is free text a person wrote. It is stored and
  listed in `GET /sessions`, and it never reaches an NWB file (D19).
- The database-backed tests need Docker (OrbStack). Never commit while a test run is going on this checkout.

## Decisions on what the spec leaves to the builder (§7) or does not say

- **D1. Where a reopen lives.** `request.PositionReopen`, a part of `PositionSet`:
  - `-> master`, `positions_seq : int unsigned` as the key;
  - `reason : varchar(1000)`, `received_at : datetime(6)`, and `placed_at = null : datetime(6)`.
  - A reopen is **pending** while `placed_at` is null. Only a placing pass sets it (spec §4.2, amended).
  - `PositionSet` gains `set_seq : int unsigned`, the seq at which the stored set last changed. `positions_seq` stays
    the latest seq recorded.
- **D2. How retirement is stored** (§7). `core.RetiredMontage` (`-> Montage`; `positions_seq : int unsigned`,
  `retired_at : datetime(6)`) and `core.RetiredGroup` (`-> SharedGroup`; the same two columns).
  - A retired montage or group keeps every row it had (`Montage`, `MontageProbe`, `MontageSortableRun`,
    `SharedGroup` and its parts), so its activations still point at what they named.
  - `read_stored` lists only current ones in `montages` and `groups`, and the retired ones apart.
- **D3. The derivation's two seqs.** `core.MontageDerivation` gains `derived_seq = null : int unsigned`, the
  `PositionSet.set_seq` its montages came from (null when derived with no positions). Its `positions_seq` is the
  listed seq: the latest seq known to give these montages.
  - A same-set `PUT` at a higher seq raises `PositionSet.positions_seq`, and in the same transaction the
    derivation's `positions_seq`. This holds before and after the first request. It does not raise the derivation's
    while a reopen is pending (spec §4.5); the placing pass then lists `PositionSet.positions_seq`.
  - `positions_status` gains `'reopening'`. `PUT /positions` writes it under the derivation lock whenever it stores
    a changed set for a fired session, so requests are refused at once, not from the next pass on.
- **D4. The trigger.** A session with an accepted request is derived only while it has a pending reopen. Before the
  first request, nothing changes.
- **D5. `PUT /positions` after the first request**, in order, after today's 404 and seq checks:

  | Stored | Sent | Answer |
  |---|---|---|
  | no request yet | `reopen` | `422`: *reopen is for positions fixed by an accepted request, and none has been accepted for `<subject>`/`<session_datetime>`: send the set without reopen* |
  | equal seq, same set | with or without `reopen` | no-op `200` (a retry) |
  | higher seq, same set | `reopen` | `409`: *positions_seq `N` with reopen sends the set this host holds: nothing to reopen* |
  | higher seq, same set | no `reopen` | `200 changed: false`, the seq recorded (D3) |
  | higher seq, changed set, no reopen pending | no `reopen` | `409`: *the positions are fixed by the request `'<key>'`; positions_seq `N` changes them: a correction after firing is sent with reopen* |
  | higher seq, changed set, no reopen pending | `reopen` | `200 changed: true`: the set stored, a `PositionReopen` row, the status `reopening` |
  | higher seq, changed set, a reopen pending | either | `200 changed: true`: the set stored (latest wins), a `PositionReopen` row only when `reopen` is given, the status `reopening` |

  - A session fixed as empty (no positions on file when its request was accepted, a session without ephys) follows
    the same table. Its set is "the empty set", and a non-empty set without `reopen` keeps today's *… adds them*
    `409`, with the reopen sentence appended.
- **D6. The retirement seq.** A placing pass retires at the seq of the **latest** pending reopen. It sets
  `placed_at` on every pending reopen. So `retired_montages[].positions_seq` always joins a listed `reopens[]` entry
  and its reason.
- **D7. The matching's home** (§7): `montage/rematch.py`, pure. The stage reads the current montages as
  `DerivedMontage` (their `run_numbers` are the runs whose start lies in the window, as the listing computes them).
  It reads the current groups as `DerivedGroup`, with electrodes from `ElectrodeConfig.Electrode` and
  `member_hashes` `()`.
- **D8. New ids.**
  - New montages take `max_ever + 1, + 2, …` in `derive`'s order, which is time order. New groups take the same, in
    `shared_groups`' order. `max_ever` counts retired rows.
  - A new `montage_id` above 127 (`core.Montage.montage_id : tinyint`) is the stage's per-session error, *montage
    ids would pass 127, core.Montage.montage_id's bound*. Nothing is written.
- **D9. A pass for a fired session with a pending reopen.**
  - *Placed or not needed:* the stage matches, then `stored.write_reopened` runs under the derivation lock. It
    looks again: if the pending reopens or `PositionSet.set_seq` differ from what it derived from, it writes nothing,
    and the next pass derives again. Otherwise it:
    - inserts the new montages' and groups' rows, and their retirement rows;
    - replaces `PlacedPosition` and `MontageDerivation.Flag`;
    - updates the derivation (status, both seqs, `derived_at`) and sets `placed_at`.
  - *Ambiguous or waiting:* `stored.write_pending` writes only the derivation's status, both seqs, `derived_at` and
    its flags, when they differ from the stored ones. Montages, groups and `PlacedPosition` are untouched, and the
    reopen stays pending.
- **D10. `selection.positions_seq`.** An absent key is null. A non-null value must be an int in `[0, 4294967295]`,
  or it is a 422 naming `selection['positions_seq']` (the existing range message, no code). With the derivation's
  `derived_seq` `lo` and `positions_seq` `hi`, the value `s` is in range when:
  - `s` is null and `lo` is null; or
  - `s` is not null, `hi` is not null, `s <= hi`, and `lo` is null or `lo <= s`.

  Otherwise it is `positions_seq_out_of_range`. So a session whose montages came from stored positions refuses a
  null, and a session without positions refuses a number.
- **D11. Refusals with a code.** `handler.CodedRefusal(ValueError)` carries `.code`. `_error_body` answers
  `{"error": str, "code": str}` for it, and every other 422 body is unchanged. In `accept()` and `_accept_shared`,
  after `_require_landed_session`, the checks run in this order:
  1. the named montage or group is retired: `montage_retired`;
  2. a reopen is pending: `positions_reopening`;
  3. `_listed`'s existing *no montage `N` is listed* refusal;
  4. `_check_positions_seq` (existing: a changed set awaits its pass);
  5. the range (D10): `positions_seq_out_of_range`.

  A replacement whose montage is retired is `montage_retired`, never a `SupersedeConflict`.
- **D12. The answer to a retry**, read before any check, is the one `submit*` gives that retry today. It is given
  when a `Request` under the key exists and its task type, origin, requester and payload match (the payload through
  `_as_current_payload`):
  - a canonical: `current_canonical` of its montage (the 2b final review's M2, kept);
  - a replacement: the activation the key produced;
  - a derivative: the activation of its montage with its `selection_hash`;
  - a shared request: its group's `SharedActivation`.

  When the content differs, or nothing is found, `accept()` goes on as today, and key reuse is still the `409`
  inside `submit*`. A retry writes no subject details or probe reports: they would be the same.
- **D13. Activations of a retired montage or group.**
  - The NWB stage, its invalid-rebuild loop and `wlpp nwb build` never build one. The CLI prints *retired by the
    positions correction at seq `N`: an activation of a retired montage is not built*.
  - `note_superseded` writes one `superseded` change for each one with an `NwbFile` row, unless it already has a
    `superseded` change at or after its montage's `retired_at`.
  - `GET /nwb` lists `superseded_by_positions_seq` from `RetiredMontage`.
- **D14. No correction in place** (spec §4.3, amended at `c715005`). A canonical's description no longer names a
  group by id. When any shared group touches its montage, it ends with the one fixed sentence *Electrodes it shares
  with other montages at one position are also sorted across those montages, in shared-group files that name the
  montages they span.* No reopen can falsify it. A kept montage's file is left exactly as built: no `corrected`
  change, no new column, and `nwb/correct.py` is untouched.
- **D15. A same-set `PUT` while a reopen is pending** records its seq on `PositionSet` only (D3). The spec says
  such a `PUT` "records no seq". Recording none would leave wl.works' seq above every listing, and its Confirm gate
  would refuse the session for good. Recording it on `PositionSet` alone keeps the trigger from being overtaken,
  which is what that rule exists for.
- **D16. `ListedFlag`'s new fields** (`serial`, `insertion_number`, `edge`), by flag:
  - an edge flag (ambiguous, a gap its time does not touch, an unknown run, inside a run): the position's serial
    and number, with `edge` `"start"` for its insertion and `"end"` for its end;
  - D15's *ends before it starts*: the serial and number, `edge` null;
  - D15's *overlap*: the serial and the first insertion's number, `edge` null;
  - `probe_without_position`: the serial only.

  `MontageDerivation.Flag` stores them as `probe_serial = null : varchar(32)`, `insertion_number = null : tinyint
  unsigned` and `edge = null : enum('start','end')`.
- **D17. What `GET /sessions` lists for retirements**, at every status:
  - `retired_montages` names each montage's activation ids: canonical, replacements and derivatives, built or not;
  - `retired_groups` names each group's `SharedActivation` ids;
  - `reopens` lists every reopen by seq, with `at` its `received_at`.
- **D18. `job_request.json` does not change**: `selection` is an untyped object. The new key is documented in the
  protocol and in the amendments block. wl.works pins the file unchanged.
- **D19. `reason` stays out of every NWB file.** No file is written because of a reopen; only `GET /nwb`'s marks change.
- **D20. A reopen of a session without ephys** is stored and re-derived. Its one montage is kept, and nothing is
  retired.
- **D21. Pre-first-request behaviour that changes:** a same-set `PUT` at a higher seq now raises the derivation's
  `positions_seq` too (D3), so the next pass does not rewrite it.

## Review Focus

1. **Two corrections before the pass.** A reopen at seq 2 is followed by another reopen at 3, then a plain set at 4,
   and only then the pass. The pass derives from seq 4's set and retires at seq 3 (D6). Both reopens are listed and
   both are placed. (Task 5.)
2. **A reopen that changes no montage.** A time moved within the same gap: the pass places it, every montage and
   group keeps its id, nothing is retired or marked, the listed seq moves, and requests go on. (Task 5.)
3. **A reopen of a session without ephys** (D20): stored, its one montage kept, no retirement, and its next request
   carries the new seq. (Task 5.)
4. **A malformed `selection.positions_seq`** (`True`, `"1"`, `-1`, `2**32`): each is a 422 naming
   `selection['positions_seq']`, never a 500 and never a silent pass. (Task 7.)
5. **A replacement of a retired montage's canonical.** It is `montage_retired`, and its body's `code` says so. It is
   never the `409` `SupersedeConflict` that tells wl.works a person must look. (Task 7.)

---

### Task 1: The contract

**Files:**
- Modify: `wl_preproc/contracts/protocol.py`:
  - `PositionsRequest` (:478-520) gains `reopen`, and a new `PositionsReopen` goes before it;
  - `ListedFlag` (:591-607);
  - new `ListedRetiredMontage`, `ListedRetiredGroup` and `ListedReopen` before `SessionEntry`;
  - `SessionEntry` (:827-869);
  - `NwbListingEntry` (:545-558).
- Modify: `docs/ops/lab-host-protocol.md`, one line naming each new field: `reopen` and `reason` under
  `PUT /positions`; `serial`, `insertion_number`, `edge`, `retired_montages`, `retired_groups`, `reopens`,
  `activation_ids` and `reopening` under `GET /sessions`; `superseded_by_positions_seq` under `GET /nwb`. Task 10
  writes the prose.
- Modify (exported): `docs/schemas/positions_request.json`, `session_listing.json` and `nwb_listing.json`.
- Test: `tests/contracts/test_protocol.py`, `tests/cli/test_schemas_export.py`,
  `tests/responder/test_protocol_document.py`

**Interfaces:**
- Produces:
  - `PositionsReopen`: `reason: Annotated[str, Field(min_length=1, max_length=1000)]`. A reason of only white space
    raises `PydanticCustomError("reopen_reason_blank", "reopen.reason is only white space: say why the positions
    are reopened")`.
  - `PositionsRequest.reopen: PositionsReopen | None = None`.
  - `ListedFlag` gains `serial: str | None = None`, `insertion_number: int | None = None` and
    `edge: Literal["start", "end"] | None = None`.
  - `ListedRetiredMontage`: `montage_id: int`, `positions_seq: int`, `activation_ids: list[int]`.
  - `ListedRetiredGroup`: `group_id: int`, `positions_seq: int`, `activation_ids: list[int]`.
  - `ListedReopen`: `positions_seq: int`, `reason: str`, `at: datetime.datetime`.
  - `SessionEntry`:
    - `positions_status` adds `"reopening"`;
    - `retired_montages: list[ListedRetiredMontage] = []`;
    - `retired_groups: list[ListedRetiredGroup] = []`;
    - `reopens: list[ListedReopen] = []`.
  - `NwbListingEntry.superseded_by_positions_seq: int | None = None`.

- [ ] **Step 1: Write the failing tests:**
  - `test_protocol.py::test_a_reopen_carries_its_reason`: a set with `{"reopen": {"reason": "depth typed for the
    wrong probe"}}` round-trips. Without `reopen` it is None.
  - `test_protocol.py::test_a_reopen_reason_is_bounded_and_not_blank` (parametrized `""`, `"   "`, `"x" * 1001`):
    each raises `ValidationError`, whose single error's `loc` holds `"reopen"`, and none has type `value_error`.
    The blank case's message is exactly "reopen.reason is only white space: say why the positions are reopened".
  - `test_protocol.py::test_a_flag_may_name_its_position_and_edge`: `ListedFlag(code="position_edge_ambiguous",
    message="m", serial="S1", insertion_number=2, edge="end")` validates. `edge="middle"` raises. All three default
    to None.
  - `test_protocol.py::test_a_session_lists_its_retirements_and_reopens`: a `SessionEntry` with
    `positions_status="reopening"`, one retired montage `{2, 2, [0, 1]}`, one retired group `{1, 2, [0]}` and one
    reopen validates. Without them, the three lists are `[]`.
  - `test_protocol.py::test_a_listed_file_may_be_superseded_by_a_correction`: `NwbListingEntry` with
    `superseded_by_positions_seq=2` validates, and it defaults to None.
  - `test_schemas_export.py::test_the_reopening_fields_are_exported_for_wl_works`: `positions_request.json` names
    `reopen` and `reason`. `session_listing.json` names `retired_montages`, `retired_groups`, `reopens`,
    `activation_ids`, `edge` and `"reopening"`. `nwb_listing.json` names `superseded_by_positions_seq`.
  - `test_protocol_document.py`: add `ListedRetiredMontage`, `ListedRetiredGroup` and `ListedReopen` to
    `test_every_field_a_listed_session_carries_is_named_in_the_protocol`'s models, and `PositionsReopen` to the
    positions test's.
- [ ] **Step 2:** Run `PYTEST tests/contracts/test_protocol.py tests/cli/test_schemas_export.py
  tests/responder/test_protocol_document.py`. Expected: FAIL.
- [ ] **Step 3: Implement** the models and the protocol document's names.
- [ ] **Step 4:** Run `.venv/bin/wlpp schemas export --out docs/schemas`, then `git diff --stat docs/schemas`.
  Expected: exactly `positions_request.json`, `session_listing.json` and `nwb_listing.json`.
- [ ] **Step 5:** Run Step 2's tests with both interpreters. Expected: PASS.
- [ ] **Step 6: Commit** `feat(contracts): a reopen and its reason, flags that name their edge, retirements listed,
  files superseded by a correction` (files: `wl_preproc/contracts/protocol.py`, `docs/ops/lab-host-protocol.md`,
  the three schema files, the three test files).

### Task 2: The split fix and the flags' edge fields (pure)

**Files:**
- Modify: `wl_preproc/montage/derive.py`:
  - `_flag` (:94), `_place_edge` (:123-159) and `_place_positions`' D15 flags (:182-199);
  - `derive`'s `probe_without_position` (:261-264);
  - `_splits` (:203-231);
  - `PositionIn`, `DerivationInput` and `Derivation`, for `set_seq`/`derived_seq` (D3).
- Test: `tests/montage/test_derive.py`

**Interfaces:**
- Produces:
  - `_flag(code, message, run_number=None, *, serial=None, insertion_number=None, edge=None) -> dict`. Every flag
    dict now has the keys `code`, `message`, `run_number`, `block_number`, `segment_id`, `serial`,
    `insertion_number` and `edge` (D16).
  - `DerivationInput.set_seq: int | None = None` (`PositionSet.set_seq`; None with no positions), the last field,
    so `stage.gather_input` keeps building until Task 4 passes it.
  - `Derivation.derived_seq: int | None = None`, the last field, echoing `set_seq` at every status, beside today's
    `positions_seq`.

- [ ] **Step 1: Write the failing tests.** Use the file's `T0`, `RUNS`, `M` and `S`, and `t0_source="barcode"`.
  Every run selects `"A"` for S1:
  - `test_a_position_over_no_run_splits_nothing`:
    - Positions: S1 insertion 1 from `M(8, 50)`, open. S2 insertion 1 from `S(9, 5, 30)`, ended `S(9, 6, 10)`
      `moved`, which covers no run. S2 insertion 2 from `S(9, 7, 30)`, open.
    - `recorded_serials={"S1", "S2"}`, and S2's selection is `"B"` for run 3 only.
    - The result is `placed`, with `montages == (DerivedMontage(1, 0.0, 800.0, (1, 2, 3), (DerivedProbe("S1", 1,
      "A", (1, 2, 3)), DerivedProbe("S2", 2, "B", (3,)))),)`.
    - `placed == (PlacedPosition("S1", 1, (1, 2, 3)), PlacedPosition("S2", 1, ()), PlacedPosition("S2", 2,
      (3,)))`.
    - Today's rule cuts at gaps 1 and 2.
  - `test_a_position_over_no_run_is_not_its_serials_first`: S1 insertion 1 from `M(8, 50)`, withdrawn `M(8, 52)`
    (gap 0 to gap 0); insertion 2 from `S(9, 5, 30)`, open. One montage `(1, 0.0, 800.0, (1, 2, 3))`, with
    `DerivedProbe("S1", 2, "A", (2, 3))`.
  - `test_an_edge_flag_names_its_position_and_edge`: the existing ambiguous case (insertion 1 ended `M(9, 7)`
    `moved`, insertion 2 from `M(9, 7)`, `t0_source="manifest"`). Its two flags have
    `(serial, insertion_number, edge) == ("S1", 1, "end")` and `("S1", 2, "start")`.
  - `test_a_flag_about_two_positions_names_the_first` (D16): the existing crossed-gaps case. Its overlap flag has
    `("S1", 1, None)`, and its message still names insertions 1 and 2.
  - `test_a_probe_without_a_position_is_named_by_serial`: the flag has `("S2", None, None)`.
  - `test_the_set_seq_is_echoed_as_the_derived_seq`: `set_seq=3, positions_seq=5` gives `derived_seq == 3` and
    `positions_seq == 5`, at `placed` and at `waiting`.
  - Existing tests that compare whole flag dicts gain the three keys (fix the fixture).
- [ ] **Step 2:** Run `PYTEST tests/montage/test_derive.py`. Expected: FAIL.
- [ ] **Step 3: Implement.** In `_splits`' first loop, skip a placed position with `start_gap >= end_gap` before
  either rule. It neither cuts at its `moved` end nor enters `seen`. `_place_edge` maps its `edge` word
  (`"insertion"`/`"end"`) to `"start"`/`"end"` for the field and keeps its messages.
- [ ] **Step 4:** Run `PYTEST tests/montage` with both interpreters. Expected: PASS.
- [ ] **Step 5: Commit** `fix(montage): a position over no run splits nothing and is no serial's first; flags name
  their position and edge` (files: `wl_preproc/montage/derive.py`, `tests/montage/test_derive.py`).

### Task 3: Matching a re-derivation to what is stored (pure)

**Files:**
- Create: `wl_preproc/montage/rematch.py`
- Test: `tests/montage/test_rematch.py` (create)

**Interfaces:**
- Consumes: `DerivedMontage`, `DerivedProbe` (Task 2's `derive.py`) and `DerivedGroup` (`groups.py`).
- Produces:
  - `@dataclass(frozen=True) class Rematch`:
    - `montages: tuple[DerivedMontage, ...]`: the new current set with final ids, in time order;
    - `groups: tuple[DerivedGroup, ...]`: final ids, `montage_ids` mapped, by id;
    - `new_montages: tuple[int, ...]` and `new_groups: tuple[int, ...]`: the final ids not stored before;
    - `retired_montages: tuple[int, ...]` and `retired_groups: tuple[int, ...]`.
  - `rematch(derived: Sequence[DerivedMontage], derived_groups: Sequence[DerivedGroup], current:
    Sequence[DerivedMontage], current_groups: Sequence[DerivedGroup], max_montage_id: int, max_group_id: int) ->
    Rematch`.
  - Montage equality: `(start_s, end_s, run_numbers, sorted((serial, insertion_number, electrode_config_hash,
    tuple(sorted(sortable_runs)))))`.
  - Group equality, taken after the montages are mapped: `(serial, insertion_number, tuple(sorted(mapped
    montage_ids)), electrodes, tuple(sorted(sortable_runs)))`. `member_hashes` is not compared.
  - A kept montage or group is returned as the `current` object. A new group keeps its `member_hashes`, so the stage
    can mint it.

- [ ] **Step 1: Write the failing tests.** Name `P = DerivedProbe` and `M = DerivedMontage`. The stored current set
  is:
  - `M1 = M(1, 0.0, 400.0, (1,), (P("S1", 1, "A", (1,)), P("S2", 2, "B", (1,))))`;
  - `M2 = M(2, 400.0, 800.0, (2, 3), (P("S1", 1, "A", (2, 3)), P("S2", 3, "B", (2, 3))))`;
  - `G1 = DerivedGroup(1, "S1", 1, (1, 2), (0, 1, 2, 3), (), (1, 2, 3))`.

  The tests:
  - `test_an_unchanged_derivation_keeps_every_id`: `derived=(M1, M2)` and the derived G1 (with `member_hashes
    ("A", "A")`), maximums 2 and 1. The result is `Rematch((M1, M2), (G1,), (), (), (), ())`.
  - `test_a_changed_montage_gets_one_above_the_highest_ever` (§4.2): the derived montage 2 has S2 at insertion 4,
    and `max_montage_id=5` (3-5 retired before).
    - `montages == (M1, M(6, 400.0, 800.0, (2, 3), (P("S1", 1, "A", (2, 3)), P("S2", 4, "B", (2, 3)))))`;
    - `new_montages == (6,)` and `retired_montages == (2,)`;
    - G1's montages map to `(1, 6)`, so it changed: `groups == (DerivedGroup(2, "S1", 1, (1, 6), (0, 1, 2, 3),
      ("A", "A"), (1, 2, 3)),)`, with `new_groups == (2,)` and `retired_groups == (1,)`.
  - `test_a_montage_the_derivation_lacks_is_retired`: derived is one montage `M(1, 0.0, 800.0, (1, 2, 3), (P("S1",
    1, "A", (1, 2, 3)), P("S2", 2, "B", (1, 2, 3))))` and no group. `montages` is that montage as id 3,
    `retired_montages == (1, 2)`, `retired_groups == (1,)`, and `groups == ()`.
  - `test_a_group_is_matched_after_its_montages` (§4.2's group rule). A third stored montage is `M3 = M(3, 800.0,
    900.0, (4,), (P("S1", 5, "A", (4,)), P("S2", 2, "B", (4,))))`, where M1-M3's S2 is all at insertion 2. The
    stored groups are G1 (S1 over 1, 2) and `G2 = DerivedGroup(2, "S2", 2, (1, 2, 3), None, (), (1, 2, 3, 4))`.
    - The derivation keeps M1 and M2, and moves S2 in M3 to insertion 3. Its groups are S1 over (1, 2) and S2 at
      insertion 2 over (1, 2), electrodes None.
    - `montages` keeps ids 1 and 2, and M3 becomes 4.
    - G1 is kept as group 1. G2 is retired, and S2's group over (1, 2) is new as group 3.
  - `test_ids_are_never_reused_across_two_reopens`:
    - The first call changes montage 2, giving new 3 and retired 2.
    - The second takes `current=(M1, that montage 3)` and `max_montage_id=3`, and derives M2's original content
      back. The result is new 4, retired 3. Neither 2 nor 3 is reused.
    - The groups go the same way: 1 → 2, then 2 → 3.
  - `test_new_ids_follow_time_order`: two changed montages get `max + 1` for the earlier window and `max + 2` for
    the later.
- [ ] **Step 2:** Run `PYTEST tests/montage/test_rematch.py`. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** Match the montages first, then map the derived groups' `montage_ids` through the
  montage map, then match the groups. A stored id that nothing matched is retired. Number the new montages and
  groups in input order (D8).
- [ ] **Step 4:** Run the tests with both interpreters. Expected: PASS.
- [ ] **Step 5: Commit** `feat(montage): a re-derivation keeps the montages and groups it does not change, and the
  rest take never-used ids` (files: `wl_preproc/montage/rematch.py`, `tests/montage/test_rematch.py`).

### Task 4: `PUT /positions` stores a reopen

**Files:**
- Modify: `wl_preproc/schema/request.py`: `PositionSet` gets `set_seq` and its part `PositionReopen` (D1), plus
  `pending_reopens(session_key: dict) -> list[int]` after `first_accepted_request` (:262).
- Modify: `wl_preproc/schema/core.py`:
  - `MontageDerivation` (:73-101): `derived_seq`, the `'reopening'` value, and the comment;
  - `MontageDerivation.Flag`'s three columns (D16);
  - `RetiredMontage` and `RetiredGroup` after `SharedGroup` (:147-180), with comments naming D2.
- Modify: `wl_preproc/montage/stored.py`: `StoredMontages` gains `derived_seq: int | None = None`; read and written,
  with the flags' three keys. `_derivation_query` (:132-146) also returns `derived_seq`.
- Modify: `wl_preproc/montage/stage.py`: `gather_input` reads `set_seq`, and `to_stored` carries `derived_seq` and
  the flags' keys.
- Modify: `wl_preproc/responder/positions.py`: `put_positions` (:59-137) follows D3 and D5;
  `stored_positions` (:40-56) returns `(positions_seq, positions, set_seq)`.
- Modify: `wl_preproc/responder/handler.py`:
  - `CodedRefusal` beside `NotFoundError` (:299);
  - `_error_body` (:333) adds `"code"`;
  - `_put_positions` (:1009) maps a `ValueError` from `positions_fn` to 422 `_error_body`.
- Modify: `tests/positions.py`:
  - `put(..., reopen: str | None = None)` sends `{"reason": reopen}`;
  - `seed_montage` sets `derived_seq` from the stored `set_seq` beside `positions_seq`.
- Test: `tests/responder/test_positions.py`, `tests/responder/test_http.py`, `tests/schema/test_montage_stage.py`
  (the stored-positions tuple), and every caller of `stored_positions`. Find them with `grep -rn stored_positions
  wl_preproc tests`; today they are `jobs.py` and `stage.py`.

**Interfaces:**
- Produces:
  - `request.pending_reopens(session_key) -> list[int]`: the seqs with `placed_at` null, ascending.
  - `handler.CodedRefusal(ValueError)`, built as `CodedRefusal(code: str, message: str)`, with `.code`.
  - `stored_positions(session_key, prefix=None) -> tuple[int, list[dict], int] | None`.
  - `MontageDerivation.positions_status` is `enum('not_needed','waiting','placed','ambiguous','reopening')`.

- [ ] **Step 1: Write the failing tests** in `tests/responder/test_positions.py`, on its fired-session setup
  (`test_after_the_first_request_the_set_is_fixed`'s):
  - `test_a_reopen_before_any_request_is_a_422`: `ValueError`, whose message holds "reopen" and "send the set
    without reopen". Nothing is stored.
  - `test_a_change_after_firing_without_reopen_says_how_to_send_it`: the existing 409. Its message now ends "a
    correction after firing is sent with reopen".
  - `test_a_reopen_stores_the_set_and_its_reason` (D5):
    - It answers `{"positions_seq": 9, "changed": True}`.
    - `PositionSet` has `set_seq == positions_seq == 9`.
    - There is one `PositionReopen` row (9, the reason, `placed_at` None).
    - `MontageDerivation` is `reopening`, with `derived_seq` and `positions_seq` unchanged.
  - `test_a_reopen_of_the_same_set_is_a_409`: "nothing to reopen", and `positions_seq` is the stored seq.
  - `test_a_retried_reopen_is_a_no_op`: the same seq, set and reason again answers `changed: False`, with one
    reopen row.
  - `test_while_a_reopen_is_pending_a_plain_change_is_taken` (spec §4.2, amended): after a reopen at 9, a changed
    set at 10 without `reopen` answers `changed: True`. `set_seq` is 10, there is still one reopen row, and the
    status is `reopening`.
  - `test_while_a_reopen_is_pending_the_same_set_moves_no_derivation_seq` (§4.5): after a reopen at 9, the same set
    at 10 answers `changed: False` and `PositionSet.positions_seq == 10`. The derivation's `positions_seq` and
    `derived_seq` are unchanged.
  - `test_a_same_set_records_its_seq_on_the_derivation` (D3, D21): before any request and after one, with no reopen
    pending, the same set at a higher seq moves `PositionSet.positions_seq` and the derivation's `positions_seq`.
    `set_seq` and `derived_seq` stay.
  - `test_a_session_fixed_as_empty_takes_a_reopen` (D20): the session without ephys of
    `test_montage_stage.py::test_an_empty_set_after_a_request_on_a_session_without_ephys_leaves_requests_accepted`.
    A non-empty set with `reopen` is stored. Without `reopen` it is the *… adds them* 409, whose message ends with
    the reopen sentence.
  - In `tests/responder/test_http.py`:
    - `test_a_positions_value_error_is_a_422`: a fake `positions_fn` raising `ValueError("reopen is …")` answers
      422 `{"error": "reopen is …"}`.
    - `test_a_coded_refusal_carries_its_code`: a fake `accept_fn` raising `CodedRefusal("montage_retired", "m")`
      answers 422 `{"error": "m", "code": "montage_retired"}`.
- [ ] **Step 2:** Run `PYTEST tests/responder/test_positions.py tests/responder/test_http.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - The pending check is `pending_reopens(key)`, read after `lock_derivation` in the same `READ COMMITTED`
    transaction, so the lock order stays derivation, then `PositionSet` (§5).
  - The reopen row and the `reopening` status are written in that transaction.
  - A fired session always has a derivation row (a request needs one listed). Raise `AssertionError` if it has none.
- [ ] **Step 4:** Run `PYTEST tests/responder tests/schema/test_montage_stage.py tests/schema/test_request.py`.
  Expected: PASS. Then run Step 2's tests with both interpreters.
- [ ] **Step 5: Commit** `feat(responder): PUT /positions takes a reopen after firing, pending until a pass places
  it` (files: `wl_preproc/schema/request.py`, `wl_preproc/schema/core.py`, `wl_preproc/montage/stored.py`,
  `wl_preproc/montage/stage.py`, `wl_preproc/responder/positions.py`, `wl_preproc/responder/handler.py`,
  `tests/positions.py`, each test file by name).

### Task 5: The stage re-derives a reopened session

**Files:**
- Modify: `wl_preproc/montage/stage.py`: `derive_session` (:184-199), with D4's trigger and D9's two paths;
  `_current(key, runs) -> tuple[tuple[DerivedMontage, ...], tuple[DerivedGroup, ...]]`; and the module docstring.
- Modify: `wl_preproc/montage/stored.py`:
  - `read_stored` (:64-125) filters retired rows out of `montages` and `groups`;
  - `StoredMontages` gains `retired_montages: tuple[dict, ...] = ()` (`{montage_id, positions_seq,
    activation_ids}`) and `retired_groups: tuple[dict, ...] = ()`, the ids read from `request.Activation` and
    `request.SharedActivation`;
  - new `write_reopened` and `write_pending`;
  - the module docstring's lock paragraph names both.
- Modify: `tests/positions.py`: `reopen_moved_probe(daemon, prefix, tmp_path_factory) -> dict`.
- Test: `tests/schema/test_montage_stage.py`

**Interfaces:**
- Consumes: Task 3's `rematch`, Task 4's `pending_reopens`, `set_seq` and tables.
- Produces:
  - `write_reopened(session_key: dict, stored: StoredMontages, matched: Rematch, *, pending: list[int], set_seq:
    int) -> bool`. `stored` is `to_stored` of the matched montages and groups. It returns True when it wrote.
  - `write_pending(session_key: dict, stored: StoredMontages, *, pending: list[int], set_seq: int) -> bool`.
  - `reopen_moved_probe` builds a fired session and corrects it:
    - Two probes. `other` moves after run 1 (as in
      `test_a_moved_probe_splits_the_montages_and_the_other_probe_shares_its_electrodes`), so montages 1 and 2 are
      placed, with group 1 over (1, 2).
    - It accepts canonicals on both montages and a derivative on montage 2 over run 2, at `positions_seq` 1, and
      builds nothing.
    - Then a reopen at seq 2 ("serial moved after run 1 too"): `serial` ends `moved` after run 1, and insertion 4
      starts after it. Then one pass.
    - It returns `{"key", "serial", "other", "canonicals": {1: key, 2: key}, "derivative": key}`.

- [ ] **Step 1: Write the failing tests** in `tests/schema/test_montage_stage.py`:
  - `test_a_reopen_keeps_what_it_does_not_change_and_retires_the_rest`, on `reopen_moved_probe`:
    - `_derivation(key) == ("placed", 2)`, and `derived_seq == 2`.
    - Montage 1's rows are exactly as before the reopen.
    - `RetiredMontage` holds (2, seq 2). Montage 3 is new over run 2, with `(3, serial): (4, config, [2])`.
    - `RetiredGroup` holds (1, seq 2), and there is no current group.
    - The `PositionReopen` at 2 has `placed_at` set.
    - `PlacedPosition` is the new set's.
    - Every activation of montage 2 is still stored.
  - `test_without_a_pending_reopen_a_fired_session_is_left_alone`: the existing
    `test_an_accepted_request_fixes_the_derivation`, unchanged. It must still pass.
  - `test_an_ambiguous_reopen_keeps_the_session_open_and_the_reopen_pending` (spec §4.2):
    - The reopen at seq 2 gives `serial`'s move at `_t0(key)` with no gap named, which the manifest's widening
      makes ambiguous.
    - After a pass, the status is `ambiguous`, with the `position_edge_ambiguous` flags. The `Montage`,
      `MontageProbe`, `SharedGroup` and `PlacedPosition` rows are as before. `placed_at` is None. Requests are
      refused (Task 7 owns the code).
  - `test_a_plain_change_while_a_reopen_is_pending_is_derived_from` (amended §4.2):
    - After the ambiguous pass, `put` the corrected set at seq 3 without `reopen`. It answers `changed: True`, and
      the status is `reopening`.
    - After a pass, it is `placed` with `derived_seq` 3. The retirement is at seq 2 (D6), and the reopen at 2 is
      placed.
  - `test_the_pending_reopen_survives_an_ambiguous_pass`: two ambiguous passes in a row leave `placed_at` None and
    `derived_at` unchanged after the second.
  - `test_after_the_placing_pass_a_change_needs_another_reopen`: a changed set without `reopen` is the 409 again.
  - `test_two_corrections_before_the_pass_retire_at_the_latest_reopen` (Review Focus 1): reopens at 2 and 3, then a
    plain set at 4, then one pass. It derives `derived_seq` 4, retires at 3, and places both reopens.
  - `test_a_reopen_that_changes_no_montage_retires_nothing` (Review Focus 2): the reopen moves `serial`'s insertion
    time within the gap before run 1. Every id stays, `RetiredMontage & key` is empty, and the derivation's seqs are
    (2, 2).
  - `test_a_reopen_of_a_session_without_ephys_keeps_its_montage` (Review Focus 3, D20).
  - `test_montage_ids_stop_at_the_columns_bound` (D8): with `core.Montage` rows seeded to id 127 and retired, a
    changing reopen makes the pass report *montage ids would pass 127* for the session and write nothing.
- [ ] **Step 2:** Run `PYTEST tests/schema/test_montage_stage.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `derive_session` returns False when a request is accepted and `pending_reopens` is empty.
  - With one pending, it derives and groups as today.
    - At `placed`/`not_needed`, it builds `_current`, calls `rematch` with the maximum `montage_id` and `group_id`
      over every row of the session, `to_stored` of the matched result, and `write_reopened`.
    - Otherwise it calls `write_pending`.
  - Both writers take `lock_derivation` first in `READ COMMITTED`, as `write` does. Under it they read
    `pending_reopens` and `PositionSet.set_seq` again, and write nothing if either moved.
  - `write_reopened` never deletes a `Montage`, `MontageProbe`, `MontageSortableRun` or `SharedGroup` row.
- [ ] **Step 4:** Run `PYTEST tests/schema/test_montage_stage.py tests/schema/test_daemon.py
  tests/schema/test_probe_linking.py tests/schema/test_session_listing.py tests/montage` with both interpreters.
  Expected: PASS. `test_probe_linking.py`'s relink tests show `ephys.link_insertions` follows the replaced
  `PlacedPosition`, as for any position change.
- [ ] **Step 5: Commit** `feat(montage): a pending reopen is derived again, matched to what is stored, and placed or
  kept open` (files: `wl_preproc/montage/stage.py`, `wl_preproc/montage/stored.py`, `tests/positions.py`,
  `tests/schema/test_montage_stage.py`).

### Task 6: The listing

**Files:**
- Modify: `wl_preproc/listing/entry.py`:
  - `SessionFacts` gains `reopens: list[dict] = ()`;
  - `gather_all` (:314) reads `request.PositionReopen` once for all keys;
  - `_montages` (:236-269) lists `retired_montages`, `retired_groups` and `reopens`, with montages and groups null
    at `reopening` as at `waiting`.
- Modify: `docs/ops/lab-host-protocol.md` (`GET /sessions`: the `reopening` status, one line; Task 10 writes the
  prose).
- Test: `tests/listing/test_entry.py`, `tests/schema/test_session_listing.py`

**Interfaces:**
- Consumes: Task 5's `StoredMontages.retired_montages` and `retired_groups`, and Task 2's flag keys.

- [ ] **Step 1: Write the failing tests:**
  - `test_entry.py::test_a_reopening_session_lists_no_montages`: `status="reopening"` gives `montages` and
    `shared_groups` None, and keeps `positions_seq`.
  - `test_entry.py::test_retirements_and_reopens_are_listed_at_every_status` (D17): for `placed` and `reopening`,
    `retired_montages == [{"montage_id": 2, "positions_seq": 2, "activation_ids": [0, 1]}]`, `retired_groups ==
    [{"group_id": 1, "positions_seq": 2, "activation_ids": [0]}]`, and `reopens == [{"positions_seq": 2, "reason":
    "moved too", "at": "…"}]`. A session with none lists `[]` for all three.
  - `test_entry.py::test_stored_flags_carry_their_position`: a stored flag with `serial`, `insertion_number` and
    `edge` is listed with them, and the entry's own flags list them null.
  - `test_session_listing.py::test_a_retired_montage_names_its_unbuilt_activations` (amended §4.4), on
    `reopen_moved_probe`. `session_entry(key)`:
    - lists `retired_montages == [{"montage_id": 2, "positions_seq": 2, "activation_ids": [0, 1]}]`. Activation 1
      is the derivative, which was never built and has no `GET /nwb` entry.
    - lists montages 1 and 3, `reopens` with the reason, and `positions_status == "placed"`.
- [ ] **Step 2:** Run `PYTEST tests/listing tests/schema/test_session_listing.py`. Expected: FAIL.
- [ ] **Step 3: Implement.** `reason` is listed as stored (D19: the listing is wl.works', and no NWB file carries
  it).
- [ ] **Step 4:** Run Step 2's tests, `PYTEST tests/responder/test_sessions_http.py
  tests/responder/test_protocol_document.py`, with both interpreters. Expected: PASS.
- [ ] **Step 5: Commit** `feat(listing): a reopening session, its retired montages and groups with their
  activations, and its reopens` (files: `wl_preproc/listing/entry.py`, `docs/ops/lab-host-protocol.md`, both test
  files).

### Task 7: Requests name their positions seq, and a retry is answered first

**Files:**
- Modify: `wl_preproc/schema/request.py`: `answered(...)` after `_reject_key_reuse` (:405-524), sharing its content
  comparison (refactor the content half into `_content_conflicts(stored, ...) -> list[str]`, which both use).
- Modify: `wl_preproc/responder/jobs.py`:
  - `accept` (:759-949) and `_accept_shared` (:952-990): build the payload before the checks, call `answered`, and
    run D11's checks;
  - `_listed` (:671-694) raises `montage_retired` and `positions_reopening`;
  - new `_check_seq_range(session_key, derivation, selection) -> None` (D10);
  - `_check_positions_seq` (:697-708) is unchanged;
  - the module docstring's montages paragraph.
- Modify: `tests/positions.py`: `listed_seq(key: dict) -> int | None`, the stored derivation's `positions_seq`.
- Migrate (fix the fixture): every request builder sends `"positions_seq": listed_seq(key)` in `selection`. Each of
  these files reaches `accept()`:
  - `tests/responder/test_jobs.py` (its `_request`, `_lifecycle_job` and every inline `JobRequest`);
  - `tests/responder/test_positions.py`;
  - `tests/responder/test_http.py` (its real-`accept` cases, if any);
  - `tests/schema/test_montage_stage.py::_job` and its inline `JobRequest`;
  - `tests/schema/test_nwb_probes.py::_canonical`;
  - `tests/schema/test_probe_linking.py::_report`;
  - `tests/schema/test_nwb_build.py::_request`, and through it `tests/schema/test_nwb_correct.py`,
    `test_nwb_trials.py`, `test_nwb_rig_fields.py`, `test_nwb_rig_record.py`, `test_nwb_console_settings.py`,
    `test_nwb_outside_runs.py`, `test_eye_by_copy.py`, `test_intan_by_strobes.py`, `test_ni_clock.py` and
    `test_partial_sync_box.py`;
  - `tests/schema/test_request.py` calls `submit*` directly and needs no seq. It must still pass, since the key-reuse
    refactor touches it.
  - Confirm the list with `grep -rln "accept(\|JobRequest(\|_request(\|_canonical(\|_report(" tests` before
    Step 1.
- Test: `tests/responder/test_jobs.py`

**Interfaces:**
- Consumes: Task 4's `CodedRefusal`, `pending_reopens` and `derived_seq`, and Task 5's retired rows.
- Produces: `request.answered(idempotency_key: str, *, role: Literal["canonical", "derivative", "shared"],
  target: dict, task_type: str, origin: str, payload: dict, requested_by: str | None, run_numbers: list[int] = (),
  supersedes: int | None = None, read_stored_payload=None) -> dict | None` (D12). `target` is the montage key or the
  group key.
- The messages, exactly:
  - `montage_retired`: `f"montage {m} of {subject}/{datetime} was retired by the positions correction at seq {seq}:
    nothing new may name it; rebuild the request from a fresh GET /sessions"`, and `f"shared group {g} of …"` for a
    group;
  - `positions_reopening`: `f"the positions of {subject}/{datetime} are reopened (seq {pending[-1]}) and await a pass
    that places them: positions_status is {status}; send the request again from GET /sessions once it lists them
    placed"`;
  - `positions_seq_out_of_range`: `f"selection.positions_seq {s} is outside the seqs {lo}..{hi} the listed montages
    of {subject}/{datetime} were derived from; rebuild the request from a fresh GET /sessions"`, with `null` for a
    missing bound or value.

- [ ] **Step 1: Write the failing tests** in `test_jobs.py`:
  - `test_a_request_names_a_seq_between_the_derived_and_the_listed` (§4.5), on a positioned session with `seed_montage`
    at `derived_seq` 1 and `positions_seq` 3 (same-set `put`s at 2 and 3):
    - canonicals at seqs 1, 2 and 3 are accepted (one activation);
    - 0, 4 and null each raise `CodedRefusal` with `code == "positions_seq_out_of_range"` and "1..3" in the
      message.
  - `test_a_session_without_positions_sends_null` (§4.5): a session without ephys and no stored positions. An
    absent seq and a null are accepted, and 1 is `positions_seq_out_of_range`.
  - `test_a_malformed_positions_seq_is_a_422` (Review Focus 4, parametrized `True`, `"1"`, `-1`, `2**32`): a
    `ValueError` naming `selection['positions_seq']` that is not a `CodedRefusal`.
  - `test_a_pending_reopen_refuses_every_request` (§4.3), on a stored reopen (status `reopening`), then on an
    ambiguous-pending derivation: canonical, derivative and shared requests each raise `positions_reopening`.
  - `test_a_retired_montage_is_refused_for_good` (§4.3), on `reopen_moved_probe`: a new key naming montage 2 raises
    `montage_retired` with "seq 2". So do a derivative on it, a replacement of its canonical (Review Focus 5, never
    `SupersedeConflict`), and a shared request naming group 1.
  - `test_a_retry_is_answered_before_the_checks` (§4.5, D12), on `reopen_moved_probe`:
    - the canonical of montage 2, sent again under its key with the payload it was accepted with (seq 1), returns
      its key;
    - so does the derivative;
    - the same key with another `requested_by` is not answered here: it raises `KeyReuseError` or
      `montage_retired`, never returning the stored key.
  - `test_a_retry_answer_never_changes_across_a_replacement` (M2 kept): the existing
    `test_a_replacement_request_supersedes_the_named_canonical`'s last assertion holds, now through `answered`.
  - `test_the_new_refusals_carry_their_codes_over_http`: a real `accept` behind `make_handler`. Retired, reopening
    and out-of-range requests answer 422 with `code` `montage_retired`, `positions_reopening` and
    `positions_seq_out_of_range`. An existing refusal (a montage not listed) has no `code` key.
- [ ] **Step 2:** Run `PYTEST tests/responder/test_jobs.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `answered` runs outside any transaction, before `_require_landed_session`.
  - The derivation row read by `_listed` now holds `derived_seq`, so `_hold_derivation`'s equality also catches a
    reopen stored while the request was checked.
- [ ] **Step 4:** Run every migrated file with both interpreters, under `REFS`:
  `REFS PYTEST tests/contracts tests/responder tests/schema/test_request.py tests/schema/test_montage_stage.py
  tests/schema/test_probe_linking.py tests/schema/test_nwb_*.py tests/schema/test_eye_by_copy.py
  tests/schema/test_intan_by_strobes.py tests/schema/test_ni_clock.py tests/schema/test_partial_sync_box.py
  tests/cli`. Expected: PASS, and no test skipped for a reference that `REFS` sets.
- [ ] **Step 5: Commit** `feat(responder): a request names the positions seq it was built from, a retry is answered
  first, and the new refusals carry a code` (files: `wl_preproc/schema/request.py`, `wl_preproc/responder/jobs.py`,
  `tests/positions.py`, every migrated test file by name).

### Task 8: Files of a retired montage are marked, and never built

**Files:**
- Modify: `wl_preproc/nwb/build.py`:
  - `note_superseded` (:143-165) also marks retired montages' and groups' built activations (D13);
  - `run_stage` (:199-255) skips them in both loops, beside `request.is_superseded`.
- Modify: `wl_preproc/schema/request.py`: `retired_by(key: dict) -> int | None`, the `RetiredMontage.positions_seq`
  of the activation's montage, beside `superseded_by` (:786).
- Modify: `wl_preproc/responder/nwb.py::list_files` (:25-77): `superseded_by_positions_seq`, read once for the page.
- Modify: `wl_preproc/cli/main.py`: `nwb build` (:786-790) refuses as D13 says.
- Create: `tests/schema/test_nwb_reopen.py`, with a module fixture on `reopen_moved_probe`. Before the reopen, the
  fixture builds and records both canonicals (`record(key, build(key, root))`, as `test_nwb_probes.py`'s `built`
  does) and leaves the derivative unbuilt.

**Interfaces:**
- Consumes: Task 5's `core.RetiredMontage`/`RetiredGroup` and `reopen_moved_probe`.
- Produces: `request.retired_by(key) -> int | None`.

- [ ] **Step 1: Write the failing tests** in `tests/schema/test_nwb_reopen.py`:
  - `test_a_retired_montages_file_is_superseded_by_the_correction` (§4.3): after `note_superseded()`,
    `list_files(None)` gives montage 2's canonical `superseded_by_positions_seq == 2` and `superseded_by is None`.
    Montage 1's has None. Its file is still at its path.
  - `test_the_correction_is_noted_once`: `note_superseded()` returns 1, then 0. `GET /nwb` with the cursor from
    before the reopen lists montage 2's canonical.
  - `test_an_activation_of_a_retired_montage_is_never_built`: `run_stage(root)` records no `NwbFile` for the
    derivative.
  - `test_the_cli_will_not_build_it`: `wlpp nwb build` of the derivative (`test_nwb_build.py::_command`'s shape)
    returns 1, printing "retired by the positions correction at seq 2".
  - `test_a_superseded_and_then_retired_file_is_noted_again` (D13): a replacement of montage 2's canonical, built
    and noted superseded before the reopen. It gets a second `superseded` change after the retirement.
  - `test_no_reason_reaches_the_file` (D19): no dataset of either built canonical holds the reopen's reason text.
- [ ] **Step 2:** Run `PYTEST tests/schema/test_nwb_reopen.py`. Expected: FAIL.
- [ ] **Step 3: Implement.** `note_superseded`'s retired half reads the built activations of `RetiredMontage`'s
  montages (`NwbFile & retired`), less those with a `superseded` `NwbChange` whose `changed_at` is at or after the
  montage's `retired_at`, and records one change for each through `publish.record_change`, as its replacement half
  does. `run_stage` and the CLI test `request.retired_by(key) is not None`.
- [ ] **Step 4:** Run `REFS PYTEST tests/schema/test_nwb_*.py tests/responder/test_nwb_http.py tests/nwb` with both
  interpreters. Expected: PASS.
- [ ] **Step 5: Commit** `feat(nwb): an activation of a retired montage is never built, and its file is marked
  superseded by the correction` (files: `wl_preproc/nwb/build.py`, `wl_preproc/schema/request.py`,
  `wl_preproc/responder/nwb.py`, `wl_preproc/cli/main.py`, `tests/schema/test_nwb_reopen.py`).

### Task 9: A canonical names no shared group by id

**Files:**
- Modify: `wl_preproc/nwb/gather.py::_shared_groups_sentence` (:969-981): the fixed sentence (D14). Its signature,
  and its call in `gather` (:1036-1037, canonicals only), stay.
- Test: `tests/schema/test_nwb_probes.py`:
  - `_shared_sentence` (:530) and the two tests that pin the old sentence,
    `test_a_canonical_names_the_shared_groups_over_its_montage` (:534) and
    `test_a_group_of_a_probe_with_no_channel_map_shares_every_channel` (:559);
  - `tests/schema/test_nwb_reopen.py`.

**Interfaces:**
- Produces: `_shared_groups_sentence(montage_id: int, stored) -> str`. It returns `" Electrodes it shares with other
  montages at one position are also sorted across those montages, in shared-group files that name the montages they
  span."` when any stored group's `montage_ids` holds `montage_id`, and `""` otherwise.

- [ ] **Step 1: Write the failing tests:**
  - In `test_nwb_probes.py`, `_shared_sentence()` takes no argument and returns that sentence exactly. Both tests
    assert `description.endswith(_shared_sentence())`, and also that `"group 1"` is not in it. The derivative case
    keeps asserting that no sentence is there.
  - `test_nwb_reopen.py::test_a_kept_canonicals_file_stays_true_after_the_correction` (spec §4.3, amended):
    - montage 1's canonical, built before the reopen while group 1 touched it, ends with the sentence;
    - after the reopen's pass and `note_superseded()`, it has no `NwbChange` beyond the ones it had, and its
      `superseded_by_positions_seq` is None.
- [ ] **Step 2:** Run `PYTEST tests/schema/test_nwb_probes.py tests/schema/test_nwb_reopen.py`. Expected: FAIL.
- [ ] **Step 3: Implement** the sentence. Its docstring cites the reopening spec §4.3, which reversed the montages
  spec's §4.7 call.
- [ ] **Step 4:** Run `REFS PYTEST tests/schema/test_nwb_*.py tests/nwb` with both interpreters. Expected: PASS.
- [ ] **Step 5: Commit** `feat(nwb): a canonical names no shared group by id, so a positions correction cannot
  falsify it` (files: `wl_preproc/nwb/gather.py`, `tests/schema/test_nwb_probes.py`,
  `tests/schema/test_nwb_reopen.py`).

### Task 10: The records

**Files:**
- Modify: `docs/ops/lab-host-protocol.md`:
  - `PUT /positions`: `reopen` and D5's table in prose, the pending reopen, and D15;
  - `GET /sessions`: `reopening`, the retirement lists and `activation_ids` (D17), `reopens`, and the flags' three
    fields (D16);
  - `POST /jobs`: `selection.positions_seq` and D10's range, the three codes and which is final (spec §4.3), D11's
    order, and the retry rule (D12) in *Idempotency*;
  - `GET /nwb`: `superseded_by_positions_seq`. The shared-groups paragraph (:686-690) gives the fixed sentence
    (D14) in place of *group `G` (probe `S`, …)*;
  - the status table's 422 row names `code`.
- Modify: `docs/pending-wl-works-amendments.md`: one new block, "Added by the reopening piece (2026-11-28)". It
  names:
  - each contract change of Tasks 1, 4, 6, 7 and 8;
  - the four schema files wl.works pins at this merge, `job_request.json` unchanged (D18);
  - the split fix and the flag fields;
  - that a canonical's description names no group by id any more (D14);
  - D6, D10, D12 and D15, each in one line;
  - that a request without `selection.positions_seq` is refused once a session's montages come from positions.
- Create: `docs/handoffs/2026-11-28-reopen-positions.md`, laid out as `docs/handoffs/2026-11-28-console-settings-reader.md`
  is: what was built, rulings and choices (D1-D21), the task reviews, `FINAL_REVIEW` under *The whole-branch
  review*, deferred minors, `SUITE_RESULTS` under *The suite*, deploy (development databases rebuilt), and told to.
- Test: `tests/responder/test_protocol_document.py`

- [ ] **Step 1: Write the failing test**
  `test_protocol_document.py::test_reopening_and_its_codes_are_documented`:
  - the `` `PUT /positions` `` section holds `` `reopen` `` and "nothing to reopen";
  - the `` `POST /jobs` `` section holds `` `positions_seq` ``, `` `montage_retired` ``,
    `` `positions_seq_out_of_range` `` and `` `positions_reopening` ``;
  - the `` `GET /nwb` `` section holds `` `superseded_by_positions_seq` ``.
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Edit the three documents.
- [ ] **Step 4:** Run `PYTEST tests/responder/test_protocol_document.py` with both interpreters. Expected: PASS.
- [ ] **Step 5: Commit** `docs: the reopening piece's records` (files: the three documents and the test file).
