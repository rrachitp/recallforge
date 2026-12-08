"""Review: question -> Space -> answer -> 1/2/3/4. Shows the next interval on every button."""
from __future__ import annotations

import html
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QInputDialog, QTextBrowser, QVBoxLayout, QWidget

from ...core.fsrs import Rating, State, fmt_interval
from ..kit.theme import ThemeManager
from ..kit.widgets import Card, Chip, EmptyState, PageHeader, button, label, page_layout

BUTTONS = [(Rating.AGAIN, "Again", "danger"), (Rating.HARD, "Hard", "outlined"), (Rating.GOOD, "Good", "filled"),
           (Rating.EASY, "Easy", "outlined")]


class ReviewPage(QWidget):
    changed = Signal()

    def __init__(self, engine, shell):
        super().__init__()
        self.engine, self.shell = engine, shell
        self.card = None
        self.deck_id = None
        self.shown_at = 0.0
        self.revealed = False
        self.session = 0
        lay = page_layout(self)
        hdr = PageHeader("Review", "Try to recall the answer before you reveal it. Be honest: the schedule is only "
                                   "as good as your ratings.")
        self.deck = QComboBox()
        self.deck.setMinimumWidth(240)
        self.deck.currentIndexChanged.connect(self._deck_changed)
        hdr.add_action(self.deck)
        ub = hdr.add_action(button("Undo", "text", icon="history", tooltip="Undo last answer (Ctrl+Z)"))
        ub.clicked.connect(self.undo)
        lay.addWidget(hdr)

        counts = QHBoxLayout()
        self.c_new = Chip("0 new", "chip-success")
        self.c_learn = Chip("0 learning", "chip-warning")
        self.c_rev = Chip("0 review", "chip-primary")
        for c in (self.c_new, self.c_learn, self.c_rev):
            counts.addWidget(c)
        counts.addStretch(1)
        self.meta = label("", "caption")
        counts.addWidget(self.meta)
        lay.addLayout(counts)

        self.empty = EmptyState("check", "All done for now", "Come back later: learning cards return in minutes, "
                                                            "reviews when FSRS predicts you are about to forget.")
        lay.addWidget(self.empty, 1)

        self.box = Card("true", padding=28, spacing=12)
        self.front = QTextBrowser()
        self.front.setFrameShape(QTextBrowser.NoFrame)
        self.box.add(self.front, 1)
        self.back = QTextBrowser()
        self.back.setFrameShape(QTextBrowser.NoFrame)
        self.box.add(self.back, 1)
        lay.addWidget(self.box, 1)

        bar = QHBoxLayout()
        self.edit_btn = button("Edit", "text", icon="edit")
        self.edit_btn.clicked.connect(self.edit)
        bar.addWidget(self.edit_btn)
        self.susp_btn = button("Suspend", "text", icon="pause")
        self.susp_btn.clicked.connect(self.suspend)
        bar.addWidget(self.susp_btn)
        bar.addStretch(1)
        self.show_btn = button("Show answer   (Space)", "filled", icon="eye")
        self.show_btn.setMinimumWidth(260)
        self.show_btn.clicked.connect(self.reveal)
        bar.addWidget(self.show_btn)
        self.rate_box = QWidget()
        rb = QHBoxLayout(self.rate_box)
        rb.setContentsMargins(0, 0, 0, 0)
        self.rate_btns = {}
        for r, text, variant in BUTTONS:
            col = QVBoxLayout()
            col.setSpacing(2)
            ivl = label("", "caption")
            ivl.setAlignment(Qt.AlignCenter)
            b = button(f"{text}  ({r.value})", variant)
            b.setMinimumWidth(120)
            b.clicked.connect(lambda _=False, rr=r: self.rate(rr))
            col.addWidget(ivl)
            col.addWidget(b)
            rb.addLayout(col)
            self.rate_btns[r] = (b, ivl)
        bar.addWidget(self.rate_box)
        bar.addStretch(1)
        lay.addLayout(bar)

        # shortcuts only fire while this page (or a child) has focus, so typing elsewhere is never captured
        self.setFocusPolicy(Qt.StrongFocus)
        keys = [(QKeySequence(Qt.Key_Space), self._space), (QKeySequence("Ctrl+Z"), self.undo),
                (QKeySequence("E"), self.edit)]
        keys += [(QKeySequence(str(r.value)), lambda rr=r: self.rate(rr) if self.revealed else None) for r in Rating]
        for seq, fn in keys:
            sc = QShortcut(seq, self, activated=fn)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
        ThemeManager.instance().changed.connect(lambda *_: self._render())
        self.refresh_decks()

    # ---------------------------------------------------------- deck / queue
    def refresh_decks(self):
        cur = self.deck_id
        self.deck.blockSignals(True)
        self.deck.clear()
        self.deck.addItem("All decks", None)
        for d in self.engine.store.decks():
            self.deck.addItem(d.name, d.id)
        self.deck.setCurrentIndex(max(0, self.deck.findData(cur)))
        self.deck.blockSignals(False)

    def start(self, deck_id=None):
        self.deck_id = deck_id
        self.refresh_decks()
        self.next()
        self.setFocus()

    def _deck_changed(self, _i):
        self.deck_id = self.deck.currentData()
        self.next()

    def next(self):
        self.card = self.engine.next_card(self.deck_id)
        self.revealed = False
        self.shown_at = time.time()
        q = self.engine.queue_counts(self.deck_id)
        self.c_new.setText(f"{q['new']} new")
        self.c_learn.setText(f"{q['learning']} learning")
        self.c_rev.setText(f"{q['review']} review")
        has = self.card is not None
        self.empty.setVisible(not has)
        self.box.setVisible(has)
        for w in (self.show_btn, self.edit_btn, self.susp_btn):
            w.setVisible(has)
        self.rate_box.setVisible(False)
        self._render()

    # ---------------------------------------------------------- rendering
    def _render(self):
        c, s = self.card, ThemeManager.instance().scheme
        if c is None:
            return
        size = "20pt" if len(c.front) < 120 else "15pt"
        front = html.escape(c.front).replace("[…]", f"<span style='background:{s.primary_container};color:"
                                                     f"{s.on_primary_container};border-radius:4px'>&nbsp;[…]&nbsp;</span>")
        self.front.setHtml(f"<div style='font-size:{size};line-height:140%'>{front.replace(chr(10), '<br>')}</div>")
        if self.revealed:
            parts = c.back.split("\n\n", 1)
            main = html.escape(parts[0]).replace("\n", "<br>")
            extra = (f"<p style='color:{s.on_surface_variant};font-size:11pt'>{html.escape(parts[1])}</p>"
                     if len(parts) > 1 else "")
            self.back.setHtml(f"<hr style='border:none;border-top:1px solid {s.outline_variant}'>"
                              f"<div style='font-size:17pt;color:{s.primary};line-height:140%'>{main}</div>{extra}")
        else:
            self.back.setHtml("")
        m = c.memory
        bits = [State(m.state).name.title()]
        if m.stability:
            bits.append(f"stability {m.stability:.1f} d")
            bits.append(f"difficulty {m.difficulty:.1f}/10")
            r = self.engine.fsrs.memory_retrievability(m)
            if m.state == State.REVIEW:
                bits.append(f"recall chance now {r * 100:.0f}%")
        if c.source:
            bits.append(c.source)
        self.meta.setText(" · ".join(bits))

    def reveal(self):
        if self.card is None or self.revealed:
            return
        self.revealed = True
        self.show_btn.setVisible(False)
        self.rate_box.setVisible(True)
        iv = self.engine.intervals(self.card)
        for r, (_b, lab) in self.rate_btns.items():
            lab.setText(fmt_interval(iv[r]) if self.engine.settings.show_intervals else "")
        self._render()

    def _space(self):
        if self.card is None:
            return
        if self.revealed:
            self.rate(Rating.GOOD)
        else:
            self.reveal()

    def rate(self, r: Rating):
        if self.card is None or not self.revealed:
            return
        self.engine.answer(self.card, r, duration_ms=int((time.time() - self.shown_at) * 1000))
        self.session += 1
        self.changed.emit()
        self.next()

    def undo(self):
        cid = self.engine.undo()
        if cid is None:
            self.shell.toast("Nothing to undo.")
            return
        self.card = self.engine.store.get(cid)
        self.revealed = False
        self.box.setVisible(True)
        self.empty.setVisible(False)
        self.show_btn.setVisible(True)
        self.edit_btn.setVisible(True)
        self.susp_btn.setVisible(True)
        self.rate_box.setVisible(False)
        self._render()
        self.changed.emit()

    def edit(self):
        if self.card is None:
            return
        f, ok = QInputDialog.getMultiLineText(self, "Edit card", "Front", self.card.front)
        if not ok:
            return
        b, ok = QInputDialog.getMultiLineText(self, "Edit card", "Back", self.card.back)
        if ok:
            self.engine.store.update_card(self.card.id, f.strip(), b.strip())
            self.card = self.engine.store.get(self.card.id)
            self._render()

    def suspend(self):
        if self.card is None:
            return
        self.engine.store.set_suspended(self.card.id, True)
        self.shell.toast("Card suspended. Unsuspend it on the Cards page.")
        self.changed.emit()
        self.next()
