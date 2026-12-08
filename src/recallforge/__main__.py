"""RecallForge command line.

    python -m recallforge                                   # launch the desktop app
    python -m recallforge decks
    python -m recallforge make notes.pdf --deck "Networks"  # generate cards (offline or with your LLM)
    python -m recallforge import cards.csv --deck "Spanish" # CSV / Anki plain-text export (front, back[, tags])
    python -m recallforge export --deck "Networks" --out cards.csv
    python -m recallforge study --deck "Networks"           # review in the terminal
    python -m recallforge stats
    python -m recallforge simulate --days 365 --new 20      # reviews/day vs desired retention
    python -m recallforge verify                            # compare FSRS with the reference package
    python -m recallforge eval-definitions eval/definitions_heldout.jsonl
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path


def _cli(argv: list[str]) -> int:
    from .core.engine import Engine
    from .core.fsrs import Rating, fmt_interval

    p = argparse.ArgumentParser(prog="recallforge", description="Spaced repetition with FSRS-6.")
    p.add_argument("--home", help="Data folder (default: %%APPDATA%%\\RecallForge or ~/.recallforge)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("decks", help="List decks with counts")
    pm = sub.add_parser("make", help="Generate cards from a PDF, Markdown/text file or .vtt/.srt transcript")
    pm.add_argument("file")
    pm.add_argument("--deck", required=True)
    pm.add_argument("--offline", action="store_true", help="Ignore the configured LLM")
    pm.add_argument("--dry-run", action="store_true")
    pi = sub.add_parser("import", help="Import CSV / tab-separated cards")
    pi.add_argument("file")
    pi.add_argument("--deck", required=True)
    pe = sub.add_parser("export", help="Export cards as CSV")
    pe.add_argument("--deck")
    pe.add_argument("--out", required=True)
    ps = sub.add_parser("study", help="Review due cards in the terminal")
    ps.add_argument("--deck")
    sub.add_parser("stats", help="Counts, streak and calibration")
    pv = sub.add_parser("simulate", help="Workload vs desired retention (model-based)")
    pv.add_argument("--days", type=int, default=365)
    pv.add_argument("--new", type=int, default=20)
    sub.add_parser("verify", help="Check FSRS against the reference implementation (pip install fsrs)")
    pd = sub.add_parser("eval-definitions", help="Precision/recall of the definition finder")
    pd.add_argument("file")
    args = p.parse_args(argv)
    eng = Engine(home=args.home)

    def deck_id(name):
        if not name:
            return None
        return eng.store.deck(name).id

    if args.cmd == "decks":
        for d in eng.store.decks():
            c = eng.store.counts(d.id)
            q = eng.queue_counts(d.id)
            print(f"{d.name:<30} {c['total']:>5} cards · due {q['review'] + q['learning']:>4} · new {c['new']:>4}")
    elif args.cmd == "make":
        secs = eng.sections_from_file(Path(args.file))
        drafts = eng.generate(secs, progress=lambda i, n, t: print(f"[{i + 1}/{n}] {t[:60]}"), use_llm=not args.offline)
        for d in drafts:
            print(f"- [{d.why}] {d.front}\n    -> {d.back.splitlines()[0][:100]}")
        if not args.dry_run:
            print(f"Added {eng.add_drafts(args.deck, drafts)} new cards to '{args.deck}'.")
    elif args.cmd == "import":
        n = eng.store.import_delimited(eng.store.deck(args.deck).id, Path(args.file).read_text(encoding="utf-8"))
        print(f"Imported {n} cards.")
    elif args.cmd == "export":
        Path(args.out).write_text(eng.store.export_csv(deck_id(args.deck)), encoding="utf-8")
        print(f"Wrote {args.out}")
    elif args.cmd == "study":
        did = deck_id(args.deck)
        done = 0
        while True:
            card = eng.next_card(did)
            if card is None:
                print(f"Done for now. {done} reviews.")
                break
            print("\n" + "=" * 60 + f"\n{card.front}\n")
            input("  [Enter] show answer ")
            print(f"{card.back}\n")
            iv = eng.intervals(card)
            print("  " + "   ".join(f"{r.value}) {r.name.title()} ({fmt_interval(iv[r])})" for r in Rating) + "   q) quit")
            t0 = time.time()
            choice = input("  > ").strip().lower()
            if choice == "q":
                break
            if choice in ("1", "2", "3", "4"):
                eng.answer(card, Rating(int(choice)), duration_ms=int((time.time() - t0) * 1000))
                done += 1
    elif args.cmd == "stats":
        c = eng.store.counts()
        print(f"Cards: {c['total']} (new {c['new']}, learning {c['learning'] + c['relearning']}, review {c['review']}, "
              f"suspended {c['suspended']})")
        print(f"Streak: {eng.streak()} days")
        cal = eng.calibration()
        if cal["n"]:
            print(f"Calibration on {cal['n']} reviews: log loss {cal['log_loss']}, RMSE (bins) {cal['rmse_bins']}, "
                  f"true retention {cal['true_retention']}")
    elif args.cmd == "simulate":
        from .core.evaluation import workload_table

        print(f"{'scheduler':<14} {'reviews/day':>11} {'recall':>7} {'cards known':>12} {'known/100 rev':>14}")
        for r in workload_table(args.days, args.new):
            print(f"{r['scheduler']:<14} {r['reviews_per_day']:>11} {r['recall_rate']:>7} {r['cards_known']:>12} "
                  f"{r['known_per_100_reviews']:>14}")
    elif args.cmd == "verify":
        from .core.evaluation import reference_check

        print(reference_check())
    elif args.cmd == "eval-definitions":
        from .core.evaluation import eval_definitions

        r = eval_definitions(Path(args.file))
        print({k: v for k, v in r.items() if k != "errors"})
        for kind, s in r["errors"]:
            print(f"  {kind}: {s}")
    return 0


def main() -> int:
    if len(sys.argv) > 1:
        return _cli(sys.argv[1:])
    from .ui.app import main as gui_main

    return gui_main()


if __name__ == "__main__":
    sys.exit(main())
