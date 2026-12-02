"""Installs Viva Voce's voice tools with the right GPU build of PyTorch.

Why this script exists: chatterbox-tts pins torch==2.6.0, and PyTorch 2.6 has no
kernels for RTX 50-series (Blackwell, sm_120) cards — a plain
``pip install chatterbox-tts`` gives a CPU-only or non-working setup there.
So we install the CUDA 12.8 build of PyTorch ourselves, then Chatterbox
*without* its torch pin, then the rest of its dependencies.

    python tools/install_voice.py torch    # step 1: PyTorch (GPU build if an NVIDIA card is present)
    python tools/install_voice.py voice    # step 2: Chatterbox + faster-whisper
    python tools/install_voice.py check    # report what will run where
"""

from __future__ import annotations

import shutil
import subprocess
import sys

TORCH = ["torch==2.8.0", "torchaudio==2.8.0"]
CUDA_INDEX = "https://download.pytorch.org/whl/cu128"     # CUDA 12.8: first with Blackwell support
SKIP = {"torch", "torchaudio", "torchvision", "gradio"}      # gradio is only for Chatterbox's demo UI


def pip(*args: str) -> None:
    cmd = [sys.executable, "-m", "pip", "install", *args]
    print("  >", " ".join(cmd[3:]), flush=True)
    subprocess.check_call(cmd)


def has_nvidia() -> bool:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return False
    try:
        out = subprocess.run([exe, "--query-gpu=name,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    if out:
        print(f"  NVIDIA GPU: {out}")
    return bool(out)


def step_torch() -> None:
    if has_nvidia():
        print("  Installing PyTorch for CUDA 12.8 (supports RTX 50-series) ...")
        pip(*TORCH, "--index-url", CUDA_INDEX)
    else:
        print("  No NVIDIA GPU found - installing the CPU build of PyTorch.")
        pip(*TORCH)


def step_voice() -> None:
    pip("packaging")
    from importlib.metadata import requires
    from packaging.requirements import Requirement

    print("  Installing Chatterbox (without its torch pin) ...")
    pip("chatterbox-tts", "--no-deps")
    deps = []
    for raw in requires("chatterbox-tts") or []:
        req = Requirement(raw)
        if req.marker and not req.marker.evaluate({"extra": ""}):
            continue
        if req.name.lower() in SKIP:
            continue
        # Git-URL requirements (e.g. resemble-perth) -> use the PyPI release (no git needed).
        deps.append(req.name if req.url else f"{req.name}{req.specifier}")
    pip(*deps)
    print("  Installing transcription (faster-whisper) ...")
    pip("faster-whisper>=1.1", "soundfile>=0.12")
    step_check()


def step_check() -> None:
    try:
        import torch
    except ImportError:
        print("  PyTorch: not installed")
        return
    print(f"  PyTorch {torch.__version__}")
    if not torch.cuda.is_available():
        print("  GPU acceleration: no - voice cloning will run on the CPU (slow).")
        return
    name = torch.cuda.get_device_name(0)
    major, minor = torch.cuda.get_device_capability(0)
    arch = f"sm_{major}{minor}"
    if arch not in torch.cuda.get_arch_list():
        print(f"  GPU acceleration: NO - this PyTorch has no kernels for {name} ({arch}).")
        print("  Run:  .venv\\Scripts\\python tools\\install_voice.py torch")
        return
    x = torch.randn(256, 256, device="cuda")
    (x @ x).sum().item()                              # real kernel launch, not just detection
    vram = torch.cuda.get_device_properties(0).total_memory / 2**30
    print(f"  GPU acceleration: yes - {name} ({arch}, {vram:.0f} GB)")
    try:
        import ctranslate2
        print(f"  Whisper GPU devices: {ctranslate2.get_cuda_device_count()}")
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    {"torch": step_torch, "voice": step_voice, "check": step_check}[sys.argv[1] if len(sys.argv) > 1 else "check"]()
