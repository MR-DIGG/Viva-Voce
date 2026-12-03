# PyInstaller recipe for the one-file VivaVoce.exe.
# Built automatically by .github/workflows/build.yml; to build by hand on Windows:
#     pip install -r requirements.txt pyinstaller
#     pyinstaller VivaVoce.spec --noconfirm        ->  dist\VivaVoce.exe
#
# Bundled: the app, Qt (incl. multimedia), the core libraries and a copy of FFmpeg.
# Also bundled: sherpa-onnx (~20 MB), which plays the natural voices, and
# onnxruntime + tokenizers (~25 MB) for the expressive narrator. The voice
# models themselves are downloaded on demand from the app's Voices page.
# Not bundled: the optional multi-GB voice tools (PyTorch, Chatterbox, Whisper).
# Those still need the from-source setup (setup.bat option 3).

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [("assets", "assets")]
binaries = []
hiddenimports = collect_submodules("readby") + collect_submodules("mobi") + ["comtypes.client"]
# The expressive narrator (Chatterbox Turbo) runs on onnxruntime + tokenizers (~25 MB in the exe);
# the model itself (~1.4 GB) is downloaded from the Voices page. Both use their PyInstaller hooks.
hiddenimports += ["onnxruntime", "tokenizers"]

for pkg in ("imageio_ffmpeg",           # its ffmpeg.exe is the bundled fallback
            "sherpa_onnx"):             # natural voices engine + onnxruntime DLLs
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["vivavoce.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=[
        # optional voice tools: far too large to bundle, loaded only if installed
        "torch", "torchaudio", "kokoro", "chatterbox", "faster_whisper", "soundfile",
        # unused and heavy
        "tkinter", "matplotlib", "IPython", "pytest",
        # onnxruntime extras we don't use (model conversion / quantization tools)
        "onnxruntime.quantization", "onnxruntime.tools", "onnxruntime.transformers", "onnx", "sympy",
        "huggingface_hub", "transformers",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
        "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtPdf", "PySide6.QtCharts",
        "PySide6.QtDataVisualization",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="VivaVoce",
    icon="assets/viva-voce.ico",
    console=False,          # a normal windowed app, no black console box
    upx=False,
    debug=False,
    strip=False,
)
