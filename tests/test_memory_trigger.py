from unittest.mock import patch

import pytest
from hypothesis import given, strategies as st


def _pinned():
    return patch.multiple("config", MEMORY_TRIGGER_EXCHANGES=15, MEMORY_TRIGGER_SECONDS=1200)


@given(count=st.integers(0, 40), elapsed=st.integers(0, 5000))
def test_the_trigger_rule_at_a_given_time(count, elapsed):
    from core.conversation import should_trigger_memory
    with _pinned():
        assert should_trigger_memory(count, 1000.0, now=1000.0 + elapsed) == (count >= 15 or elapsed >= 1200)


@pytest.mark.parametrize("stamps, closed, tail", [
    ([i * 60 for i in range(16)], [list(range(15))], [15]),
    ([0, 60, 120, 1260], [[0, 1, 2, 3]], []),
    ([0, 1200], [[0, 1]], []),
    ([0, 60], [], [0, 1]),
])
def test_batches_close_as_production_does(stamps, closed, tail):
    from tools.probe_memory import batches
    with _pinned():
        assert batches([float(stamp) for stamp in stamps]) == (closed, tail)


@given(gaps=st.lists(st.integers(0, 3000), min_size=1, max_size=60))
def test_batches_cover_every_turn_once_and_close_at_the_first_turn_that_meets_the_rule(gaps):
    from tools.probe_memory import batches
    stamps = [float(sum(gaps[:i + 1])) for i in range(len(gaps))]
    with _pinned():
        closed, tail = batches(stamps)
    assert [i for part in (*closed, tail) for i in part] == list(range(len(stamps)))
    previous = stamps[0]
    for part in (*closed, tail):
        meets = [k + 1 >= 15 or stamps[i] - previous >= 1200 for k, i in enumerate(part)]
        assert not any(meets[:-1])
        if part is not tail:
            assert meets[-1]
            previous = stamps[part[-1]]
        elif part:
            assert not meets[-1]
