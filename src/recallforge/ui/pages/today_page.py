"""Today: what is due, streak, decks with a Study button, and the review forecast."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QWidget

from ...config import resource_dir
from ..kit.charts import BarChart
from ..kit.widgets import Card, Chip, EmptyState, PageHeader, StatCard, button, label, page_layout, scroll_page


class TodayPage(QWidget):
    study = Signal(object)        # deck id or None
    create = Signal()

    def __init__(self, engine, shell):
        super().__init__()
        self.engine, self.shell = engine, shell
        outer = page_layout(self, margins=0, spacing=0)
        inner = QWidget()
        self.lay = page_layout(inner)
        outer.addWidget(scroll_page(inner))
        hdr = PageHeader("Today", "Short daily sessions beat long cramming. FSRS schedules each card for the moment "
                                  "you are about to forget it.")
        self.study_btn = hdr.add_action(button("Study now", "filled", icon="play"))
        self.study_btn.clicked.connect(lambda: self.study.emit(None))
        self.lay.addWidget(hdr)

        tiles = QHBoxLayout()
        self.t_due = StatCard("Due now", "0", "clock", "reviews + learning")
        self.t_new = StatCard("New today", "0", "sparkle", "left of your daily limit")
        self.t_streak = StatCard("Streak", "0", "trend", "days in a row")
        self.t_total = StatCard("Cards", "0", "cards", "in all decks")
        for t in (self.t_due, self.t_new, self.t_streak, self.t_total):
            tiles.addWidget(t)
        self.lay.addLayout(tiles)

        self.empty = Card("true", padding=24)
        self.empty.add(EmptyState("cards", "No cards yet", "Create cards from a PDF, your notes or a lecture transcript, "
                                  "or load the sample deck to try it out."))
        row = QHBoxLayout()
        row.addStretch(1)
        sb = button("Load sample deck", "outlined", icon="sparkle")
        sb.clicked.connect(self.load_sample)
        row.addWidget(sb)
        cb = button("Create cards", "filled", icon="add")
        cb.clicked.connect(self.create.emit)
        row.addWidget(cb)
        row.addStretch(1)
        self.empty.add(row)
        self.lay.addWidget(self.empty)

        self.decks_card = Card("true", padding=20, spacing=10)
        self.decks_card.add(label("Decks", "title"))
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(12)
        self.decks_card.add(self.grid_host)
        self.lay.addWidget(self.decks_card)

        fc = Card("true", padding=20, spacing=6)
        fc.add(label("Forecast", "title"))
        fc.add(label("Cards that become due on each of the next 21 days (overdue cards count for today).", "caption"))
        self.forecast = BarChart("")
        self.forecast.setMinimumHeight(220)
        fc.add(self.forecast)
        self.lay.addWidget(fc)
        self.lay.addStretch(1)
        self.refresh()

    def load_sample(self):
        eng = self.engine
        secs = eng.sections_from_file(resource_dir() / "samples" / "computer-networks.md")
        n = eng.add_drafts("Computer networks (sample)", eng.generate(secs, use_llm=False))
        self.shell.toast(f"Added {n} sample cards.", "success")
        self.shell.refresh_all()

    def refresh(self):
        eng = self.engine
        q = eng.queue_counts()
        c = eng.store.counts()
        self.t_due.set(str(q["review"] + q["learning"]))
        self.t_new.set(str(q["new"]))
        self.t_streak.set(str(eng.streak()))
        self.t_total.set(str(c["total"]), f"{c['review']} in review · {c['new']} new · {c['suspended']} suspended")
        has = c["total"] > 0
        self.empty.setVisible(not has)
        self.decks_card.setVisible(has)
        self.study_btn.setEnabled(sum(q.values()) > 0)
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, d in enumerate(eng.store.decks()):
            dc = eng.store.counts(d.id)
            dq = eng.queue_counts(d.id)
            card = Card("tonal", padding=16, spacing=8)
            card.add(label(d.name, "subtitle"))
            chips = QHBoxLayout()
            chips.addWidget(Chip(f"{dq['review']} review", "chip-primary"))
            chips.addWidget(Chip(f"{dq['learning']} learning", "chip-warning"))
            chips.addWidget(Chip(f"{dq['new']} new", "chip-success"))
            chips.addStretch(1)
            card.add(chips)
            bottom = QHBoxLayout()
            bottom.addWidget(label(f"{dc['total']} cards", "caption"), 1)
            sb = button("Study", "filled" if sum(dq.values()) else "outlined", icon="play")
            sb.setEnabled(sum(dq.values()) > 0)
            sb.clicked.connect(lambda _=False, k=d.id: self.study.emit(k))
            bottom.addWidget(sb)
            card.add(bottom)
            self.grid.addWidget(card, i // 3, i % 3)
        fc = eng.forecast(21)
        self.forecast.set_data(["Today"] + [f"+{i}" for i in range(1, 21)], {"due": fc})
