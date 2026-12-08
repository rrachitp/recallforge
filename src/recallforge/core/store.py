"""SQLite storage: decks, cards (with their FSRS memory state) and the full review log."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .fsrs import Memory, State

SCHEMA = """
CREATE TABLE IF NOT EXISTS decks (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, description TEXT DEFAULT '', created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS cards (
  id INTEGER PRIMARY KEY, deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
  front TEXT NOT NULL, back TEXT NOT NULL, kind TEXT DEFAULT 'basic', source TEXT DEFAULT '', tags TEXT DEFAULT '',
  created REAL NOT NULL, suspended INTEGER DEFAULT 0,
  state INTEGER DEFAULT 0, step INTEGER, stability REAL, difficulty REAL, due TEXT, last_review TEXT,
  reps INTEGER DEFAULT 0, lapses INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS cards_due ON cards(due);
CREATE INDEX IF NOT EXISTS cards_deck ON cards(deck_id);
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  ts TEXT NOT NULL, rating INTEGER NOT NULL, state_before INTEGER NOT NULL, elapsed_days INTEGER,
  retrievability REAL, stability REAL, difficulty REAL, duration_ms INTEGER
);
CREATE INDEX IF NOT EXISTS reviews_card ON reviews(card_id);
CREATE INDEX IF NOT EXISTS reviews_ts ON reviews(ts);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


@dataclass
class Card:
    id: int
    deck_id: int
    front: str
    back: str
    kind: str = "basic"
    source: str = ""
    tags: str = ""
    created: float = 0.0
    suspended: bool = False
    memory: Memory = field(default_factory=Memory)


@dataclass
class Deck:
    id: int
    name: str
    description: str = ""
    created: float = 0.0


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat() if dt else None


def _dt(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # ---------------------------------------------------------- decks
    def deck(self, name: str, description: str = "") -> Deck:
        row = self.db.execute("SELECT * FROM decks WHERE name = ?", (name,)).fetchone()
        if row:
            return Deck(row["id"], row["name"], row["description"], row["created"])
        cur = self.db.execute("INSERT INTO decks(name, description, created) VALUES (?, ?, ?)",
                              (name, description, time.time()))
        self.db.commit()
        return Deck(cur.lastrowid, name, description, time.time())

    def decks(self) -> list[Deck]:
        return [Deck(r["id"], r["name"], r["description"], r["created"])
                for r in self.db.execute("SELECT * FROM decks ORDER BY name COLLATE NOCASE")]

    def rename_deck(self, deck_id: int, name: str) -> None:
        self.db.execute("UPDATE decks SET name = ? WHERE id = ?", (name, deck_id))
        self.db.commit()

    def delete_deck(self, deck_id: int) -> None:
        self.db.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
        self.db.commit()

    # ---------------------------------------------------------- cards
    def _card(self, r: sqlite3.Row) -> Card:
        m = Memory(State(r["state"]), r["step"], r["stability"], r["difficulty"], _dt(r["due"]), _dt(r["last_review"]),
                   r["reps"], r["lapses"])
        return Card(r["id"], r["deck_id"], r["front"], r["back"], r["kind"], r["source"], r["tags"], r["created"],
                    bool(r["suspended"]), m)

    def add_card(self, deck_id: int, front: str, back: str, kind: str = "basic", source: str = "", tags: str = "") -> int:
        cur = self.db.execute("INSERT INTO cards(deck_id, front, back, kind, source, tags, created) VALUES (?,?,?,?,?,?,?)",
                              (deck_id, front.strip(), back.strip(), kind, source, tags, time.time()))
        self.db.commit()
        return cur.lastrowid

    def add_cards(self, deck_id: int, cards: list[dict]) -> int:
        now = time.time()
        existing = {r[0].strip().lower() for r in self.db.execute("SELECT front FROM cards WHERE deck_id = ?", (deck_id,))}
        rows = []
        for c in cards:
            key = c["front"].strip().lower()
            if not key or key in existing:
                continue
            existing.add(key)
            rows.append((deck_id, c["front"].strip(), c["back"].strip(), c.get("kind", "basic"), c.get("source", ""),
                         c.get("tags", ""), now))
        self.db.executemany("INSERT INTO cards(deck_id, front, back, kind, source, tags, created) VALUES (?,?,?,?,?,?,?)",
                            rows)
        self.db.commit()
        return len(rows)

    def get(self, card_id: int) -> Card:
        return self._card(self.db.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone())

    def update_card(self, card_id: int, front: str, back: str, tags: str | None = None) -> None:
        if tags is None:
            self.db.execute("UPDATE cards SET front = ?, back = ? WHERE id = ?", (front, back, card_id))
        else:
            self.db.execute("UPDATE cards SET front = ?, back = ?, tags = ? WHERE id = ?", (front, back, tags, card_id))
        self.db.commit()

    def set_suspended(self, card_id: int, on: bool) -> None:
        self.db.execute("UPDATE cards SET suspended = ? WHERE id = ?", (int(on), card_id))
        self.db.commit()

    def delete_card(self, card_id: int) -> None:
        self.db.execute("DELETE FROM cards WHERE id = ?", (card_id,))
        self.db.commit()

    def save_memory(self, card_id: int, m: Memory) -> None:
        self.db.execute("UPDATE cards SET state=?, step=?, stability=?, difficulty=?, due=?, last_review=?, reps=?, "
                        "lapses=? WHERE id=?", (int(m.state), m.step, m.stability, m.difficulty, _iso(m.due),
                                                _iso(m.last_review), m.reps, m.lapses, card_id))

    def cards(self, deck_id: int | None = None, query: str = "", limit: int = 100_000) -> list[Card]:
        sql, args = "SELECT * FROM cards WHERE 1=1", []
        if deck_id is not None:
            sql += " AND deck_id = ?"
            args.append(deck_id)
        if query:
            sql += " AND (front LIKE ? OR back LIKE ? OR tags LIKE ?)"
            args += [f"%{query}%"] * 3
        sql += " ORDER BY created, id LIMIT ?"
        args.append(limit)
        return [self._card(r) for r in self.db.execute(sql, args)]

    def due_cards(self, now: datetime, deck_id: int | None = None, limit: int = 1000) -> list[Card]:
        sql = "SELECT * FROM cards WHERE suspended = 0 AND state != 0 AND due <= ?"
        args: list = [_iso(now)]
        if deck_id is not None:
            sql += " AND deck_id = ?"
            args.append(deck_id)
        sql += " ORDER BY due LIMIT ?"
        args.append(limit)
        return [self._card(r) for r in self.db.execute(sql, args)]

    def new_cards(self, deck_id: int | None = None, limit: int = 20) -> list[Card]:
        sql, args = "SELECT * FROM cards WHERE suspended = 0 AND state = 0", []
        if deck_id is not None:
            sql += " AND deck_id = ?"
            args.append(deck_id)
        sql += " ORDER BY created, id LIMIT ?"
        args.append(limit)
        return [self._card(r) for r in self.db.execute(sql, args)]

    def counts(self, deck_id: int | None = None) -> dict[str, int]:
        sql = "SELECT state, suspended, COUNT(*) FROM cards" + (" WHERE deck_id = ?" if deck_id is not None else "") + \
              " GROUP BY state, suspended"
        out = {"new": 0, "learning": 0, "review": 0, "relearning": 0, "suspended": 0, "total": 0}
        for state, susp, n in self.db.execute(sql, [deck_id] if deck_id is not None else []):
            out["total"] += n
            if susp:
                out["suspended"] += n
            else:
                out[State(state).name.lower()] += n
        return out

    # ---------------------------------------------------------- reviews
    def log_review(self, card_id: int, ts: datetime, rating: int, state_before: State, elapsed_days: int | None,
                   retrievability: float, m: Memory, duration_ms: int | None = None) -> int:
        cur = self.db.execute("INSERT INTO reviews(card_id, ts, rating, state_before, elapsed_days, retrievability, "
                              "stability, difficulty, duration_ms) VALUES (?,?,?,?,?,?,?,?,?)",
                              (card_id, _iso(ts), int(rating), int(state_before), elapsed_days, retrievability,
                               m.stability, m.difficulty, duration_ms))
        return cur.lastrowid

    def commit(self) -> None:
        self.db.commit()

    def reviews(self, since: datetime | None = None) -> list[sqlite3.Row]:
        if since:
            return list(self.db.execute("SELECT * FROM reviews WHERE ts >= ? ORDER BY ts", (_iso(since),)))
        return list(self.db.execute("SELECT * FROM reviews ORDER BY ts"))

    def delete_review(self, review_id: int) -> None:
        self.db.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
        self.db.commit()

    # ---------------------------------------------------------- meta
    def get_meta(self, key: str, default=None):
        r = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return json.loads(r[0]) if r else default

    def set_meta(self, key: str, value) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, json.dumps(value)))
        self.db.commit()

    # ---------------------------------------------------------- import / export
    def export_csv(self, deck_id: int | None = None) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["front", "back", "tags", "deck"])
        names = {d.id: d.name for d in self.decks()}
        for c in self.cards(deck_id):
            w.writerow([c.front, c.back, c.tags, names.get(c.deck_id, "")])
        return buf.getvalue()

    def import_delimited(self, deck_id: int, text: str) -> int:
        """Anki 'Notes in Plain Text' (tab separated) or CSV with front, back[, tags] columns."""
        lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
        if not lines:
            return 0
        delim = "\t" if "\t" in lines[0] else ("," if "," in lines[0] else ";")
        rows = list(csv.reader(lines, delimiter=delim))
        if rows and [x.strip().lower() for x in rows[0][:2]] == ["front", "back"]:
            rows = rows[1:]
        cards = [{"front": r[0], "back": r[1], "tags": r[2] if len(r) > 2 else "", "source": "import"}
                 for r in rows if len(r) >= 2]
        return self.add_cards(deck_id, cards)
