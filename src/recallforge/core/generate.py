"""Flashcard generation from study material.

Offline generator (no model needed):

* **Definitions** - "TCP is a connection-oriented protocol that..." -> *What is TCP?*
  Also "X refers to / means / is defined as / is called ..." patterns.
* **Lists** - "The three types of RAID are ..." -> *What are the three types of RAID?*
* **Cloze** - important sentences (TF-IDF weight, numbers, terms from headings) with their key term blanked.

LLM generator: each section is sent with instructions that follow the *minimum information principle*
(one fact per card, short answers, only facts in the text). Output is JSON, validated, and every card goes to a
review queue before it is saved.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from .ingest import Section, sentences
from .llm import complete_json

PRONOUNS = {"it", "this", "these", "that", "those", "they", "there", "he", "she", "we", "you", "i", "which", "what",
            "here", "one", "each", "such", "its", "our", "their", "his", "her", "some", "many", "most", "all", "both",
            "the result", "the problem", "the answer", "the idea", "the goal", "the point", "the reason", "the main"}
STOP = set("""a an the of to in on for and or but is are was were be been being with by as at from that this these those
it its into than then so such not no can may might will would should could also which who whom what when where why
how there their they them we our you your he she his her i me my more most many much very just only each other some
any all both few""".split())
NUM_WORDS = r"(?:two|three|four|five|six|seven|eight|nine|ten|\d+)"
GROUPS = r"(?:types|kinds|layers|stages|steps|phases|parts|components|categories|classes|levels|principles|properties|" \
         r"forms|states|modes|rules|laws|elements|pillars|methods|ways)"


@dataclass
class Draft:
    front: str
    back: str
    kind: str = "basic"       # basic | cloze
    source: str = ""
    why: str = ""             # which rule or model produced it


# ---------------------------------------------------------------- definitions

DEF_IS = re.compile(r"^(?P<term>(?:[A-Z][\w+#./-]*|[a-z][\w+#./-]*)(?:[ -][\w+#./()-]+){0,5}?)\s+(?P<verb>is|are|was|were)\s+"
                    r"(?P<def>(?:a|an|the|one of the)\s+.{8,})$")
DEF_VERB = re.compile(r"^(?P<term>[\w+#./()-]+(?:[ -][\w+#./()-]+){0,5}?)\s+(?P<verb>refers to|means|is defined as|"
                      r"are defined as|describes|stands for|is known as|is called)\s+(?P<def>.{6,})$", re.I)
CALLED = re.compile(r"^(?P<def>.{12,}?),?\s+(?:is|are)\s+(?:called|known as|termed)\s+(?P<term>[\w+#./ -]{2,40}?)\.?$", re.I)
LIST = re.compile(rf"^(?P<head>(?:The|There are)\s+(?P<n>{NUM_WORDS})\s+(?P<group>{GROUPS})\s+(?:of|in)\s+"
                  rf"(?P<topic>[^,:]{{3,60}}?))\s*(?:are|is|include|:)\s*:?\s*(?P<items>.+)$", re.I)


def _term_ok(term: str) -> bool:
    t = term.strip().lower()
    words = t.split()
    if words and words[0] in ("a", "an") and len(words) > 1:
        words = words[1:]
        t = " ".join(words)
    if not words or len(words) > 6 or t in PRONOUNS or words[0] in PRONOUNS or words[0] in STOP - {"the"}:
        return False
    if words[0] == "the" and (len(words) == 1 or " ".join(words[:2]) in PRONOUNS):
        return False
    return not re.search(r"\d{3,}", t)


def _term_for_question(term: str) -> str:
    """'A hash table' -> 'a hash table', 'The OSI model' -> 'the OSI model', keep acronyms and names."""
    words = term.strip().split()
    if not words:
        return ""
    w0 = words[0]
    title = w0[:1].isupper() and w0[1:].islower()
    common_noun = len(words) == 1 and len(w0) > 3 and re.search(
        r"(?:tion|sion|ment|ness|ity|ance|ence|ing|ism|sis|ure|age|ics|ogy|cy|ty|[^s]s)$", w0) is not None
    if w0 in ("A", "An", "The") or (title and ((len(words) > 1 and words[1][:1].islower()) or common_noun)):
        words[0] = w0.lower()
    return " ".join(words)


def _strip_end(s: str) -> str:
    return s.strip().rstrip(".;:").strip()


def find_definition(sentence: str) -> Draft | None:
    s = _strip_end(sentence)
    m = DEF_IS.match(s)
    if m and _term_ok(m.group("term")):
        term = _term_for_question(m.group("term"))
        q = f"What {m.group('verb')} {term}?"
        return Draft(q, _cap(m.group("def")), "basic", why="definition")
    m = DEF_VERB.match(s)
    if m and _term_ok(m.group("term")):
        term, verb = _term_for_question(m.group("term")), m.group("verb").lower()
        q = {"means": f"What does {term} mean?", "refers to": f"What does {term} refer to?",
             "stands for": f"What does {term} stand for?", "is called": f"What is {term} called?",
             "is known as": f"What is {term} known as?", "describes": f"What does {term} describe?",
             "are defined as": f"What are {term}?"}.get(verb, f"What is {term}?")
        return Draft(q, _cap(m.group("def")), "basic", why="definition")
    m = CALLED.match(s)
    if m and _term_ok(m.group("term")) and not m.group("def").lower().startswith(tuple(PRONOUNS)):
        return Draft(f"What is {m.group('def').strip()[0].lower() + m.group('def').strip()[1:]} called?",
                     _cap(m.group("term")), "basic", why="naming")
    return None


def find_list(sentence: str) -> Draft | None:
    m = LIST.match(_strip_end(sentence))
    if not m:
        return None
    items = m.group("items")
    if items.count(",") < 1 and " and " not in items:
        return None
    q = f"What are the {m.group('n')} {m.group('group')} of {m.group('topic').strip()}?"
    return Draft(q, _cap(items), "basic", why="list")


def _cap(s: str) -> str:
    s = _strip_end(s)
    return s[:1].upper() + s[1:] if s else s


# ---------------------------------------------------------------- cloze

def _words(s: str) -> list[str]:
    return [w for w in re.findall(r"[A-Za-z][A-Za-z0-9+#-]*", s) if w.lower() not in STOP and len(w) > 2]


def _candidates(sentence: str) -> list[str]:
    """Spans worth blanking: numbers with units/years, multi-word Capitalised terms, ALLCAPS acronyms."""
    c = re.findall(r"\b\d[\d,.]*\s?(?:%|percent|ms|s|seconds|minutes|hours|days|years|bits?|bytes?|KB|MB|GB|TB|Hz|"
                   r"kHz|MHz|GHz|km|m|cm|mm|kg|g|°C|K|V|W|A)\b", sentence)
    c += re.findall(r"\b(?:1[5-9]\d\d|20\d\d)\b", sentence)
    c += [m for m in re.findall(r"\b[A-Z]{2,}[0-9]?s?\b", sentence)]
    c += [m.strip() for m in re.findall(r"(?<!^)(?<![.!?]\s)\b(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b", sentence)]
    return list(dict.fromkeys(x for x in c if x))


def cloze_cards(secs: list[Section], limit: int, used: set[str]) -> list[Draft]:
    docs = [(s, sent) for s in secs for sent in sentences(s.text)]
    if not docs:
        return []
    df = Counter(w.lower() for _, sent in docs for w in set(_words(sent)))
    n = len(docs)
    heading_words = {w.lower() for s in secs for w in _words(s.title)}
    scored = []
    for sec, sent in docs:
        if sent in used or len(sent.split()) < 7 or len(sent.split()) > 40 or sent.endswith("?"):
            continue
        cands = _candidates(sent)
        if not cands:
            # fall back to the rarest content word that also appears in a heading
            ws = [w for w in _words(sent) if w.lower() in heading_words and len(w) > 3]
            cands = sorted(ws, key=lambda w: df[w.lower()])[:1]
        if not cands:
            continue
        tfidf = sum(math.log((1 + n) / (1 + df[w.lower()])) for w in _words(sent)) / max(1, len(_words(sent)))
        bonus = 0.5 * any(ch.isdigit() for ch in cands[0]) + 0.3 * any(w.lower() in heading_words for w in _words(sent))
        scored.append((tfidf + bonus, sec, sent, cands[0]))
    scored.sort(key=lambda x: -x[0])
    out = []
    for _score, sec, sent, term in scored[:limit]:
        blanked = sent.replace(term, "[…]", 1)
        out.append(Draft(blanked, f"{term}\n\n{sent}", "cloze", sec.source, "cloze"))
    return out


def offline_cards(secs: list[Section], per_section: int = 6) -> list[Draft]:
    out: list[Draft] = []
    used: set[str] = set()
    for sec in secs:
        found = []
        for sent in sentences(sec.text):
            d = find_list(sent) or find_definition(sent)
            if d:
                d.source = f"{sec.source}" + (f" p.{sec.page}" if sec.page else "")
                found.append(d)
                used.add(sent)
        out += found[:per_section]
    budget = max(0, per_section * len(secs) // 2 - 0)
    out += cloze_cards(secs, budget, used)
    return dedupe(out)


def dedupe(cards: list[Draft]) -> list[Draft]:
    seen, out = set(), []
    for c in cards:
        k = re.sub(r"\W+", " ", c.front.lower()).strip()
        if k and k not in seen:
            seen.add(k)
            out.append(c)
    return out


# ---------------------------------------------------------------- LLM

SYSTEM = ("You write excellent spaced-repetition flashcards from study material. Rules: one fact per card; the question "
          "must make sense on its own; answers under 25 words; prefer 'why' and 'how' questions over trivia; use only "
          "facts stated in the text; skip examples, anecdotes and anything not worth remembering.")


def llm_cards(client, secs: list[Section], per_section: int = 6, progress=None, stop=None) -> list[Draft]:
    out: list[Draft] = []
    for i, sec in enumerate(secs):
        if stop is not None and stop.is_set():
            break
        if progress:
            progress(i, len(secs), sec.title)
        if len(sec.text) < 80:
            continue
        data = complete_json(client, SYSTEM, f"Section: {sec.title}\n\n{sec.text[:6000]}\n\nWrite up to {per_section} "
                                             'cards as JSON: [{"front": "question", "back": "answer"}]')
        if isinstance(data, dict):
            data = data.get("cards", [])
        for c in data if isinstance(data, list) else []:
            if isinstance(c, dict) and str(c.get("front", "")).strip() and str(c.get("back", "")).strip():
                out.append(Draft(str(c["front"]).strip(), str(c["back"]).strip(), "basic",
                                 sec.source + (f" p.{sec.page}" if sec.page else ""), getattr(client, "label", "llm")))
    return dedupe(out)


def generate(secs: list[Section], client=None, per_section: int = 6, progress=None, stop=None) -> list[Draft]:
    if client is None:
        return offline_cards(secs, per_section)
    return llm_cards(client, secs, per_section, progress, stop)
