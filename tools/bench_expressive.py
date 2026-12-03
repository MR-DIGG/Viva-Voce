"""Time each part of Chatterbox Turbo, for several precisions (developer tool)."""
from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np  # noqa: E402
import onnxruntime as ort  # noqa: E402

from readby.core import expressive as ex  # noqa: E402

d = ex.model_dir()
ex.download()
want = {"language_model": ["_q4", "_quantized", "_q4f16", "_fp16"],
        "conditional_decoder": ["", "_quantized", "_q4", "_fp16"],
        "embed_tokens": ["_quantized", "_q4"]}
for name, sfx in want.items():
    for s in sfx:
        for f in (f"onnx/{name}{s}.onnx", f"onnx/{name}{s}.onnx_data"):
            if not (d / f).exists():
                t = time.time()
                urllib.request.urlretrieve(ex.BASE + f, d / f)
                print(f"got {f} in {time.time()-t:.0f}s", flush=True)

import os  # noqa: E402
print("cpu_count", os.cpu_count(), "ort", ort.__version__, ort.get_available_providers(), flush=True)


def sess(name, sfx, threads):
    o = ort.SessionOptions()
    o.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    o.intra_op_num_threads = threads
    return ort.InferenceSession(str(d / f"onnx/{name}{sfx}.onnx"), sess_options=o, providers=["CPUExecutionProvider"])


m = ex.model()
ref = ex.reference_for("narrator:heart")
c = m.conditionals(ref)
text = "The door creaked open, and there, at last, stood the old man, smiling."
ids = np.array([m.tokenizer.encode(text).ids], dtype=np.int64)

for threads in (os.cpu_count(), max(1, (os.cpu_count() or 2) // 2)):
    for lsfx in want["language_model"]:
        try:
            lm = sess("language_model", lsfx, threads)
            emb = sess("embed_tokens", "_quantized", threads)
        except Exception as e:  # noqa: BLE001
            print("LM", lsfx, "failed", e)
            continue
        kv = [i for i in lm.get_inputs() if "past_key_values" in i.name]
        e0 = emb.run(None, {"input_ids": ids})[0]
        embeds = np.concatenate([c["cond_emb"].astype(e0.dtype), e0], axis=1)
        past = {i.name: np.zeros((1, 16, 0, 64), dtype=np.float16 if "float16" in i.type else np.float32) for i in kv}
        mask = np.ones((1, embeds.shape[1]), np.int64)
        pos = np.arange(embeds.shape[1], dtype=np.int64)[None]
        toks = [ex.START_SPEECH]
        t0 = time.time()
        first = None
        for step in range(80):
            outs = lm.run(None, {"inputs_embeds": embeds.astype(np.float16 if "16" in lsfx else np.float32) if False else embeds,
                                 "attention_mask": mask, "position_ids": pos, **past})
            if first is None:
                first = time.time() - t0
            nxt = int(np.argmax(outs[0][0, -1]))
            toks.append(nxt)
            for i, v in zip(kv, outs[1:]):
                past[i.name] = v
            embeds = emb.run(None, {"input_ids": np.array([[nxt]], np.int64)})[0]
            mask = np.concatenate([mask, np.ones((1, 1), np.int64)], 1)
            pos = pos[:, -1:] + 1
        per = (time.time() - t0 - first) / 79
        print(f"threads={threads} LM{lsfx}: prefill {first*1000:.0f} ms, {per*1000:.0f} ms/token "
              f"(25 tokens = 1 s of speech -> {1/(per*25):.2f}x real time)", flush=True)
    speech = np.concatenate([c["prompt_token"], np.random.default_rng(0).integers(0, 6561, (1, 100)),
                             np.full((1, 3), ex.SILENCE)], 1).astype(np.int64)
    ref_wav = None
    for dsfx in want["conditional_decoder"]:
        try:
            dec = sess("conditional_decoder", dsfx, threads)
        except Exception as e:  # noqa: BLE001
            print("DEC", dsfx, "failed", e)
            continue
        feed = {"speech_tokens": speech, "speaker_embeddings": c["speaker_embeddings"],
                "speaker_features": c["speaker_features"]}
        dec.run(None, feed)
        t0 = time.time()
        w = dec.run(None, feed)[0].reshape(-1)
        dt = time.time() - t0
        if ref_wav is None:
            ref_wav = w
        n = min(w.size, ref_wav.size)
        snr = 10 * np.log10(np.sum(ref_wav[:n] ** 2) / (np.sum((ref_wav[:n] - w[:n]) ** 2) + 1e-12))
        print(f"threads={threads} DEC{dsfx or '_fp32'}: {dt:.2f}s for {w.size/24000:.1f}s audio, "
              f"SNR vs fp32 {snr:.1f} dB", flush=True)
