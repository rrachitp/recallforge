"""RecallForge engine: study queue, answering with undo, statistics and card generation."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from ..config import Settings, app_home
from .fsrs import FSRS, Memory, Rating, State, utcnow
from .generate import Draft, generate
from .ingest import Section, from_text, load
from .llm import make_client
from .store import Card, Store


def parse_steps(text: str) -> tuple[timedelta, ...]:
    """'1m 10m 1h' -> (1 min, 10 min, 1 h)."""
    out = []
    for tok in text.replace(",", " ").split():
        m = re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", tok.strip().lower())
        if not m:
            raise ValueError(f"Bad step: {tok!r} (use e.g. 1m 10m 1h)")
        v, unit = float(m.group(1)), m.group(2) or "m"
        units = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}
        out.append(timedelta(**{units[unit]: v}))
    return tuple(out)


@dataclass
class Answered:
    card_id: int
    before: Memory
    review_id: int


class Engine:
    def __init__(self, settings: Settings | None = None, home: Path | str | None = None):
        self.home = Path(home) if home else app_home()
        self.home.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.home / "settings.json"
        self.settings = settings or Settings.load(self.settings_path)
        self.store = Store(self.home / "recallforge.db")
        self.undo_stack: list[Answered] = []
        self.rebuild_scheduler()

    def rebuild_scheduler(self) -> None:
        s = self.settings
        self.fsrs = FSRS(desired_retention=s.desired_retention, learning_steps=parse_steps(s.learning_steps),
                         relearning_steps=parse_steps(s.relearning_steps), maximum_interval=s.maximum_interval)

    def save_settings(self) -> None:
        self.settings.save(self.settings_path)
        self.rebuild_scheduler()

    # ---------------------------------------------------------- days
    def day_start(self, now: datetime | None = None) -> datetime:
        """Start of the current study day in local time (default 4 am, like Anki), as UTC."""
        now = (now or utcnow()).astimezone()
        start = now.replace(hour=self.settings.day_starts_hour, minute=0, second=0, microsecond=0)
        if now < start:
            start -= timedelta(days=1)
        return start.astimezone(timezone.utc)

    def new_done_today(self, now: datetime | None = None) -> int:
        rows = self.store.db.execute("SELECT COUNT(*) FROM reviews WHERE state_before = 0 AND ts >= ?",
                                     (self.day_start(now).isoformat(),)).fetchone()
        return rows[0]

    # ---------------------------------------------------------- queue
    def next_card(self, deck_id: int | None = None, now: datetime | None = None) -> Card | None:
        """Due learning cards first (they have minute-level steps), then due reviews, then new cards."""
        now = now or utcnow()
        due = self.store.due_cards(now, deck_id, limit=50)
        learning = [c for c in due if c.memory.state in (State.LEARNING, State.RELEARNING)]
        if learning:
            return learning[0]
        reviews_today = self.store.db.execute("SELECT COUNT(*) FROM reviews WHERE state_before = 2 AND ts >= ?",
                                              (self.day_start(now).isoformat(),)).fetchone()[0]
        if due and reviews_today < self.settings.reviews_per_day:
            return due[0]
        if self.new_done_today(now) < self.settings.new_per_day:
            new = self.store.new_cards(deck_id, 1)
            if new:
                return new[0]
        # nothing else: show learning cards that become due within the next 20 minutes (like Anki's learn-ahead)
        soon = self.store.due_cards(now + timedelta(minutes=20), deck_id, limit=5)
        soon = [c for c in soon if c.memory.state in (State.LEARNING, State.RELEARNING)]
        return soon[0] if soon else None

    def queue_counts(self, deck_id: int | None = None, now: datetime | None = None) -> dict[str, int]:
        now = now or utcnow()
        due = self.store.due_cards(now, deck_id, limit=100_000)
        learn = sum(c.memory.state in (State.LEARNING, State.RELEARNING) for c in due)
        new_left = max(0, self.settings.new_per_day - self.new_done_today(now))
        new_avail = min(new_left, self.store.counts(deck_id)["new"])
        return {"new": new_avail, "learning": learn, "review": len(due) - learn}

    def intervals(self, card: Card, now: datetime | None = None) -> dict[Rating, timedelta]:
        return self.fsrs.preview(card.memory, now)

    def answer(self, card: Card, rating: Rating, now: datetime | None = None, duration_ms: int | None = None) -> Memory:
        now = now or utcnow()
        before = card.memory
        elapsed = (now - before.last_review).days if before.last_review else None
        new, r_before = self.fsrs.review(before, Rating(rating), now)
        self.store.save_memory(card.id, new)
        rid = self.store.log_review(card.id, now, int(rating), before.state, elapsed, r_before, new, duration_ms)
        self.store.commit()
        self.undo_stack.append(Answered(card.id, before, rid))
        del self.undo_stack[:-50]
        return new

    def undo(self) -> int | None:
        if not self.undo_stack:
            return None
        a = self.undo_stack.pop()
        self.store.save_memory(a.card_id, a.before)
        self.store.delete_review(a.review_id)
        return a.card_id

    def reset_card(self, card_id: int) -> None:
        self.store.save_memory(card_id, Memory())
        self.store.commit()

    # ---------------------------------------------------------- statistics
    def reviews_per_day(self, days: int = 30, now: datetime | None = None) -> list[tuple[str, int]]:
        now = (now or utcnow()).astimezone()
        start = (now - timedelta(days=days - 1)).date()
        counts = Counter(datetime.fromisoformat(r["ts"]).astimezone().date() for r in
                         self.store.reviews(datetime.combine(start, datetime.min.time()).astimezone()))
        return [((start + timedelta(days=i)).strftime("%d/%m"), counts.get(start + timedelta(days=i), 0))
                for i in range(days)]

    def forecast(self, days: int = 30, deck_id: int | None = None, now: datetime | None = None) -> list[int]:
        """Cards becoming due on each of the next ``days`` days (overdue ones count for today)."""
        now = (now or utcnow()).astimezone()
        today = now.date()
        out = [0] * days
        for c in self.store.cards(deck_id):
            if c.suspended or c.memory.state == State.NEW or not c.memory.due:
                continue
            k = (c.memory.due.astimezone().date() - today).days
            if k < days:
                out[max(0, k)] += 1
        return out

    def streak(self, now: datetime | None = None) -> int:
        now = (now or utcnow()).astimezone()
        days = {datetime.fromisoformat(r["ts"]).astimezone().date() for r in self.store.reviews(now - timedelta(days=400))}
        n, d = 0, now.date()
        if d not in days:
            d -= timedelta(days=1)
        while d in days:
            n += 1
            d -= timedelta(days=1)
        return n

    def calibration(self, bins: int = 10) -> dict:
        """How well predicted recall matched reality on your own reviews (long-term reviews only).

        Returns per-bin (mean predicted R, actual recall rate, count), log loss and RMSE over bins
        (the metric used by the open-spaced-repetition benchmark)."""
        rows = [r for r in self.store.reviews() if r["state_before"] == State.REVIEW and r["elapsed_days"] is not None
                and r["elapsed_days"] >= 1 and r["retrievability"] is not None]
        if not rows:
            return {"n": 0, "bins": [], "log_loss": None, "rmse_bins": None}
        p = np.clip(np.array([r["retrievability"] for r in rows]), 1e-6, 1 - 1e-6)
        y = np.array([1.0 if r["rating"] > 1 else 0.0 for r in rows])
        ll = float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
        edges = np.linspace(0, 1, bins + 1)
        out, se, wsum = [], 0.0, 0
        for i in range(bins):
            sel = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= 1)
            if sel.any():
                out.append((float(p[sel].mean()), float(y[sel].mean()), int(sel.sum())))
                se += sel.sum() * (p[sel].mean() - y[sel].mean()) ** 2
                wsum += sel.sum()
        return {"n": len(rows), "bins": out, "log_loss": round(ll, 4), "rmse_bins": round(math.sqrt(se / wsum), 4),
                "true_retention": round(float(y.mean()), 4)}

    def heatmap(self, weeks: int = 16, now: datetime | None = None) -> tuple[list[list[float]], list[str]]:
        """Reviews per day for the last ``weeks`` weeks as a 7 x weeks matrix (rows Mon..Sun)."""
        now = (now or utcnow()).astimezone()
        today = now.date()
        start = today - timedelta(days=today.weekday() + 7 * (weeks - 1))
        counts = Counter(datetime.fromisoformat(r["ts"]).astimezone().date() for r in
                         self.store.reviews(datetime.combine(start, datetime.min.time()).astimezone()))
        m = [[0.0] * weeks for _ in range(7)]
        labels = []
        for w in range(weeks):
            labels.append((start + timedelta(days=7 * w)).strftime("%d/%m") if w % 2 == 0 else "")
            for d in range(7):
                day = start + timedelta(days=7 * w + d)
                m[d][w] = float(counts.get(day, 0)) if day <= today else 0.0
        return m, labels

    # ---------------------------------------------------------- creating cards
    def client(self):
        s = self.settings
        return make_client(s.provider, s.model, s.base_url, s.api_key, s.temperature)

    def sections_from_file(self, path: Path) -> list[Section]:
        return load(path)

    def sections_from_text(self, text: str, title: str = "Pasted text") -> list[Section]:
        return from_text(text, title)

    def generate(self, secs: list[Section], progress=None, stop=None, use_llm: bool = True) -> list[Draft]:
        client = self.client() if use_llm else None
        return generate(secs, client, self.settings.cards_per_chunk, progress, stop)

    def add_drafts(self, deck_name: str, drafts: list[Draft]) -> int:
        deck = self.store.deck(deck_name)
        return self.store.add_cards(deck.id, [{"front": d.front, "back": d.back, "kind": d.kind, "source": d.source}
                                              for d in drafts])
