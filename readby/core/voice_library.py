"""Downloadable natural voices: what's on offer, what's installed, and getting them.

Voices are open-source neural models run offline by sherpa-onnx (bundled in the
exe, ~20 MB). The models themselves are NOT bundled; each pack is downloaded on
demand from the sherpa-onnx model releases on GitHub and unpacked into
``data/voices/<pack id>/``.

Two kinds of pack:

kokoro  Kokoro-82M v1.0 (Apache-2.0). One ~350 MB download holds 28 English
        voices (US and UK). The best-sounding option.
piper   Piper voices (each ~70-115 MB, one speaker each). Fast even on old PCs.
        Each voice is trained on its own recordings, so each has its own licence;
        ``licence`` says which, and ``personal_only`` flags the ones whose
        recordings forbid commercial use (fine for listening at home).
"""

from __future__ import annotations

import os
import shutil
import tarfile
import threading
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from readby import config

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"


class DownloadCancelled(Exception):
    pass


@dataclass(frozen=True)
class Voice:
    pack: str            # pack id
    key: str             # speaker name inside the pack ("af_heart") or "0" for one-voice packs
    name: str            # "Heart"
    accent: str          # "US", "UK", "Scottish", "Irish"
    gender: str          # "female" | "male"
    stars: int = 0       # 0..3, our quality pick (3 = best)
    sid: int = 0         # speaker id inside the model

    @property
    def id(self) -> str:
        return f"{self.pack}:{self.key}"

    @property
    def label(self) -> str:
        return f"{self.name} ({self.accent}, {self.gender})"


@dataclass(frozen=True)
class Pack:
    id: str
    kind: str            # "kokoro" | "piper"
    archive: str         # file name on the releases page (without .tar.bz2)
    title: str
    blurb: str
    size_mb: int
    licence: str
    personal_only: bool = False
    voices: tuple[Voice, ...] = field(default_factory=tuple)

    @property
    def url(self) -> str:
        return RELEASES + self.archive + ".tar.bz2"


# --------------------------------------------------------------------------- catalogue

# Kokoro v1.0 English speakers: (speaker id in the model, key, name, accent, gender, stars).
# Stars follow the Kokoro authors' own quality grades (A/B = 3, C+ = 2, C = 1).
_KOKORO = [
    (3, "af_heart", "Heart", "US", "female", 3), (2, "af_bella", "Bella", "US", "female", 3),
    (6, "af_nicole", "Nicole", "US", "female", 2), (1, "af_aoede", "Aoede", "US", "female", 2),
    (5, "af_kore", "Kore", "US", "female", 2), (9, "af_sarah", "Sarah", "US", "female", 2),
    (0, "af_alloy", "Alloy", "US", "female", 1), (7, "af_nova", "Nova", "US", "female", 1),
    (10, "af_sky", "Sky", "US", "female", 0), (4, "af_jessica", "Jessica", "US", "female", 0),
    (8, "af_river", "River", "US", "female", 0),
    (14, "am_fenrir", "Fenrir", "US", "male", 2), (16, "am_michael", "Michael", "US", "male", 2),
    (18, "am_puck", "Puck", "US", "male", 2), (12, "am_echo", "Echo", "US", "male", 0),
    (13, "am_eric", "Eric", "US", "male", 0), (15, "am_liam", "Liam", "US", "male", 0),
    (17, "am_onyx", "Onyx", "US", "male", 0), (11, "am_adam", "Adam", "US", "male", 0),
    (19, "am_santa", "Santa", "US", "male", 0),
    (21, "bf_emma", "Emma", "UK", "female", 3), (22, "bf_isabella", "Isabella", "UK", "female", 1),
    (20, "bf_alice", "Alice", "UK", "female", 0), (23, "bf_lily", "Lily", "UK", "female", 0),
    (26, "bm_george", "George", "UK", "male", 1), (25, "bm_fable", "Fable", "UK", "male", 1),
    (27, "bm_lewis", "Lewis", "UK", "male", 0), (24, "bm_daniel", "Daniel", "UK", "male", 0),
]

KOKORO = Pack(
    id="kokoro", kind="kokoro", archive="kokoro-multi-lang-v1_0",
    title="Kokoro voices (28 English voices)",
    blurb="The most natural-sounding voices here. One download gives you all 28 US and UK voices.",
    size_mb=350, licence="Apache 2.0 (free for any use)",
    voices=tuple(Voice("kokoro", k, n, a, g, st, sid) for sid, k, n, a, g, st in _KOKORO),
)


def _piper(name: str, accent: str, gender: str, quality: str, size: int, licence: str,
           blurb: str, stars: int = 1, personal_only: bool = False) -> Pack:
    loc = "en_GB" if accent in ("UK", "Scottish", "Irish") else "en_US"
    pid = f"piper-{name}"
    title = name.replace("_", " ").title()
    return Pack(id=pid, kind="piper", archive=f"vits-piper-{loc}-{name}-{quality}",
                title=f"{title} (Piper, {accent}, {gender})", blurb=blurb, size_mb=size,
                licence=licence, personal_only=personal_only,
                voices=(Voice(pid, "0", title, accent, gender, stars, 0),))


PIPER = [
    _piper("cori", "UK", "female", "high", 115, "Public domain",
           "Warm British reader trained on LibriVox audiobooks.", 2),
    _piper("ljspeech", "US", "female", "high", 115, "Public domain",
           "Clear American reader trained on audiobook recordings.", 2),
    _piper("lessac", "US", "female", "high", 115, "Research recordings (personal use only)",
           "Expressive American narrator.", 2, personal_only=True),
    _piper("ryan", "US", "male", "high", 115, "CC BY-NC-SA 4.0 (personal use only)",
           "Steady American male reader.", 2, personal_only=True),
    _piper("kristin", "US", "female", "medium", 67, "Public domain",
           "American reader trained on LibriVox audiobooks.", 1),
    _piper("norman", "US", "male", "medium", 67, "Public domain",
           "American male reader trained on LibriVox audiobooks.", 1),
    _piper("john", "US", "male", "medium", 67, "Public domain",
           "American male reader trained on LibriVox audiobooks.", 1),
    _piper("bryce", "US", "male", "medium", 67, "Public domain", "Younger American male voice.", 1),
    _piper("joe", "US", "male", "medium", 67, "CC0 (free for any use)", "Relaxed American male voice.", 1),
    _piper("alan", "UK", "male", "medium", 67, "Mycroft Mimic 3 voice (free licence)",
           "British male voice.", 1),
    _piper("northern_english_male", "UK", "male", "medium", 67, "CC BY-SA 4.0",
           "Northern English male voice.", 1),
    _piper("alba", "Scottish", "female", "medium", 67, "CC BY 4.0", "Scottish female voice.", 1),
    _piper("jenny_dioco", "Irish", "female", "medium", 67, "Jenny dataset licence (free with credit)",
           "Irish-English female voice.", 1),
    _piper("hfc_female", "US", "female", "medium", 67, "CC BY-NC-SA 4.0 (personal use only)",
           "Bright American female voice.", 1, personal_only=True),
    _piper("hfc_male", "US", "male", "medium", 67, "CC BY-NC-SA 4.0 (personal use only)",
           "American male voice.", 1, personal_only=True),
]

PACKS: dict[str, Pack] = {p.id: p for p in [KOKORO, *PIPER]}


# --------------------------------------------------------------------------- install state

def voices_dir() -> Path:
    return config.DATA_DIR / "voices"


def pack_dir(pack: Pack | str) -> Path:
    pid = pack if isinstance(pack, str) else pack.id
    return voices_dir() / pid


def _model_file(d: Path, kind: str) -> Path | None:
    if kind == "kokoro":
        f = d / "model.onnx"
        return f if f.exists() else None
    found = sorted(d.glob("*.onnx"))
    return found[0] if found else None


def is_installed(pack: Pack | str) -> bool:
    p = PACKS[pack] if isinstance(pack, str) else pack
    d = pack_dir(p)
    return (d / "tokens.txt").exists() and (d / "espeak-ng-data").is_dir() and _model_file(d, p.kind) is not None


def installed_packs() -> list[Pack]:
    return [p for p in PACKS.values() if is_installed(p)]


def installed_voices() -> list[Voice]:
    """Installed voices, best first."""
    out = [v for p in installed_packs() for v in p.voices]
    return sorted(out, key=lambda v: (-v.stars, v.pack != "kokoro", v.accent, v.gender, v.name))


def find_voice(voice_id: str) -> Voice | None:
    """Look a voice up by id. Old settings stored bare Kokoro names ("af_heart")."""
    if voice_id and ":" not in voice_id:
        voice_id = f"kokoro:{voice_id}"
    pid, _, key = (voice_id or "").partition(":")
    pack = PACKS.get(pid)
    if not pack:
        return None
    return next((v for v in pack.voices if v.key == key), None)


def disk_used_mb() -> float:
    d = voices_dir()
    if not d.exists():
        return 0.0
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) / 1e6


# --------------------------------------------------------------------------- download

def download(pack: Pack | str, progress: Callable[[float, str], None] | None = None,
             cancel: threading.Event | None = None) -> Pack:
    """Download and unpack one pack into data/voices/<id>. Safe to re-run."""
    p = PACKS[pack] if isinstance(pack, str) else pack
    progress = progress or (lambda f, m="": None)
    root = voices_dir()
    work = root / "_downloads"
    work.mkdir(parents=True, exist_ok=True)
    archive = work / f"{p.archive}.tar.bz2"
    part = archive.with_suffix(".bz2.part")

    def stop_if_cancelled():
        if cancel is not None and cancel.is_set():
            raise DownloadCancelled("Download cancelled")

    # 1) fetch (resumes a partial download if the server allows it)
    if not archive.exists():
        have = part.stat().st_size if part.exists() else 0
        req = urllib.request.Request(p.url, headers={"User-Agent": "VivaVoce"})
        if have:
            req.add_header("Range", f"bytes={have}-")
        with urllib.request.urlopen(req, timeout=60) as r:
            if have and r.status != 206:         # server ignored the range: start over
                have = 0
            total = int(r.headers.get("Content-Length") or 0) + have
            with open(part, "ab" if have else "wb") as f:
                got = have
                while True:
                    stop_if_cancelled()
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total:
                        progress(0.9 * got / total, f"Downloading {p.title}: {got / 1e6:.0f} of {total / 1e6:.0f} MB")
        if total and part.stat().st_size < total:
            raise OSError("The download was cut short. Please try again.")
        part.replace(archive)

    # 2) unpack into a temporary folder, then move into place
    stop_if_cancelled()
    progress(0.92, f"Unpacking {p.title} (this can take a minute)…")
    tmp = work / f"{p.id}.unpacking"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with tarfile.open(archive, "r:bz2") as tf:
        try:
            tf.extractall(tmp, filter="data")     # refuses paths outside tmp
        except TypeError:                         # Python without extraction filters
            for m in tf.getmembers():
                if m.name.startswith(("/", "\\")) or ".." in Path(m.name).parts:
                    raise OSError(f"Unsafe path in download: {m.name}")
            tf.extractall(tmp)
    inner = [d for d in tmp.iterdir() if d.is_dir()]
    src = inner[0] if len(inner) == 1 else tmp
    dest = pack_dir(p)
    if dest.exists():                             # a broken earlier install: keep it aside
        dest.rename(root / "_downloads" / f"{p.id}.old-{os.getpid()}")
    shutil.move(str(src), str(dest))
    shutil.rmtree(tmp, ignore_errors=True)
    archive.unlink(missing_ok=True)               # our own temporary download, no longer needed
    if not is_installed(p):
        raise OSError(f"{p.title} downloaded but some files are missing.")
    progress(1.0, f"{p.title} ready")
    return p


# --------------------------------------------------------------------------- engine side

_tts_cache: dict[str, object] = {}
_tts_lock = threading.Lock()
_gen_lock = threading.Lock()      # live reading and the Voices page may both speak


def sherpa_available() -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec("sherpa_onnx") is not None
    except (ImportError, ValueError):
        return False


def load_tts(pack: Pack, accent: str = "US"):
    """The sherpa-onnx engine for a pack, created once and reused.

    Kokoro gets one engine per accent, so British voices use British
    pronunciations ("tomato", "schedule")."""
    gb = pack.kind == "kokoro" and accent == "UK"
    key = pack.id + (":gb" if gb else "")
    with _tts_lock:
        if key in _tts_cache:
            return _tts_cache[key]
        import sherpa_onnx as so
        d = pack_dir(pack)
        threads = max(1, min(8, (os.cpu_count() or 4) - 1))
        if pack.kind == "kokoro":
            model = so.OfflineTtsModelConfig(
                kokoro=so.OfflineTtsKokoroModelConfig(
                    model=str(d / "model.onnx"), voices=str(d / "voices.bin"),
                    tokens=str(d / "tokens.txt"), data_dir=str(d / "espeak-ng-data"),
                    lexicon=str(d / ("lexicon-gb-en.txt" if gb else "lexicon-us-en.txt")),
                    dict_dir=str(d / "dict"), lang="en-gb-x-rp" if gb else "en-us"),
                num_threads=threads)
        else:
            model = so.OfflineTtsModelConfig(
                vits=so.OfflineTtsVitsModelConfig(
                    model=str(_model_file(d, "piper")), tokens=str(d / "tokens.txt"),
                    data_dir=str(d / "espeak-ng-data")),
                num_threads=threads)
        tts = so.OfflineTts(so.OfflineTtsConfig(model=model, max_num_sentences=1))
        _tts_cache[key] = tts
        return tts


def speak(voice: Voice, text: str, speed: float = 1.0):
    """(float32 samples, sample_rate) for ``text`` in ``voice``."""
    import numpy as np
    pack = PACKS[voice.pack]
    tts = load_tts(pack, voice.accent)
    with _gen_lock:
        audio = tts.generate(text, sid=voice.sid, speed=float(speed))
    samples = np.asarray(audio.samples, dtype=np.float32)
    return samples, int(audio.sample_rate)
