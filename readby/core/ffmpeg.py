"""Thin, dependency-free wrapper around the FFmpeg command line.

Viva Voce only needs the ``ffmpeg`` binary (not ``ffprobe``): durations come from
``ffmpeg -i`` and chapters from the FFMETADATA dump. The binary is found in this
order: the path in Settings, the system PATH, then the copy shipped with the
``imageio-ffmpeg`` package (installed by setup.bat as a fallback).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from readby.config import settings

# Hide the console window that would flash up for every call on Windows.
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class FFmpegError(RuntimeError):
    pass


_cached: str | None = None


def ffmpeg_exe() -> str:
    global _cached
    configured = settings().ffmpeg_path.strip()
    if configured:
        if Path(configured).is_file():
            return configured
        raise FFmpegError(f"FFmpeg not found at configured path: {configured}")
    if _cached:
        return _cached
    found = shutil.which("ffmpeg")
    if not found:
        try:
            import imageio_ffmpeg
            found = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:  # noqa: BLE001 - optional fallback
            found = None
    if not found:
        raise FFmpegError(
            "FFmpeg was not found. Install it (winget install Gyan.FFmpeg) or set "
            "its location in Settings."
        )
    _cached = found
    return found


def available() -> bool:
    try:
        ffmpeg_exe()
        return True
    except FFmpegError:
        return False


def run(args: list[str], check: bool = True, input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", *args]
    proc = subprocess.run(
        cmd, input=input_bytes, capture_output=True, creationflags=_NO_WINDOW
    )
    if check and proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-6:]
        raise FFmpegError("FFmpeg failed:\n" + "\n".join(tail))
    return proc


# --------------------------------------------------------------------------- probing

@dataclass
class Chapter:
    title: str
    start: float   # seconds
    end: float     # seconds


@dataclass
class MediaInfo:
    path: Path
    duration: float
    has_audio: bool
    has_video: bool
    title: str = ""
    artist: str = ""
    album: str = ""
    chapters: list[Chapter] | None = None


_DUR = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def probe(path: str | Path) -> MediaInfo:
    path = Path(path)
    proc = run(["-i", str(path), "-f", "ffmetadata", "-"], check=False)
    err = proc.stderr.decode("utf-8", "replace")
    if "Invalid data found" in err or "No such file" in err:
        raise FFmpegError(f"Unreadable media file: {path.name}")
    m = _DUR.search(err)
    duration = (int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])) if m else 0.0
    meta, chapters = parse_ffmetadata(proc.stdout.decode("utf-8", "replace"))
    stream_lines = [l for l in err.splitlines() if "Stream #" in l]
    has_video = any(
        "Video:" in l and "attached pic" not in l and "mjpeg" not in l and "png" not in l
        for l in stream_lines
    )
    return MediaInfo(
        path=path,
        duration=duration,
        has_audio=any("Audio:" in l for l in stream_lines),
        has_video=has_video,
        title=meta.get("title", ""),
        artist=meta.get("artist", "") or meta.get("album_artist", ""),
        album=meta.get("album", ""),
        chapters=chapters or None,
    )


def parse_ffmetadata(text: str) -> tuple[dict, list[Chapter]]:
    """Parse FFMETADATA1 text into (global tags, chapters)."""
    meta: dict[str, str] = {}
    chapters: list[Chapter] = []
    section: dict | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line == "[CHAPTER]":
            section = {"TIMEBASE": "1/1000"}
            chapters.append(section)  # type: ignore[arg-type]
            continue
        if line.startswith("["):
            section = {}
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            target = section if section is not None else meta
            target[k.strip() if section is not None else k.strip().lower()] = v.strip()
    out = []
    for i, c in enumerate(chapters):
        num, den = (int(x) for x in c.get("TIMEBASE", "1/1000").split("/"))
        start = int(c.get("START", 0)) * num / den
        end = int(c.get("END", 0)) * num / den
        out.append(Chapter(c.get("title", f"Chapter {i + 1}"), start, end))
    return meta, out


# --------------------------------------------------------------------------- audio io

def to_wav(src: str | Path, dst: str | Path, sample_rate: int = 24000, mono: bool = True,
           start: float | None = None, end: float | None = None, filters: str | None = None) -> Path:
    """Decode any audio/video file into a PCM WAV (optionally a time range + filters)."""
    args: list[str] = ["-y"]
    if start is not None:
        args += ["-ss", f"{start:.3f}"]
    if end is not None:
        args += ["-to", f"{end:.3f}"]
    args += ["-i", str(src), "-vn", "-ar", str(sample_rate)]
    if mono:
        args += ["-ac", "1"]
    if filters:
        args += ["-af", filters]
    args += ["-c:a", "pcm_s16le", str(dst)]
    run(args)
    return Path(dst)


def read_samples(path: str | Path, sample_rate: int = 8000) -> np.ndarray:
    """Decode to mono float32 samples in [-1, 1] (used for waveforms and analysis)."""
    proc = run(["-i", str(path), "-vn", "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "-"])
    return np.frombuffer(proc.stdout, dtype="<i2").astype(np.float32) / 32768.0


def read_samples_range(path: str | Path, start: float, end: float, sample_rate: int = 16000) -> np.ndarray:
    """Decode just [start, end) seconds to mono float32 samples."""
    proc = run(["-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(path), "-vn", "-ac", "1",
                "-ar", str(sample_rate), "-f", "s16le", "-"])
    return np.frombuffer(proc.stdout, dtype="<i2").astype(np.float32) / 32768.0


def peaks(path: str | Path, buckets: int = 2000) -> np.ndarray:
    """Return per-bucket peak amplitude (0..1) for drawing a waveform."""
    s = np.abs(read_samples(path, 4000))
    if s.size == 0:
        return np.zeros(buckets, dtype=np.float32)
    pad = (-s.size) % buckets
    s = np.pad(s, (0, pad))
    return s.reshape(buckets, -1).max(axis=1)


_SIL_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SIL_END = re.compile(r"silence_end:\s*([\d.]+)")


def detect_silence(path: str | Path, noise_db: float = -35.0, min_silence: float = 0.4) -> list[tuple[float, float]]:
    """Return [(start, end), ...] of silent stretches using FFmpeg's silencedetect."""
    proc = run(["-i", str(path), "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
                "-f", "null", "-"], check=False)
    err = proc.stderr.decode("utf-8", "replace")
    starts = [max(0.0, float(x)) for x in _SIL_START.findall(err)]
    ends = [float(x) for x in _SIL_END.findall(err)]
    return list(zip(starts, ends))


def concat_wavs(parts: list[Path], dst: Path) -> Path:
    """Concatenate WAV files with identical format (stream copy, no re-encode)."""
    lst = dst.with_suffix(".txt")
    def esc(p: Path) -> str:
        return p.resolve().as_posix().replace("'", "'\\''")
    lst.write_text("".join(f"file '{esc(p)}'\n" for p in parts), encoding="utf-8")
    run(["-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(dst)])
    lst.unlink(missing_ok=True)
    return dst
