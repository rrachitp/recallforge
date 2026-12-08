"""Render the README screenshots off-screen.

    python tools/screenshots.py docs/screenshots

Creates a throw-away collection (the sample deck plus a second deck), simulates ~6 weeks of honest study
(recall is drawn from FSRS's own prediction, so the history is synthetic and labelled as such in the README),
then grabs pages in light and dark mode at 1440x900.
"""
from __future__ import annotations

import os
import random
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

BIO = """# Cell biology
Mitochondria are the organelles that produce most of the cell's ATP.
Osmosis is the movement of water across a semi-permeable membrane.
Diffusion is the net movement of particles from high to low concentration.
An enzyme is a protein that speeds up a chemical reaction without being used up.
The three stages of cellular respiration are glycolysis, the Krebs cycle and the electron transport chain.
Ribosomes are the sites of protein synthesis in the cell.
A gene is a section of DNA that codes for a protein.
DNA replication happens during the S phase of the cell cycle.
Photosynthesis is the process by which plants turn light energy into chemical energy.
The four bases of DNA are adenine, thymine, guanine and cytosine.
"""


def build_history(eng, days: int = 42, seed: int = 3) -> None:
    from recallforge.core.fsrs import Rating, State

    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    for day in range(days):
        if rng.random() < 0.12:  # skipped days happen
            continue
        t = start + timedelta(days=day, hours=rng.choice([7, 8, 19, 21]))
        for _ in range(60):
            card = eng.next_card(now=t)
            if card is None:
                break
            m = card.memory
            if m.state == State.REVIEW:
                p = eng.fsrs.memory_retrievability(m, t)
                ok = rng.random() < p
            else:
                ok = rng.random() < 0.8
            r = Rating.AGAIN if not ok else rng.choices([Rating.HARD, Rating.GOOD, Rating.EASY], [1, 6, 1])[0]
            eng.answer(card, r, now=t, duration_ms=rng.randint(2500, 12000))
            t += timedelta(seconds=rng.randint(5, 20))


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/screenshots")
    out.mkdir(parents=True, exist_ok=True)
    from recallforge.config import Settings
    from recallforge.core.engine import Engine
    from recallforge.ui.app import MainWindow
    from recallforge.ui.kit.shell import create_app

    home = Path(tempfile.mkdtemp(prefix="recallforge-shots-"))
    eng = Engine(Settings(new_per_day=4), home)
    eng.add_drafts("Computer networks", eng.generate(eng.sections_from_file(ROOT / "samples" / "computer-networks.md"),
                                                     use_llm=False))
    eng.add_drafts("Cell biology", eng.generate(eng.sections_from_text(BIO), use_llm=False))
    build_history(eng)
    eng.settings.new_per_day = 10
    app, tm = create_app("rrachitp", "RecallForgeShots")
    win = MainWindow(eng)
    win.resize(1440, 900)
    win.show()

    def settle(n=40):
        for _ in range(n):
            app.processEvents()
            time.sleep(0.01)

    def shot(name, mode, accent="#7C3AED"):
        tm.set_accent(accent)
        tm.set_mode(mode)
        settle()
        win.grab().save(str(out / f"{name}.png"))
        print("saved", out / f"{name}.png")

    win.go("today")
    shot("today", "light")
    win.study(None)
    for _ in range(8):  # find a definition card for a nicer picture
        if win.review.card and "?" in win.review.card.front:
            break
        win.review.reveal()
        win.review.rate(3)
    win.review.reveal()
    shot("review", "dark")
    win.go("create")
    win.create.from_file(ROOT / "samples" / "computer-networks.md")
    while win.create.worker.isRunning():
        settle(5)
    settle()
    shot("create", "light", "#0D9488")
    win.go("stats")
    win.stats.simulate()
    settle(150)
    shot("stats", "dark")
    win.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
