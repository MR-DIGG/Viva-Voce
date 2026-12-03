"""Download Chatterbox Turbo (if needed) and check it speaks. Used by the automatic build.

    python tools/check_expressive.py [out_dir]

Prints the model's inputs/outputs, how long each test sentence took, and
fails if the audio is missing, silent or implausibly short/long.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from readby.core import expressive as ex  # noqa: E402
from readby.core.tts import write_wav  # noqa: E402

out = Path(sys.argv[1] if len(sys.argv) > 1 else "expressive-check")
out.mkdir(parents=True, exist_ok=True)

t0 = time.time()
ex.download(progress=lambda f, m="": None)
print(f"model ready in {time.time() - t0:.0f}s at {ex.model_dir()}")

t0 = time.time()
m = ex.model()
print(f"model loaded in {time.time() - t0:.1f}s on the {m.device}")
for name, s in (("encoder", m.encoder), ("embed", m.embed), ("lm", m.lm), ("decoder", m.decoder)):
    ins = [(i.name, i.type, i.shape) for i in s.get_inputs()]
    outs = [(o.name, o.type, o.shape) for o in s.get_outputs()]
    print(f"{name}: {len(ins)} inputs {ins[:4]}{' …' if len(ins) > 4 else ''}")
    print(f"{name}: {len(outs)} outputs {outs[:3]}{' …' if len(outs) > 3 else ''}")

tests = [
    ("heart", "The door creaked open, and there, at last, stood the old man."),
    ("george", "\"You came back,\" he whispered. \"I always knew you would.\""),
    ("emma", "Doctor Watson arrived at Baker Street on the fifth of January, eighteen eighty-one, "
             "just as the fog was beginning to lift from the river."),
]
failed = False
total_audio = total_time = 0.0
for voice, text in tests:
    t0 = time.time()
    samples, sr = ex.speak(f"narrator:{voice}", text)
    dt = time.time() - t0
    secs = samples.size / sr
    words = len(text.split())
    rms = float(np.sqrt(np.mean(samples ** 2))) if samples.size else 0.0
    write_wav(out / f"{voice}.wav", samples, sr)
    ok = secs > 0 and rms > 0.005 and 0.8 <= words / secs <= 5.0
    total_audio += secs
    total_time += dt
    print(f"{'OK ' if ok else 'BAD'} {voice}: {secs:.1f}s audio for {words} words "
          f"({words / max(secs, 0.01):.1f} words/s, loudness {rms:.3f}) made in {dt:.1f}s")
    failed |= not ok
print(f"speed: {total_audio / max(total_time, 0.01):.2f}x real time on this machine "
      f"({__import__('os').cpu_count()} CPU threads)")
sys.exit(1 if failed else 0)
