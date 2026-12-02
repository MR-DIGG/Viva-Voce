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
        """For each chunk, what follows it: "sentence", "paragraph" or "chapter"."""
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

_SENT_END = re.compile(r"(?<=[.!?…])\s+|(?<=[.!?…][\"'”’)\]])\s+|\n{2,}")
_WS = re.compile(r"[ \t\r\f\v]+")


def clean_text(text: str) -> str:
    text = text.replace("­", "")                       # soft hyphens
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)              # hyphenated line breaks
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)              # single newlines -> space
    text = _WS.sub(" ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def split_for_speech(text: str, max_chars: int = 280) -> list[str]:
    """Split text into sentence-aligned chunks no longer than ``max_chars``.

    Short chunks keep live reading responsive (first audio starts fast) and keep
    neural voices stable, which tend to drift on very long inputs.
    """
    pieces = [p.strip() for p in _SENT_END.split(text) if p and p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in pieces:
        while len(p) > max_chars:                 # a single monster sentence
            cut = p.rfind(",", 0, max_chars)
            if cut < max_chars // 3:
                cut = p.rfind(" ", 0, max_chars)
            if cut <= 0:
                cut = max_chars
            head, p = p[: cut + 1].strip(), p[cut + 1:].strip()
            if buf:
                chunks.append(buf)
                buf = ""
            chunks.append(head)
        if not p:
            continue
        if buf and len(buf) + 1 + len(p) > max_chars:
            chunks.append(buf)
            buf = p
        else:
            buf = f"{buf} {p}".strip()
    if buf:
        chunks.append(buf)
    return chunks


def chunk_with_breaks(text: str, max_chars: int = 280) -> list[tuple[str, str]]:
    """Paragraph-aware chunking: [(chunk, break_after), ...]."""
    out: list[tuple[str, str]] = []
    for para in re.split(r"\n\s*\n", text):
        chunks = split_for_speech(para, max_chars)
        out += [(c, "sentence") for c in chunks[:-1]]
        if chunks:
            out.append((chunks[-1], "paragraph"))
    if out:
        out[-1] = (out[-1][0], "chapter")
    return out


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
