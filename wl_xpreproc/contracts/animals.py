"""wl-xcon's animal ID rule, and the comparison its records are read by.

wl-xcon's `config.json` and `trials.jsonl` name the animal by its folder
(`Ziggy`); the ID that leaves the rig is that name with A to Z lowercased
(`ziggy`), by the PI's rule of 2026-11-21 (wl-xcon's `animals.animal_id`,
681cf1be). Until wl-xcon's XC-356 puts the ID in the session manifest, a
record is this animal's when its name lowercases, by that rule, to the same
ID as the session's subject (the user's ruling, 2026-12-08). Both sides are
lowercased: a real subject is already an ID, and a test record named `A`
stays the animal `A` it was frozen under.
"""

from __future__ import annotations

import string

_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def animal_id(name: str) -> str:
    """`name` with A to Z lowercased and every other character as it is."""
    return name.translate(_LOWER)


def same_animal(recorded: str, subject: str) -> bool:
    """Whether a wl-xcon record naming `recorded` is the animal `subject`."""
    return animal_id(recorded) == animal_id(subject)
