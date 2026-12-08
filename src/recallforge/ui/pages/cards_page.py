"""Cards: browse, search, edit, add, suspend, reset; import / export CSV."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLineEdit, QMessageBox,
    QPlainTextEdit, QSplitter, QTableWidget, QTableWidgetItem, QWidget,
)

from ...core.fsrs import State
from ..kit.widgets import Card, PageHeader, button, label, page_layout


class CardsPage(QWidget):
    changed = Signal()

    def __init__(self, engine, shell):
        super().__init__()
        self.engine, self.shell = engine, shell
        self.current = None
        lay = page_layout(self)
        hdr = PageHeader("Cards", "Every card with its memory state. Edit freely: the schedule is kept.")
        ib = hdr.add_action(button("Import CSV…", "text", icon="upload"))
        ib.clicked.connect(self.import_csv)
        eb = hdr.add_action(button("Export CSV…", "text", icon="download"))
        eb.clicked.connect(self.export_csv)
        ab = hdr.add_action(button("Add card", "filled", icon="add"))
        ab.clicked.connect(self.add_card)
        lay.addWidget(hdr)
        bar = QHBoxLayout()
        self.deck = QComboBox()
        self.deck.setMinimumWidth(240)
        self.deck.currentIndexChanged.connect(lambda _: self.refresh_table())
        bar.addWidget(self.deck)
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search front, back or tags…")
        self.q.textChanged.connect(lambda _: self.refresh_table())
        bar.addWidget(self.q, 1)
        self.count = label("", "caption")
        bar.addWidget(self.count)
        lay.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Front", "State", "Due", "Stability", "Difficulty", "Recall now"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._select)
        self.table.setSortingEnabled(True)
        split.addWidget(self.table)

        ed = Card("true", padding=18, spacing=8)
        ed.add(label("Edit card", "title"))
        ed.add(label("Front", "caption"))
        self.front = QPlainTextEdit()
        ed.add(self.front, 1)
        ed.add(label("Back", "caption"))
        self.back = QPlainTextEdit()
        ed.add(self.back, 1)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("tags (space separated)")
        ed.add(self.tags)
        self.info = label("", "caption", wrap=True)
        ed.add(self.info)
        row = QHBoxLayout()
        sb = button("Save", "filled", icon="save")
        sb.clicked.connect(self.save)
        row.addWidget(sb)
        self.susp = button("Suspend", "outlined", icon="pause")
        self.susp.clicked.connect(self.toggle_suspend)
        row.addWidget(self.susp)
        rb = button("", "icon", icon="refresh", tooltip="Forget: reset to a new card")
        rb.clicked.connect(self.reset)
        row.addWidget(rb)
        db = button("", "icon", icon="delete", tooltip="Delete card")
        db.clicked.connect(self.delete)
        row.addWidget(db)
        ed.add(row)
        self.editor = ed
        split.addWidget(ed)
        split.setSizes([800, 380])
        lay.addWidget(split, 1)
        self.refresh()

    def refresh(self):
        cur = self.deck.currentData()
        self.deck.blockSignals(True)
        self.deck.clear()
        self.deck.addItem("All decks", None)
        for d in self.engine.store.decks():
            self.deck.addItem(d.name, d.id)
        self.deck.setCurrentIndex(max(0, self.deck.findData(cur)))
        self.deck.blockSignals(False)
        self.refresh_table()

    def refresh_table(self):
        cards = self.engine.store.cards(self.deck.currentData(), self.q.text().strip())
        fsrs = self.engine.fsrs
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(cards))
        for i, c in enumerate(cards):
            m = c.memory
            due = m.due.astimezone().strftime("%d %b %Y %H:%M") if (m.due and m.state != State.NEW) else ""
            state = "Suspended" if c.suspended else State(m.state).name.title()
            r = fsrs.memory_retrievability(m) if m.state == State.REVIEW else None
            vals = [c.front.replace("\n", " ")[:120], state, due, f"{m.stability:.1f}" if m.stability else "",
                    f"{m.difficulty:.1f}" if m.difficulty else "", f"{r * 100:.0f}%" if r is not None else ""]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if j == 0:
                    it.setData(Qt.UserRole, c.id)
                self.table.setItem(i, j, it)
        self.table.setSortingEnabled(True)
        self.count.setText(f"{len(cards)} cards")
        self.editor.setEnabled(False)

    def _select(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        cid = self.table.item(rows[0].row(), 0).data(Qt.UserRole)
        c = self.current = self.engine.store.get(cid)
        self.front.setPlainText(c.front)
        self.back.setPlainText(c.back)
        self.tags.setText(c.tags)
        m = c.memory
        created = datetime.fromtimestamp(c.created).strftime("%d %b %Y")
        self.info.setText(f"Created {created} · {m.reps} reviews · {m.lapses} lapses" +
                          (f" · source: {c.source}" if c.source else ""))
        self.susp.setText("Unsuspend" if c.suspended else "Suspend")
        self.editor.setEnabled(True)

    def save(self):
        if not self.current:
            return
        self.engine.store.update_card(self.current.id, self.front.toPlainText().strip(), self.back.toPlainText().strip(),
                                      self.tags.text().strip())
        self.shell.toast("Saved.", "success")
        self.refresh_table()
        self.changed.emit()

    def toggle_suspend(self):
        if self.current:
            self.engine.store.set_suspended(self.current.id, not self.current.suspended)
            self.refresh_table()
            self.changed.emit()

    def reset(self):
        if self.current and QMessageBox.question(self, "Forget card", "Reset this card to new?") == QMessageBox.Yes:
            self.engine.reset_card(self.current.id)
            self.refresh_table()
            self.changed.emit()

    def delete(self):
        if self.current and QMessageBox.question(self, "Delete card", "Delete this card and its history?") == QMessageBox.Yes:
            self.engine.store.delete_card(self.current.id)
            self.current = None
            self.refresh_table()
            self.changed.emit()

    def _ask_deck(self, title: str) -> str | None:
        names = [d.name for d in self.engine.store.decks()] or ["My deck"]
        name, ok = QInputDialog.getItem(self, title, "Deck (type a new name to create one)", names, 0, True)
        return name.strip() if ok and name.strip() else None

    def add_card(self):
        deck = self._ask_deck("Add card")
        if not deck:
            return
        f, ok = QInputDialog.getMultiLineText(self, "Add card", "Front (question)")
        if not ok or not f.strip():
            return
        b, ok = QInputDialog.getMultiLineText(self, "Add card", "Back (answer)")
        if ok and b.strip():
            self.engine.store.add_card(self.engine.store.deck(deck).id, f, b, source="manual")
            self.refresh()
            self.changed.emit()

    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import cards", "", "CSV or text (*.csv *.tsv *.txt)")
        if not path:
            return
        deck = self._ask_deck("Import into deck")
        if deck:
            n = self.engine.store.import_delimited(self.engine.store.deck(deck).id,
                                                   Path(path).read_text(encoding="utf-8", errors="ignore"))
            self.shell.toast(f"Imported {n} cards.", "success")
            self.refresh()
            self.changed.emit()

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export cards", "cards.csv", "CSV (*.csv)")
        if path:
            Path(path).write_text(self.engine.store.export_csv(self.deck.currentData()), encoding="utf-8")
            self.shell.toast(f"Saved {Path(path).name}", "success")

