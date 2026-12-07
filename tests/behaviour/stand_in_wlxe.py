"""A stand-in for `wlxe run` (wl-xeval's CLI), for the behaviour job's tests.

It parses `wlxe run`'s options and does what `<xtasks>/stand_in_mode` says:
ok, no_declaration, exit3, exit1, hang, fork_and_hang, fork_and_exit, oversize, bad_png. The
file's subject, identifier and tasks come from `<xtasks>/stand_in_identity.json`
(the real `wlxe` reads them from the NWB file). It records its argv in
`<reports>/argv.json` and writes the report tree as wl-xeval lays it out
(`wl_xeval/report.py` at wl-xeval `ea73276`):

    <reports>/<subject>/<identifier>/manifest.json
    <reports>/<subject>/<identifier>/<task>/report.json
    <reports>/<subject>/<identifier>/<task>/behavior_summary/numbers.json
    <reports>/<subject>/<identifier>/<task>/behavior_summary/rate.png
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command")
    for name in ("--nwb", "--xtasks", "--reports", "--library", "--commit", "--xtasks-commit", "--task", "--runs",
                 "--past-from"):
        parser.add_argument(name)
    args = parser.parse_args()
    xtasks, reports = Path(args.xtasks), Path(args.reports)
    mode = (xtasks / "stand_in_mode").read_text().strip()
    identity = json.loads((xtasks / "stand_in_identity.json").read_text())
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "argv.json").write_text(json.dumps(sys.argv[1:]))
    (reports / "where.json").write_text(json.dumps({"cwd": os.getcwd(), "home": os.environ.get("HOME")}))

    if mode == "exit3":
        print("wl-preproc publishes no NWB reader yet", file=sys.stderr)
        return 3
    if mode == "exit1":
        sys.stderr.write("x" * 100_000 + "THE-LAST-LINE\n")
        return 1
    if mode == "hang":
        time.sleep(600)
        return 0
    if mode == "fork_and_hang":
        child = subprocess.Popen(["sleep", "600"])
        (reports / "child.pid").write_text(str(child.pid))
        time.sleep(600)
        return 0

    if mode == "fork_and_exit":
        # A child left behind, holding none of wlxe's pipes.
        child = subprocess.Popen(["sleep", "600"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (reports / "child.pid").write_text(str(child.pid))

    folder = reports / identity["subject"] / identity["identifier"]
    folder.mkdir(parents=True, exist_ok=True)
    tasks = [args.task] if args.task else identity["tasks"]
    rows = []
    for task in tasks:
        if task not in identity["tasks"]:
            continue
        if mode == "no_declaration":
            rows.append({"task": task, "status": "no_declaration", "reason": f"wl-xtasks declares no analysis for {task}",
                         "lines": ["no analysis.toml"], "run_at": "2027-01-05T12:00:00"})
            continue
        block = folder / task / "behavior_summary"
        block.mkdir(parents=True, exist_ok=True)
        (folder / task / "report.json").write_text(json.dumps({"task": task, "at": time.time_ns()}))
        numbers = b"x" * 2000 if mode == "oversize" else json.dumps({"n": time.time_ns()}).encode()
        (block / "numbers.json").write_bytes(numbers)
        (block / "rate.png").write_bytes(b"not a png" if mode == "bad_png" else PNG)
        rows.append({"task": task, "status": "analyzed", "report": f"{task}/report.json", "reason": "",
                     "run_at": "2027-01-05T12:00:00"})
    (folder / "manifest.json").write_text(json.dumps({"identifier": identity["identifier"],
                                                      "subject": identity["subject"], "tasks": rows,
                                                      "side": bool(args.past_from), "pid": os.getpid()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
