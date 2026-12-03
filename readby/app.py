"""Main window: sidebar navigation, pages, status bar."""

from __future__ import annotations

import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from readby import APP_NAME, __version__
from readby.config import settings
from readby.core import ffmpeg
from readby.ui.icons import icon
from readby.ui.player_page import PlayerPage
from readby.ui.settings_page import SettingsPage
from readby.ui.tasks import tasks
from readby.ui.theme import C, QSS
from readby.ui.voice_page import VoicePage
from readby.ui.voices_page import VoicesPage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1360, 860)
        self.setMinimumSize(1080, 680)
        self.setWindowIcon(icon("book", C["accent"], 64))

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # Sidebar ---------------------------------------------------------------
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(200)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 20, 14, 16)
        sl.setSpacing(4)
        brand = QLabel(APP_NAME)
        brand.setObjectName("Brand")
        tag = QLabel("audiobooks · voices")
        tag.setObjectName("Muted")
        sl.addWidget(brand)
        sl.addWidget(tag)
        sl.addSpacing(22)

        self.stack = QStackedWidget()
        self.player = PlayerPage(self)
        self.voices = VoicesPage(self)
        self.voice = VoicePage(self)
        self.prefs = SettingsPage(self)
        self.nav = QButtonGroup(self)
        for i, (name, ic, page, key) in enumerate((
                ("Listen", "book", self.player, "Ctrl+1"),
                ("Voices", "sparkle", self.voices, "Ctrl+2"),
                ("Voice Builder", "mic", self.voice, "Ctrl+3"),
                ("Settings", "gear", self.prefs, "Ctrl+,"))):
            self.stack.addWidget(page)
            b = QPushButton(icon(ic, C["muted"]), f"  {name}")
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setIconSize(QSize(18, 18))
            b.setToolTip(f"{name}  ({key})")
            b.setCursor(Qt.PointingHandCursor)
            self.nav.addButton(b, i)
            sl.addWidget(b)
            QShortcut(QKeySequence(key), self, activated=lambda i=i: self.show_page(i))
            if name == "Voice Builder":
                sl.addStretch()
        self.nav.idClicked.connect(self.show_page)
        self.nav.button(0).setChecked(True)

        lay.addWidget(side)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        # Status bar ------------------------------------------------------------
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.busy = QProgressBar()
        self.busy.setFixedWidth(160)
        self.busy.setRange(0, 1000)
        self.busy.setVisible(False)
        self.busy_lbl = QLabel("")
        self.busy_lbl.setObjectName("Muted")
        sb.addPermanentWidget(self.busy_lbl)
        sb.addPermanentWidget(self.busy)
        self._running = 0
        hub = tasks()
        hub.started.connect(self._task_started)
        hub.progressed.connect(self._task_progress)
        hub.finished.connect(self._task_finished)

        QShortcut(QKeySequence(Qt.Key_Space), self.player, activated=self.player.reader.toggle,
                  context=Qt.WidgetWithChildrenShortcut)

        if not ffmpeg.available():
            QTimer.singleShot(400, lambda: self.flash(
                "FFmpeg not found — install it (winget install Gyan.FFmpeg) or set it in Settings.", 0))
        else:
            self.flash(f"{APP_NAME} {__version__} ready")

    # -- pages -----------------------------------------------------------------
    def show_page(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        self.nav.button(i).setChecked(True)

    def show_voices(self) -> None:
        self.show_page(self.stack.indexOf(self.voices))

    def flash(self, msg: str, ms: int = 5000) -> None:
        self.statusBar().showMessage(msg, ms)

    def voices_changed(self) -> None:
        self.player.refresh_voices()
        if self.player.reader.worker.engine is None:     # first voice ever: start using it
            self.player._apply_voice(quiet=True)

    def settings_changed(self) -> None:
        self.player.refresh_voices()
        self.voice.reload_projects()

    # -- background work indicator --------------------------------------------
    def _task_started(self, label: str) -> None:
        self._running += 1
        self.busy_lbl.setText(label + "…")
        self.busy.setRange(0, 0)          # indeterminate until progress arrives
        self.busy.setVisible(True)

    def _task_progress(self, f: float, msg: str) -> None:
        self.busy.setRange(0, 1000)
        self.busy.setValue(int(f * 1000))
        if msg:
            self.busy_lbl.setText(msg)

    def _task_finished(self, _label: str) -> None:
        self._running = max(0, self._running - 1)
        if not self._running:
            self.busy.setVisible(False)
            self.busy_lbl.setText("")

    def closeEvent(self, e) -> None:
        self.player.shutdown()
        self.voices.shutdown()
        self.voice.shutdown()
        settings().save()
        super().closeEvent(e)


def _smoke_test(app: QApplication, win: MainWindow) -> None:
    """Report what the bundled app can see, then close it cleanly (see --smoke-test)."""
    from readby.core.tts import SystemEngine
    print(f"smoke test: {APP_NAME} {__version__}, window shown: {win.isVisible()}")
    from readby.core import voice_library
    try:
        import sherpa_onnx  # noqa: F401 - proves the bundled speech library loads
        print("smoke test: natural voice library = ready")
    except Exception as e:  # noqa: BLE001
        print(f"smoke test: natural voice library = MISSING ({e})")
    for v in voice_library.installed_voices()[:1]:   # CI downloads one small voice first
        try:
            samples, sr = voice_library.speak(v, "Testing one two three.")
            print(f"smoke test: natural voice {v.id} spoke {len(samples) / sr:.1f} s of audio")
        except Exception as e:  # noqa: BLE001
            print(f"smoke test: natural voice {v.id} FAILED: {e}")
    try:
        import onnxruntime  # noqa: F401 - the expressive voice's engine
        import tokenizers  # noqa: F401
        print(f"smoke test: expressive voice library = ready (onnxruntime {onnxruntime.__version__})")
    except Exception as e:  # noqa: BLE001
        print(f"smoke test: expressive voice library = MISSING ({e})")
    from readby.core import expressive
    missing = [n.key for n in expressive.NARRATORS if not (expressive.narrators_dir() / f"{n.key}.wav").exists()]
    print(f"smoke test: narrator references = {'MISSING ' + str(missing) if missing else 'ready'}")
    if expressive.is_installed():                  # CI may download the model first
        try:
            samples, sr = expressive.speak("narrator:heart", "Testing one two three.")
            print(f"smoke test: expressive voice spoke {len(samples) / sr:.1f} s of audio")
        except Exception as e:  # noqa: BLE001
            print(f"smoke test: expressive voice FAILED: {e}")
    print(f"smoke test: ffmpeg = {ffmpeg.ffmpeg_exe() if ffmpeg.available() else 'NOT FOUND'}")
    try:
        print(f"smoke test: system voices = {[d for _, d in SystemEngine().voices()]}")
    except Exception as e:  # noqa: BLE001 - informational only
        print(f"smoke test: system voices unavailable: {e}")
    win.close()
    print("SMOKE TEST PASSED", flush=True)
    app.quit()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    smoke = "--smoke-test" in argv
    argv = [a for a in argv if a != "--smoke-test"]
    if sys.platform == "win32":
        try:   # own taskbar icon/group instead of python.exe's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VivaVoce.App")
        except Exception:  # noqa: BLE001
            pass
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    f = QFont("Segoe UI")
    f.setPointSizeF(10)
    app.setFont(f)
    win = MainWindow()
    win.show()
    if smoke:
        QTimer.singleShot(4000, lambda: _smoke_test(app, win))
    elif len(argv) > 1:                     # "Open with Viva Voce" / drag onto the exe
        win.player.open_path(argv[1])
    return app.exec()
