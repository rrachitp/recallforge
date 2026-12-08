"""Measurements behind the README: definition extraction accuracy, FSRS reference check, workload simulation."""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .fsrs import FSRS, Memory, Rating
from .generate import find_definition
from .simulate import simulate


def _version(pkg: str) -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(pkg)
    except PackageNotFoundError:
        return "?"


def eval_definitions(path: Path) -> dict:
    """Precision / recall of the offline definition finder on labelled sentences (term or null)."""
    tp = fp = fn = 0
    errors = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        r = find_definition(d["sentence"])
        term = (d["term"] or "").lower()
        if term.split(" ", 1)[0] in ("a", "an") and " " in term:
            term = term.split(" ", 1)[1]
        ok = r is not None and bool(term) and term in r.front.lower()
        if d["term"] and ok:
            tp += 1
        elif d["term"]:
            fn += 1
            errors.append(("missed", d["sentence"]))
        elif r is not None:
            fp += 1
            errors.append(("false", d["sentence"]))
    p, rc = tp / max(1, tp + fp), tp / max(1, tp + fn)
    return {"precision": round(p, 3), "recall": round(rc, 3), "f1": round(2 * p * rc / max(1e-9, p + rc), 3),
            "tp": tp, "fp": fp, "fn": fn, "errors": errors}


def reference_check(n_cards: int = 400, seed: int = 1) -> dict:
    """Replay random review histories through this FSRS and the reference package (``pip install fsrs``)."""
    import fsrs as ref  # optional, dev dependency

    rng = random.Random(seed)
    mine, theirs = FSRS(), ref.Scheduler(enable_fuzzing=False)
    worst_s = worst_d = 0.0
    reviews = mismatched_due = 0
    for _ in range(n_cards):
        now = datetime(2026, 1, 1, 9, tzinfo=timezone.utc) + timedelta(minutes=rng.randint(0, 10_000))
        m, c = Memory(), ref.Card()
        for _ in range(rng.randint(1, 25)):
            r = rng.choices([1, 2, 3, 4], weights=[2, 2, 6, 1])[0]
            m, _ = mine.review(m, Rating(r), now)
            c, _ = theirs.review_card(c, ref.Rating(r), now)
            reviews += 1
            worst_s = max(worst_s, abs(m.stability - c.stability) / c.stability)
            worst_d = max(worst_d, abs(m.difficulty - c.difficulty))
            mismatched_due += int(m.due != c.due or int(m.state) != int(c.state))
            now += max((m.due - now) * rng.choice([0.3, 1.0, 1.0, 1.7, 3.0]), timedelta(minutes=1))
    return {"cards": n_cards, "reviews": reviews, "max_rel_stability_diff": worst_s, "max_difficulty_diff": worst_d,
            "due_or_state_mismatches": mismatched_due, "reference_version": _version("fsrs")}


def workload_table(days: int = 365, new_per_day: int = 20, seeds: int = 5) -> list[dict]:
    """Average over ``seeds`` runs: reviews/day, measured recall and cards known for FSRS targets and SM-2."""
    rows = []
    for name, target in [("fsrs", t) for t in (0.8, 0.85, 0.9, 0.95)] + [("sm2", 0.9)]:
        res = [simulate(target, days, new_per_day, name, seed) for seed in range(seeds)]
        rows.append({"scheduler": "SM-2" if name == "sm2" else f"FSRS @ {target:.2f}",
                     "reviews_per_day": round(sum(r.mean_reviews for r in res) / seeds, 1),
                     "recall_rate": round(sum(r.recall_rate for r in res) / seeds, 3),
                     "cards_known": round(sum(r.memorized for r in res) / seeds),
                     "known_per_100_reviews": round(sum(r.efficiency for r in res) / seeds, 2)})
    return rows
