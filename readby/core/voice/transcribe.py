"""Speech-to-text with faster-whisper (optional dependency).

Transcription does two jobs in the Voice Builder: it gives every clip its text
(needed for dataset export and for checking you're hearing the right speaker),
and its word timings make the best clip boundaries of all — clips end between
words, at the speaker's own pauses, never mid-syllable.

GPU notes
---------
* On an NVIDIA card the "turbo" model (Whisper large-v3-turbo, ~1.6 GB download
  on first use) runs in float16 and transcribes 5 minutes of audio in seconds.
* On Windows, CTranslate2 needs the cuBLAS/cuDNN DLLs. The CUDA build of
  PyTorch already ships them, so we expose torch's ``lib`` folder before loading.
* If the GPU can't be used for any reason we fall back to the CPU (int8)
  instead of failing, and report which device was used.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable

from readby.config import settings
from readby.core.voice.processing import _replace_clips
from readby.core.voice.project import Clip, Source, VoiceProject

_model = None
_model_key: tuple = ()
last_device = ""


def is_available() -> tuple[bool, str]:
    from readby.core.tts import installed      # checked without importing (fast startup)
    if installed("faster_whisper"):
        return True, ""
    return False, "Optional: pip install faster-whisper"


def _expose_cuda_dlls() -> None:
    """Let CTranslate2 find cuBLAS/cuDNN on Windows (from torch or nvidia-* wheels)."""
    if sys.platform != "win32":
        return
    dirs = []
    try:
        import torch
        dirs.append(Path(torch.__file__).parent / "lib")
    except Exception:  # noqa: BLE001 - torch is optional
        pass
    try:
        import nvidia
        for sub in ("cublas", "cudnn", "cuda_runtime"):
            dirs.append(Path(list(nvidia.__path__)[0]) / sub / "bin")
    except Exception:  # noqa: BLE001
        pass
    for d in dirs:
        if d.is_dir():
            try:
                os.add_dll_directory(str(d))
            except OSError:
                pass
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")


def _cuda_count() -> int:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count()
    except Exception:  # noqa: BLE001
        return 0


def _get_model():
    global _model, _model_key, last_device
    from faster_whisper import WhisperModel
    _expose_cuda_dlls()
    name = settings().whisper_model
    dev = settings().compute_device
    if dev == "auto":
        dev = "cuda" if _cuda_count() > 0 else "cpu"
    key = (name, dev)
    if _model is None or _model_key != key:
        try:
            _model = WhisperModel(name, device=dev, compute_type="float16" if dev == "cuda" else "int8")
            last_device = dev
        except Exception:  # noqa: BLE001 - GPU problems shouldn't stop transcription
            if dev != "cuda":
                raise
            _model = WhisperModel(name, device="cpu", compute_type="int8")
            last_device = "cpu (GPU failed to load)"
        _model_key = key
    return _model


def _words_to_rows(words, min_len: float, max_len: float, sentence_pause: float = 0.5):
    """Group timed words into clips: end at sentence ends or real pauses, never mid-word."""
    rows, cur = [], []

    def flush():
        if cur:
            rows.append([cur[0].start, cur[-1].end, "".join(w.word for w in cur).strip()])
            cur.clear()

    for i, w in enumerate(words):
        if cur and (w.end - cur[0].start) > max_len:
            # Too long: cut at the widest gap in the second half of what we have.
            half = cur[0].start + (cur[-1].end - cur[0].start) / 2
            gaps = [(cur[j + 1].start - cur[j].end, j) for j in range(len(cur) - 1) if cur[j].end >= half]
            if gaps:
                _, j = max(gaps)
                tail = cur[j + 1:]
                del cur[j + 1:]
                flush()
                cur.extend(tail)
            else:
                flush()
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt.start - w.end) if nxt else 99.0
        ends_sentence = w.word.strip().endswith((".", "!", "?", "…"))
        length = w.end - cur[0].start
        if length >= min_len and (gap >= sentence_pause or (ends_sentence and gap >= 0.15 and length >= 4.0)):
            flush()
    flush()
    return rows


def transcribe_source(project: VoiceProject, src: Source, min_len: float = 2.0, max_len: float = 12.0,
                      progress: Callable[[float, str], None] | None = None) -> list[Clip]:
    """Transcribe a source and replace its clips with sentence-aligned ones."""
    if progress:
        progress(0.0, "Loading Whisper (first use downloads the model)…")
    model = _get_model()
    segments, _info = model.transcribe(
        src.wav, vad_filter=True, beam_size=5, word_timestamps=True,
        condition_on_previous_text=False,     # avoids repetition loops on long audio
    )
    words = []
    for seg in segments:
        if progress and src.duration:
            progress(min(seg.end / src.duration, 1.0), f"[{last_device}] {seg.text.strip()[:60]}")
        words.extend(w for w in (seg.words or []) if w.end > w.start)
    rows = _words_to_rows(words, min_len, max_len)
    # Keep every word's timing: the gaps between them are this speaker's real pauses.
    src.words = [[round(w.start, 3), round(w.end, 3), w.word.strip()] for w in words]
    src.transcript = " ".join(r[2] for r in rows)

    # Pad each clip into the surrounding silence (≤0.2 s, never into a neighbour).
    out = []
    for i, (s, e, t) in enumerate(rows):
        prev_end = rows[i - 1][1] if i else 0.0
        next_start = rows[i + 1][0] if i + 1 < len(rows) else src.duration
        s2 = max(s - 0.2, (prev_end + s) / 2, 0.0)
        e2 = min(e + 0.2, (e + next_start) / 2, src.duration)
        if e2 - s2 >= min_len:
            out.append((s2, e2, t))
    return _replace_clips(project, src, out)
