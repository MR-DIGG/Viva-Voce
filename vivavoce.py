"""Launcher used to build VivaVoce.exe (PyInstaller needs a script, not ``-m readby``)."""

from readby.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
