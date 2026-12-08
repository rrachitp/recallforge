"""Opens the real window off-screen, loads the sample deck, studies a few cards and visits every page."""
import time

import pytest

pytest.importorskip("PySide6")


def _wait(app, cond, secs=20):
    deadline = time.time() + secs
    while not cond() and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    for _ in range(10):
        app.processEvents()


def test_main_window(home):
    from recallforge.config import Settings
    from recallforge.core.engine import Engine
    from recallforge.core.fsrs import Rating
    from recallforge.ui.app import MainWindow
    from recallforge.ui.kit.shell import create_app

    app, tm = create_app("rrachitp", "RecallForgeTest")
    eng = Engine(Settings(new_per_day=5), home)
    win = MainWindow(eng)
    win.show()
    assert win.today.empty.isVisible()
    win.today.load_sample()
    app.processEvents()
    assert eng.store.counts()["total"] >= 15 and not win.today.empty.isVisible()
    win.study(None)
    assert win.review.card is not None
    win.review.reveal()
    assert win.review.rate_box.isVisible()
    for r in (Rating.GOOD, Rating.AGAIN, Rating.EASY):
        if not win.review.revealed:
            win.review.reveal()
        win.review.rate(r)
    assert len(eng.store.reviews()) == 3
    win.review.undo()
    assert len(eng.store.reviews()) == 2

    win.go("create")
    win.create.text.setPlainText("# Bio\nOsmosis is the movement of water across a membrane.\n"
                                 "Diffusion is the spreading of particles from high to low concentration.")
    win.create.deck.setCurrentText("Biology")
    win.create.from_text()
    _wait(app, lambda: not win.create.worker.isRunning())
    assert win.create.table.rowCount() == 2
    win.create.add()
    assert eng.store.counts(eng.store.deck("Biology").id)["total"] == 2

    win.go("cards")
    assert win.cards.table.rowCount() == eng.store.counts()["total"]
    win.cards.table.selectRow(0)
    assert win.cards.editor.isEnabled()
    for key in ("stats", "settings", "today", "review"):
        win.go(key)
        app.processEvents()
    for mode in ("dark", "light"):
        tm.set_mode(mode)
        app.processEvents()
    win.close()
