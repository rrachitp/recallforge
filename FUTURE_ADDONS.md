# Future add-ons

A backlog written so a contributor (human or AI) can pick an item up without extra context.

## How to work on this repo

1. Read `README.md`, then `src/recallforge/core/fsrs.py`, `core/engine.py` and `core/store.py`.
2. Layering: `core/` never imports Qt. The UI only calls `Engine` / `Store` methods; long jobs (generation,
   simulation) run in `Worker` threads.
3. Scheduling changes must keep `tests/test_fsrs_reference.py` green: RecallForge's FSRS must keep matching the
   reference `fsrs` package (fuzzing off). If you add fuzzing or a new feature, put it behind an option and keep
   the exact path.
4. Schema changes: add columns with `ALTER TABLE ... ADD COLUMN` guarded by a `PRAGMA user_version` check in
   `Store.__init__`; never break existing databases.
5. Definition of done: `ruff check src tests tools` and `pytest -q` clean; new behaviour tested; any README number
   produced by a command shown next to it; screenshots regenerated with `python tools/screenshots.py`.

Priorities: **P1** next release, **P2** soon, **P3** later.

## P1

### F1. Personal FSRS parameters (optimiser)
- **Why:** default weights are good; weights fitted to your own history are better (lower log loss).
- **Where:** new `core/optimize.py`; button on the Stats page; `Settings.parameters` (21 floats, default = FSRS-6).
- **Approach:** rebuild each card's history from the `reviews` table, run the FSRS forward pass in NumPy, and
  minimise binary cross-entropy of R against recall with finite-difference gradients + Adam, clamping to the
  reference parameter bounds. Use a time-based split (first 80% of days to fit, last 20% to evaluate).
- **Done when:** on a synthetic history generated with non-default weights, the optimiser recovers weights whose
  held-out log loss beats the defaults; the UI shows before/after log loss and only applies the new weights if
  they are better.

### F2. Anki .apkg import
- **Why:** most students already have decks in Anki.
- **Where:** `core/anki.py`. An `.apkg` is a zip with `collection.anki21` (SQLite) and media.
- **Approach:** read `notes` (fields split by `\x1f`) and `cards`; map Basic and Cloze note types; optionally import
  the review log (`revlog`) and replay it through FSRS so existing progress is kept.
- **Done when:** a small fixture `.apkg` imports with the right card count and replayed memory states.

### F3. Images and LaTeX on cards
- Store media in `home/media/`, render `<img>` and `$...$` (via a bundled KaTeX in a `QWebEngineView`, or
  matplotlib mathtext to PNG) on the review page. Keep the CSV export text-only with references.

## P2

### F4. Load balancing and "easy days"
- Spread due dates within the fuzz range to flatten the forecast; let users mark days with fewer reviews.
  Must stay off by default so the reference test still passes.

### F5. Card quality checks
- Flag cards whose answer is longer than ~25 words, cards with several facts ("and" lists), and near-duplicates
  (TF-IDF cosine > 0.85) in the review queue.

### F6. Generation evaluation with an LLM
- Extend `eval/` with source paragraphs and reference cards; score generated cards for coverage and correctness
  with a rubric, comparing the offline rules with Ollama models.

## P3

### F7. Sync through a folder (OneDrive / Google Drive) with last-writer-wins per card
### F8. Text-to-speech for language decks (Windows SAPI voices)
### F9. Mobile companion (read-only export to a static HTML study page)
