"""Settings: appearance, scheduling (FSRS), card generation model, data."""
from __future__ import annotations

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QSpinBox, QWidget

from ... import __version__
from ...core.engine import parse_steps
from ...core.llm import DEFAULT_MODELS, PROVIDERS, make_client
from ..kit.appearance import AppearanceCard
from ..kit.forms import FormRow, LabeledSlider
from ..kit.widgets import Card, Chip, PageHeader, button, label, page_layout, scroll_page
from ..kit.worker import run_in_thread


def _spin(lo, hi, val, suffix=""):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(val)
    if suffix:
        s.setSuffix(suffix)
    return s


class SettingsPage(QWidget):
    saved = Signal()

    def __init__(self, engine, shell):
        super().__init__()
        self.engine, self.shell = engine, shell
        outer = page_layout(self, margins=0, spacing=0)
        inner = QWidget()
        lay = page_layout(inner)
        outer.addWidget(scroll_page(inner))
        s = engine.settings
        hdr = PageHeader("Settings", "Your cards and reviews are stored in one SQLite file on this computer.")
        sb = hdr.add_action(button("Save changes", "filled", icon="save"))
        sb.clicked.connect(self.save)
        lay.addWidget(hdr)
        lay.addWidget(AppearanceCard())

        f = Card("true", padding=20, spacing=6)
        f.add(label("Scheduling (FSRS-6)", "title"))
        f.add(label("Desired retention is the chance you want to still remember a card when it comes back. Higher means "
                    "more reviews (see Stats -> simulation). 0.85-0.92 suits most people.", "muted", wrap=True))
        self.retention = LabeledSlider(0.70, 0.97, s.desired_retention)
        f.add(FormRow("Desired retention", self.retention))
        self.new = _spin(0, 9999, s.new_per_day)
        f.add(FormRow("New cards per day", self.new, "", 140))
        self.reviews = _spin(1, 99999, s.reviews_per_day)
        f.add(FormRow("Maximum reviews per day", self.reviews, "", 140))
        self.lsteps = QLineEdit(s.learning_steps)
        f.add(FormRow("Learning steps", self.lsteps, "e.g. 1m 10m  (s, m, h, d)", 200))
        self.rsteps = QLineEdit(s.relearning_steps)
        f.add(FormRow("Relearning steps", self.rsteps, "after you forget a card", 200))
        self.maxivl = _spin(1, 36500, s.maximum_interval, " days")
        f.add(FormRow("Maximum interval", self.maxivl, "", 160))
        self.day_start = _spin(0, 23, s.day_starts_hour, ":00")
        f.add(FormRow("Next day starts at", self.day_start, "so a late-night session counts for the same day", 140))
        self.show_ivl = QCheckBox("Show next intervals on the answer buttons")
        self.show_ivl.setChecked(s.show_intervals)
        f.add(self.show_ivl)
        lay.addWidget(f)

        m = Card("true", padding=20, spacing=6)
        m.add(label("Card generation", "title"))
        m.add(label("Offline rules find definitions, lists and key facts. A model writes better 'why' and 'how' "
                    "questions; Ollama keeps your notes on this PC.", "muted", wrap=True))
        self.provider = QComboBox()
        for k, v in PROVIDERS.items():
            self.provider.addItem(v, k)
        self.provider.setCurrentIndex(max(0, self.provider.findData(s.provider)))
        self.provider.currentIndexChanged.connect(self._prov)
        m.add(FormRow("Provider", self.provider))
        self.model = QLineEdit(s.model)
        m.add(FormRow("Model", self.model, "e.g. qwen2.5:7b, llama3.1:8b, gpt-4o-mini, claude-haiku-5-5"))
        self.base_url = QLineEdit(s.base_url)
        self.base_url.setPlaceholderText("default")
        m.add(FormRow("Base URL", self.base_url))
        self.api_key = QLineEdit(s.api_key)
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("or OPENAI_API_KEY / ANTHROPIC_API_KEY")
        m.add(FormRow("API key", self.api_key, "Stored locally in settings.json"))
        self.per_chunk = _spin(1, 30, s.cards_per_chunk)
        m.add(FormRow("Cards per section", self.per_chunk, "", 140))
        tr = QHBoxLayout()
        tb = button("Test connection", "outlined", icon="network")
        tb.clicked.connect(self.test)
        tr.addWidget(tb)
        self.test_chip = Chip("not tested", "chip")
        tr.addWidget(self.test_chip)
        tr.addStretch(1)
        m.add(tr)
        lay.addWidget(m)
        self._prov()

        st = Card("true", padding=20, spacing=6)
        st.add(label("Data", "title"))
        st.add(label(f"Database: {engine.store.path}", "muted", wrap=True))
        row = QHBoxLayout()
        ob = button("Open folder", "outlined", icon="folder")
        ob.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(engine.home))))
        row.addWidget(ob)
        row.addStretch(1)
        row.addWidget(label(f"RecallForge {__version__} · MIT © rrachitp", "caption"))
        st.add(row)
        lay.addWidget(st)
        lay.addStretch(1)

    def _prov(self, *_):
        k = self.provider.currentData()
        self.model.setPlaceholderText(DEFAULT_MODELS.get(k, "not needed"))
        for w in (self.model, self.base_url, self.api_key):
            w.setEnabled(k != "offline")

    def apply(self) -> bool:
        try:
            parse_steps(self.lsteps.text())
            parse_steps(self.rsteps.text())
        except ValueError as e:
            self.shell.toast(str(e), "error")
            return False
        s = self.engine.settings
        s.desired_retention = round(self.retention.value(), 2)
        s.new_per_day, s.reviews_per_day = self.new.value(), self.reviews.value()
        s.learning_steps, s.relearning_steps = self.lsteps.text().strip(), self.rsteps.text().strip()
        s.maximum_interval, s.day_starts_hour = self.maxivl.value(), self.day_start.value()
        s.show_intervals = self.show_ivl.isChecked()
        s.provider = self.provider.currentData()
        s.model, s.base_url, s.api_key = self.model.text().strip(), self.base_url.text().strip(), self.api_key.text().strip()
        s.cards_per_chunk = self.per_chunk.value()
        return True

    def save(self):
        if self.apply():
            self.engine.save_settings()
            self.saved.emit()
            self.shell.toast("Settings saved.", "success")

    def test(self):
        if not self.apply():
            return
        s = self.engine.settings
        client = make_client(s.provider, s.model, s.base_url, s.api_key)
        if client is None:
            self.test_chip.setText("offline: nothing to test")
            return
        self.test_chip.setText("testing…")
        run_in_thread(lambda _w: client.complete("Reply with the single word: ok", "ping"),
                      on_result=lambda r: (self.test_chip.setText(f"✓ {client.label}: {r.strip()[:20]}"),
                                           self.test_chip.set_kind("success")),
                      on_error=lambda e: (self.test_chip.setText(e[:60]), self.test_chip.set_kind("error")))
