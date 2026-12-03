"""Text-to-speech engines.

Every engine turns a short piece of text into a WAV file. That single contract
is all the player (live reading) and the exporter (recordings) rely on, so a new
engine is one class with ``voices()`` and ``synth()``.

Engines
-------
system   Windows' built-in SAPI voices (offline, instant, always available on
         Windows). On Linux/macOS it falls back to ``espeak-ng`` if installed.
natural  Open-source neural voices (Kokoro, Piper) run offline by sherpa-onnx. The
         voice models are downloaded on demand (see ``voice_library``).
expressive  Chatterbox Turbo, a narrator-like voice run offline by ONNX Runtime
         (no PyTorch). One-time download on the Voices page (see ``expressive``).
clone    Chatterbox zero-shot voice cloning driven by a Viva Voce voice profile.
         Optional: ``pip install chatterbox-tts`` (a GPU is strongly recommended).

``synth()`` is always called from a single background thread; engines create
their heavy objects lazily on first use, in that thread.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from readby.config import settings
from readby.core import pacing

_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class TTSUnavailable(RuntimeError):
    pass


def installed(*modules: str) -> bool:
    """True if the modules are installed — checked WITHOUT importing them.

    Importing chatterbox or kokoro pulls in PyTorch, transformers, spaCy…
    (seconds of work, and on Windows torch's DLLs can clash with Qt's if they
    load late). Availability checks run at startup, so they must stay cheap;
    real import problems surface when a voice is actually used.
    """
    import importlib.util
    try:
        return all(importlib.util.find_spec(m) is not None for m in modules)
    except (ImportError, ValueError):
        return False


class TTSEngine:
    id = "base"
    label = "Base"
    description = ""

    def __init__(self) -> None:
        self.voice = ""
        self.rate_wpm = 180
        self.pauses = pacing.PauseProfile()

    # -- capability ------------------------------------------------------------
    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        return True, ""

    def voices(self) -> list[tuple[str, str]]:
        """[(voice_id, display name), ...]"""
        return []

    def synth(self, text: str, out_wav: Path) -> Path:  # pragma: no cover - abstract
        raise NotImplementedError

    # -- caching ---------------------------------------------------------------
    def cache_key(self, text: str) -> str:
        h = hashlib.sha1(f"{self.id}|{self.voice}|{self.rate_wpm}|{text}".encode("utf-8"))
        return h.hexdigest()[:20]

    def synth_cached(self, text: str) -> Path:
        out = settings().cache_dir / "tts" / f"{self.cache_key(text)}.wav"
        if out.exists() and out.stat().st_size > 44:
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{threading.get_ident()}.part.wav")
        self.synth(text, tmp)
        tmp.replace(out)
        return out

    def pause_profile(self) -> pacing.PauseProfile:
        return self.pauses

    def spoken(self, text: str, brk: str = "sentence") -> str:
        """What the voice actually says for a chunk: abbreviations, numbers and
        Roman numerals written out, and the reader's own name list applied."""
        from readby.core.textnorm import for_speech
        return for_speech(text, settings().pronunciations, heading=brk == "heading") or text

    def render(self, text: str, brk: str = "sentence") -> Path:
        """Narration-ready audio for one chunk: the text made speakable, the
        model's own silence trimmed, then the pause that should follow it
        (phrase / sentence / paragraph / heading / chapter).
        Live reading and exports both use this, so they sound identical."""
        base = self.synth_cached(self.spoken(text, brk))
        pause = self.pause_profile().after(brk)
        out = base.with_name(f"{base.stem}_p{int(round(pause * 1000))}.wav")
        if out.exists() and out.stat().st_size > 44:
            return out
        tmp = out.with_suffix(f".{threading.get_ident()}.part.wav")
        pacing.pace_wav(base, tmp, pause)
        tmp.replace(out)
        return out


# =========================================================================== system

class SystemEngine(TTSEngine):
    id = "system"
    label = "System voices"
    description = "Voices built into Windows. Fast and offline."

    def __init__(self) -> None:
        super().__init__()
        self._local = threading.local()

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        if sys.platform == "win32":
            if installed("comtypes"):
                return True, ""
            return False, "Install 'comtypes' (pip install comtypes)."
        if shutil.which("espeak-ng") or shutil.which("espeak"):
            return True, ""
        return False, "No system speech engine found (needs Windows or espeak-ng)."

    # Windows SAPI ---------------------------------------------------------------
    def _sapi(self):
        sp = getattr(self._local, "sp", None)
        if sp is None:
            import comtypes
            import comtypes.client
            try:
                comtypes.CoInitialize()
            except OSError:
                pass
            sp = comtypes.client.CreateObject("SAPI.SpVoice")
            self._local.sp = sp
        return sp

    def voices(self) -> list[tuple[str, str]]:
        if sys.platform == "win32":
            try:
                toks = self._sapi().GetVoices()
                return [(toks.Item(i).Id, toks.Item(i).GetDescription()) for i in range(toks.Count)]
            except Exception:  # noqa: BLE001
                return []
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        if not exe:
            return []
        out = subprocess.run([exe, "--voices=en"], capture_output=True, text=True).stdout
        rows = [l.split() for l in out.splitlines()[1:] if l.strip()]
        return [(r[4], f"{r[3]} ({r[1]})") for r in rows if len(r) > 4]

    def synth(self, text: str, out_wav: Path) -> Path:
        if sys.platform == "win32":
            import comtypes.client
            sp = self._sapi()
            if self.voice:
                toks = sp.GetVoices()
                for i in range(toks.Count):
                    if toks.Item(i).Id == self.voice:
                        sp.Voice = toks.Item(i)
                        break
            # SAPI rate is -10..10; 0 is roughly 180 wpm, each step ~10%.
            sp.Rate = max(-10, min(10, round((self.rate_wpm - 180) / 18)))
            stream = comtypes.client.CreateObject("SAPI.SpFileStream")
            fmt = comtypes.client.CreateObject("SAPI.SpAudioFormat")
            fmt.Type = 26                     # SAFT24kHz16BitMono
            stream.Format = fmt
            stream.Open(str(out_wav), 3)      # SSFMCreateForWrite
            sp.AudioOutputStream = stream
            sp.Speak(text, 0)
            stream.Close()
            return out_wav
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        args = [exe, "-s", str(self.rate_wpm), "-w", str(out_wav)]
        if self.voice:
            args += ["-v", self.voice]
        subprocess.run(args + [text], check=True, capture_output=True)
        return out_wav


# =========================================================================== natural

class NaturalEngine(TTSEngine):
    id = "natural"
    label = "Natural voices"
    description = "Open-source neural voices (Kokoro, Piper), run offline. Download them on the Voices page."

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        from readby.core import voice_library as lib
        if not lib.sherpa_available():
            return False, "The speech library (sherpa-onnx) is missing: pip install -r requirements.txt"
        if not lib.installed_voices():
            return False, "No natural voices downloaded yet. Get some on the Voices page."
        return True, ""

    def voices(self):
        from readby.core import voice_library as lib
        return [(v.id, v.label) for v in lib.installed_voices()]

    def _voice(self):
        from readby.core import voice_library as lib
        v = lib.find_voice(self.voice)
        if v is None or not lib.is_installed(v.pack):
            installed = lib.installed_voices()
            if not installed:
                raise TTSUnavailable("No natural voices downloaded yet. Get some on the Voices page.")
            v = installed[0]
        return v

    def cache_key(self, text: str) -> str:
        try:
            vid = self._voice().id
        except TTSUnavailable:
            vid = self.voice
        h = hashlib.sha1(f"natural2|{vid}|{self.rate_wpm}|{text}".encode("utf-8"))
        return h.hexdigest()[:20]

    def synth(self, text: str, out_wav: Path) -> Path:
        from readby.core import voice_library as lib
        samples, sr = lib.speak(self._voice(), text, speed=self.rate_wpm / 180)
        write_wav(out_wav, samples, sr)
        return out_wav


def write_wav(path: Path, samples, sample_rate: int) -> None:
    """Float samples (-1..1) to a 16-bit mono WAV, with no extra libraries."""
    import wave

    import numpy as np
    a = np.asarray(samples, dtype=np.float32).reshape(-1)
    if a.size == 0:
        a = np.zeros(sample_rate // 10, dtype=np.float32)
    pcm = (np.clip(a, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sample_rate))
        w.writeframes(pcm.tobytes())


# =========================================================================== expressive

class ExpressiveEngine(TTSEngine):
    id = "expressive"
    label = "Expressive voices"
    description = "Chatterbox Turbo: a narrator-like open-source voice, run offline. Download it on the Voices page."

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        from readby.core import expressive as ex
        if not ex.onnxruntime_available():
            return False, "The speech library (onnxruntime) is missing: pip install -r requirements.txt"
        if not ex.is_installed():
            return False, "Not downloaded yet. Get it on the Voices page (one-time download)."
        return True, ""

    def voices(self):
        from readby.core import expressive as ex
        return ex.voices()

    def cache_key(self, text: str) -> str:
        from readby.core import expressive as ex
        ref = ex.reference_for(self.voice)
        stamp = ""
        try:
            stamp = str(int(ref.stat().st_mtime))
        except OSError:
            pass
        h = hashlib.sha1(f"expressive1|{self.voice}|{stamp}|{ex.VARIANTS}|{text}".encode("utf-8"))
        return h.hexdigest()[:20]

    def pause_profile(self) -> pacing.PauseProfile:
        if self.voice.startswith("profile:"):
            try:
                from readby.core.voice.profile import load_profile
                return load_profile(self.voice.partition(":")[2]).pause_profile
            except Exception:  # noqa: BLE001
                pass
        return self.pauses

    def synth(self, text: str, out_wav: Path) -> Path:
        from readby.core import expressive as ex
        samples, sr = ex.speak(self.voice, text)
        write_wav(out_wav, samples, sr)
        return out_wav


# =========================================================================== clone

class CloneEngine(TTSEngine):
    id = "clone"
    label = "My voice profiles"
    description = "Reads in a voice you built in the Voice Builder (Chatterbox)."

    _model = None
    _model_lock = threading.Lock()
    _gen_lock = threading.Lock()

    def __init__(self) -> None:
        super().__init__()
        # None = use the profile's own settings (set in the Voice Builder tester).
        self.exaggeration: float | None = None
        self.cfg_weight: float | None = None

    def _profile(self):
        from readby.core.voice.profile import load_profile
        if not self.voice:
            raise TTSUnavailable("Choose a voice profile first.")
        return load_profile(self.voice)

    def _knobs(self, prof) -> tuple[float, float]:
        ex = prof.exaggeration if self.exaggeration is None else self.exaggeration
        cfg = prof.cfg_weight if self.cfg_weight is None else self.cfg_weight
        return float(ex), float(cfg)

    def pause_profile(self) -> pacing.PauseProfile:
        try:
            return self._profile().pause_profile
        except Exception:  # noqa: BLE001
            return self.pauses

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        if installed("chatterbox", "torch", "soundfile"):
            return True, ""
        return False, "Optional: run setup.bat option 2 (see docs/VOICE_PROFILES.md)"

    def voices(self):
        from readby.core.voice.profile import list_profiles
        return [(p.folder.name, p.name) for p in list_profiles()]

    def cache_key(self, text: str) -> str:
        # Include the profile's build stamp and knobs so changes refresh the audio.
        stamp, ex, cfg = "", self.exaggeration, self.cfg_weight
        try:
            prof = self._profile()
            stamp = prof.built_at
            ex, cfg = self._knobs(prof)
        except Exception:  # noqa: BLE001
            pass
        h = hashlib.sha1(f"clone|{self.voice}|{stamp}|{ex}|{cfg}|{text}".encode())
        return h.hexdigest()[:20]

    @staticmethod
    def pick_device() -> str:
        """'cuda' if usable, else 'cpu'. Explains clearly when torch can't drive the GPU."""
        import torch
        want = settings().compute_device
        if want == "cpu":
            return "cpu"
        if not torch.cuda.is_available():
            if want == "cuda":
                raise TTSUnavailable("CUDA was requested but this PyTorch build has no GPU support. "
                                     "Re-run setup.bat and choose option 2.")
            return "cpu"
        major, minor = torch.cuda.get_device_capability(0)
        arch = f"sm_{major}{minor}"
        if arch not in torch.cuda.get_arch_list():
            # e.g. RTX 50-series (sm_120) with a PyTorch older than 2.7 / not built for CUDA 12.8
            raise TTSUnavailable(
                f"PyTorch {torch.__version__} can't run on {torch.cuda.get_device_name(0)} ({arch}). "
                "Re-run setup.bat and choose option 2 to install the CUDA 12.8 build.")
        return "cuda"

    @classmethod
    def model(cls):
        with cls._model_lock:
            if cls._model is None:
                import torch
                from chatterbox.tts import ChatterboxTTS
                dev = cls.pick_device()
                if dev == "cuda":
                    torch.backends.cuda.matmul.allow_tf32 = True
                    torch.backends.cudnn.allow_tf32 = True
                cls._model = ChatterboxTTS.from_pretrained(device=dev)
                cls._model.readby_conds_for = None
            return cls._model

    def synth(self, text: str, out_wav: Path) -> Path:
        import soundfile as sf
        import torch
        prof = self._profile()
        ex, cfg = self._knobs(prof)
        m = self.model()
        # One model, possibly two callers (live reading + the Voice Builder test).
        with self._gen_lock, torch.inference_mode():
            # Analysing the reference (speaker embedding + prompt tokens) is the same
            # work for every sentence, so do it once per profile build, not per call.
            key = (str(prof.reference_wav), prof.built_at)
            if getattr(m, "readby_conds_for", None) != key:
                m.prepare_conditionals(str(prof.reference_wav), exaggeration=ex)
                m.readby_conds_for = key
            wav = m.generate(text, exaggeration=ex, cfg_weight=cfg)
        sf.write(str(out_wav), wav.squeeze(0).detach().cpu().float().numpy(), m.sr, subtype="PCM_16")
        return out_wav


# =========================================================================== registry

ENGINES: dict[str, type[TTSEngine]] = {e.id: e for e in (SystemEngine, NaturalEngine, ExpressiveEngine, CloneEngine)}


def make_engine(engine_id: str | None = None) -> TTSEngine:
    s = settings()
    cls = ENGINES.get(engine_id or s.tts_engine, SystemEngine)
    ok, why = cls.is_available()
    if not ok:
        raise TTSUnavailable(f"{cls.label} is not available. {why}")
    eng = cls()
    eng.rate_wpm = s.speech_rate
    eng.voice = {SystemEngine: s.system_voice, NaturalEngine: s.natural_voice,
                 ExpressiveEngine: s.expressive_voice, CloneEngine: s.clone_profile}.get(cls, "")
    return eng
