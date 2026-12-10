# What this repository paid to learn

Lessons other lab sessions would otherwise pay for again. Each names what it cost and how it was found.

## `ps` cuts command lines to `$COLUMNS` on Linux

`ps -o command= -p PID` on Linux (procps) cuts its line to `$COLUMNS` whenever that variable is set, terminal or not.
GitHub Actions sets it. macOS `ps` ignores it, so a suite green on macOS can fail only on CI.

- **Cost:** a red `main` after `f1f5a62` (CI run 48017936435, 2026-12-08). The same cut would have stopped
  `behaviour/run.py::kill_left` from finding a crashed daemon's `wlxe` on serv, whose name sits deep in a long
  environment path.
- **Rule:** read command lines with `ps -ww`.
- **Proving such a fix:** macOS cannot show the failure. Install the package in `python:3.11-slim` (with `procps` and
  `build-essential`), set `COLUMNS=40`, and call the real function from `main`'s copy and from the fix's. Fixed in
  `5e4ec99`.

## Floats through trigonometry differ on Linux

Numbers computed through `sin`, `cos`, `atan2` or `hypot` on macOS can differ in their last digits on CI's Linux
runners; this failed `main` three times (2026-10-20, 2026-11-06, 2026-11-07). Compare such numbers to a tolerance,
never exactly or as text, and rebuild fixtures field by field.

## A wl-xcon subject name may not fit the subject table

element-animal's `subject` is `varchar(8)`. wl-xcon names a session's animal by its folder (`config.json` `subject`),
and `wlx demo` wrote `REFERENCE`, nine characters: such a session cannot be landed at all.

- **Cost:** the planned `popout-standard` frozen case was dropped (2026-12-08); wl-xcon made a `testmonk` reference in
  its place and filed a fix for `wlx demo`.
- **Rule:** before building a fixture from another repository's session, check its subject fits eight characters.

## A session dated in the future cannot be written as NWB

nwbinspector's `check_session_start_time_future_date` is CRITICAL, so the builder refuses (`invalid`) a session that
starts after today. wl-xcon's fuzzed sessions carry 2027 dates.

- **Cost:** a failed freeze of the frozen files (2026-12-08).
- **Rule:** a fixture's session day is in the past; a grafted session's day is ours to choose, since nothing reads the
  record's own.

## The guardrail scan flags `importlib`

`tests/test_cli_guardrails.py::test_nothing_in_wl_xpreproc_opens_an_outbound_connection` scans all source and flags
`importlib`, so a dispatch table of module names fails it.

- **Cost:** the reader's Tasks 4 and 5 went unrecorded until a later task's run showed the failure (2026-12-08).
- **Rule:** dispatch by a plain lazy `import` inside a function, and run both guardrail files with every task.

## `git add` skips an ignored file without a word, and local tests still read it

`.gitignore`'s `*.nwb` kept every frozen NWB file out of the commit that published them. `git add <folder>`
added the JSON beside them and said nothing about the rest. Every local run read the files from the working tree,
so the branch's suite, its review and its merge all passed. CI's fresh checkout had none of them.

- **Cost:** a red `main` after `f2cec1a` (CI run 48154852358, 2026-12-08), all 27 frozen-file tests failing on both
  interpreters.
- **Rule:** fixtures meant to ship get a test that they are in `git ls-files`
  (`tests/nwb/test_frozen_files.py::test_every_frozen_file_is_committed`). Before pushing new fixtures, run
  `git status --short --ignored <folder>`.

## A file name another repository writes comes from its code, not a message

The plan pinned wl-xcon's online calibration map as `gaze_calibration.yaml`, taken from a peer session's message.
wl-xcon's writer (`wl_xcon/gaze.py`) and its contract test both use `eye_calibration.yaml`, and the message's name
came from a class name. With that pin, every real session's online map would have been silently ignored.

- **Cost:** a Critical in the final review of `fix/calibration-valid-frames` (2026-12-08), caught before merge.
- **Rule:** before pinning a name, path or code another repository writes, read the line in its code that writes
  it, and the test that holds it, and cite both in the constant's comment.

## A scaling ratio timed with the collector on can cross its bound

`tests/scaling/_bounds.py` bounds the time ratio of `n` against `4n` at 6, where linear reads about 4. The
conjunction's timing at `n` is 1.6 ms. On CI's 3.13 it read 6.02 once, from a merge that changed only tests, while
it reads 4.05-4.12 locally: the `4n` run allocates four times the objects, which can draw a collection into its
timing.

- **Cost:** a red `main` after `7dc04bd` (CI run 48648506378, 2026-12-11), and a rerun.
- **Rule:** time an algorithm the way `timeit` does, with the cyclic collector off, and restore it after. Memory has
  its own bound (`peak_ratio`), so this hides nothing a scaling test is for.
