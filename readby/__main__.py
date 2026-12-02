"""Entry point: ``python -m readby`` or the bundled VivaVoce.exe (neither has a console).

``--smoke-test`` starts the whole app, waits a few seconds and exits with code 0
(the automatic build uses it to check the exe starts).

Startup is defensive because a windowless app that dies at launch looks like
"nothing happened":

* stdout/stderr go to data/readby.log (under pythonw they are None, and any
  library that prints — e.g. a model-download progress bar — would crash).
* Native crashes are dumped to the same log (faulthandler).
* If startup fails, the error is shown in a message box and logged.
* PyTorch, when installed, is loaded *before* Qt. On Windows, loading torch's
  DLLs after PySide6's can fail with "WinError 1114 … c10.dll".
"""

from __future__ import annotations

import faulthandler
import importlib.util
import sys
import time
import traceback
from pathlib import Path

from readby import APP_NAME, app_dir

LOG = app_dir() / "data" / "readby.log"
SMOKE_TEST = "--smoke-test" in sys.argv


def _open_log():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    try:   # keep the log small: start fresh when it passes 2 MB
        if LOG.exists() and LOG.stat().st_size > 2_000_000:
            LOG.unlink()
    except OSError:
        pass
    f = open(LOG, "a", encoding="utf-8", buffering=1)
    f.write(f"\n===== {APP_NAME} started {time.strftime('%Y-%m-%d %H:%M:%S')} "
            f"(Python {sys.version.split()[0]}, {sys.executable}) =====\n")
    return f


def _fatal(msg: str) -> None:
    print(msg, file=sys.stderr)
    if sys.platform == "win32" and not SMOKE_TEST:   # no dialog to block an unattended check
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None, msg[-1500:] + f"\n\nFull details: {LOG}", f"{APP_NAME} couldn't start", 0x10)
        except Exception:  # noqa: BLE001
            pass


def main() -> int:
    log = _open_log()
    if sys.stdout is None or sys.platform == "win32" and "pythonw" in Path(sys.executable).name.lower():
        sys.stdout = log
    if sys.stderr is None or sys.stdout is log:
        sys.stderr = log
    faulthandler.enable(log)

    def excepthook(etype, value, tb):          # errors inside Qt slots: log, don't vanish
        log.write("Unhandled error:\n" + "".join(traceback.format_exception(etype, value, tb)))
    sys.excepthook = excepthook

    if importlib.util.find_spec("torch") is not None:
        t0 = time.time()
        try:
            import torch  # noqa: F401  - must precede PySide6 on Windows
            print(f"torch {torch.__version__} loaded in {time.time() - t0:.1f}s")
        except Exception:  # noqa: BLE001 - voice tools just won't be available
            print("torch failed to load (voice cloning disabled):\n" + traceback.format_exc())

    try:
        from readby.app import main as app_main
        return app_main()
    except Exception:  # noqa: BLE001
        msg = traceback.format_exc()
        log.write(msg)
        _fatal(msg)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
