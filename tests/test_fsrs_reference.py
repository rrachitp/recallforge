"""Checks the from-scratch FSRS-6 against the reference implementation (pip install fsrs)."""
import random
from datetime import datetime, timedelta, timezone

import pytest

from recallforge.core.fsrs import FSRS, Memory, Rating, State

ref = pytest.importorskip("fsrs")


def compare_histories(n_cards: int, seed: int, retention: float = 0.9):
    rng = random.Random(seed)
    mine = FSRS(desired_retention=retention)
    theirs = ref.Scheduler(desired_retention=retention, enable_fuzzing=False)
    worst = 0.0
    reviews = 0
    for _ in range(n_cards):
        now = datetime(2026, 1, 1, 9, tzinfo=timezone.utc) + timedelta(minutes=rng.randint(0, 10_000))
        m, c = Memory(), ref.Card()
        for _ in range(rng.randint(1, 25)):
            r = rng.choices([1, 2, 3, 4], weights=[2, 2, 6, 1])[0]
            m, _R = mine.review(m, Rating(r), now)
            c, _log = theirs.review_card(c, ref.Rating(r), now)
            reviews += 1
            assert int(m.state) == int(c.state)
            assert m.step == c.step
            assert m.due == c.due
            worst = max(worst, abs(m.stability - c.stability) / c.stability, abs(m.difficulty - c.difficulty))
            # review on time, early or late (random), sometimes on the same day
            gap = (m.due - now) * rng.choice([0.3, 1.0, 1.0, 1.7, 3.0])
            now = now + max(gap, timedelta(minutes=1))
    return worst, reviews


def test_matches_reference_on_random_histories():
    worst, reviews = compare_histories(400, seed=1)
    assert reviews > 4000 and worst < 1e-9


def test_matches_reference_at_other_retention():
    worst, _ = compare_histories(100, seed=2, retention=0.8)
    assert worst < 1e-9


def test_retrievability_matches_reference():
    mine = FSRS()
    theirs = ref.Scheduler(enable_fuzzing=False)
    now = datetime(2026, 3, 1, tzinfo=timezone.utc)
    m, _ = mine.review(Memory(), Rating.GOOD, now)
    m, _ = mine.review(m, Rating.GOOD, now + timedelta(minutes=10))
    c = ref.Card()
    c, _ = theirs.review_card(c, ref.Rating.Good, now)
    c, _ = theirs.review_card(c, ref.Rating.Good, now + timedelta(minutes=10))
    for days in (0, 1, 3, 10, 40):
        t = now + timedelta(days=days, minutes=11)
        assert abs(mine.memory_retrievability(m, t) - theirs.get_card_retrievability(c, t)) < 1e-12
    assert m.state == State.REVIEW
