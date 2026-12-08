from datetime import datetime, timedelta, timezone

import pytest

from recallforge.core.fsrs import FSRS, Memory, Rating, State, fmt_interval

T0 = datetime(2026, 5, 1, 8, tzinfo=timezone.utc)


def graduate(f: FSRS, rating=Rating.GOOD):
    m, _ = f.review(Memory(), Rating.GOOD, T0)
    m, _ = f.review(m, rating, T0 + timedelta(minutes=10))
    return m


def test_learning_steps_then_review():
    f = FSRS()
    m, r = f.review(Memory(), Rating.GOOD, T0)
    assert m.state == State.LEARNING and m.step == 1 and m.due - T0 == timedelta(minutes=10) and r == 0
    m2 = graduate(f)
    assert m2.state == State.REVIEW and m2.step is None and (m2.due - T0).days >= 1
    easy, _ = f.review(Memory(), Rating.EASY, T0)
    assert easy.state == State.REVIEW


def test_lapse_goes_to_relearning_and_counts():
    f = FSRS()
    m = graduate(f)
    later = m.due + timedelta(days=1)
    m2, r = f.review(m, Rating.AGAIN, later)
    assert m2.state == State.RELEARNING and m2.lapses == 1 and m2.stability < m.stability and 0 < r < 0.9


def test_intervals_grow_and_ratings_are_ordered():
    f = FSRS()
    m = graduate(f)
    prev = 0
    now = T0
    for _ in range(5):
        now = m.due
        iv = f.preview(m, now)
        assert iv[Rating.AGAIN] < iv[Rating.HARD] <= iv[Rating.GOOD] <= iv[Rating.EASY]
        m, _ = f.review(m, Rating.GOOD, now)
        days = (m.due - now).days
        assert days > prev
        prev = days


def test_higher_retention_means_shorter_intervals():
    lo, hi = FSRS(desired_retention=0.8), FSRS(desired_retention=0.95)
    assert hi.interval_days(20.0) < 20 < lo.interval_days(20.0)
    assert FSRS().interval_days(20.0) == 20  # by definition R(S) = 0.9


def test_retrievability_curve():
    f = FSRS()
    assert f.retrievability(0, 5) == 1.0
    assert abs(f.retrievability(5, 5) - 0.9) < 1e-12
    assert f.retrievability(50, 5) < f.retrievability(10, 5)


def test_validation_and_serialisation():
    with pytest.raises(ValueError):
        FSRS(parameters=(1.0,) * 5)
    with pytest.raises(ValueError):
        FSRS(desired_retention=1.0)
    m = graduate(FSRS())
    assert Memory.from_dict(m.to_dict()) == m


def test_fmt_interval():
    assert fmt_interval(timedelta(minutes=1)) == "1m"
    assert fmt_interval(timedelta(hours=5)) == "5h"
    assert fmt_interval(timedelta(days=3)) == "3d"
    assert fmt_interval(timedelta(days=90)) == "3mo"
    assert fmt_interval(timedelta(days=730)) == "2y"
