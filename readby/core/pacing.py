"""Pauses and pacing for narration.

A neural voice decides the pauses *inside* each piece of text it's given, from
the punctuation and from the speaking style it heard in the reference. The
pauses *between* pieces are ours to choose. Viva Voce makes those the speaker's
own: when a source is transcribed, every word gets a start and end time, and
the gaps after sentence-ending words tell us how long this person really
pauses between sentences — and, from the longer ones, between thoughts.

Every narrated chunk is then post-processed the same way, for live listening
and for exports alike:
    trim the model's own (inconsistent) leading/trailing silence
    → keep a short natural lead-in and release tail
    → append the speaker's pause for what follows (sentence / paragraph / chapter)
"""

from __future__ import annotations

import wave
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

SENTENCE_END = (".", "!", "?", "…", '."', '?"', '!"', ".”", "?”", "!”")
PHRASE_END = (",", ";", ":", "—", "–")
MAX_GAP = 3.0          # longer gaps are interruptions / other speakers, not pacing
LEAD_IN = 0.04         # seconds of silence kept before speech starts
TAIL = 0.10            # seconds kept after the last audible frame (breath/release)
FADE = 0.008           # tiny fade in/out at each cut so joins never click
PHRASE_PAUSE = 0.12    # where a very long sentence had to be split: barely a breath


@dataclass
class PauseProfile:
    sentence: float = 0.45       # between sentences (between chunks inside a paragraph)
    paragraph: float = 0.95      # at a paragraph break
    chapter: float = 1.6         # at the end of a chapter
    phrase: float = 0.0          # median pause at commas (informational: the model handles these)
    words_per_sec: float = 0.0   # speaking rate while talking (informational, ~2.5 is average)
    samples: int = 0             # how many sentence gaps were measured (0 = defaults)

    @property
    def measured(self) -> bool:
        return self.samples > 0

    def after(self, brk: str) -> float:
        """Silence after a chunk, by what follows it.

        "phrase" is a long sentence split mid-way (keep it flowing), "heading"
        is a chapter title or section heading (a clear beat before the text)."""
        return {"phrase": PHRASE_PAUSE, "sentence": self.sentence, "paragraph": self.paragraph,
                "heading": max(1.0, self.paragraph * 1.25), "chapter": self.chapter}.get(brk, self.sentence)

    def to_json(self) -> dict:
        return {k: round(v, 3) if isinstance(v, float) else v for k, v in asdict(self).items()}

    @classmethod
    def from_json(cls, d: dict | None) -> "PauseProfile":
        if not d:
            return cls()
        known = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in d.items() if k in known})

    def describe(self) -> str:
        if not self.measured:
            return "Default pauses (transcribe a source to measure this speaker's)"
        pace = f" · {self.words_per_sec:.1f} words/s" if self.words_per_sec else ""
        return (f"Pauses: sentence {self.sentence:.2f}s · paragraph {self.paragraph:.2f}s"
                f" · comma {self.phrase:.2f}s{pace}")


def measure(sources: list[tuple[list[list], list[tuple[float, float]] | None]]) -> PauseProfile:
    """Measure pauses from timed words, across one or more sources.

    ``sources`` is ``[(words, keep), ...]`` where ``words`` is
    ``[[start, end, "word"], ...]`` in time order and ``keep`` lists the clip
    intervals you kept (``None`` = everything). Only words inside kept clips
    count, so an interviewer's lines or a rejected stretch don't skew it.
    """
    sentence, phrase, n_words, spoken = [], [], 0, 0.0
    for words, keep in sources:
        def kept(w) -> bool:
            if keep is None:
                return True
            mid = (w[0] + w[1]) / 2
            return any(a <= mid <= b for a, b in keep)

        short_gaps = []
        for prev, nxt in zip(words, words[1:]):
            if not (kept(prev) and kept(nxt)):
                continue
            gap = nxt[0] - prev[1]
            if gap < 0 or gap > MAX_GAP:
                continue
            token = prev[2].strip()
            if token.endswith(SENTENCE_END):
                sentence.append(gap)
            elif token.endswith(PHRASE_END):
                phrase.append(gap)
            if gap < 0.3 and not token.endswith(SENTENCE_END):
                short_gaps.append(gap)
        for w in words:
            if kept(w):
                n_words += 1
                spoken += max(0.0, w[1] - w[0])
        spoken += sum(short_gaps)
    return summarize(sentence, phrase, n_words / spoken if spoken > 5 else 0.0)


def summarize(sentence: list[float], phrase: list[float], words_per_sec: float = 0.0) -> PauseProfile:
    p = PauseProfile(words_per_sec=round(words_per_sec, 2))
    if phrase:
        p.phrase = float(np.median(phrase))
    if len(sentence) >= 5:
        s = np.array(sentence)
        p.sentence = float(np.clip(np.median(s), 0.2, 1.2))
        # The longer end of their sentence gaps is how they pause between thoughts.
        p.paragraph = float(np.clip(np.percentile(s, 85), p.sentence * 1.4, 2.2))
        p.chapter = max(1.5, p.paragraph * 1.6)
        p.samples = len(sentence)
    return p


# --------------------------------------------------------------------------- audio

def _frames_db(x: np.ndarray, sr: int, frame: float = 0.01) -> np.ndarray:
    n = max(1, int(sr * frame))
    usable = x[: x.size // n * n]
    if usable.size == 0:
        return np.zeros(0)
    return 20 * np.log10(np.sqrt(np.mean(usable.reshape(-1, n) ** 2, axis=1)) + 1e-9)


def pace_wav(src: Path, dst: Path, pause_after: float) -> Path:
    """Trim a synthesized WAV's own silence and append ``pause_after`` seconds."""
    with wave.open(str(src), "rb") as w:
        params = w.getparams()
        raw = w.readframes(params.nframes)
    if params.sampwidth != 2:
        raise ValueError("Expected 16-bit PCM audio from the voice engine.")
    pcm = np.frombuffer(raw, dtype="<i2").reshape(-1, params.nchannels)
    mono = pcm.mean(axis=1).astype(np.float32) / 32768.0
    sr = params.framerate
    db = _frames_db(mono, sr)
    if db.size:
        thr = max(db.max() - 40.0, -60.0)
        loud = np.nonzero(db > thr)[0]
        if loud.size:
            hop = int(sr * 0.01)
            a = max(0, loud[0] * hop - int(sr * LEAD_IN))
            b = min(pcm.shape[0], (loud[-1] + 1) * hop + int(sr * TAIL))
            pcm = pcm[a:b].copy()
    nf = min(int(sr * FADE), pcm.shape[0] // 4)
    if nf > 1:
        ramp = np.linspace(0.0, 1.0, nf, dtype=np.float32)[:, None]
        pcm[:nf] = (pcm[:nf] * ramp).astype("<i2")
        pcm[-nf:] = (pcm[-nf:] * ramp[::-1]).astype("<i2")
    silence = np.zeros((int(sr * max(0.0, pause_after)), params.nchannels), dtype="<i2")
    with wave.open(str(dst), "wb") as out:
        out.setnchannels(params.nchannels)
        out.setsampwidth(2)
        out.setframerate(sr)
        out.writeframes(np.concatenate([pcm, silence]).astype("<i2").tobytes())
    return dst
