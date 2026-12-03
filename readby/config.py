"""Application settings and data locations.

All user data lives in one folder (``data/`` next to the program by default) so
the whole app stays portable: copy the folder and everything comes with it.
Settings are a small JSON file; unknown keys are ignored and missing keys fall
back to the defaults below.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from readby import app_dir

ROOT_DIR = app_dir()
DATA_DIR = ROOT_DIR / "data"
SETTINGS_FILE = DATA_DIR / "settings.json"


@dataclass
class Settings:
    # Paths
    ffmpeg_path: str = ""            # blank = auto-detect (PATH, then bundled)
    export_dir: str = str(DATA_DIR / "exports")
    profiles_dir: str = str(DATA_DIR / "voice_profiles")
    projects_dir: str = str(DATA_DIR / "voice_projects")

    # Reading
    tts_engine: str = "system"       # "system" | "natural" | "expressive" | "clone"
    system_voice: str = ""           # blank = OS default voice
    natural_voice: str = "kokoro:af_heart"   # "<pack>:<voice>", see core/voice_library.py
    clone_profile: str = ""          # voice profile folder name
    speech_rate: int = 180           # words per minute (system voices)
    volume: float = 1.0
    export_format: str = "m4b"       # "m4b" | "mp3" | "wav"
    export_bitrate: str = "64k"
    expressive_voice: str = "narrator:heart"   # Expressive voices: "narrator:<name>" or "profile:<folder>"
    pronunciations: dict = field(default_factory=dict)   # written name -> how to say it

    # Voice builder
    compute_device: str = "auto"     # "auto" | "cpu" | "cuda"
    whisper_model: str = "turbo"     # Whisper large-v3-turbo: fast + accurate on a GPU
    target_sample_rate: int = 24000

    # Session
    last_book: str = ""
    positions: dict = field(default_factory=dict)   # book path -> position info

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        if SETTINGS_FILE.exists():
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                known = {f.name for f in fields(cls)}
                for k, v in raw.items():
                    if k in known:
                        setattr(s, k, v)
            except (OSError, ValueError):
                pass
        s.ensure_dirs()
        return s

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    def ensure_dirs(self) -> None:
        for p in (self.export_dir, self.profiles_dir, self.projects_dir):
            Path(p).mkdir(parents=True, exist_ok=True)
        (DATA_DIR / "cache").mkdir(parents=True, exist_ok=True)

    @property
    def cache_dir(self) -> Path:
        return DATA_DIR / "cache"


_settings: Settings | None = None


def settings() -> Settings:
    """Process-wide settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings.load()
    return _settings
