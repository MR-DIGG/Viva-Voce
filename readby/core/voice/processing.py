"""Import, clean, segment and score source media for a voice project.

Pipeline
--------
1. import_file    video/audio -> mono WAV at the project rate, cleaned with
                  a configurable FFmpeg filter chain; text/subtitles -> attached
                  to the matching media source as transcript / timings.
2. segment_*      cut a source into clips (by silence, by subtitle timings, or
                  by Whisper transcription in transcribe.py).
3. score_clips    loudness, clipping and length heuristics to pre-select the
                  best material. Everything stays editable in the UI.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from readby.config import settings
from readby.core import ffmpeg
from readby.core.book import AUDIO_EXTS, SUBTITLE_EXTS, VIDEO_EXTS
from readby.core.voice.project import Clip, Source, VoiceProject, new_id

TEXT_SOURCE_EXTS = {".txt", ".md"} | SUBTITLE_EXTS
IMPORTABLE = AUDIO_EXTS | VIDEO_EXTS | TEXT_SOURCE_EXTS


@dataclass
class CleanOptions:
    highpass: bool = True        # remove rumble below 80 Hz
    denoise: bool = True         # FFT denoiser (afftdn)
    normalize: bool = True       # loudness to -20 LUFS with ONE fixed gain (two-pass, linear)
    trim_silence: bool = False   # strip leading/trailing silence

    @classmethod
    def natural(cls) -> "CleanOptions":
        """Keep the recording's own sound (room, mic, tone) — only set the level."""
        return cls(highpass=False, denoise=False, normalize=True, trim_silence=False)

    def pre_chain(self) -> list[str]:
        f = []
        if self.highpass:
            f.append("highpass=f=80")
        if self.denoise:
            f.append("afftdn=nf=-25")
        if self.trim_silence:
            f.append("silenceremove=start_periods=1:start_threshold=-45dB:"
                     "stop_periods=1:stop_threshold=-45dB")
        return f

    def chain(self) -> str:
        """Single-pass chain (used only when a measurement isn't available)."""
        f = self.pre_chain()
        if self.normalize:
            f.append(f"loudnorm={LOUDNORM}")
        return ",".join(f)

    def describe(self) -> str:
        names = [n for n, on in (("high-pass", self.highpass), ("denoise", self.denoise),
                                 ("trim", self.trim_silence), ("normalize", self.normalize)) if on]
        return ", ".join(names) or "none"


LOUDNORM = "I=-20:TP=-1.5:LRA=20"   # wide LRA so two-pass mode stays truly linear


def extract_audio(src: str | Path, dst: Path, clean: CleanOptions, start: float | None = None,
                  end: float | None = None) -> Path:
    """Decode media to the project's WAV format with cleaning applied.

    Loudness normalization is done in two passes: measure first, then apply one
    constant gain (loudnorm ``linear=true``). The one-pass mode rides the gain
    up and down through the recording, which flattens the speaker's natural
    dynamics — and a clone would learn that flattened delivery.
    """
    sr = settings().target_sample_rate
    pre = clean.pre_chain()
    if not clean.normalize:
        return ffmpeg.to_wav(src, dst, sr, mono=True, start=start, end=end, filters=",".join(pre) or None)
    args: list[str] = []
    if start is not None:
        args += ["-ss", f"{start:.3f}"]
    if end is not None:
        args += ["-to", f"{end:.3f}"]
    probe_chain = ",".join(pre + [f"loudnorm={LOUDNORM}:print_format=json"])
    proc = ffmpeg.run([*args, "-i", str(src), "-vn", "-ac", "1", "-af", probe_chain, "-f", "null", "-"],
                      check=False)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr.decode("utf-8", "replace"))
    try:
        j = json.loads(m.group(0)) if m else None
        measured = (f":measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}"
                    f":measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
        if "inf" in measured:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return ffmpeg.to_wav(src, dst, sr, mono=True, start=start, end=end, filters=clean.chain())
    chain = ",".join(pre + [f"loudnorm={LOUDNORM}{measured}"])
    return ffmpeg.to_wav(src, dst, sr, mono=True, start=start, end=end, filters=chain)


# --------------------------------------------------------------------------- import

def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in TEXT_SOURCE_EXTS:
        return "text"
    raise ValueError(f"Can't import '{ext}' files into a voice project.")


def import_file(project: VoiceProject, path: str | Path, clean: CleanOptions | None = None,
                start: float | None = None, end: float | None = None) -> Source:
    """Import a file. For media, ``start``/``end`` (seconds) import just that part."""
    path = Path(path)
    kind = kind_of(path)
    if kind == "text":
        return _import_text(project, path)
    clean = clean or CleanOptions()
    info = ffmpeg.probe(path)
    if not info.has_audio:
        raise ValueError(f"{path.name} has no audio track.")
    if start is not None or end is not None:
        start = max(0.0, start or 0.0)
        end = min(info.duration, end) if end else info.duration
        if end - start < 1.0:
            raise ValueError(f"The range {fmt_range(start, end)} is outside {path.name} "
                             f"(length {fmt_clock(info.duration)}).")
    sid = new_id()
    project.sources_dir.mkdir(parents=True, exist_ok=True)
    wav = project.sources_dir / f"{sid}.wav"
    extract_audio(path, wav, clean, start, end)
    name = path.name if start is None else f"{path.name}  [{fmt_range(start, end)}]"
    src = Source(id=sid, name=name, original=str(path), kind=kind, wav=str(wav),
                 duration=ffmpeg.probe(wav).duration, cleaned_with=clean.describe(),
                 range_start=start or 0.0, range_end=end or 0.0)
    # Pick up a sidecar subtitle/transcript with the same name (movie.mp4 + movie.srt).
    for ext in (".srt", ".vtt", ".txt"):
        side = path.with_suffix(ext)
        if side.exists():
            _attach_text(src, side)
            break
    project.sources.append(src)
    project.save()
    return src


def import_parts(project: VoiceProject, path: str | Path, ranges: list[tuple[float, float]],
                 clean: CleanOptions | None = None) -> list[Source]:
    """Import several time ranges of one file, each as its own source."""
    return [import_file(project, path, clean, a, b) for a, b in ranges]


def head_tail_ranges(duration: float, minutes: float) -> list[tuple[float, float]]:
    """The first and last ``minutes`` of a file (one range if they would overlap)."""
    span = minutes * 60
    if duration <= 2 * span + 5:
        return [(0.0, duration)]
    return [(0.0, span), (duration - span, duration)]


def parse_ranges(text: str) -> list[tuple[float, float]]:
    """Parse "0:00-5:00, 25:30-30:00" (also h:mm:ss, plain seconds, "end") into ranges."""
    out = []
    for part in re.split(r"[,;\n]+", text):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"([\d:.]+)\s*(?:-|–|to)\s*([\d:.]+|end)", part, re.IGNORECASE)
        if not m:
            raise ValueError(f"Couldn't read the range “{part}”. Use a form like 0:00-5:00.")
        a = _clock(m[1])
        b = float("inf") if m[2].lower() == "end" else _clock(m[2])
        if b <= a:
            raise ValueError(f"The range “{part}” ends before it starts.")
        out.append((a, b))
    if not out:
        raise ValueError("Enter at least one range, e.g. 0:00-5:00.")
    return out


def _clock(t: str) -> float:
    secs = 0.0
    for piece in t.split(":"):
        secs = secs * 60 + float(piece or 0)
    return secs


def fmt_clock(t: float) -> str:
    t = int(round(t))
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_range(a: float, b: float) -> str:
    return f"{fmt_clock(a)}–{fmt_clock(b)}"


def reclean(project: VoiceProject, src: Source, clean: CleanOptions) -> None:
    """Re-extract a source from its original file with different cleaning (same range)."""
    extract_audio(src.original, Path(src.wav), clean, src.range_start or None, src.range_end or None)
    src.cleaned_with = clean.describe()
    src.duration = ffmpeg.probe(src.wav).duration
    project.save()


def _import_text(project: VoiceProject, path: Path) -> Source:
    """Attach text to the media source with the same stem, else the newest media."""
    media = [s for s in project.sources if s.kind != "text"]
    target = next((s for s in media if Path(s.name).stem == path.stem), None)
    if target is None and len(media) >= 1:
        target = media[-1]
    if target is not None:
        _attach_text(target, path)
        project.save()
        return target
    src = Source(id=new_id(), name=path.name, original=str(path), kind="text")
    _attach_text(src, path)
    project.sources.append(src)
    project.save()
    return src


def _attach_text(src: Source, path: Path) -> None:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if path.suffix.lower() in SUBTITLE_EXTS:
        cues = parse_subtitles(raw)
        if src.range_end:            # partial import: keep cues inside the range, re-timed
            a, b = src.range_start, src.range_end
            cues = [[max(0.0, s - a), min(b, e) - a, t] for s, e, t in cues if e > a and s < b]
        src.subtitles = cues
        src.transcript = " ".join(t for _, _, t in src.subtitles)
    else:
        src.transcript = raw.strip()


_TS = r"(\d+):(\d{2}):(\d{2})[,.](\d{3})|(\d{2}):(\d{2})[,.](\d{3})"


def _ts(m: re.Match) -> float:
    if m.group(1) is not None:
        return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000
    return int(m[5]) * 60 + int(m[6]) + int(m[7]) / 1000


def parse_subtitles(text: str) -> list[list]:
    """Parse SRT or WebVTT into [[start, end, text], ...]."""
    cues = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    for b in blocks:
        lines = [l for l in b.strip().split("\n") if l.strip()]
        for i, line in enumerate(lines):
            if "-->" in line:
                a, _, z = line.partition("-->")
                ma, mz = re.search(_TS, a), re.search(_TS, z)
                if not (ma and mz):
                    break
                body = " ".join(lines[i + 1:])
                body = html.unescape(re.sub(r"<[^>]+>|\{[^}]+\}", "", body)).strip()
                if body:
                    cues.append([_ts(ma), _ts(mz), body])
                break
    return cues


# --------------------------------------------------------------------------- segmentation

FRAME = 0.02          # 20 ms analysis frames
ANALYSIS_SR = 16000


def frame_db(samples: np.ndarray, sr: int = ANALYSIS_SR) -> np.ndarray:
    n = int(sr * FRAME)
    usable = samples[: samples.size // n * n]
    if usable.size == 0:
        return np.zeros(0)
    return 20 * np.log10(np.sqrt(np.mean(usable.reshape(-1, n) ** 2, axis=1)) + 1e-9)


def find_segments(samples: np.ndarray, sr: int = ANALYSIS_SR, min_len: float = 2.0, max_len: float = 12.0,
                  min_pause: float = 0.25, sentence_pause: float = 0.6) -> list[tuple[float, float]]:
    """Find speech clips, cutting in the middle of pauses.

    The silence threshold adapts to the recording: it sits between the noise
    floor (quiet frames) and the speech level (loud frames), so it works for a
    quiet voice memo and for a video with room tone or a music bed alike. Runs
    of speech longer than ``max_len`` are split at their quietest moment rather
    than at an arbitrary point mid-word.
    """
    db = frame_db(samples, sr)
    if db.size == 0:
        return []
    floor, speech = np.percentile(db, 10), np.percentile(db, 90)
    thr = min(floor + max(6.0, 0.35 * (speech - floor)), speech - 10.0)   # never above the voice itself
    loud = db > thr
    # Close tiny gaps (consonants, plosives) and drop tiny blips (clicks).
    k = max(1, int(0.06 / FRAME))
    loud = np.convolve(loud.astype(float), np.ones(k), "same") > 0

    # Pauses = runs of quiet frames at least min_pause long.
    pauses: list[tuple[int, int]] = []
    i, n = 0, loud.size
    while i < n:
        if not loud[i]:
            j = i
            while j < n and not loud[j]:
                j += 1
            if (j - i) * FRAME >= min_pause or i == 0 or j == n:
                pauses.append((i, j))
            i = j
        else:
            i += 1
    if not pauses or pauses[0][0] > 0:
        pauses.insert(0, (0, 0))
    if pauses[-1][1] < n:
        pauses.append((n, n))

    # Speech runs between pauses, each tagged with the length of the pause before/after it.
    runs = []
    for (a0, a1), (b0, b1) in zip(pauses, pauses[1:]):
        if b0 > a1:
            runs.append([a1, b0, (a1 - a0) * FRAME, (b1 - b0) * FRAME])

    def split_long(a: int, b: int) -> list[tuple[int, int]]:
        out = []
        while (b - a) * FRAME > max_len:
            lo, hi = a + int(max_len * 0.5 / FRAME), a + int(max_len / FRAME)
            cut = lo + int(np.argmin(db[lo:hi]))
            out.append((a, cut))
            a = cut
        out.append((a, b))
        return out

    # Greedily group runs into clips, preferring to end a clip at a sentence-length pause.
    clips: list[tuple[int, int]] = []
    cur: list | None = None
    for a, b, _before, after in runs:
        if cur is None:
            cur = [a, b]
        elif (b - cur[0]) * FRAME <= max_len:
            cur[1] = b
        else:
            clips += split_long(*cur)
            cur = [a, b]
        if after >= sentence_pause and (cur[1] - cur[0]) * FRAME >= min_len:
            clips += split_long(*cur)
            cur = None
    if cur is not None:
        clips += split_long(*cur)

    # Pad into the surrounding pause (up to 0.2 s) so word onsets/tails aren't clipped.
    pad = int(0.2 / FRAME)
    out = []
    for idx, (a, b) in enumerate(clips):
        prev_end = clips[idx - 1][1] if idx else 0
        next_start = clips[idx + 1][0] if idx + 1 < len(clips) else n
        a2 = max(prev_end + (a - prev_end) // 2, a - pad, 0)
        b2 = min(b + (next_start - b) // 2, b + pad, n)
        if (b2 - a2) * FRAME >= min_len:
            out.append((round(a2 * FRAME, 3), round(b2 * FRAME, 3)))
    return out


def segment_by_silence(project: VoiceProject, src: Source, min_len: float = 2.0,
                       max_len: float = 12.0) -> list[Clip]:
    """Split a source at the speaker's pauses into clips of ``min_len``–``max_len`` seconds."""
    samples = ffmpeg.read_samples(src.wav, ANALYSIS_SR)
    rows = [(a, b, "") for a, b in find_segments(samples, ANALYSIS_SR, min_len, max_len)]
    return _replace_clips(project, src, rows, samples)


def segment_by_subtitles(project: VoiceProject, src: Source, min_len: float = 1.5, max_len: float = 15.0) -> list[Clip]:
    """Use attached subtitle cues as clip boundaries and text (merging tiny cues)."""
    if not src.subtitles:
        raise ValueError("This source has no subtitles attached. Import an .srt or .vtt first.")
    merged: list[list] = []
    for s, e, t in src.subtitles:
        if merged and (e - merged[-1][0]) <= max_len and (merged[-1][1] - merged[-1][0]) < min_len * 2 \
                and s - merged[-1][1] < 0.6:
            merged[-1][1] = e
            merged[-1][2] += " " + t
        else:
            merged.append([s, e, t])
    rows = [(s, min(e, src.duration), t) for s, e, t in merged if min_len <= e - s <= max_len]
    return _replace_clips(project, src, rows)


def _replace_clips(project: VoiceProject, src: Source, rows, samples: np.ndarray | None = None) -> list[Clip]:
    project.clips = [c for c in project.clips if c.source_id != src.id]
    clips = [Clip(id=new_id(), source_id=src.id, start=round(s, 3), end=round(e, 3), text=t)
             for s, e, t in rows]
    score_clips(src, clips, samples)
    project.clips.extend(clips)
    project.save()
    return clips


# --------------------------------------------------------------------------- scoring

def score_clips(src: Source, clips: list[Clip], samples: np.ndarray | None = None) -> None:
    """Fill level/peak/score for each clip. Higher score = better reference material.

    Pass ``samples`` (mono, 16 kHz) when you already have them; otherwise a few
    clips are decoded individually and many clips share one full decode.
    """
    if not clips:
        return
    sr = ANALYSIS_SR
    if samples is None and len(clips) > 4:
        samples = ffmpeg.read_samples(src.wav, sr)
    for c in clips:
        if samples is not None:
            seg = samples[int(c.start * sr): int(c.end * sr)]
        else:
            seg = ffmpeg.read_samples_range(src.wav, c.start, c.end, sr)
        _score_one(c, seg, sr)


def _score_one(c: Clip, seg: np.ndarray, sr: int) -> None:
    if seg.size < int(sr * FRAME):
        c.score = 0.0
        return
    rms = float(np.sqrt(np.mean(seg ** 2)) + 1e-9)
    c.level_db = round(20 * np.log10(rms), 1)
    c.peak = round(float(np.max(np.abs(seg))), 3)
    db = frame_db(seg, sr)
    active = float(np.mean(db > c.level_db - 15))                  # how much is actual speech
    length = 1.0 - min(abs(c.duration - 8.0) / 8.0, 1.0)          # sweet spot ~8 s
    loud = 1.0 - min(abs(c.level_db + 22) / 18, 1.0)               # around -22 dBFS RMS
    clip_pen = 0.0 if c.peak < 0.98 else 0.5
    c.score = round(max(0.0, 0.35 * active + 0.35 * length + 0.30 * loud - clip_pen), 3)
    if c.peak >= 0.99 or c.level_db < -45:
        c.keep = False


def export_clip(project: VoiceProject, clip: Clip, dst: Path | None = None) -> Path:
    src = project.source(clip.source_id)
    dst = dst or (project.clips_dir / f"{clip.id}.wav")
    dst.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.to_wav(src.wav, dst, settings().target_sample_rate, start=clip.start, end=clip.end)
    return dst
