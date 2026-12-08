"""Turn PDFs, notes and lecture transcripts into clean text sections."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TEXT_EXTS = {".txt", ".md", ".markdown"}
TRANSCRIPT_EXTS = {".vtt", ".srt"}
SUPPORTED = TEXT_EXTS | TRANSCRIPT_EXTS | {".pdf"}


@dataclass
class Section:
    title: str
    text: str
    source: str
    page: int | None = None


def _clean(text: str) -> str:
    text = text.replace("­", "").replace("ﬁ", "fi").replace("ﬂ", "fl")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # words hyphenated across lines
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def strip_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__|\*|_|`)", "", text)
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.M)
    text = re.sub(r"^\s*>\s?", "", text, flags=re.M)
    return text


def transcript_to_text(text: str) -> str:
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if not line or line == "WEBVTT" or "-->" in line or line.isdigit() or line.startswith(("NOTE", "Kind:", "Language:")):
            continue
        line = re.sub(r"<[^>]+>", "", line)
        if not out or out[-1] != line:  # YouTube auto-captions repeat lines
            out.append(line)
    text = " ".join(out)
    return re.sub(r"\s+", " ", text)


def _markdown_sections(text: str, source: str) -> list[Section]:
    secs, title, buf = [], Path(source).stem.replace("-", " ").replace("_", " "), []
    for line in text.split("\n"):
        m = re.match(r"^\s{0,3}#{1,6}\s+(.*)", line)
        if m:
            if "".join(buf).strip():
                secs.append(Section(title, _clean(strip_markdown("\n".join(buf))), source))
            title, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        secs.append(Section(title, _clean(strip_markdown("\n".join(buf))), source))
    return secs


def load(path: Path) -> list[Section]:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        out = []
        for i, page in enumerate(reader.pages, 1):
            t = _clean(page.extract_text() or "")
            if len(t) > 40:
                first = next((ln.strip() for ln in t.split("\n") if len(ln.strip()) > 3), f"Page {i}")
                out.append(Section(first[:80], t, path.name, i))
        return out
    raw = path.read_text(encoding="utf-8", errors="ignore")
    if ext in TRANSCRIPT_EXTS:
        text = transcript_to_text(raw)
        # long transcripts -> ~2,000 character sections
        parts = [text[i:i + 2000] for i in range(0, len(text), 2000)]
        return [Section(f"{path.stem} part {i + 1}", p, path.name) for i, p in enumerate(parts)]
    return _markdown_sections(raw, path.name)


def from_text(text: str, title: str = "Pasted text") -> list[Section]:
    return _markdown_sections(text, title) or [Section(title, _clean(text), title)]


def sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'])", text)
    return [p.strip() for p in parts if len(p.strip()) > 15]
