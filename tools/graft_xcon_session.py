"""Graft a wl-xcon session folder into a synthetic sync-box session
(`wl_xpreproc/synth/graft.py`; design spec
`docs/superpowers/specs/2026-12-08-nwb-reader-design.md` section 7).

    python tools/graft_xcon_session.py XCON_DIR OUT_ROOT [--seed N]

XCON_DIR is the session's `xcon/` folder as wl-xcon wrote it. The session is
written under OUT_ROOT, named as `GRAFT_RECIPE` names it; its path is printed."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from wl_xpreproc.synth.graft import GRAFT_RECIPE, graft, subject_of
from wl_xpreproc.synth.recipe import SessionRecipe


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("xcon_dir", type=Path, help="the session's xcon/ folder, as wl-xcon wrote it")
    parser.add_argument("out_root", type=Path, help="where the grafted session is written")
    parser.add_argument("--seed", type=int, default=GRAFT_RECIPE.seed, help="the synthetic recording's seed")
    args = parser.parse_args(argv)
    if not (args.xcon_dir / "words.jsonl").is_file():
        parser.error(f"{args.xcon_dir} holds no words.jsonl: give the session's xcon/ folder")
    # The record's own animal: a graft never lands under another.
    subject = subject_of(args.xcon_dir) or GRAFT_RECIPE.subject
    recipe = SessionRecipe.model_validate({**GRAFT_RECIPE.model_dump(), "seed": args.seed, "subject": subject})
    args.out_root.mkdir(parents=True, exist_ok=True)
    graft(args.xcon_dir, args.out_root, recipe)
    print(args.out_root / recipe.session_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
