# Viva Voce

A desktop app with two halves:

- **Listen.** Plays audiobooks (M4B, MP3, M4A, FLAC, OGG, a folder of tracks) and reads ebooks aloud (EPUB, Kindle AZW3 and MOBI, PDF, TXT, HTML, DOCX). You can listen live, or export a recording as an M4B with chapters, or as MP3s.
- **Voice Builder.** Turns recordings you already have (videos, interviews, voice memos, along with their transcripts or subtitles) into a **voice profile**. Any book can then be read in that voice.

Everything runs locally and nothing is uploaded. All your data lives in the `data/` folder next to the program.

![Version](https://img.shields.io/badge/version-0.2.0-d1603d) ![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-555)

---

## Get the app (Windows)

Every change to this repository automatically builds a ready-to-run **`VivaVoce.exe`** (one file, with Qt, the icons and FFmpeg bundled) and checks that it starts. The newest one is always on the [**latest release**](../../releases/tag/latest):

1. Download `VivaVoce.exe` from the [latest release](../../releases/tag/latest) and put it in any folder.
2. Double-click it. Your settings, voice profiles and exports are kept in a `data` folder next to the exe, so replacing the exe with a newer one keeps them.

Each build's exe is also attached to its run in the [Actions tab](../../actions/workflows/build.yml) for 90 days.

The exe includes the player, Windows voices, the natural voices, export and the Voice Builder basics. Natural voices (Kokoro and Piper) are downloaded inside the app from the **Voices** page, so only the ones you pick take up space. Voice cloning needs several GB of extra libraries, so it is not bundled; for that, run from source (below).

## Run from source

1. Install **Python 3.11** from python.org. During install, tick *Add python.exe to PATH*.
2. Install **FFmpeg**: `winget install Gyan.FFmpeg`. This is optional: if you skip it, setup installs a bundled copy.
3. Double-click **`setup.bat`** and choose what to install:
   - `1` Core: the player, Windows voices and natural voices (about 220 MB)
   - `2` Everything: also adds transcription and voice cloning (several GB, and an NVIDIA GPU is recommended). It installs the CUDA 12.8 build of PyTorch, which RTX 50-series cards need.
4. Double-click **`run.bat`**.

You can re-run `setup.bat` at any time to add the optional parts.

To build the exe yourself: `pip install -r requirements.txt pyinstaller`, then `pyinstaller VivaVoce.spec --noconfirm`. The result is `dist\VivaVoce.exe`.

## The 30-second tour

| | |
|---|---|
| **Open a book** | Use **Open ▾** or drag a file or folder onto the window. Viva Voce remembers your place in every book. |
| **Listen** | Space plays and pauses. ← / → skip 30 s. Click a chapter to jump to it. For text books, click a sentence to read from there. |
| **Get better voices** | Open **Voices**, press **Download** on a voice you like, then **Try** and **Use**. Kokoro sounds the most natural. |
| **Pick a voice** | The *Voice* menu in the bottom bar lists Windows voices, Natural voices and your own profiles. |
| **Export** | **Export** saves the whole book, one chapter or a range of chapters as M4B, MP3, M4A or WAV. |
| **Build a voice** | Go to Voice Builder → **New project** → import media → **Split** or **Transcribe** → review the clips → **Build voice profile**. |

## Documentation

| Doc | What's in it |
|---|---|
| [User Guide](docs/USER_GUIDE.md) | Every screen and control, with walkthroughs |
| [Formats](docs/FORMATS.md) | What opens, what exports, and the known limits |
| [Voice Profiles](docs/VOICE_PROFILES.md) | Recording tips, engines, GPU setup, dataset format, consent |
| [Architecture](docs/ARCHITECTURE.md) | Code map and how to add a format or a voice engine |
| [Roadmap](docs/ROADMAP.md) | What's next |

## Project layout

```
Viva Voce/
├── VivaVoce.spec              how the one-file exe is built (PyInstaller)
├── vivavoce.py                exe entry point
├── .github/workflows/         automatic build + start-up check on every change
├── assets/                    app icon
├── run.bat / setup.bat        launch / install from source
├── requirements*.txt          core and optional dependencies
├── tools/install_voice.py     GPU-aware install of PyTorch, Chatterbox, Whisper (setup option 2)
├── readby/                    the application package
│   ├── app.py                 main window
│   ├── config.py              settings + data folders
│   ├── core/                  no UI code: formats, FFmpeg, TTS, export, voice pipeline
│   └── ui/                    PySide6 pages and widgets
├── docs/                      documentation
├── tests/                     pytest suite (python -m pytest -q)
└── data/                      created on first run (never uploaded): settings, exports, voice projects, profiles, cache
```

## Requirements

- Windows 10/11 (the core also runs on Linux/macOS, using espeak-ng for system voices)
- Python 3.10–3.11 (3.11 recommended; voice-cloning libraries lag behind new Python releases)
- FFmpeg (system install or the bundled fallback)
- Optional: an NVIDIA GPU for voice cloning and fast transcription

## Responsible use

Voice Builder only builds a profile after you confirm that the voice is yours or that you have the speaker's permission. Please don't use it to impersonate people.
