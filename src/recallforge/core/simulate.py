"""Workload simulator: how many reviews a day does a given desired retention cost?

Each simulated card has a "true" memory that follows the FSRS-6 model with default parameters; a scheduler (FSRS
at some desired retention, or classic SM-2 as used by old Anki) decides when to review it. Recall at a review is a
coin flip with the true probability. Everything is vectorised with NumPy so a year of 20 new cards/day runs in
well under a second.

This answers "what does 0.95 retention cost me compared with 0.85?". It assumes memory behaves like the FSRS
model, so it shows trade-offs, not proof that one algorithm beats another on real people.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .fsrs import DEFAULT_PARAMETERS


@dataclass
class SimResult:
    retention_target: float
    scheduler: str
    days: int
    reviews_per_day: list[int]
    recall_rate: float          # share of reviews that were remembered
    memorized: float            # sum of recall probability over all cards at the end ("cards you know")
    total_reviews: int

    @property
    def mean_reviews(self) -> float:
        return float(np.mean(self.reviews_per_day)) if self.reviews_per_day else 0.0

    @property
    def efficiency(self) -> float:
        """Cards known at the end per 100 reviews done."""
        return 100 * self.memorized / max(1, self.total_reviews)


def _fsrs_vec(w):
    w = np.asarray(w, dtype=np.float64)
    decay = -w[20]
    factor = 0.9 ** (1 / decay) - 1

    def R(t, s):
        return (1 + factor * np.maximum(t, 0) / s) ** decay

    def init(r):
        s = w[r - 1]
        d = np.clip(w[4] - np.exp(w[5] * (r - 1)) + 1, 1, 10)
        return s, d

    def nxt(d, s, r_now, rating):
        recall = s * (1 + np.exp(w[8]) * (11 - d) * s ** -w[9] * (np.exp((1 - r_now) * w[10]) - 1)
                      * np.where(rating == 2, w[15], 1.0) * np.where(rating == 4, w[16], 1.0))
        forget = np.minimum(w[11] * d ** -w[12] * ((s + 1) ** w[13] - 1) * np.exp((1 - r_now) * w[14]),
                            s / np.exp(w[17] * w[18]))
        s2 = np.maximum(np.where(rating == 1, forget, recall), 0.001)
        target = w[4] - np.exp(w[5] * 3) + 1
        damped = d + (10 - d) * (-w[6] * (rating - 3)) / 9
        d2 = np.clip(w[7] * target + (1 - w[7]) * damped, 1, 10)
        return s2, d2

    def interval(s, retention):
        return np.clip(np.round(s / factor * (retention ** (1 / decay) - 1)), 1, 36500)

    return R, init, nxt, interval


def simulate(retention: float = 0.9, days: int = 365, new_per_day: int = 20, scheduler: str = "fsrs",
             seed: int = 0, parameters=DEFAULT_PARAMETERS) -> SimResult:
    rng = np.random.default_rng(seed)
    R, init, nxt, interval = _fsrs_vec(parameters)
    n = days * new_per_day
    s = np.zeros(n)
    d = np.zeros(n)
    last = np.zeros(n)
    due = np.full(n, np.inf)
    ease = np.full(n, 2.5)       # SM-2 state
    ivl = np.zeros(n)
    reps = np.zeros(n, dtype=int)
    per_day, recalled_total, reviews_total = [], 0, 0
    for day in range(days):
        # introduce today's new cards: first look is a "rating" with no prior memory
        new = np.arange(day * new_per_day, (day + 1) * new_per_day)
        first = rng.choice([1, 2, 3, 4], size=len(new), p=[0.25, 0.1, 0.55, 0.1])
        s[new], d[new] = init(first)
        last[new] = day
        if scheduler == "fsrs":
            due[new] = day + interval(s[new], retention)
        else:
            ivl[new] = 1
            due[new] = day + 1
        todo = np.flatnonzero(due <= day)
        if len(todo):
            p = R(day - last[todo], s[todo])
            ok = rng.random(len(todo)) < p
            rating = np.where(ok, rng.choice([2, 3, 4], size=len(todo), p=[0.15, 0.75, 0.10]), 1)
            s[todo], d[todo] = nxt(d[todo], s[todo], p, rating)
            last[todo] = day
            if scheduler == "fsrs":
                due[todo] = day + interval(s[todo], retention)
            else:  # SM-2: 1 day, 6 days, then interval x ease; a lapse resets to 1 day and lowers ease
                reps[todo] = np.where(ok, reps[todo] + 1, 0)
                ease[todo] = np.clip(ease[todo] + np.select([rating == 1, rating == 2, rating == 4],
                                                            [-0.2, -0.15, 0.15], 0.0), 1.3, None)
                ivl[todo] = np.where(~ok, 1, np.where(reps[todo] == 1, 1, np.where(reps[todo] == 2, 6,
                                                                                     np.round(ivl[todo] * ease[todo]))))
                due[todo] = day + ivl[todo]
            recalled_total += int(ok.sum())
            reviews_total += len(todo)
        per_day.append(int(len(todo)) + len(new))
    memorized = float(R(days - last, s).sum())
    return SimResult(retention, scheduler, days, per_day, recalled_total / max(1, reviews_total), memorized,
                     reviews_total + n)


def sweep(targets=(0.75, 0.8, 0.85, 0.9, 0.93, 0.95, 0.97), **kw) -> list[SimResult]:
    return [simulate(t, **kw) for t in targets]
