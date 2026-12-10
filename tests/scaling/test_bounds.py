"""The scaling timer itself (`tests/scaling/_bounds.py`)."""

from __future__ import annotations

import gc


def test_the_timer_times_with_the_collector_off_and_restores_it():
    """As `timeit` does: a collection landing in the `4n` run's timing is not
    the algorithm. A 1.6 ms timing read 6.02 against the bound of 6 once on
    CI's 3.13 (run 48648506378) where it reads 4.05-4.12 locally."""
    from tests.scaling._bounds import time_ratio

    seen = []
    assert gc.isenabled()
    time_ratio(lambda n: seen.append(gc.isenabled()), 10)
    assert seen and not any(seen[1:])
    assert gc.isenabled()

    gc.disable()
    try:
        time_ratio(lambda n: None, 10)
        assert not gc.isenabled()
    finally:
        gc.enable()
