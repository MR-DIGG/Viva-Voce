"""The Book model shared by every format.

A book is a list of chapters. An *audio* chapter points at a span of an audio
file; a *text* chapter holds plain text that a voice reads aloud. Everything
downstream (player, exporter, UI) works on this one model, so adding a format
only means writing a loader that returns a Book.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

AUDIO_EXTS = {".m4b", ".m4a", ".mp3", ".aac", ".ogg", ".oga", ".opus", ".flac", ".wav", ".wma"}
TEXT_EXTS = {".epub", ".azw3", ".azw", ".mobi", ".txt", ".md", ".markdown", ".html", ".htm", ".xhtml", ".pdf", ".docx"}
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v", ".flv"}
SUBTITLE_EXTS = {".srt", ".vtt"}


@dataclass
class Chapter:
    title: str
    # audio chapters
    file: Path | None = None
    start: float = 0.0
    end: float = 0.0
    # text chapters
    text: str = ""
    _chunks: list[str] | None = field(default=None, repr=False)
    _breaks: list[str] | None = field(default=None, repr=False)

    @property
    def is_audio(self) -> bool:
        return self.file is not None

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def chunks(self) -> list[str]:
        """Text split into speakable pieces (sentences grouped up to ~280 chars).

        A chunk never spans two paragraphs, so the pause that follows it can
        be a sentence pause or a (longer) paragraph pause — see ``breaks``.
        """
        if self._chunks is None:
            pairs = chunk_with_breaks(self.text)
            self._chunks = [c for c, _ in pairs]
            self._breaks = [b for _, b in pairs]
        return self._chunks

    @property
    def breaks(self) -> list[str]:
        """For each chunk, what follows it: "phrase", "sentence", "paragraph", "heading" or "chapter"."""
        self.chunks
        return self._breaks or []


@dataclass
class Book:
    path: Path
    title: str
    author: str = ""
    kind: str = "audio"            # "audio" | "text"
    chapters: list[Chapter] = field(default_factory=list)
    cover: bytes | None = None

    @property
    def is_audio(self) -> bool:
        return self.kind == "audio"

    @property
    def total_duration(self) -> float:
        return sum(c.duration for c in self.chapters)

    @property
    def word_count(self) -> int:
        return sum(len(c.text.split()) for c in self.chapters)


# --------------------------------------------------------------------------- text helpers

_WS = re.compile(r"[ \t\r\f\v]+")


def clean_text(text: str) -> str:
    text = text.replace("\u00ad", "")                       # soft hyphens
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)              # hyphenated line breaks
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)              # single newlines -> space
    text = _WS.sub(" ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


# Words that end in a full stop without ending the sentence ("Dr. Watson", "Ch. 3").
_NO_SPLIT_AFTER = set("""mr mrs ms messrs dr st sts prof rev revd fr capt col gen lt sgt cpl maj adm cmdr gov sen
rep pres hon supt insp det jr sr mt ft ave rd blvd ln sq pl vs v etc e.g i.e approx viz cf co corp inc ltd bros
dept univ jan feb mar apr jun jul aug sep sept oct nov dec ch chap no nos vol vols p pp pg fig figs pt art sec
sect para ed bk ex eq op a.m p.m""".split())
_CANDIDATE = re.compile(r"([.!?…]+)([\"'”’)\]]*)(\s+)")
_HEADING_START = re.compile(r"^(chapter|part|book|volume|prologue|epilogue|preface|introduction|"
                            r"act|scene|stave|canto|letter|appendix|afterword|foreword|interlude)\b", re.I)


def sentences(text: str) -> list[str]:
    """Split a paragraph into sentences without breaking at "Dr.", "J. R. R.",
    "No. 5", "3.5" or an ellipsis that runs on into lower-case words."""
    out, start = [], 0
    for m in _CANDIDATE.finditer(text):
        end = m.end()
        nxt = text[end:end + 1]
        word = re.search(r"(\S+)$", text[start:m.start()])
        word = word.group(1).lower().lstrip("(\"'“‘") if word else ""
        punct = m.group(1)
        if punct.endswith(".") and not m.group(2):
            if word in _NO_SPLIT_AFTER or (len(word) == 1 and word.isalpha()):
                continue                         # an abbreviation or an initial
            if re.fullmatch(r"(?:[a-z]\.)+[a-z]", word):
                continue                         # "u.s." style
        if nxt and (nxt.islower() or nxt.isdigit()):
            continue                             # '"Hello!" he said', "late... and then"
        out.append(text[start:m.start() + len(m.group(1)) + len(m.group(2))].strip())
        start = end
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return [s for s in out if s]


def is_heading(para: str) -> bool:
    """A short line without a full stop, or one that starts like "Chapter 3"."""
    p = para.strip()
    if not p or len(p) > 90 or "\n" in p:
        return False
    if _HEADING_START.match(p) and len(p) < 70:
        return True
    from readby.core.textnorm import roman_value
    if roman_value(p.rstrip(".").strip()) or re.fullmatch(r"\d{1,3}\.?", p):
        return True
    return p[-1] not in ".!?…,;:\"'”’)" and len(p.split()) <= 10


def _split_long(sentence: str, max_chars: int) -> list[str]:
    """Break a very long sentence at its most natural places: ; : — first, then commas."""
    parts: list[str] = []
    s = sentence
    while len(s) > max_chars:
        window = s[: max_chars]
        cut = -1
        for marks in ((";", ":", " —", "—", " –"), (",",)):
            cut = max(window.rfind(m) for m in marks)
            if cut >= max_chars // 3:
                break
        if cut < max_chars // 3:
            cut = window.rfind(" ")
        if cut <= 0:
            cut = max_chars - 1
        parts.append(s[: cut + 1].strip())
        s = s[cut + 1:].strip()
    if s:
        parts.append(s)
    return parts


def split_with_breaks(text: str, max_chars: int = 280) -> list[tuple[str, str]]:
    """Sentence-aligned chunks of one paragraph, each with what follows it:
    "sentence" (a normal pause) or "phrase" (mid-sentence split of a very long
    sentence: barely a breath, so it doesn't sound choppy)."""
    out: list[tuple[str, str]] = []
    buf = ""
    for sent in sentences(text):
        if len(sent) > max_chars:
            if buf:
                out.append((buf, "sentence"))
                buf = ""
            pieces = _split_long(sent, max_chars)
            out += [(p, "phrase") for p in pieces[:-1]]
            out.append((pieces[-1], "sentence"))
            continue
        if buf and len(buf) + 1 + len(sent) > max_chars:
            out.append((buf, "sentence"))
            buf = sent
        else:
            buf = f"{buf} {sent}".strip()
    if buf:
        out.append((buf, "sentence"))
    return out


def split_for_speech(text: str, max_chars: int = 280) -> list[str]:
    """Split text into sentence-aligned chunks no longer than ``max_chars``.

    Short chunks keep live reading responsive (first audio starts fast) and keep
    neural voices stable, which tend to drift on very long inputs.
    """
    return [c for c, _ in split_with_breaks(text, max_chars)]


def chunk_with_breaks(text: str, max_chars: int = 280) -> list[tuple[str, str]]:
    """Paragraph-aware chunking: [(chunk, break_after), ...].

    break_after is "phrase", "sentence", "paragraph", "heading" or "chapter"."""
    out: list[tuple[str, str]] = []
    for para in re.split(r"\n\s*\n", text):
        if not para.strip():
            continue
        if is_heading(para):
            out.append((para.strip(), "heading"))
            continue
        chunks = split_with_breaks(para, max_chars)
        out += chunks[:-1]
        if chunks:
            out.append((chunks[-1][0], "paragraph"))
    if out:
        out[-1] = (out[-1][0], "chapter")
    return out


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
