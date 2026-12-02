"""Settings: paths, defaults, optional engines and their status."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from readby import APP_NAME, BUILD, __version__
from readby.config import DATA_DIR, settings
from readby.core import ffmpeg
from readby.core.tts import ENGINES
from readby.core.voice import transcribe
from readby.ui.theme import C


def open_folder(path: str | Path) -> None:
    Path(path).mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa: S606
    else:
        subprocess.Popen(["xdg-open" if sys.platform != "darwin" else "open", str(path)])


class SettingsPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.win = window
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("Page")
        scroll.setWidget(body)
        outer.addWidget(scroll)

        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 22, 28, 28)
        lay.setSpacing(16)
        h = QLabel("Settings")
        h.setObjectName("H1")
        sub = QLabel(f"{APP_NAME} {__version__} (build {BUILD}) · everything is stored in {DATA_DIR}")
        sub.setObjectName("Muted")
        lay.addWidget(h)
        lay.addWidget(sub)

        s = settings()

        # Reading ---------------------------------------------------------------
        f1, l1 = self._section("Reading")
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.rate = QSpinBox()
        self.rate.setRange(80, 400)
        self.rate.setSuffix(" words / min")
        self.rate.setValue(s.speech_rate)
        self.rate.setToolTip("Narration speed for voices that support it (also used for time estimates)")
        form.addRow("Speaking rate", self.rate)
        self.fmt = QComboBox()
        for k, v in (("m4b", "M4B (chapters, cover)"), ("mp3", "MP3"), ("wav", "WAV")):
            self.fmt.addItem(v, k)
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(s.export_format)))
        form.addRow("Default export format", self.fmt)
        self.export_dir = self._path_row(form, "Export folder", s.export_dir)
        l1.addLayout(form)
        lay.addWidget(f1)

        # Voice builder ---------------------------------------------------------
        f2, l2 = self._section("Voice Builder")
        form2 = QFormLayout()
        form2.setVerticalSpacing(10)
        self.device = QComboBox()
        for k, v in (("auto", "Automatic (GPU if available)"), ("cuda", "NVIDIA GPU (CUDA)"), ("cpu", "CPU only")):
            self.device.addItem(v, k)
        self.device.setCurrentIndex(max(0, self.device.findData(s.compute_device)))
        form2.addRow("Compute device", self.device)
        self.whisper = QComboBox()
        for m in ("turbo", "large-v3", "distil-large-v3", "medium", "small", "base", "tiny"):
            self.whisper.addItem(m, m)
        self.whisper.setCurrentIndex(max(0, self.whisper.findData(s.whisper_model)))
        self.whisper.setToolTip("'turbo' (large-v3-turbo) is the best choice on a GPU. Use 'small' or 'base' on CPU-only machines.")
        form2.addRow("Transcription model", self.whisper)
        self.sr = QComboBox()
        for r in (16000, 22050, 24000, 44100):
            self.sr.addItem(f"{r:,} Hz", r)
        self.sr.setCurrentIndex(max(0, self.sr.findData(s.target_sample_rate)))
        self.sr.setToolTip("Sample rate for extracted voice audio. 24 kHz suits Chatterbox.")
        form2.addRow("Voice sample rate", self.sr)
        self.profiles_dir = self._path_row(form2, "Voice profiles", s.profiles_dir)
        self.projects_dir = self._path_row(form2, "Voice projects", s.projects_dir)
        l2.addLayout(form2)
        lay.addWidget(f2)

        # Tools -----------------------------------------------------------------
        f3, l3 = self._section("Tools & engines")
        form3 = QFormLayout()
        form3.setVerticalSpacing(10)
        self.ffmpeg = self._path_row(form3, "FFmpeg", s.ffmpeg_path, file=True,
                                     placeholder="Automatic (system PATH, then bundled)")
        l3.addLayout(form3)
        self.status = QLabel()
        self.status.setTextFormat(Qt.RichText)
        self.status.setWordWrap(True)
        l3.addWidget(self.status)
        lay.addWidget(f3)

        # Storage ---------------------------------------------------------------
        f4, l4 = self._section("Storage")
        row = QHBoxLayout()
        self.cache_lbl = QLabel()
        self.cache_lbl.setObjectName("Muted")
        clear = QPushButton("Clear speech cache")
        clear.clicked.connect(self._clear_cache)
        data = QPushButton("Open data folder")
        data.clicked.connect(lambda: open_folder(DATA_DIR))
        row.addWidget(self.cache_lbl, 1)
        row.addWidget(clear)
        row.addWidget(data)
        l4.addLayout(row)
        lay.addWidget(f4)

        save_row = QHBoxLayout()
        save_row.addStretch()
        save = QPushButton("Save settings")
        save.setObjectName("Primary")
        save.clicked.connect(self.save)
        save_row.addWidget(save)
        lay.addLayout(save_row)
        lay.addStretch()
        self.refresh_status()

    def _section(self, title: str):
        f = QFrame()
        f.setObjectName("Card")
        f.setMaximumWidth(900)
        l = QVBoxLayout(f)
        l.setContentsMargins(18, 14, 18, 16)
        cap = QLabel(title)
        cap.setObjectName("H2")
        l.addWidget(cap)
        return f, l

    def _path_row(self, form: QFormLayout, label: str, value: str, file: bool = False, placeholder: str = "") -> QLineEdit:
        edit = QLineEdit(value)
        edit.setPlaceholderText(placeholder)
        btn = QPushButton("Browse…")

        def pick():
            if file:
                p, _ = QFileDialog.getOpenFileName(self, label, edit.text())
            else:
                p = QFileDialog.getExistingDirectory(self, label, edit.text())
            if p:
                edit.setText(p)
        btn.clicked.connect(pick)
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        row.addWidget(btn)
        form.addRow(label, row)
        return edit

    def refresh_status(self) -> None:
        def line(ok: bool, name: str, detail: str) -> str:
            dot = C["ok"] if ok else C["faint"]
            return (f"<div style='margin:3px 0'><span style='color:{dot}'>●</span>&nbsp; <b>{name}</b>"
                    f" <span style='color:{C['muted']}'>— {detail}</span></div>")
        rows = []
        try:
            exe = ffmpeg.ffmpeg_exe()
            rows.append(line(True, "FFmpeg", exe))
        except ffmpeg.FFmpegError as e:
            rows.append(line(False, "FFmpeg", str(e)))
        for cls in ENGINES.values():
            ok, why = cls.is_available()
            rows.append(line(ok, cls.label, cls.description if ok else why))
        ok, why = transcribe.is_available()
        rows.append(line(ok, "Transcription (faster-whisper)", "Ready" if ok else why))
        self.status.setText("".join(rows))
        cache = settings().cache_dir / "tts"
        size = sum(f.stat().st_size for f in cache.glob("*.wav")) if cache.exists() else 0
        self.cache_lbl.setText(f"Speech cache: {size / 1e6:.1f} MB — narration you've already heard, "
                               "reused for instant replay and faster exports.")

    def _clear_cache(self) -> None:
        shutil.rmtree(settings().cache_dir / "tts", ignore_errors=True)
        self.refresh_status()
        self.win.flash("Speech cache cleared")

    def save(self) -> None:
        s = settings()
        s.speech_rate = self.rate.value()
        s.export_format = self.fmt.currentData()
        s.export_dir = self.export_dir.text().strip() or s.export_dir
        s.compute_device = self.device.currentData()
        s.whisper_model = self.whisper.currentData()
        s.target_sample_rate = self.sr.currentData()
        s.profiles_dir = self.profiles_dir.text().strip() or s.profiles_dir
        s.projects_dir = self.projects_dir.text().strip() or s.projects_dir
        s.ffmpeg_path = self.ffmpeg.text().strip()
        ffmpeg._cached = None
        try:
            s.ensure_dirs()
        except OSError as e:
            QMessageBox.warning(self, "Settings", f"Couldn't create a folder: {e}")
            return
        s.save()
        self.refresh_status()
        self.win.settings_changed()
        self.win.flash("Settings saved")

    def showEvent(self, e):
        self.refresh_status()
        super().showEvent(e)
