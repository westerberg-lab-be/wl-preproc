"""wl-xcon's animal ID rule, which its `config.json` and `trials.jsonl`
subjects are compared by (the user's ruling of 2026-12-08: compare
lowercased until wl-xcon's XC-356 puts the ID in the manifest)."""

from __future__ import annotations


def test_an_animal_id_lowercases_a_to_z_only():
    """wl-xcon's `animals.animal_id` (681cf1be): "the name with A to Z
    lowercased, every other character as it is"."""
    from wl_xpreproc.contracts.animals import animal_id

    assert animal_id("Ziggy") == "ziggy"
    assert animal_id("A") == "a"
    assert animal_id("ÄB") == "Äb"


def test_a_folder_spelling_is_the_same_animal_as_its_id():
    from wl_xpreproc.contracts.animals import same_animal

    assert same_animal("Ziggy", "ziggy")
    assert same_animal("ziggy", "ziggy")
    assert same_animal("A", "A")
    assert not same_animal("Ziggy", "zigg")
    assert not same_animal("ÄB", "äb")
