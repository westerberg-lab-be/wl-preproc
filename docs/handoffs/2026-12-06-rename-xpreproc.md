# The rename: wl-preproc is wl-xpreproc

The requester decided on 2026-12-06 to rename this package, so it reads as part of the wlx pipeline with wl-xcon,
wl-xtasks, wl-xviz and wl-xeval. The scope is everything, and the rename was coordinated with wl-orchestrator.

| Was | Is |
|---|---|
| repository `westerberg-lab-be/wl-preproc` | `westerberg-lab-be/wl-xpreproc` (`gh repo rename`, after this merge; GitHub redirects the old URL) |
| distribution `wl-preproc`, `wl.yaml` slug | `wl-xpreproc` (wl-orchestrator's registry keeps `wl-preproc` as an alias) |
| import package `wl_preproc` | `wl_xpreproc` |
| command `wlpp` | `wlxpp` |
| DataJoint prefix `wlpp_` | `wlxpp_` |
| environment `WLPP_*` (the responder token, the probe and reference settings) | `WLXPP_*` |
| `/etc/wlpp/` | `/etc/wlxpp/` |
| on-disk `.wlpp-archive-share`, `.wlpp-archive-complete` | `.wlxpp-archive-share`, `.wlxpp-archive-complete` |

## What keeps the old name

- **Dated specs, plans and handoffs** (`docs/superpowers/`, `docs/handoffs/`) are history, as in the September renames.
- **The published saccade fixtures** (`docs/fixtures/saccade/v*.json`): wl-xcon holds copies, and their text is fixed.
- **Names inside other repositories**, such as `pending-wl-preproc-amendments.md`, wl.works'
  `lab-host-protocol-wl-preproc.md` and wl-xcon's `tests/fixtures/wl-preproc/`, which their owners rename or not.
- **The local cache folders** (`~/.cache/wl-preproc-*`), which are not part of the repository.

## The alias

`wl_preproc` is a package of one file. It warns once with a DeprecationWarning, and resolves every `wl_preproc.X` to the
module object `wl_xpreproc.X` itself, never a second copy, which would declare every DataJoint table twice
(`tests/test_rename_shim.py`). It is kept for one release: until every repository known to import it (wl-xcon, with 53
imports in its tests and tools; wl-phantom, with 18; wl-xeval) has switched, and each is told before it goes. The
command, the prefix and the environment have no alias: nobody outside this repository uses them.

## Deploy

Nothing is deployed with real data, and the database is rebuilt, never migrated. On a host that ran the old name:
- reinstall the package (`pip install -e .`), so `wlxpp` exists;
- rename the environment variables, and move `/etc/wlpp/responder.env` to `/etc/wlxpp/responder.env`;
- mark the archive share again with `.wlxpp-archive-share`;
- the old `wlpp_` schemas are left behind, never read.

## After the merge (wl-orchestrator's sequence)

1. `gh repo rename wl-xpreproc`.
2. `git remote set-url origin https://github.com/westerberg-lab-be/wl-xpreproc.git`.
3. Move `~/GitHub/wl-preproc` to `~/GitHub/wl-xpreproc` and run `git worktree repair` with every worktree's path,
   while no session is mid-task; reinstall both virtual environments.
4. Send wl-orchestrator the merge commit for its registry.

## Told to

wl-orchestrator, wl-xcon (which merges its own switch right after this), wl.works, wl-sync and wl-xeval. wl-phantom has
no session; the requester tells it.
