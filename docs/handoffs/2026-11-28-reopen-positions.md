# Reopening a session's positions: a correction after firing reaches the montages, a retired montage's files are kept and marked, and a request names the listing it was built from

A probe position corrected in wl.works after a session's first accepted request now reaches the montages. `PUT
/positions` takes `reopen` with a reason; the daemon derives the session again, keeps every montage and group it
does not change under the same id, gives the rest ids never used before and retires the others. A file of a retired
montage stays where it is, readable and marked `superseded_by_positions_seq`; nothing is deleted. A `POST /jobs`
request names the positions seq it was built from, and three of its refusals carry a `code`. The flags name their
position and edge, and a position over no run no longer splits every probe's montage.
- **Spec:** `docs/superpowers/specs/2026-11-28-reopen-positions-design.md` (`c715005`).
- **Plan:** `docs/superpowers/plans/2026-11-28-reopen-positions.md` (`f98b18c`), ten tasks, decisions D1 to D21.
- **Branch:** `feat/reopen-positions`, from the plan.
- **The ledger:** `.superpowers/sdd/2026-11-28-reopen-positions/progress.md` holds the full wording of every
  ruling below.

## What was built

By task, each with its commits.
- **Task 1, the contract** (`0314acb`). `PositionsReopen` and `PositionsRequest.reopen`; `ListedFlag`'s `serial`,
  `insertion_number` and `edge`; `ListedRetiredMontage`, `ListedRetiredGroup` and `ListedReopen`, and the
  `SessionEntry` fields that hold them; `positions_status` `reopening`; `NwbListingEntry.superseded_by_positions_seq`.
  Three schema files re-exported.
- **Task 2, the split fix and the flag keys** (`d876280`). A position that covers no measured run splits nothing and
  is no serial's first; each position flag names its serial, insertion number and edge (D16).
- **Task 3, the matching** (`abfa75d`). `montage/rematch.py`: an unchanged montage or group keeps its id, the rest
  take ids above every one the session ever used (D7, D8).
- **Task 4, `PUT /positions`** (`f9feec6`). `reopen` after firing, the D5 table, the derivation's two seqs
  (`derived_seq` and the listed `positions_seq`), `set_seq`, `request.PositionSet.PositionReopen`, `CodedRefusal`.
- **Task 5, the stage** (`1aedef8`, `c54fb10`). A session with a pending reopen is derived again, matched to what is
  stored, and placed or kept open; `core.RetiredMontage` and `core.RetiredGroup`; the 127 bound (D8, D9).
- **Task 6, the listing** (`bcadc8a`). `reopening`, the retirement lists with their `activation_ids`, and `reopens`
  (D17).
- **Task 7, the request** (`8c57226`, `651352c`). `selection.positions_seq` and its range (D10), a retry answered
  before every check and writing nothing (D12), the three coded refusals in D11's order, and the coded
  `positions_reopening` under the lock for a reopen that lands while a request is checked.
- **Task 8, the files** (`ccca314`, `8dffaad`). An activation of a retired montage is never built, its file is
  marked `superseded_by_positions_seq`, an invalid one survives, `wlpp nwb build` refuses one (D13).
- **Task 9, the canonical's sentence** (`da52d9e`, `157e8e3`). A canonical's description names no group by id (D14).
- **Task 10, the records.** `docs/ops/lab-host-protocol.md`, `docs/pending-wl-works-amendments.md` (one block, with
  the montages block's pointer now resolving), this handoff, and `test_reopening_and_its_codes_are_documented`.
  Task 6's routed minor (`activation_ids` are every accepted activation the retirement superseded, built or not) is
  corrected in the protocol.

## Rulings and choices

In the order made, each with what it costs if wrong. Copied from the ledger.
- Task 4: Ruling (concern 1): the extra guard stands — before the first request, a same-set PUT raises the derivation's positions_seq only when the derivation lists the stored seq; otherwise a stale derivation (a changed set awaiting its pass) would take the new seq and _check_positions_seq would accept a request on the old montages — cost if wrong: one clause.
- Task 4: Ruling (concern 3): cli/deleting.py's map gains RetiredMontage/RetiredGroup (the guardrail requires it) and jobs.py unpacks the new 3-tuple — both necessary — cost: none.
- Task 4: Ruling: at `reopening`, flags stored by an earlier (ambiguous) pass are NOT listed — they describe positions since replaced; the next pass writes fresh ones — Task 6 implements — cost if wrong: a person briefly does not see an old flag.
- Task 5: Ruling: minor 1 (kept groups' dicts in `stored` carry None configuration) joins the fix round — pass write_reopened only the new groups' dicts or build kept ones from read_stored, so `stored` stays what is stored — cost: small.
- Task 7: Ruling (concern 1): three NWB tests fail when a reopen test runs earlier in the same process, because the NWB stage still tries to build a retired montage's activation (shared test DB) — reproduced at bcadc8a without this task — that is Task 8's D13, which lands next; the merge suite must be fully green after Task 8 — cost if wrong: Task 8 must prove it.
- Task 7: Ruling (⚠️ 1): D11's reading stands — `positions_reopening` is raised only when a reopen is pending; a session at waiting/ambiguous that never fired keeps the existing uncoded "no montage N is listed" (spec §4.3: existing 422s unchanged); my carried wording was loose — cost: none.
- Task 7: Ruling (re-grade by effect): Minor 3 joins a fix round — a reopen committed between _listed's pending check and the lock gets an uncoded "derived again"/"not listed" 422, which wl.works (classifying frozen-request refusals by code) could read as final; _hold_derivation re-checks pending_reopens under the lock and raises the coded positions_reopening. With Minors 1 (pin D12's "a retry writes no probe report", fix the stale comment) and 2 (assert montage_retired exactly) — cost: one small round.
- Task 8: Ruling (re-grade by effect): Minor 1 joins a fix round — the invalid-rebuild loop's retired skip (build.py:269) is what keeps _discard from deleting a retired montage's invalid file for good, the requester's "nothing is deleted"; add a test that an invalid canonical of a retired montage survives run_stage (row and file), and one that a freed session's retired activation gets no rehydrate error — cost: one small round.
- Task 9: Ruling: the vacuous derivative assertion joins the fix round (it is the test that a derivative carries no sentence) — cost: one line.
- Task 9: Ruling: the amendments' "see its block" pointer resolves once Task 10 writes the reopening block (next task) — cost: none if Task 10 lands.
- Final: Ruling: fix wave = I1 (reclaim and its report/verdict count current montages only: (core.Montage & key) - core.RetiredMontage; a reclaim test on a reopened session) + M3 (contracts/protocol.py retired lists' descriptions and the re-exported session_listing.json: every accepted activation superseded, built or not — wl.works pins it) + M2 (write() deletes RetiredMontage/RetiredGroup before the montages it references, so an operator's delete-from-Request leaves a session derivable; ids keep counting from the retained max) + M1 (document why _locked_pending_reopens' range lock is safe: one inserter, under the process lock and after the derivation lock) + M4 (stale daemon/_montage_stage and core.Montage wording) + M5 (handoff: drop the fixed NwbChange-comment minor; name request.PositionSet.PositionReopen) + M6 (a shared request retried after its group is retired gets its stored answer) — why: I1 is a cross-task consumer defect; M3 is pinned text; the rest are small — cost if wrong: one wave.
- Final: Ruling: the reviewer's declined-to-judge items stand (the fixed sentence for a kept montage with only retired groups, final out-of-range for a frozen request after a placing pass, _current's start-time run rule, the single-process responder, group_id > 65535 unreachable) — each the spec's or the existing design — cost: none new.
- Final: Ruling: after an operator's delete-from-Request on a reopened session, write() rebuilds every montage row and ids restart from the fresh derivation (no retained max) — acceptable: that delete removed every activation naming the old ids, so no stored activation can point at a reused id; an operator reset, not a reopen — cost if wrong: a file on disk from before the delete shares an id with a new montage (the delete's own preview names those files).
- Final: Ruling: fix the code, not the guardrail — answered()'s parameter renamed replacing_activation_id and the replacement retry matched on row["supersedes"] == ... in Python (a comparison the guard reads as a read) — why: exempting answered() would blind the guard to a future real write there — cost if wrong: one more Python-side filter over a key's few canonical rows.

Decisions D1 to D21 of the plan bind: where a reopen lives (D1), how retirement is stored (D2), the derivation's two
seqs (D3), the trigger (D4), `PUT /positions` after the first request (D5), the retirement seq (D6), the matching's
home (D7), new ids (D8), a pass for a fired session (D9), `selection.positions_seq` (D10), the refusals with a code
(D11), a retry's answer (D12), activations of a retired montage or group (D13), no correction in place (D14), a
same-set `PUT` while a reopen is pending (D15), the flags' new fields (D16), what the listing says of retirements
(D17), `job_request.json` unchanged (D18), `reason` out of every file (D19), a reopen without ephys (D20) and the
pre-first-request change (D21).

### The requester's choices

- **2026-11-28, execution:** subagent-driven.
- **2026-11-28, the files:** a file of a montage a correction changes is kept where it is, readable, and marked in
  `GET /nwb` as superseded by a position correction; nothing is deleted.
- **2026-11-28, adoption:** wl.works adopts this piece, the montages contract and the two fixes at one merge.

## The task reviews

Tasks 1 to 10 each had a review; Tasks 4, 5, 7 and 8 were Opus, the rest Sonnet. Counts are findings of the review,
not of tests.
- **Task 1:** approved, 4 Minor. **Task 2:** approved, 3 Minor. **Task 3:** approved, 2 Minor. **Task 4:**
  approved, 3 Minor.
- **Task 5:** 2 Important and 7 Minor, one fix round (`c54fb10`): the placing pass's listed seq had no test, and the
  writers duplicated their inserts; kept groups carry their stored rows.
- **Task 6:** approved, 3 Minor, one routed to Task 10.
- **Task 7:** approved, 6 Minor, one fix round (`651352c`): a reopen stored while a request is checked is the coded
  `positions_reopening` under the lock; a retry writes no report; a reused key is `montage_retired` exactly.
- **Task 8:** approved, 3 Minor, one fix round (`8dffaad`): a retired montage's invalid file survives, and a freed
  session's retired activation asks for no rehydration.
- **Task 9:** 2 Important (the records still said a canonical names its groups) and 2 Minor, one fix round
  (`157e8e3`).
- **Task 10:** approved, 4 Minor; every claim to wl.works and every quoted message checked against the code.

### The whole-branch review

Opus, over `bd4788f..12e8a2f`: ready with fixes, 0 Critical, 1 Important, 7 Minor. The lock order (the derivation
row first, everywhere) is deadlock-free and race-free; the three seqs keep their meanings for every consumer; no
montage id can come to name a different montage than a stored activation names; no reason or name reaches a
published file; a retired group's shared activations are processed nowhere they should not be. Every ruling stood.
- **Important:** `archive/reclaim.py`'s canonical check walked retired montages too, so a reopened session could
  never be reclaimed automatically. It now counts current montages only, with a test on a reopened session.
- **Fixed with it** (one wave, `b2ebddc`, re-reviewed clean): the retired lists' schema descriptions (every accepted
  activation superseded, built or not; `session_listing.json`, which wl.works pins); `write()` clears retirement rows
  first, so an operator's delete leaves a reopened session derivable; why the pending-reopen lock is safe; stale
  wording in the daemon and `core.Montage`; this handoff's table name; a test that a shared retry after its group is
  retired gets its answer.
- **The full suite then found one more** (below), fixed in `651a6b7`.

## Deferred minors

The ledger holds the full wording of each. Copied from it.
- Task 1: minor (deferred): "" case does not pin the reopen_invalid wrap path; no tests of a non-string reason, unknown keys or extra="forbid" on the new models; schema-export check is substring-based.
- Task 2: minor (deferred): no test of a failed attempt mid-session AFTER a real covering position (code correct on reading); one 125-char docstring line; ambiguous/not_needed seq echoes covered by reading only.
- Task 3: minor (deferred): no test of a changed early montage taking an id above a kept later one (ids non-ascending in time order); duplicate-key current montages would silently keep one (unreachable; comment it).
- Task 4: minor (deferred): no test of the same set with reopen while a reopen is pending (409 nothing to reopen) nor of [] with reopen on a session fixed as empty; every ValueError from positions_fn is a 422 (as accept_fn's); reopen received_at shares PositionSet's timestamp.
- Task 5: minor (deferred): `passed` duplicates the test file's `_pass`; `_matched` re-implements derive_session's fired path; write_reopened's `matched` unannotated; pending-write re-check test covers only a moved set_seq; ambiguous refusal check broad until Task 7.
- Task 5: minor (deferred): derive_session reads read_stored for kept groups outside the writer's lock (harmless: write_reopened re-checks under it).
- Task 6: minor (deferred): retirement unit test covers placed/reopening only; `reopens: list[dict] = ()` annotation.
- Task 7: minor (deferred): duplicated session string in _listed; dead `if derivation else None` branches; malformed check precedes the retry check (harmless).
- Task 7: minor (deferred): the race test borrows tests.schema.test_request._raw_connection (a private helper of another module).
- Task 8: minor (deferred): test_helpers' pre-existing pynwb UserWarning.
- Task 9: minor (deferred): historical montages spec/plan/handoff still quote the old sentence (history, superseded by the reopening spec §4.3).
- Task 10: minor (deferred): D5 table row 2 "any other seq" loose (a higher seq); a few unwrapped protocol lines; multi-sentence amendments bullets.
- Final: minor (deferred): M7 nwb/build.py retired_by is one query per never-built retired activation per pass (harmless at lab scale); Phase 2b's sorter must skip RetiredMontage/RetiredGroup activations (carried).
- Final: minor (deferred): an operator's delete-from-Request while a reopen is still pending leaves placed_at NULL, so every later request gets positions_reopening until the operator re-sends positions (write() never places a reopen); after that delete, ids restart and an earlier built file on disk or wl.works' cached ids may share an old id (operator reset path) — carry to the handoff.

## Carried to later parts

- **A look's light in cd/m².** Reading `light_xyz_cd_m2` once wl-xcon writes it and tells us the commit.
- **An order-dependent test.** `test_the_daemon_stage_records_every_activation` fails when run alone by node id
  (`KeyError: (1, 0)`): it depends on a row an earlier test in its own file writes. Whole-file runs pass.

## The suite

At `b2ebddc`, with every reference set (NSLR, BMD and Boost, Andersson, the OpenIris recording), run one
interpreter after the other:
- **Python 3.11:** 1 failed, 3769 passed, 2 skipped, 1 deselected, 1 xfailed, in 1:12:02.
- **Python 3.13:** 1 failed, 3769 passed, 3 skipped, 1 xfailed, in 1:16:50.

The failure, on both: `tests/schema/test_guardrails.py::test_no_code_path_writes_activation_supersedes`. Task 7's
retry check read `supersedes` through a restriction dict and a keyword argument, which the guard's source scan
reads as writes. No task's targeted run held the guardrail file. The code was fixed, not the guard (`651a6b7`).
At `651a6b7`, the guardrails, `test_request`, `test_nwb_reopen`, `test_nwb_build`, `test_nwb_correct`,
`tests/nwb/test_describe.py` and `tests/responder`, with every reference set: 510 passed on 3.11 and 510 on 3.13.
The change touches only `request.answered()` and its one canonical caller; CI runs the whole suite on both at the
merge.

The skips: U'n'Eye (numba cannot load OpenMP here) and the `.bhv2` sample (`WLPP_BHV2_SAMPLE` unset) on 3.11; two
Kilosort tests (not installed in the 3.13 venv) and the `.bhv2` sample on 3.13.

## Deploy

- **Development databases are rebuilt, never migrated.** New tables `request.PositionSet.PositionReopen`, `core.RetiredMontage`
  and `core.RetiredGroup`; new columns `PositionSet.set_seq`, `MontageDerivation.derived_seq`, and the flag's
  `probe_serial`, `insertion_number` and `edge`; `positions_status` takes `reopening`.
- **`READ COMMITTED` needs `binlog_format` `ROW` or `MIXED`** where binary logging is on, as for the montages piece.
- **Three schema files change** (`positions_request.json`, `session_listing.json`, `nwb_listing.json`);
  `job_request.json` does not (D18).
- **A canonical built before this merge** carries the montages piece's sentence naming its groups by id. No lab
  host has run the pipeline, so none is real today.
- **`wl.yaml`:** no dependency changed.

## Told to

Nobody yet. At the merge:
- **wl.works:** the block "Added by the reopening piece (2026-11-28)" in `docs/pending-wl-works-amendments.md`
  lists every change: the three changed pins and `job_request.json` unchanged, `reopen`, the three codes and which
  is final, `selection.positions_seq`, the retirement lists, the flag fields and the split fix.
