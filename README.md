# RecallForge: remember what you study

RecallForge is a Windows spaced-repetition app. It turns your **PDFs, notes and lecture transcripts into flashcards**, then schedules every review with **FSRS-6**, the modern algorithm behind newer Anki versions, **implemented from scratch** and checked against the reference implementation. Study a few minutes a day and review each card just before you would forget it.

![CI](https://github.com/rrachitp/recallforge/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

| Today (light) | Review with next intervals (dark) |
|---|---|
| ![today](docs/screenshots/today.png) | ![review](docs/screenshots/review.png) |
| **Create cards from notes (light)** | **Stats, calibration and simulation (dark)** |
| ![create](docs/screenshots/create.png) | ![stats](docs/screenshots/stats.png) |

*The screenshots use a demo collection with six weeks of simulated study (`tools/screenshots.py`).*

## Features

| | |
|---|---|
| **FSRS-6 from scratch** | All 21 parameters, the power forgetting curve, short-term (same-day) stability, learning and relearning steps, desired retention and maximum interval, in ~200 lines of plain Python ([`core/fsrs.py`](src/recallforge/core/fsrs.py)). It gives **the same results as the reference `fsrs` package** ([see results](#results)) |
| **Card generation** | Drop a PDF, Markdown or text notes, or a YouTube / lecture `.vtt` / `.srt` transcript. Offline rules find **definitions** (*"TCP is a…"* → *What is TCP?*), **lists** (*"The seven layers of the OSI model are…"*) and **cloze** facts (numbers, terms, acronyms). With Ollama, OpenAI, Anthropic or any OpenAI-compatible server, a model writes cards following the minimum-information principle |
| **Review queue** | Every generated card is shown in an editable table. Nothing is added until you approve it, and duplicates are skipped |
| **Study** | Space to reveal, 1-4 to rate, with the next interval shown on every button. Undo with Ctrl+Z, edit in place, suspend. Learning cards come first, there are daily limits for new cards and reviews, and the day rolls over at 4 am like Anki |
| **Stats** | Reviews per day, a 12-week heat map, a 21-day forecast, and **calibration**: FSRS's predicted recall against what you actually remembered, with log loss and RMSE |
| **Workload simulator** | *"What does 95% retention cost compared with 90%?"* A vectorised simulation of a year of study, also compared with classic SM-2 |
| **Your data** | One SQLite file, CSV import and export (works with Anki's "Notes in Plain Text" export), and a full review log |
| **Desktop UI** | PySide6 with Material You dynamic colour: light, dark or system mode, 12 accents, a custom accent or **your Windows accent colour**, and a title bar that follows the theme |

## How FSRS works (short version)

Each card has a **stability** *S* (days until recall probability falls to 90%) and a **difficulty** *D* (1-10). Recall probability after *t* days is

R(t) = (1 + F · t / S)<sup>−w₂₀</sup>, with F = 0.9<sup>−1/w₂₀</sup> − 1 (so R(S) = 0.9).

A successful review multiplies *S* by a factor that is larger when the card is easy (low *D*), when *S* is still small, and when you recalled it at a **low** R (a hard-won success teaches more). A lapse shrinks *S* according to the forget formula. The next review is scheduled when R would fall to your **desired retention**. The 21 default weights come from FSRS-6, which was fitted on hundreds of millions of Anki reviews.

## Architecture

```mermaid
flowchart LR
    subgraph Create
      P[PDF · Markdown · TXT] --> I[Ingest<br/>sections + clean text]
      V[.vtt / .srt transcript] --> I
      T[Pasted text] --> I
      I --> G{Generator}
      G -->|offline| R1[Definitions · lists · cloze]
      G -->|LLM| R2[Ollama · OpenAI · Anthropic<br/>JSON cards]
      R1 & R2 --> Q[Review queue<br/>edit · untick · dedupe]
    end
    Q --> DB[(SQLite<br/>decks · cards · memory · review log)]
    DB --> S[Study queue<br/>learning → due → new]
    S --> F[FSRS-6<br/>stability · difficulty · R]
    F --> DB
    DB --> ST[Stats<br/>forecast · heat map · calibration]
    F --> SIM[Simulator<br/>retention vs workload]
```

## Quick start (Windows)

```bat
git clone https://github.com/rrachitp/recallforge.git
cd recallforge
setup.bat      :: creates .venv and installs dependencies
run.bat        :: launches the app
```

Click **Load sample deck** on the Today page to get 19 computer-networks cards, or open **Create** and drop your own notes.

| Goal | Do this |
|---|---|
| Better cards from free-form text | Install [Ollama](https://ollama.com), run `ollama pull qwen2.5:7b`, then choose **Ollama** under Settings → Card generation |
| Move cards from Anki | In Anki: File → Export → *Notes in Plain Text*, then Cards → **Import CSV…** |
| Standalone app | `build_exe.bat` → `dist\RecallForge\RecallForge.exe` |

## CLI

```bash
python -m recallforge make lecture-03.pdf --deck "Operating systems"
python -m recallforge make notes.md --deck "Biology" --offline --dry-run
python -m recallforge import anki-export.txt --deck "Spanish"
python -m recallforge study --deck "Biology"        # review in the terminal
python -m recallforge stats
python -m recallforge simulate --days 365 --new 20
python -m recallforge verify                         # needs: pip install fsrs
python -m recallforge eval-definitions eval/definitions_heldout.jsonl
```

## Results

**FSRS correctness** (`python -m recallforge verify`, also run in CI as `tests/test_fsrs_reference.py`): 400 random cards with 5,296 reviews (random ratings, and reviews taken early, on time, late or on the same day) were replayed through RecallForge's FSRS and the reference package **`fsrs` 6.3.4** with fuzzing off.

| Check | Result |
|---|---|
| State and learning step after every review | identical (0 mismatches) |
| Due date after every review | identical (0 mismatches) |
| Largest relative difference in stability | 5.8 × 10⁻¹⁵ (floating-point rounding) |
| Largest difference in difficulty | 4.4 × 10⁻¹⁵ |

**Workload simulation** (`python -m recallforge simulate`): a year of 20 new cards a day, averaged over 5 runs. Recall at each review is drawn from the FSRS memory model itself, so this shows **trade-offs under that model**. It does not prove FSRS beats SM-2 for real people; the [open-spaced-repetition benchmark](https://github.com/open-spaced-repetition/srs-benchmark) is the place for that.

| Scheduler | Reviews per day | Recalled at review | Cards known after a year | Known per 100 reviews |
|---|---|---|---|---|
| FSRS @ 0.80 | 104.3 | 79.4% | 6,509 | 17.1 |
| FSRS @ 0.85 | 123.6 | 84.2% | 6,727 | 14.9 |
| **FSRS @ 0.90** | **158.3** | 88.9% | **6,925** | 12.0 |
| FSRS @ 0.95 | 248.4 | 93.8% | 7,108 | 7.8 |
| SM-2 (old Anki) | 173.4 | 90.7% | 6,917 | 10.9 |

Going from 90% to 95% retention costs about **57% more reviews** for **3% more cards known**. In this model, FSRS at 0.90 knows as many cards as SM-2 with about 9% fewer reviews.

**Definition finder** (`eval-definitions`): labelled sentences with the expected term, or no definition, in [`eval/`](eval/).

| Set | Precision | Recall | F1 |
|---|---|---|---|
| Development (42 sentences, used while writing the patterns) | 1.00 | 1.00 | 1.00 |
| **Held-out** (20 sentences, written afterwards) | **0.82** | **0.90** | **0.86** |

The held-out misses show the limits of the patterns. *"Isotopes are atoms of…"* has no article, so it is missed. *"Today is the last day…"* looks like a definition, so it is a false positive. Use an LLM for free-form text.

## Project structure

```
recallforge/
├── src/recallforge/
│   ├── core/
│   │   ├── fsrs.py         # FSRS-6 model + scheduler (from scratch)
│   │   ├── store.py        # SQLite: decks, cards, memory state, review log, CSV import/export
│   │   ├── engine.py       # study queue, answer/undo, day boundary, stats, calibration
│   │   ├── ingest.py       # PDF / Markdown / text / VTT-SRT → sections
│   │   ├── generate.py     # definition, list and cloze rules + LLM generator
│   │   ├── simulate.py     # vectorised workload simulator (FSRS vs SM-2)
│   │   ├── evaluation.py   # reference check, workload table, definition P/R
│   │   └── llm.py          # Ollama / OpenAI / Anthropic over plain HTTP
│   ├── ui/                 # PySide6 app: Today, Review, Cards, Create, Stats, Settings + shared kit
│   └── __main__.py         # no args = GUI, args = CLI
├── eval/                   # labelled definition sentences (dev + held-out)
├── samples/computer-networks.md
├── tools/screenshots.py
└── tests/                  # pytest, incl. the reference comparison and an off-screen UI test
```

## Design notes

- **Reference-checked, not reference-imported.** The scheduler is written from the published formulas so it can be read and changed, and the `fsrs` package is only a *development* dependency used to prove the two agree to floating-point precision. Due dates use whole elapsed days exactly like the reference, so a card's history means the same thing in both.
- **Immutable memory state.** `FSRS.review()` returns a new `Memory` and the R just before the review. The store saves both the state and a review log row, so undo is a simple restore, and calibration can be computed later from the logged predictions.
- **Calibration you can see.** RecallForge plots predicted against actual recall on your own long-term reviews, with log loss and binned RMSE (the open-spaced-repetition benchmark's metrics). That tells you whether your desired retention is being met before you think about tuning parameters.
- **A simulator instead of a guess.** People often push retention to 95%+. The simulator shows the cost in reviews per day, and the numbers above make the trade-off concrete.
- **Generated cards are proposals.** Rules are precise on textbook-style sentences but miss free-form prose; LLM cards read better but can be wrong. Both land in an editable review queue, and nothing is saved until you approve it.
- **Limitations.** No parameter optimiser yet: everyone uses the FSRS-6 default weights, which work well for most people (planned, see [FUTURE_ADDONS.md](FUTURE_ADDONS.md)). No images or audio on cards, and no sync.

## Development

```bash
pip install -r requirements-dev.txt      # includes fsrs, the reference implementation for the tests
ruff check src tests tools
pytest -q
python tools/screenshots.py docs/screenshots
```

CI runs lint and tests on Windows and Ubuntu with Python 3.11 and 3.12, plus `pip-audit`. Dependabot proposes grouped minor and patch updates every month.

## Licence

MIT © rrachitp. FSRS is by the [open-spaced-repetition](https://github.com/open-spaced-repetition) project; the default parameters are theirs.
