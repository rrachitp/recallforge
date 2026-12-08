"""Create: drop a PDF / notes / transcript or paste text, generate cards, review them, add to a deck."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QPlainTextEdit, QProgressBar, QTableWidget,
    QTableWidgetItem, QWidget,
)

from ...core.ingest import SUPPORTED
from ...core.llm import PROVIDERS
from ..kit.theme import ThemeManager
from ..kit.widgets import Card, Chip, DropZone, PageHeader, button, label, page_layout
from ..kit.worker import run_in_thread


class CreatePage(QWidget):
    added = Signal()

    def __init__(self, engine, shell):
        super().__init__()
        self.engine, self.shell = engine, shell
        self.worker = None
        self.drafts = []
        lay = page_layout(self)
        hdr = PageHeader("Create cards", "From lecture slides, a textbook chapter, your notes or a YouTube transcript. "
                                         "Nothing is added until you approve it.")
        lay.addWidget(hdr)
        top = QHBoxLayout()
        src = Card("true", padding=18, spacing=8)
        self.drop = DropZone("Drop a PDF, .md / .txt notes or a .vtt / .srt transcript",
                             "or paste text below", tuple(sorted(SUPPORTED)))
        self.drop.setMinimumHeight(110)
        self.drop.files_dropped.connect(lambda fs: self.from_file(fs[0]))
        src.add(self.drop)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("…or paste text here (Markdown headings become sections)")
        self.text.setMaximumHeight(150)
        src.add(self.text)
        row = QHBoxLayout()
        ob = button("Open file…", "outlined", icon="folder")
        ob.clicked.connect(self.open_file)
        row.addWidget(ob)
        self.engine_chip = Chip("", "chip")
        row.addWidget(self.engine_chip)
        row.addStretch(1)
        gb = button("Generate from text", "filled", icon="sparkle")
        gb.clicked.connect(self.from_text)
        row.addWidget(gb)
        src.add(row)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        src.add(self.progress)
        top.addWidget(src, 1)
        lay.addLayout(top)

        out = Card("true", padding=18, spacing=8)
        hr = QHBoxLayout()
        self.title = label("Review queue", "title")
        hr.addWidget(self.title, 1)
        allb = button("Select all", "text")
        allb.clicked.connect(lambda: self._check_all(True))
        hr.addWidget(allb)
        noneb = button("Select none", "text")
        noneb.clicked.connect(lambda: self._check_all(False))
        hr.addWidget(noneb)
        out.add(hr)
        out.add(label("Double-click a cell to edit it. Untick cards you don't want.", "caption"))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Front", "Back", "Type"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setWordWrap(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        out.add(self.table, 1)
        ThemeManager.instance().changed.connect(self._style_table)
        self._style_table(ThemeManager.instance().scheme)
        ar = QHBoxLayout()
        ar.addWidget(label("Add to deck"))
        self.deck = QComboBox()
        self.deck.setEditable(True)
        self.deck.setMinimumWidth(260)
        ar.addWidget(self.deck)
        ar.addStretch(1)
        self.add_btn = button("Add selected cards", "filled", icon="add")
        self.add_btn.clicked.connect(self.add)
        ar.addWidget(self.add_btn)
        out.add(ar)
        lay.addWidget(out, 1)
        self.refresh()

    def _style_table(self, s):
        self.table.setStyleSheet(
            f"QTableView::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 2px solid {s.outline}; "
            f"background: transparent; }} QTableView::indicator:checked {{ background: {s.primary}; "
            f"border-color: {s.primary}; }}")

    def refresh(self):
        s = self.engine.settings
        self.engine_chip.setText("Generator: offline rules" if s.provider == "offline"
                                 else f"Generator: {PROVIDERS.get(s.provider, s.provider)} {s.model}".strip())
        cur = self.deck.currentText()
        self.deck.clear()
        for d in self.engine.store.decks():
            self.deck.addItem(d.name)
        if cur:
            self.deck.setCurrentText(cur)
        self.add_btn.setEnabled(bool(self.drafts))

    def open_file(self):
        exts = " ".join(f"*{e}" for e in sorted(SUPPORTED))
        path, _ = QFileDialog.getOpenFileName(self, "Study material", "", f"Study material ({exts})")
        if path:
            self.from_file(path)

    def from_file(self, path):
        path = Path(path)
        self.deck.setCurrentText(path.stem.replace("-", " ").replace("_", " ").capitalize())
        try:
            secs = self.engine.sections_from_file(path)
        except Exception as e:
            self.shell.toast(f"Could not read {path.name}: {e}", "error")
            return
        self._run(secs, path.name)

    def from_text(self):
        t = self.text.toPlainText().strip()
        if not t:
            self.shell.toast("Paste some text or drop a file first.", "warning")
            return
        self._run(self.engine.sections_from_text(t), "pasted text")

    def _run(self, secs, name):
        if self.worker and self.worker.isRunning():
            return
        if not secs:
            self.shell.toast(f"No text found in {name}. Scanned PDFs need OCR first.", "warning")
            return
        eng = self.engine
        self.progress.setVisible(True)
        self.progress.setRange(0, len(secs))
        self.title.setText(f"Generating from {name}…")
        self.worker = run_in_thread(
            lambda w: eng.generate(secs, progress=lambda i, n, t: w.progress.emit(i, n, t), stop=w.stop_event),
            on_result=self._show, on_error=self._failed,
            on_progress=lambda i, n, t: self.progress.setValue(i))

    def _failed(self, err):
        self.progress.setVisible(False)
        self.title.setText("Review queue")
        self.shell.toast(err, "error", 7000)

    def _show(self, drafts):
        self.progress.setVisible(False)
        self.drafts = drafts
        self.title.setText(f"Review queue: {len(drafts)} cards")
        self.table.setRowCount(len(drafts))
        for i, d in enumerate(drafts):
            f = QTableWidgetItem(d.front)
            f.setFlags(f.flags() | Qt.ItemIsUserCheckable)
            f.setCheckState(Qt.Checked)
            self.table.setItem(i, 0, f)
            self.table.setItem(i, 1, QTableWidgetItem(d.back.split("\n\n")[0]))
            t = QTableWidgetItem(d.why or d.kind)
            t.setFlags(t.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 2, t)
        self.table.resizeRowsToContents()
        self.add_btn.setEnabled(bool(drafts))
        if not drafts:
            self.shell.toast("No cards found. Try an LLM in Settings for free-form text.", "warning")

    def _check_all(self, on: bool):
        for i in range(self.table.rowCount()):
            self.table.item(i, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def add(self):
        deck = self.deck.currentText().strip()
        if not deck:
            self.shell.toast("Name the deck first.", "warning")
            return
        chosen = []
        for i, d in enumerate(self.drafts):
            if self.table.item(i, 0).checkState() == Qt.Checked:
                d.front = self.table.item(i, 0).text().strip()
                first, *rest = d.back.split("\n\n", 1)
                new_first = self.table.item(i, 1).text().strip()
                d.back = new_first + ("\n\n" + rest[0] if rest else "")
                chosen.append(d)
        n = self.engine.add_drafts(deck, chosen)
        self.shell.toast(f"Added {n} cards to {deck}" + (f" ({len(chosen) - n} duplicates skipped)." if len(chosen) > n
                                                          else "."), "success")
        self.drafts = []
        self.table.setRowCount(0)
        self.title.setText("Review queue")
        self.refresh()
        self.added.emit()
