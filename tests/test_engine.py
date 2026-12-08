from datetime import datetime, timedelta, timezone

from recallforge.config import Settings
from recallforge.core.engine import Engine, parse_steps
from recallforge.core.fsrs import Memory, Rating, State
from recallforge.core.simulate import simulate


def _eng(home, **kw):
    return Engine(Settings(**kw), home)


def test_queue_new_limit_learning_first_and_undo(home):
    eng = _eng(home, new_per_day=2)
    d = eng.store.deck("Bio")
    for i in range(5):
        eng.store.add_card(d.id, f"Q{i}", f"A{i}")
    assert eng.queue_counts() == {"new": 2, "learning": 0, "review": 0}
    c = eng.next_card()
    assert c.front == "Q0"
    m = eng.answer(c, Rating.GOOD)
    assert m.state == State.LEARNING
    c2 = eng.next_card()
    assert c2.front == "Q1"  # Q0 is due in 10 minutes
    eng.answer(c2, Rating.EASY)
    nxt = eng.next_card()
    assert nxt.front == "Q0"  # learn-ahead: nothing else left today
    assert eng.queue_counts()["new"] == 0
    assert eng.undo() == c2.id
    assert eng.store.get(c2.id).memory.state == State.NEW and eng.queue_counts()["new"] == 1
    assert len(eng.store.reviews()) == 1


def test_review_history_stats_and_calibration(home):
    eng = _eng(home)
    d = eng.store.deck("Hist")
    ids = [eng.store.add_card(d.id, f"Q{i}", f"A{i}") for i in range(30)]
    now = datetime.now(timezone.utc) - timedelta(days=60)
    for k, cid in enumerate(ids):
        t = now
        for step in range(6):
            card = eng.store.get(cid)
            rating = Rating.AGAIN if (k + step) % 7 == 0 else Rating.GOOD
            m = eng.answer(card, rating, now=t)
            t = m.due if m.due > t else t + timedelta(minutes=10)
            if t > datetime.now(timezone.utc):
                break
    cal = eng.calibration()
    assert cal["n"] > 20 and 0 < cal["log_loss"] < 2 and cal["bins"]
    assert sum(eng.forecast(400)) == 30
    m, labels = eng.heatmap(16)
    assert len(m) == 7 and len(m[0]) == 16
    assert eng.reviews_per_day(90)[-1][1] >= 0


def test_streak(home):
    eng = _eng(home)
    d = eng.store.deck("S")
    cid = eng.store.add_card(d.id, "q", "a")
    now = datetime.now(timezone.utc)
    for back in (2, 1, 0):
        eng.answer(eng.store.get(cid), Rating.GOOD, now=now - timedelta(days=back))
    assert eng.streak() == 3


def test_csv_roundtrip_and_duplicates(home):
    eng = _eng(home)
    d = eng.store.deck("Spanish")
    n = eng.store.import_delimited(d.id, "front,back,tags\nperro,dog,animals\ngato,cat,animals\nperro,dog,\n")
    assert n == 2
    n2 = eng.store.import_delimited(d.id, "casa\thouse\n")
    assert n2 == 1
    csv_text = eng.store.export_csv(d.id)
    assert "gato,cat,animals,Spanish" in csv_text
    assert eng.store.counts(d.id)["new"] == 3


def test_parse_steps_and_settings(home):
    assert [s.total_seconds() for s in parse_steps("30s 1m 2h 1d")] == [30, 60, 7200, 86400]
    eng = _eng(home, desired_retention=0.8)
    assert eng.fsrs.desired_retention == 0.8
    eng.settings.desired_retention = 0.95
    eng.save_settings()
    assert Engine(home=home).fsrs.desired_retention == 0.95


def test_suspend_and_reset(home):
    eng = _eng(home)
    d = eng.store.deck("X")
    cid = eng.store.add_card(d.id, "q", "a")
    eng.answer(eng.store.get(cid), Rating.EASY)
    eng.reset_card(cid)
    assert eng.store.get(cid).memory == Memory()
    eng.store.set_suspended(cid, True)
    assert eng.next_card() is None and eng.store.counts()["suspended"] == 1


def test_simulator_tradeoff():
    lo = simulate(0.8, days=120, new_per_day=10)
    hi = simulate(0.95, days=120, new_per_day=10)
    assert hi.mean_reviews > lo.mean_reviews and hi.memorized > lo.memorized
    assert abs(hi.recall_rate - 0.95) < 0.03 and abs(lo.recall_rate - 0.8) < 0.03
    sm2 = simulate(0.9, days=120, new_per_day=10, scheduler="sm2")
    assert sm2.total_reviews > 0
