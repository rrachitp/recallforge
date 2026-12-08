from pathlib import Path

from recallforge.core.evaluation import eval_definitions
from recallforge.core.generate import find_definition, find_list, generate, offline_cards
from recallforge.core.ingest import from_text, load, transcript_to_text

ROOT = Path(__file__).resolve().parents[1]


def test_definition_patterns():
    d = find_definition("A hash table is a data structure that maps keys to values.")
    assert d.front == "What is a hash table?" and d.back.startswith("A data structure")
    assert find_definition("NAT stands for Network Address Translation.").front == "What does NAT stand for?"
    assert find_definition("Overfitting refers to memorising the training data.").front == "What does overfitting refer to?"
    assert find_definition("It is a good idea to sleep before exams.") is None
    assert find_definition("This is the most important chapter.") is None


def test_list_pattern():
    d = find_list("The three states of matter are solid, liquid and gas.")
    assert d.front == "What are the three states of matter?" and "liquid" in d.back


def test_eval_sets_regression():
    assert eval_definitions(ROOT / "eval" / "definitions.jsonl")["f1"] >= 0.95
    held = eval_definitions(ROOT / "eval" / "definitions_heldout.jsonl")
    assert held["precision"] >= 0.8 and held["recall"] >= 0.8


def test_sample_notes_cards():
    cards = offline_cards(load(ROOT / "samples" / "computer-networks.md"))
    fronts = [c.front for c in cards]
    assert "What are the seven layers of the OSI model?" in fronts
    assert "What is TCP?" in fronts and "What does NAT stand for?" in fronts
    assert any(c.kind == "cloze" and "[…]" in c.front for c in cards)
    assert len(fronts) == len(set(fronts)) and len(cards) >= 15


def test_transcript_and_markdown_ingest(tmp_path):
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nEntropy is a measure of disorder.\n\n" \
          "00:00:03.000 --> 00:00:05.000\nEntropy is a measure of disorder.\n"
    assert transcript_to_text(vtt) == "Entropy is a measure of disorder."
    p = tmp_path / "lecture.vtt"
    p.write_text(vtt, encoding="utf-8")
    secs = load(p)
    assert secs[0].text.startswith("Entropy")
    secs = from_text("# Cells\nMitochondria are **the** organelles that produce ATP.\n# Genes\nDNA stores info.")
    assert [s.title for s in secs] == ["Cells", "Genes"] and "**" not in secs[0].text


def test_pdf_ingest(tmp_path):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter, QPdfWriter
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    path = tmp_path / "notes.pdf"
    w = QPdfWriter(str(path))
    p = QPainter(w)
    p.drawText(QRectF(0, 0, 9000, 2000), "Osmosis is the movement of water across a membrane.")
    p.end()
    secs = load(path)
    assert secs and "Osmosis" in secs[0].text
    cards = generate(secs)
    assert cards[0].front == "What is osmosis?"


class FakeLLM:
    label = "fake:m"

    def complete(self, system, user):
        return '[{"front": "Why does TCP use a handshake?", "back": "To agree on sequence numbers."}, {"front": ""}]'


def test_llm_generator():
    cards = generate(from_text("# TCP\n" + "TCP is reliable. " * 10), client=FakeLLM())
    assert len(cards) == 1 and cards[0].why == "fake:m"
