"""The graft (design spec `2026-12-08-nwb-reader-design.md` section 7): a
wl-xcon session folder played onto a synthetic sync-box recording, its record
copied in unchanged."""

from __future__ import annotations

import filecmp
import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "xcon"


def _xcon(tmp_path, rows):
    folder = tmp_path / "xcon"
    folder.mkdir()
    (folder / "words.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return folder


def test_words_keep_their_order_and_spread_a_burst(tmp_path):
    from wl_xpreproc.synth.graft import STROBE_SPACING_S, words_of

    ats = [100.0, 100.5, 100.5, 100.5, 101.0, 100.9]
    folder = _xcon(tmp_path, [{"at": at, "n": n, "process": 0, "word": 7 + n} for n, at in enumerate(ats)])
    words = words_of(folder)

    assert [word for _time, word in words] == [7, 8, 9, 10, 11, 12]
    assert [time for time, _word in words] == pytest.approx(
        [0.0, 0.5, 0.5 + STROBE_SPACING_S, 0.5 + 2 * STROBE_SPACING_S, 1.0, 1.0 + STROBE_SPACING_S])


def test_the_strobes_never_touch():
    from wl_xpreproc.synth import rhs
    from wl_xpreproc.synth.graft import STROBE_SPACING_S

    assert STROBE_SPACING_S == 2 * rhs.STROBE_WIDTH_S


def test_close_words_are_spread_too(tmp_path):
    from wl_xpreproc.synth.graft import STROBE_SPACING_S, words_of

    folder = _xcon(tmp_path, [{"at": 5.0, "n": 0, "process": 0, "word": 1},
                              {"at": 5.0 + STROBE_SPACING_S / 10, "n": 1, "process": 0, "word": 2}])

    assert [time for time, _word in words_of(folder)] == pytest.approx([0.0, STROBE_SPACING_S])


def _as(subject):
    from wl_xpreproc.synth.graft import GRAFT_RECIPE
    from wl_xpreproc.synth.recipe import SessionRecipe

    return SessionRecipe.model_validate({**GRAFT_RECIPE.model_dump(), "subject": subject})


def test_a_record_names_its_subject():
    from wl_xpreproc.synth.graft import subject_of

    assert subject_of(FIXTURES / "reference" / "xcon") == "testmonk"
    assert subject_of(FIXTURES / "fuzz-mqar0dl2" / "xcon") == "A"


def test_a_graft_under_another_animal_is_refused(tmp_path):
    from wl_xpreproc.synth.graft import graft

    with pytest.raises(ValueError, match="testmonk"):
        graft(FIXTURES / "reference" / "xcon", tmp_path, _as("pico"))
    assert not list(tmp_path.iterdir())


def test_a_graft_under_the_records_id_is_its_own_animal(tmp_path):
    """A record naming its folder spelling lands under its ID."""
    from wl_xpreproc.synth.graft import graft

    graft(FIXTURES / "fuzz-mqar0dl2" / "xcon", tmp_path, _as("a"))
    assert list(tmp_path.iterdir())


@pytest.fixture(scope="module")
def grafted(tmp_path_factory):
    from wl_xpreproc.synth.graft import graft

    root, recipe = tmp_path_factory.mktemp("graft"), _as("testmonk")
    truth = graft(FIXTURES / "reference" / "xcon", root, recipe)
    return root / recipe.session_id, truth


def test_the_record_is_copied_unchanged(grafted):
    session, _truth = grafted
    source = FIXTURES / "reference" / "xcon"
    names = sorted(p.name for p in source.iterdir())

    assert sorted(p.name for p in (session / "xcon").iterdir()) == names
    match, mismatch, errors = filecmp.cmpfiles(source, session / "xcon", names, shallow=False)
    assert (sorted(match), mismatch, errors) == (names, [], [])


def test_the_synthetic_task_file_is_gone(grafted):
    session, _truth = grafted

    assert not (session / "syncbox" / "task.json").exists()


def test_every_word_is_on_the_sync_box(grafted):
    from wl_sync.log import CodeWord, read_log

    from wl_xpreproc.synth.graft import words_of
    from wl_xpreproc.synth.syncbox import SYNCBOX_PRE_ROLL_S

    session, truth = grafted
    words = words_of(FIXTURES / "reference" / "xcon")
    logged = [record for path in sorted((session / "syncbox").glob("seg-*.log"))
              for record in read_log(path)[1] if isinstance(record, CodeWord)]

    assert truth.code_words == tuple(words)
    assert [record.word for record in logged] == [word for _time, word in words]
    assert [record.tick_us / 1e6 - SYNCBOX_PRE_ROLL_S for record in logged] == pytest.approx(
        [time for time, _word in words], abs=1e-6)


def test_the_session_runs_past_the_last_word(grafted):
    session, truth = grafted
    from wl_xpreproc.synth.graft import words_of

    last = words_of(FIXTURES / "reference" / "xcon")[-1][0]

    assert max(time for _value, time in truth.barcodes) >= last
    assert truth.trials[-1].end_s >= last + 2.0


def test_the_tool_grafts_a_folder(tmp_path):
    import subprocess
    import sys

    from wl_xpreproc.synth.graft import GRAFT_RECIPE

    tool = Path(__file__).resolve().parents[2] / "tools" / "graft_xcon_session.py"
    out = subprocess.run([sys.executable, str(tool), str(FIXTURES / "fuzz-mqar0dl2" / "xcon"), str(tmp_path), "--seed", "7"],
                         capture_output=True, text=True)

    assert out.returncode == 0, out.stderr
    session = tmp_path / GRAFT_RECIPE.session_id
    assert (session / "xcon" / "words.jsonl").read_bytes() == (FIXTURES / "fuzz-mqar0dl2" / "xcon" / "words.jsonl").read_bytes()
    assert str(session) in out.stdout
