"""Viva Voce — audiobook player and voice-profile builder."""

import sys
from pathlib import Path

APP_NAME = "Viva Voce"
APP_ID = "VivaVoce"
__version__ = "0.3.0"

try:  # written by the automatic build; "dev" when running from source
    from readby._build import BUILD
except ImportError:  # pragma: no cover
    BUILD = "dev"


def app_dir() -> Path:
    """Folder the program lives in; user data goes in ``data/`` beside it.

    Running from source that is the project folder. Running as the bundled
    VivaVoce.exe it is the folder holding the exe (not PyInstaller's temporary
    unpack folder), so settings and voice profiles survive restarts and updates.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent
