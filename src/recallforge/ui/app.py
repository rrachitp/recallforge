"""RecallForge desktop application."""
from __future__ import annotations

import sys

from ..core.engine import Engine
from .kit.shell import AppShell, create_app
from .pages.cards_page import CardsPage
from .pages.create_page import CreatePage
from .pages.review_page import ReviewPage
from .pages.settings_page import SettingsPage
from .pages.stats_page import StatsPage
from .pages.today_page import TodayPage


class MainWindow(AppShell):
    def __init__(self, engine: Engine):
        super().__init__("RecallForge - remember what you study", "Recall\nForge", "R")
        self.engine = engine
        self.today = TodayPage(engine, self)
        self.review = ReviewPage(engine, self)
        self.cards = CardsPage(engine, self)
        self.create = CreatePage(engine, self)
        self.stats = StatsPage(engine, self)
        self.settings_page = SettingsPage(engine, self)
        self.add_page("today", "home", "Today", self.today)
        self.add_page("review", "school", "Review", self.review)
        self.add_page("cards", "cards", "Cards", self.cards)
        self.add_page("create", "sparkle", "Create", self.create)
        self.add_page("stats", "chart", "Stats", self.stats)
        self.add_page("settings", "settings", "Settings", self.settings_page, bottom=True)
        self.today.study.connect(self.study)
        self.today.create.connect(lambda: self.go("create"))
        self.review.changed.connect(self._after_review)
        self.cards.changed.connect(self.refresh_all)
        self.create.added.connect(self.refresh_all)
        self.settings_page.saved.connect(self.refresh_all)
        self.stack.currentChanged.connect(self._page_changed)

    def study(self, deck_id=None):
        self.go("review")
        self.review.start(deck_id)

    def _page_changed(self, _i):
        w = self.stack.currentWidget()
        if w is self.today:
            self.today.refresh()
        elif w is self.stats:
            self.stats.refresh()
        elif w is self.review and self.review.card is None:
            self.review.start(self.review.deck_id)

    def _after_review(self):
        self.cards.refresh_table()

    def refresh_all(self):
        self.today.refresh()
        self.cards.refresh()
        self.create.refresh()
        self.review.refresh_decks()
        self.stats.refresh()


def main() -> int:
    app, _ = create_app("rrachitp", "RecallForge")
    win = MainWindow(Engine())
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
