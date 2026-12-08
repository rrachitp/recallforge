"""FSRS-6 (Free Spaced Repetition Scheduler), implemented from scratch.

FSRS models each card's memory with two numbers:

* **stability** ``S`` - days until the chance of recall falls to 90%,
* **difficulty** ``D`` - 1 (easy) to 10 (hard), which slows how fast stability grows.

Recall probability after ``t`` days follows a power forgetting curve with trainable decay ``w20``::

    R(t, S) = (1 + F * t / S) ** -w20,   where F = 0.9 ** (-1 / w20) - 1   (so R(S, S) = 0.9)

After every review, S and D are updated from the rating (Again / Hard / Good / Easy) and the current R, and the
next interval is the time at which R drops to the user's desired retention. The 21 default parameters are the
published FSRS-6 defaults, trained on hundreds of millions of Anki reviews.

This module is checked against the reference Python implementation (``fsrs`` on PyPI) in
``tests/test_fsrs_reference.py``: same states, stabilities, difficulties and due dates on random review histories.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import IntEnum

DEFAULT_PARAMETERS: tuple[float, ...] = (
    0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796,
    1.4835, 0.0614, 0.2629, 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542,
)
STABILITY_MIN = 0.001
MIN_DIFFICULTY, MAX_DIFFICULTY = 1.0, 10.0


class Rating(IntEnum):
    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


class State(IntEnum):
    NEW = 0
    LEARNING = 1
    REVIEW = 2
    RELEARNING = 3


@dataclass(frozen=True)
class Memory:
    """Scheduling state of one card (immutable: every review returns a new one)."""

    state: State = State.NEW
    step: int | None = None
    stability: float | None = None
    difficulty: float | None = None
    due: datetime | None = None
    last_review: datetime | None = None
    reps: int = 0
    lapses: int = 0

    def to_dict(self) -> dict:
        return {"state": int(self.state), "step": self.step, "stability": self.stability, "difficulty": self.difficulty,
                "due": self.due.isoformat() if self.due else None,
                "last_review": self.last_review.isoformat() if self.last_review else None,
                "reps": self.reps, "lapses": self.lapses}

    @classmethod
    def from_dict(cls, d: dict) -> Memory:
        p = lambda v: datetime.fromisoformat(v) if v else None
        return cls(State(d.get("state", 0)), d.get("step"), d.get("stability"), d.get("difficulty"), p(d.get("due")),
                   p(d.get("last_review")), d.get("reps", 0), d.get("lapses", 0))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FSRS:
    def __init__(self, parameters=DEFAULT_PARAMETERS, desired_retention: float = 0.9,
                 learning_steps=(timedelta(minutes=1), timedelta(minutes=10)),
                 relearning_steps=(timedelta(minutes=10),), maximum_interval: int = 36500):
        if len(parameters) != 21:
            raise ValueError(f"FSRS-6 needs 21 parameters, got {len(parameters)}")
        if not 0.5 <= desired_retention < 1.0:
            raise ValueError("desired_retention must be in [0.5, 1)")
        self.w = tuple(float(x) for x in parameters)
        self.desired_retention = desired_retention
        self.learning_steps = tuple(learning_steps)
        self.relearning_steps = tuple(relearning_steps)
        self.maximum_interval = maximum_interval
        self.decay = -self.w[20]
        self.factor = 0.9 ** (1 / self.decay) - 1

    # ---------------------------------------------------------- the model
    def retrievability(self, elapsed_days: float, stability: float) -> float:
        return (1 + self.factor * max(0.0, elapsed_days) / stability) ** self.decay

    def memory_retrievability(self, m: Memory, now: datetime | None = None) -> float:
        if m.last_review is None or m.stability is None:
            return 0.0
        now = now or utcnow()
        return self.retrievability(max(0, (now - m.last_review).days), m.stability)

    def _clamp_s(self, s: float) -> float:
        return max(s, STABILITY_MIN)

    def _clamp_d(self, d: float) -> float:
        return min(max(d, MIN_DIFFICULTY), MAX_DIFFICULTY)

    def init_stability(self, r: Rating) -> float:
        return self._clamp_s(self.w[r - 1])

    def init_difficulty(self, r: Rating, clamp: bool = True) -> float:
        d = self.w[4] - math.exp(self.w[5] * (r - 1)) + 1
        return self._clamp_d(d) if clamp else d

    def next_difficulty(self, d: float, r: Rating) -> float:
        delta = -self.w[6] * (r - 3)
        damped = d + (10.0 - d) * delta / 9.0               # linear damping near the top
        target = self.init_difficulty(Rating.EASY, clamp=False)
        return self._clamp_d(self.w[7] * target + (1 - self.w[7]) * damped)  # mean reversion

    def short_term_stability(self, s: float, r: Rating) -> float:
        inc = math.exp(self.w[17] * (r - 3 + self.w[18])) * s ** -self.w[19]
        if r >= Rating.HARD:
            inc = max(inc, 1.0)
        return self._clamp_s(s * inc)

    def recall_stability(self, d: float, s: float, R: float, r: Rating) -> float:
        hard = self.w[15] if r == Rating.HARD else 1.0
        easy = self.w[16] if r == Rating.EASY else 1.0
        return s * (1 + math.exp(self.w[8]) * (11 - d) * s ** -self.w[9] * (math.exp((1 - R) * self.w[10]) - 1)
                    * hard * easy)

    def forget_stability(self, d: float, s: float, R: float) -> float:
        long_term = self.w[11] * d ** -self.w[12] * ((s + 1) ** self.w[13] - 1) * math.exp((1 - R) * self.w[14])
        short_term = s / math.exp(self.w[17] * self.w[18])
        return min(long_term, short_term)

    def next_stability(self, d: float, s: float, R: float, r: Rating) -> float:
        v = self.forget_stability(d, s, R) if r == Rating.AGAIN else self.recall_stability(d, s, R, r)
        return self._clamp_s(v)

    def interval_days(self, s: float) -> int:
        ivl = s / self.factor * (self.desired_retention ** (1 / self.decay) - 1)
        return min(max(round(ivl), 1), self.maximum_interval)

    # ---------------------------------------------------------- scheduling
    def review(self, m: Memory, rating: Rating, now: datetime | None = None) -> tuple[Memory, float]:
        """Apply a rating. Returns the new memory state and the retrievability just before the review."""
        rating = Rating(rating)
        now = now or utcnow()
        elapsed = (now - m.last_review).days if m.last_review else None
        R_before = self.retrievability(elapsed, m.stability) if (elapsed is not None and m.stability) else 0.0
        state = State.LEARNING if m.state == State.NEW else m.state
        step = 0 if m.state == State.NEW else m.step
        s, d = m.stability, m.difficulty

        # 1. memory update
        if s is None or d is None:
            s, d = self.init_stability(rating), self.init_difficulty(rating)
        elif elapsed is not None and elapsed < 1:
            s, d = self.short_term_stability(s, rating), self.next_difficulty(d, rating)
        else:
            s, d = self.next_stability(d, s, R_before, rating), self.next_difficulty(d, rating)

        # 2. next interval / state machine
        lapses = m.lapses
        if state == State.REVIEW:
            if rating == Rating.AGAIN and self.relearning_steps:
                state, step, wait = State.RELEARNING, 0, self.relearning_steps[0]
                lapses += 1
            else:
                if rating == Rating.AGAIN:
                    lapses += 1
                wait = timedelta(days=self.interval_days(s))
        else:  # learning or relearning: walk the steps
            steps = self.learning_steps if state == State.LEARNING else self.relearning_steps
            if not steps or (step is not None and step >= len(steps) and rating >= Rating.HARD):
                state, step, wait = State.REVIEW, None, timedelta(days=self.interval_days(s))
            elif rating == Rating.AGAIN:
                step, wait = 0, steps[0]
            elif rating == Rating.HARD:
                if step == 0 and len(steps) == 1:
                    wait = steps[0] * 1.5
                elif step == 0:
                    wait = (steps[0] + steps[1]) / 2.0
                else:
                    wait = steps[step]
            elif rating == Rating.GOOD and step + 1 < len(steps):
                step, wait = step + 1, steps[step + 1]
            else:  # Good on the last step, or Easy
                state, step, wait = State.REVIEW, None, timedelta(days=self.interval_days(s))
        new = Memory(state, step, s, d, now + wait, now, m.reps + 1, lapses)
        return new, R_before

    def preview(self, m: Memory, now: datetime | None = None) -> dict[Rating, timedelta]:
        """Time until the next review for each possible rating (shown on the answer buttons)."""
        now = now or utcnow()
        return {r: self.review(m, r, now)[0].due - now for r in Rating}


def fmt_interval(td: timedelta) -> str:
    secs = td.total_seconds()
    if secs < 3600:
        return f"{max(1, round(secs / 60))}m"
    if secs < 86400:
        return f"{round(secs / 3600)}h"
    days = secs / 86400
    if days < 30:
        return f"{round(days)}d"
    if days < 365:
        return f"{days / 30:.1f}mo".replace(".0mo", "mo")
    return f"{days / 365:.1f}y".replace(".0y", "y")


def with_due(m: Memory, due: datetime) -> Memory:
    return replace(m, due=due)
