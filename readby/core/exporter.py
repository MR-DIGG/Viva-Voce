"""Turn a Book (or a range of its chapters) into audio files.

Output modes
------------
single   One file with embedded chapter markers and cover art (M4B or MP3).
split    One file per chapter (MP3, M4A or WAV), numbered in reading order.

Text books are synthesized chunk by chunk (re-using the live-reading cache, so
anything you've already listened to is free); each chunk carries the pause that
follows it, so the export has the same rhythm as live listening. Audio books are cut/merged straight from the source without a WAV
round-trip, so a 20-hour M4B doesn't need gigabytes of scratch space.
"""

from __future__ import annotations

import re
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from readby.core import ffmpeg
from readby.core.book import Book, Chapter
from readby.core.tts import TTSEngine

CODECS = {
    "m4b": ["-c:a", "aac", "-f", "mp4"],
    "m4a": ["-c:a", "aac", "-f", "mp4"],
    "mp3": ["-c:a", "libmp3lame", "-id3v2_version", "3"],
    "wav": ["-c:a", "pcm_s16le"],
}


class Cancelled(Exception):
    pass


@dataclass
class ExportJob:
    book: Book
    chapters: list[int]            # indices into book.chapters
    fmt: str = "m4b"               # m4b | mp3 | m4a | wav
    mode: str = "single"           # single | split
    out_dir: Path = Path(".")
    bitrate: str = "64k"
    engine: TTSEngine | None = None   # required for text books


Progress = Callable[[float, str], None]   # (0..1, message)


def safe_name(s: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s).strip(" .")
    return s[:120] or "untitled"


def _meta_escape(s: str) -> str:
    return re.sub(r"([=;#\\\n])", r"\\\1", s)


def write_ffmetadata(path: Path, book: Book, marks: list[tuple[str, float, float]]) -> Path:
    lines = [";FFMETADATA1", f"title={_meta_escape(book.title)}", f"album={_meta_escape(book.title)}",
             f"artist={_meta_escape(book.author)}", "genre=Audiobook"]
    for title, start, end in marks:
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}",
                  f"END={int(end * 1000)}", f"title={_meta_escape(title)}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def make_silence(like: Path, seconds: float, dst: Path) -> Path:
    with wave.open(str(like), "rb") as w:
        params = w.getparams()
    with wave.open(str(dst), "wb") as out:
        out.setparams(params)
        out.writeframes(b"\x00" * int(params.framerate * seconds) * params.sampwidth * params.nchannels)
    return dst


def _concat_list(entries: list[tuple[Path, float | None, float | None]], dst: Path) -> Path:
    rows = []
    for p, inpoint, outpoint in entries:
        rows.append("file '" + p.resolve().as_posix().replace("'", "'\\''") + "'")
        if inpoint:
            rows.append(f"inpoint {inpoint:.3f}")
        if outpoint:
            rows.append(f"outpoint {outpoint:.3f}")
    dst.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return dst


def _encode(inputs: list[str], out: Path, fmt: str, bitrate: str, meta: Path | None, cover: Path | None) -> None:
    args = ["-y", *inputs]
    idx = 1
    maps = ["-map", "0:a"]
    if meta:
        args += ["-i", str(meta)]
        maps += ["-map_metadata", str(idx), "-map_chapters", str(idx)]
        idx += 1
    if cover and fmt in ("m4b", "m4a", "mp3"):
        args += ["-i", str(cover)]
        maps += ["-map", f"{idx}:v", "-c:v", "copy", "-disposition:v", "attached_pic"]
    codec = CODECS[fmt] + ([] if fmt == "wav" else ["-b:a", bitrate])
    try:
        ffmpeg.run(args + maps + codec + [str(out)])
    except ffmpeg.FFmpegError:
        if not cover:
            raise
        _encode(inputs, out, fmt, bitrate, meta, None)    # retry without cover art


def run_export(job: ExportJob, progress: Progress, cancelled: Callable[[], bool]) -> list[Path]:
    job.out_dir.mkdir(parents=True, exist_ok=True)
    chapters = [job.book.chapters[i] for i in job.chapters]
    if job.mode == "single" and job.fmt not in ("m4b", "mp3", "m4a", "wav"):
        raise ValueError(f"Unsupported format: {job.fmt}")
    with tempfile.TemporaryDirectory(prefix="readby_export_") as tmpd:
        tmp = Path(tmpd)
        cover = None
        if job.book.cover:
            cover = tmp / ("cover.png" if job.book.cover[:4] == b"\x89PNG" else "cover.jpg")
            cover.write_bytes(job.book.cover)
        if job.book.is_audio:
            return _export_audio(job, chapters, tmp, cover, progress, cancelled)
        if job.engine is None:
            raise ValueError("A voice is required to export a text book.")
        return _export_text(job, chapters, tmp, cover, progress, cancelled)


# --------------------------------------------------------------------------- audio books

def _export_audio(job, chapters: list[Chapter], tmp: Path, cover, progress, cancelled) -> list[Path]:
    base = safe_name(job.book.title)
    if job.mode == "split":
        outs = []
        for n, ch in enumerate(chapters, 1):
            if cancelled():
                raise Cancelled
            progress((n - 1) / len(chapters), f"Chapter {n}/{len(chapters)}: {ch.title}")
            out = job.out_dir / f"{n:03d} - {safe_name(ch.title)}.{job.fmt}"
            meta = write_ffmetadata(tmp / f"m{n}.txt", job.book, [])
            meta.write_text(meta.read_text(encoding="utf-8") + f"track={n}\n", encoding="utf-8")
            _encode(["-ss", f"{ch.start:.3f}", "-to", f"{ch.end:.3f}", "-i", str(ch.file)],
                    out, job.fmt, job.bitrate, meta, cover)
            outs.append(out)
        progress(1.0, "Done")
        return outs

    progress(0.05, "Merging audio…")
    entries, marks, t = [], [], 0.0
    for ch in chapters:
        whole = ch.start <= 0.01 and abs(ch.end - ffmpeg.probe(ch.file).duration) < 0.5
        entries.append((ch.file, None if whole else ch.start, None if whole else ch.end))
        marks.append((ch.title, t, t + ch.duration))
        t += ch.duration
    lst = _concat_list(entries, tmp / "list.txt")
    meta = write_ffmetadata(tmp / "meta.txt", job.book, marks)
    out = job.out_dir / f"{base}.{job.fmt}"
    _encode(["-f", "concat", "-safe", "0", "-i", str(lst)], out, job.fmt, job.bitrate, meta, cover)
    progress(1.0, "Done")
    return [out]


# --------------------------------------------------------------------------- text books

def _export_text(job, chapters: list[Chapter], tmp: Path, cover, progress, cancelled) -> list[Path]:
    """Narrate chapters. Each chunk is rendered with the pause that follows it
    (the voice profile's measured sentence/paragraph/chapter pauses), exactly as
    in live listening, then the pieces are joined without extra gaps."""
    eng = job.engine
    total = sum(len(c.chunks) for c in chapters) or 1
    done = 0
    rendered: list[list[Path]] = []
    for ci, ch in enumerate(chapters, 1):
        parts = []
        for chunk, brk in zip(ch.chunks, ch.breaks):
            if cancelled():
                raise Cancelled
            progress(done / total * 0.92, f"Reading chapter {ci}/{len(chapters)}: {ch.title}")
            parts.append(eng.render(chunk, brk))
            done += 1
        rendered.append(parts)
    if not any(rendered):
        raise ValueError("Nothing to export.")
    progress(0.93, "Encoding…")

    base = safe_name(job.book.title)
    if job.mode == "split":
        outs = []
        for n, (ch, parts) in enumerate(zip(chapters, rendered), 1):
            if cancelled():
                raise Cancelled
            lst = _concat_list([(p, None, None) for p in parts], tmp / f"l{n}.txt")
            out = job.out_dir / f"{n:03d} - {safe_name(ch.title)}.{job.fmt}"
            meta = write_ffmetadata(tmp / f"m{n}.txt", job.book, [])
            _encode(["-f", "concat", "-safe", "0", "-i", str(lst)], out, job.fmt, job.bitrate, meta, cover)
            outs.append(out)
            progress(0.93 + 0.07 * n / len(chapters), f"Encoded {n}/{len(chapters)}")
        return outs

    entries, marks, t = [], [], 0.0
    for ch, parts in zip(chapters, rendered):
        start = t
        for p in parts:
            entries.append((p, None, None))
            t += wav_duration(p)
        marks.append((ch.title, start, t))
    lst = _concat_list(entries, tmp / "list.txt")
    meta = write_ffmetadata(tmp / "meta.txt", job.book, marks)
    out = job.out_dir / f"{base}.{job.fmt}"
    _encode(["-f", "concat", "-safe", "0", "-i", str(lst)], out, job.fmt, job.bitrate, meta, cover)
    progress(1.0, "Done")
    return [out]
