"""Settings: paths, defaults, optional engines and their status."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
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

        # Names -----------------------------------------------------------------
        fn, ln = self._section("How names are said")
        hint = QLabel("If a voice says a name or word wrongly, write it the way it sounds. "
                      "For example: Hermione → Her-my-oh-nee, Siobhan → Shiv-awn. "
                      "This only changes what you hear, never the book.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        ln.addWidget(hint)
        self.names = QTableWidget(0, 2)
        self.names.setHorizontalHeaderLabels(["Written in the book", "Say it like"])
        self.names.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.names.verticalHeader().setVisible(False)
        self.names.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.names.setMinimumHeight(150)
        for written, said in sorted(s.pronunciations.items(), key=lambda kv: kv[0].lower()):
            self._add_name_row(written, said)
        ln.addWidget(self.names)
        nrow = QHBoxLayout()
        add = QPushButton("Add a name")
        add.clicked.connect(lambda: self._add_name_row("", "", edit=True))
        rem = QPushButton("Remove")
        rem.clicked.connect(self._remove_name_rows)
        hear = QPushButton("Hear it")
        hear.setToolTip("Say the selected name with the voice you're reading with")
        hear.clicked.connect(self._hear_name)
        nrow.addWidget(add)
        nrow.addWidget(rem)
        nrow.addStretch()
        nrow.addWidget(hear)
        ln.addLayout(nrow)
        lay.addWidget(fn)
        self._hear_player = QMediaPlayer(self)
        self._hear_out = QAudioOutput(self)
        self._hear_player.setAudioOutput(self._hear_out)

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

    # -- names -----------------------------------------------------------------
    def _add_name_row(self, written: str, said: str, edit: bool = False) -> None:
        r = self.names.rowCount()
        self.names.insertRow(r)
        self.names.setItem(r, 0, QTableWidgetItem(written))
        self.names.setItem(r, 1, QTableWidgetItem(said))
        if edit:
            self.names.setCurrentCell(r, 0)
            self.names.editItem(self.names.item(r, 0))

    def _remove_name_rows(self) -> None:
        for r in sorted({i.row() for i in self.names.selectedIndexes()}, reverse=True):
            self.names.removeRow(r)

    def name_list(self) -> dict:
        out = {}
        for r in range(self.names.rowCount()):
            w, sd = self.names.item(r, 0), self.names.item(r, 1)
            w, sd = (w.text().strip() if w else ""), (sd.text().strip() if sd else "")
            if w and sd:
                out[w] = sd
        return out

    def _hear_name(self) -> None:
        from readby.core.tts import TTSUnavailable, make_engine
        from readby.ui.tasks import run_task
        r = self.names.currentRow()
        if r < 0:
            self.win.flash("Pick a name in the list first")
            return
        said = self.names.item(r, 1)
        text = said.text().strip() if said else ""
        if not text:
            self.win.flash("Write how it should sound first")
            return
        try:
            eng = make_engine()
        except TTSUnavailable as e:
            self.win.flash(str(e))
            return

        def play(path):
            self._hear_player.setSource(QUrl.fromLocalFile(str(path)))
            self._hear_player.play()
        run_task(lambda: eng.synth_cached(f"{text}."), on_done=play,
                 on_error=lambda m: self.win.flash(f"Couldn't say it: {m}"), label="Saying the name")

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
        if s.compute_device != self.device.currentData():
            from readby.core import expressive
            expressive.reset()                 # reload the expressive voice on the chosen device
        s.compute_device = self.device.currentData()
        s.whisper_model = self.whisper.currentData()
        s.target_sample_rate = self.sr.currentData()
        s.profiles_dir = self.profiles_dir.text().strip() or s.profiles_dir
        s.projects_dir = self.projects_dir.text().strip() or s.projects_dir
        s.ffmpeg_path = self.ffmpeg.text().strip()
        s.pronunciations = self.name_list()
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
