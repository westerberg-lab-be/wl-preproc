# Reopening a session's positions after it fires — design

**Date:** 2026-11-28. **Status:** draft, for wl.works' objections and then the requester's approval.
**Asked by:** the requester, 2026-11-28, relayed by wl.works and confirmed in our UI ("Yes, right after this"):
a probe position corrected in wl.works after a session's first accepted request must be able to reach the montages.
**Builds on:** `2026-11-24-montages-design.md` (§4.1 fixes positions at the first accepted request; §8 carried
reopening forward). **Also carries** three items owed to wl.works for the same merge (its adoption pins all four at
once, the requester's ruling relayed 2026-11-28): flag fields, the split-rule fix, and a request's positions seq.

## 1. Intent

Today, once a session has an accepted request, a changed set of positions is a `409` for the session's life. A
person who finds a position was wrong (a depth typed for the wrong probe, a move put in the wrong gap) can keep the
correction in wl.works' record but can never get it into the montages, the sorts or the files. This piece lets a
correction through, deliberately, and keeps every file already built honest about what it was built from.

## 2. Decided

- **The requester (2026-11-28, UI):** a file of a montage that a correction changes is **kept where it is, readable,
  and marked** in `GET /nwb` as superseded by a position correction; new canonical files are built for the changed
  montages. This extends today's canonical replacement (a superseded file stays readable and `GET /nwb` marks it) to
  montages that no longer exist. Nothing is deleted.
- **wl.works (relayed rulings, 2026-11-28):** it decides who may send a reopen (a person, as for Confirm); it freezes
  each request at firing; it adopts this piece, the montages contract and the two fixes below at one merge.

## 3. Goals, non-goals, anti-goals

**Goals.** A correction after firing reaches the montages through one explicit act; montages it does not change keep
their ids, canonicals, groups and files; every activation it does change is marked, never silently rebuilt; a request
built from a listing older than the correction is refused.

**Non-goals.** Correcting a built file in place. Reopening anything but positions (runs, marks and the nickname
already reach files only by a replacement). Running sorts (Phase 2b).

**Anti-goals.** A montage id that points at a different montage than it did when a request named it. A file that is
superseded but not marked. A reopen an agent can send by mistake (an explicit marker is required).

## 4. The design

### 4.1 Sending a reopen

The same `PUT /positions`, with a **higher `positions_seq`** and one new optional key:

```
"reopen": {"reason": "<1-1000 characters, not only white space>"}
```

- **After the session's first accepted request:** a changed set **with** `reopen` is stored, and the session is
  re-derived on the next pass (§4.2). A changed set **without** it stays the `409` it is today; its message now says
  that a correction after firing is sent with `reopen`. The same set with `reopen` is a `409` ("nothing to reopen").
- **Before any accepted request:** `reopen` is a `422` (nothing is fixed yet; send the set without it).
- **Who sends it** is wl.works' rule (a person, as for Confirm); this host records each reopen's seq, reason and
  time (`request.PositionReopen`) and carries no author (montages spec, objection O3).
- The 409/422 bodies keep their shape (`{"error", "positions_seq"}`).

### 4.2 Re-deriving after a reopen

The montage stage derives a session that has an accepted request **only when** its stored positions carry a reopen
whose seq is above the derivation's. It derives exactly as before (wl.works' `place()`, the montage and group rules),
then matches the result to what is stored:
- **A montage is unchanged** when its window, its run numbers and, per probe, its serial, insertion number,
  `electrode_config_hash` and sortable runs all equal a stored current montage's. An unchanged montage **keeps its
  `montage_id`**; its canonical, its derivatives and its file stay current.
- **Every other new montage gets a new `montage_id`**, one above the highest the session ever used. An id is never
  reused.
- **A stored montage the new derivation does not contain is retired at that seq**: its row stays (activations refer
  to it), it is no longer listed, and nothing new may name it.
- **Shared groups follow the same rule** (unchanged when serial, insertion number, montage ids after matching,
  electrodes and sortable runs all equal), with never-reused `group_id`s.
- `PlacedPosition` rows are replaced, and `ephys.link_insertions` relinks on that pass, as for any position change.
- **The matching, retiring and new ids happen only when the re-derivation reaches `placed` or `not_needed`.** A reopen
  whose correction is itself ambiguous (an edge touching two gaps, a named gap its time does not touch, overlapping
  positions of one serial) leaves the stored montages and groups untouched and unlisted, lists `positions_status`
  `ambiguous` with its flags, and **keeps the session open**: further `PUT /positions` at higher seqs are accepted
  without `reopen`, latest wins, as before a first request, until a pass places it. Requests are refused meanwhile
  (the status is not `placed` or `not_needed`). *(The builder check's question 1; my call.)*
- **A reopen stays pending until a pass places it.** The stage's trigger is a pending reopen, not the latest seq:
  positions stored at higher seqs without `reopen`, while a reopen is pending (before its pass, or after a pass left
  it ambiguous), are accepted, latest wins, and the next pass derives from them. A pending reopen is cleared only by
  the pass that places it. *(wl.works' questions 2 and 3, 2026-11-28.)*
- After the pass that places it, the session is fixed again: a further change needs another reopen.

### 4.3 What a retired montage or group does to its activations

- Every activation of a retired montage (canonical, its replacements, derivatives) and every shared activation of a
  retired group is **superseded by the correction**. `NwbListingEntry` gains
  `superseded_by_positions_seq: int | None`, the reopen's seq; `superseded_by` stays the same-montage replacement and
  is null here. The file stays where it is, readable (the requester's choice).
- Nothing new may name a retired montage or group (a `422` naming the reopen's seq).
- **The new `422`s carry a stable machine field**, `"code"`, beside `"error"`, so a sender that resends frozen
  requests can tell a final refusal from a passing one (wl.works' question 1): `"montage_retired"` (names a retired
  montage or group: final), `"positions_seq_out_of_range"` (§4.5: final once a reopen has placed, since the range
  only moves on), and `"positions_reopening"` (a reopen awaits its pass, or left the session ambiguous: passing).
  Existing `422`s are unchanged.
- New canonicals for the new montages are fired by wl.works, as any canonical is; this host builds nothing unasked.
- **A canonical's description no longer names shared groups by id.** The montages piece's sentence (montages spec
  §4.7: "group G (probe S, montages …, N electrodes)") would go false for an unchanged montage whose groups a
  correction retires, and the file's description is written once and checksummed, so correcting it would need a new
  correction path. Instead the sentence becomes one no reopen can falsify: "Electrodes it shares with other montages
  at one position are also sorted across those montages, in shared-group files that name the montages they span."
  *(The plan's finding; my call, reversing my own §4.7 call: no real file carries the old sentence, since no lab host
  has run the pipeline.)*
- `superseded` `NwbChange` rows are written for every activation the correction supersedes, so `GET /nwb`'s cursor
  carries the new marks (as `note_superseded` does for a replacement). An activation of a retired montage that was
  never built is not built.

### 4.4 What `GET /sessions` lists

- `positions_status` gains **`"reopening"`**: a reopen is stored and the next pass has not re-derived it. Montages
  and groups are null while it holds, as at `waiting`.
- `SessionEntry` gains `retired_montages: list[{montage_id, positions_seq, activation_ids}]` and `retired_groups:
  list[{group_id, positions_seq, activation_ids}]` (empty when none). `activation_ids` names every accepted
  activation the retirement superseded, built or not, so an activation that was never built (and so has no `GET
  /nwb` entry) is stated, not inferred (wl.works' question 4); and `reopens: list[{positions_seq, reason, at}]`, so wl.works
  shows which canonicals a correction superseded and why.

### 4.5 A request names the positions it was built from

Every `POST /jobs` request for a session with stored positions carries **`selection.positions_seq`**, the
`positions_seq` of the listing it was built from. The derivation stores both the seq its montages were **derived
from** and the latest seq a same-set `PUT` recorded (the listed `positions_seq`, which wl.works' Confirm gate
compares). A request is accepted when its seq lies **between the two, inclusive**: the montages did not change over
that range, so a same-set send does not refuse a request built a moment before it. Otherwise a `422` (send it again
from a fresh `GET /sessions`). *(The builder check's question 3; my call.)*
- **A same-set `PUT` records no seq while a reopen awaits its pass**, so the reopen's trigger (its seq above the
  derivation's) cannot be overtaken.
- **An honest retry is answered first.** A request whose idempotency key and content match an accepted one gets its
  stored answer before any of these checks, so a request accepted before a reopen and retried after it is not
  refused. *(The builder check's question 4; my call: an idempotency key's answer never changes.)* This closes our known minor M3 (a frozen request naming a montage id after a
re-derivation) for reopens and for the window before the first acceptance alike. A session with no stored positions
(no ephys) sends null.

### 4.6 The two fixes owed to wl.works

- **`ListedFlag` gains optional `serial`, `insertion_number` and `edge` (`"start" | "end"`)** on the positions flags
  (`position_edge_ambiguous`, `position_edge_inside_run`, `probe_without_position`), so wl.works asks "Say which gap"
  of the edge the flag names without reading its message. A flag about two positions names the first; the message
  names both.
- **The split rule (the requester's answer 21, as wl.works rules it):** a position that covers no measured run
  splits nothing and does not count as its serial's first (`montage/derive.py::_splits` today cuts at every `moved`
  end and at any later position's start, so a failed insertion mid-session cuts every probe's montage).

## 5. Constraints

- Montage and group ids are never reused, and an unchanged montage keeps its id across any number of reopens.
- The stage, `accept()` and `put_positions` keep the derivation lock order the montages piece settled (the
  derivation's row, then `PositionSet`).
- wl.works pins at this merge: `positions_request.json`, `job_request.json`, `session_listing.json` and
  `nwb_listing` (wherever `NwbListingEntry` is exported). Development databases are rebuilt.

## 6. Approaches

1. **Explicit reopen on the same message, keep unchanged montages (chosen).** One endpoint ordered by one seq; an
   accidental correction stays a `409`; a correction that moves one probe in one gap rebuilds only what it changes.
2. **A separate `POST /positions/reopen` call.** Rejected: a second endpoint for the same set, and its ordering with
   `PUT /positions` would need its own rule.
3. **Renumber everything on a reopen and supersede every activation.** Simpler matching, but every file of the
   session is rebuilt for a one-probe correction, and ids would repeat with new meanings across reopens.

## 7. Left to the builder

Table names beyond `request.PositionReopen`; how retirement is stored (a part table or a column); the matching code's
home; the exact messages.
