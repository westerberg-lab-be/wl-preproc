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
