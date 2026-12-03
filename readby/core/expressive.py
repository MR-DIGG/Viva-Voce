"""Expressive voices: Chatterbox Turbo, run offline with ONNX Runtime.

Chatterbox Turbo (Resemble AI, MIT licence, 350M parameters) reads with far
more feeling than Kokoro or Piper: it rises and falls like a narrator and
handles dialogue well. It is a *voice-copying* model: it speaks in the voice
of a short reference recording. Viva Voce gives it:

* a few built-in narrator references (``assets/narrators/*.wav``, ~9 s each,
  made with the Apache-2.0 Kokoro voices so they're free to use), and
* every voice profile made in the Voice Builder, so your own voices work here
  too, without installing PyTorch.

Nothing heavy is bundled in the exe. The model (~1.4 GB) is a one-time
download from Resemble AI's official ONNX release on Hugging Face into
``data/voices/chatterbox-turbo/``. It runs on the graphics card through
DirectML when there is one (any make), otherwise on the processor. While one
sentence is being turned into sound, the next is already being written, so a
multi-core PC keeps two parts busy at once.
"""

from __future__ import annotations

import os
import threading
import time
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from readby import config
from readby.core.voice_library import DownloadCancelled

REPO = "ResembleAI/chatterbox-turbo-ONNX"
REVISION = "main"
BASE = f"https://huggingface.co/{REPO}/resolve/{REVISION}/"
PACK_ID = "chatterbox-turbo"
TITLE = "Chatterbox Turbo (expressive narrator)"
LICENCE = "MIT (free for any use)"

# Which precision of each part to fetch. The text model is 4-bit (fast on a
# CPU, no audible loss), the part that makes the actual sound stays full
# precision because it decides how clean the voice is.
VARIANTS = {
    "speech_encoder": "_quantized",
    "embed_tokens": "_quantized",
    "language_model": "_q4",
    "conditional_decoder": "",
}
SIZE_MB = 1420

SAMPLE_RATE = 24000
START_SPEECH = 6561
STOP_SPEECH = 6562
SILENCE = 4299
KV_HEADS = 16
HEAD_DIM = 64
MAX_NEW_TOKENS = 1000          # ~40 s of speech: far more than one chunk needs
REPETITION_PENALTY = 1.2
REFERENCE_MAX_S = 15.0


# --------------------------------------------------------------------------- files

def files() -> list[str]:
    out = ["tokenizer.json"]
    for name, suffix in VARIANTS.items():
        out += [f"onnx/{name}{suffix}.onnx", f"onnx/{name}{suffix}.onnx_data"]
    return out


def model_dir() -> Path:
    return config.DATA_DIR / "voices" / PACK_ID


def is_installed() -> bool:
    d = model_dir()
    return all((d / f).exists() and (d / f).stat().st_size > 0 for f in files())


def onnxruntime_available() -> bool:
    import importlib.util
    try:
        return all(importlib.util.find_spec(m) is not None for m in ("onnxruntime", "tokenizers"))
    except (ImportError, ValueError):
        return False


def _remote_size(url: str) -> int:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "VivaVoce"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return int(r.headers.get("Content-Length") or 0)


def download(progress: Callable[[float, str], None] | None = None,
             cancel: threading.Event | None = None) -> str:
    """Fetch every model file into data/voices/chatterbox-turbo. Resumable."""
    progress = progress or (lambda f, m="": None)
    d = model_dir()
    todo = [f for f in files() if not (d / f).exists()]
    if not todo:
        progress(1.0, f"{TITLE} ready")
        return PACK_ID
    progress(0.0, "Checking download size…")
    sizes = {}
    for f in todo:
        try:
            sizes[f] = _remote_size(BASE + f)
        except OSError:
            sizes[f] = 0
    total = sum(sizes.values()) or SIZE_MB * 1_000_000
    done = 0
    for f in todo:
        if cancel is not None and cancel.is_set():
            raise DownloadCancelled("Download cancelled")
        dest = d / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        have = part.stat().st_size if part.exists() else 0
        req = urllib.request.Request(BASE + f, headers={"User-Agent": "VivaVoce"})
        if have:
            req.add_header("Range", f"bytes={have}-")
        with urllib.request.urlopen(req, timeout=60) as r:
            if have and r.status != 206:
                have = 0
            with open(part, "ab" if have else "wb") as out:
                got = have
                while True:
                    if cancel is not None and cancel.is_set():
                        raise DownloadCancelled("Download cancelled")
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    got += len(chunk)
                    progress(min(0.99, (done + got) / total),
                             f"Downloading {TITLE}: {(done + got) / 1e6:,.0f} of {total / 1e6:,.0f} MB")
        if sizes.get(f) and part.stat().st_size < sizes[f]:
            raise OSError("The download was cut short. Please try again; it carries on where it stopped.")
        part.replace(dest)
        done += sizes.get(f) or dest.stat().st_size
    if not is_installed():
        raise OSError(f"{TITLE} downloaded but some files are missing.")
    progress(1.0, f"{TITLE} ready")
    return PACK_ID


# --------------------------------------------------------------------------- voices

@dataclass(frozen=True)
class Narrator:
    key: str
    name: str
    accent: str
    gender: str

    @property
    def id(self) -> str:
        return f"narrator:{self.key}"

    @property
    def label(self) -> str:
        return f"{self.name} ({self.accent}, {self.gender})"


NARRATORS = [
    Narrator("heart", "Heart", "US", "female"), Narrator("michael", "Michael", "US", "male"),
    Narrator("emma", "Emma", "UK", "female"), Narrator("george", "George", "UK", "male"),
    Narrator("fenrir", "Fenrir", "US", "male"), Narrator("fable", "Fable", "UK", "male"),
]


def narrators_dir() -> Path:
    import sys
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / "assets" / "narrators"


def voices() -> list[tuple[str, str]]:
    """[(voice id, label)]: built-in narrators, then the Voice Builder's profiles."""
    out = [(n.id, n.label) for n in NARRATORS if (narrators_dir() / f"{n.key}.wav").exists()]
    try:
        from readby.core.voice.profile import list_profiles
        out += [(f"profile:{p.folder.name}", f"{p.name} (my voice)") for p in list_profiles()
                if Path(p.reference_wav).exists()]
    except Exception:  # noqa: BLE001 - profiles are optional
        pass
    return out


def reference_for(voice_id: str) -> Path:
    kind, _, key = (voice_id or "narrator:heart").partition(":")
    if kind == "profile":
        from readby.core.voice.profile import load_profile
        return Path(load_profile(key).reference_wav)
    f = narrators_dir() / f"{key}.wav"
    return f if f.exists() else narrators_dir() / "heart.wav"


# --------------------------------------------------------------------------- audio helpers

def read_wav_24k(path: Path) -> "np.ndarray":
    """Mono float32 at 24 kHz, at most REFERENCE_MAX_S long, without extra libraries."""
    import numpy as np
    with wave.open(str(path), "rb") as w:
        sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    elif sw == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
    elif sw == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sw}")
    x = x.reshape(-1, ch).mean(axis=1)
    x = x[: int(sr * REFERENCE_MAX_S)]
    if sr != SAMPLE_RATE:
        x = resample(x, sr, SAMPLE_RATE)
    return x.astype(np.float32)


def resample(x, sr_in: int, sr_out: int):
    """Band-limited resampling with a windowed-sinc filter (good enough for speech)."""
    import numpy as np
    if sr_in == sr_out or x.size == 0:
        return x
    ratio = sr_out / sr_in
    n_out = int(round(x.size * ratio))
    t = np.arange(n_out) / ratio
    cutoff = min(1.0, ratio)
    half = 16
    idx0 = np.floor(t).astype(np.int64)
    out = np.zeros(n_out, dtype=np.float64)
    for k in range(-half + 1, half + 1):
        idx = idx0 + k
        valid = (idx >= 0) & (idx < x.size)
        d = t - idx
        w = cutoff * np.sinc(cutoff * d) * (0.5 + 0.5 * np.cos(np.pi * d / half))
        out[valid] += x[idx[valid]] * w[valid]
    return out.astype(np.float32)


# --------------------------------------------------------------------------- the model

class ChatterboxTurbo:
    """The four ONNX parts and the generation loop (no PyTorch needed)."""

    def __init__(self, d: Path | None = None, threads: int | None = None, gpu: bool = False) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer
        d = d or model_dir()
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.intra_op_num_threads = threads or max(1, min(8, (os.cpu_count() or 4) - 1))
        opts.log_severity_level = 3
        providers = ["CPUExecutionProvider"]
        if gpu:
            # DirectML runs on any Windows graphics card (NVIDIA, AMD, Intel).
            opts.enable_mem_pattern = False
            opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            providers = ["DmlExecutionProvider", "CPUExecutionProvider"]
        self.device = "graphics card" if gpu else "processor"

        def session(name):
            return ort.InferenceSession(str(d / f"onnx/{name}{VARIANTS[name]}.onnx"), sess_options=opts,
                                        providers=providers)
        self.encoder = session("speech_encoder")
        self.embed = session("embed_tokens")
        self.lm = session("language_model")
        self.decoder = session("conditional_decoder")
        self.tokenizer = Tokenizer.from_file(str(d / "tokenizer.json"))
        self.kv_inputs = [i for i in self.lm.get_inputs() if "past_key_values" in i.name]
        self.lm_inputs = {i.name for i in self.lm.get_inputs()}
        self.lm_outputs = [o.name for o in self.lm.get_outputs()]
        self._conds: dict[str, dict] = {}

    # -- voice -----------------------------------------------------------------
    def conditionals(self, ref: Path) -> dict:
        """What the model needs from the reference voice. Worked out once per
        voice (and remembered on disk), not for every sentence."""
        import numpy as np
        st = ref.stat()
        key = f"{ref.resolve()}|{st.st_size}|{int(st.st_mtime)}"
        if key in self._conds:
            return self._conds[key]
        import hashlib
        cache = config.DATA_DIR / "cache" / "expressive" / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".npz")
        if cache.exists():
            try:
                with np.load(cache) as z:
                    c = {k: z[k] for k in z.files}
                self._conds[key] = c
                return c
            except (OSError, ValueError):
                pass
        audio = read_wav_24k(ref)[None, :]
        names = [o.name for o in self.encoder.get_outputs()]
        outs = self.encoder.run(None, {self.encoder.get_inputs()[0].name: audio})
        c = dict(zip(("cond_emb", "prompt_token", "speaker_embeddings", "speaker_features"), outs))
        c["_names"] = np.array(names)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez(cache, **c)
        self._conds[key] = c
        return c

    # -- speech ----------------------------------------------------------------
    def generate(self, text: str, ref: Path, cancel: threading.Event | None = None) -> "np.ndarray":
        c = self.conditionals(ref)
        return self.decode(self.speech_tokens(text, c, cancel), c)

    def speech_tokens(self, text: str, c: dict, cancel: threading.Event | None = None) -> "np.ndarray":
        """The text model: writes the speech as tokens (the slow, one-at-a-time part)."""
        import numpy as np
        ids = np.array([self.tokenizer.encode(text).ids], dtype=np.int64)
        embeds = self.embed.run(None, {"input_ids": ids})[0]
        embeds = np.concatenate([c["cond_emb"].astype(embeds.dtype), embeds], axis=1)
        seq = embeds.shape[1]
        past = {}
        for i in self.kv_inputs:
            dt = np.float16 if "float16" in i.type else np.float32
            past[i.name] = np.zeros((1, KV_HEADS, 0, HEAD_DIM), dtype=dt)
        mask = np.ones((1, seq), dtype=np.int64)
        pos = np.arange(seq, dtype=np.int64)[None, :]
        tokens = [START_SPEECH]
        for _ in range(MAX_NEW_TOKENS):
            if cancel is not None and cancel.is_set():
                break
            feed = {"inputs_embeds": embeds, "attention_mask": mask, **past}
            if "position_ids" in self.lm_inputs:
                feed["position_ids"] = pos
            outs = self.lm.run(None, feed)
            logits = outs[0][:, -1, :].astype(np.float32)
            seen = np.unique(np.array(tokens))
            sc = logits[0, seen]
            logits[0, seen] = np.where(sc < 0, sc * REPETITION_PENALTY, sc / REPETITION_PENALTY)
            nxt = int(np.argmax(logits[0]))
            tokens.append(nxt)
            if nxt == STOP_SPEECH:
                break
            for name, val in zip(self.kv_inputs, outs[1:]):
                past[name.name] = val
            embeds = self.embed.run(None, {"input_ids": np.array([[nxt]], dtype=np.int64)})[0]
            mask = np.concatenate([mask, np.ones((1, 1), dtype=np.int64)], axis=1)
            pos = pos[:, -1:] + 1
        return np.array([tokens[1:-1] if tokens[-1] == STOP_SPEECH else tokens[1:]], dtype=np.int64)

    def decode(self, speech: "np.ndarray", c: dict) -> "np.ndarray":
        """The sound model: turns speech tokens into audio in the reference voice."""
        import numpy as np
        speech = np.concatenate([c["prompt_token"].astype(np.int64), speech,
                                 np.full((1, 3), SILENCE, dtype=np.int64)], axis=1)
        wav = self.decoder.run(None, {"speech_tokens": speech,
                                      "speaker_embeddings": c["speaker_embeddings"],
                                      "speaker_features": c["speaker_features"]})[0]
        return np.asarray(wav, dtype=np.float32).reshape(-1)


_model: ChatterboxTurbo | None = None
_model_lock = threading.Lock()
_text_lock = threading.Lock()     # the text model and the sound model can work on
_sound_lock = threading.Lock()    # different sentences at the same time


def gpu_available() -> bool:
    try:
        import onnxruntime as ort
        return "DmlExecutionProvider" in ort.get_available_providers()
    except Exception:  # noqa: BLE001
        return False


def want_gpu() -> bool:
    if os.environ.get("VIVAVOCE_CPU_ONLY"):
        return False
    return config.settings().compute_device != "cpu" and gpu_available()


def model() -> ChatterboxTurbo:
    """Load once. Uses the graphics card when it can, and falls back to the
    processor if the card can't run it."""
    global _model
    with _model_lock:
        if _model is None:
            if want_gpu():
                try:
                    m = ChatterboxTurbo(gpu=True)
                    c = m.conditionals(narrators_dir() / "heart.wav")
                    m.decode(m.speech_tokens("Hi.", c), c)        # proves the card really works
                    _model = m
                    print("expressive: running on the graphics card (DirectML)")
                except Exception as e:  # noqa: BLE001
                    print(f"expressive: graphics card failed ({e}); using the processor")
            if _model is None:
                _model = ChatterboxTurbo()
                print("expressive: running on the processor")
        return _model


def reset() -> None:
    """Forget the loaded model (after a settings change)."""
    global _model
    with _model_lock:
        _model = None


def tidy_for_model(text: str) -> str:
    """Chatterbox likes a capital at the start and a full stop at the end."""
    t = " ".join(text.split())
    if not t:
        return t
    t = t[0].upper() + t[1:]
    if t[-1] not in ".!?…\"'”’)":
        t += "."
    return t


def speak(voice_id: str, text: str) -> tuple["np.ndarray", int]:
    ref = reference_for(voice_id)
    m = model()
    t0 = time.time()
    with _text_lock:
        c = m.conditionals(ref)
        tokens = m.speech_tokens(tidy_for_model(text), c)
    with _sound_lock:
        samples = m.decode(tokens, c)
    secs = samples.size / SAMPLE_RATE
    print(f"expressive: {secs:.1f}s of speech in {time.time() - t0:.1f}s")
    return samples, SAMPLE_RATE
