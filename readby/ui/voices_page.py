"""Voices: browse open-source natural voices, download them, try them, use them."""

from __future__ import annotations

import threading

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from readby.config import settings
from dataclasses import dataclass

from readby.core import expressive as ex
from readby.core import voice_library as lib
from readby.ui.icons import icon
from readby.ui.settings_page import open_folder
from readby.ui.tasks import run_task
from readby.ui.theme import C

EXPRESSIVE_SAMPLE = ("The door creaked open, and there, at last, stood the old man. "
                     "\"You came back,\" he whispered. \"I always knew you would.\"")
SAMPLE = ("It was the best of times, it was the worst of times. "
          "Would you like me to read your next book?")


def stars(n: int) -> str:
    return (f"<span style='color:{C['warn']}'>{'★' * n}</span>"
            f"<span style='color:{C['faint']}'>{'★' * (3 - n)}</span>")


@dataclass(frozen=True)
class ExVoice:
    """A voice for the expressive engine, shaped like ``lib.Voice`` for VoiceRow."""
    vid: str              # "narrator:heart" or "profile:<folder>"
    name: str
    accent: str
    gender: str
    stars: int = 3

    @property
    def id(self) -> str:
        return f"expressive|{self.vid}"


def expressive_voices() -> list[ExVoice]:
    out = [ExVoice(n.id, n.name, n.accent, n.gender) for n in ex.NARRATORS]
    for vid, label in ex.voices():
        if vid.startswith("profile:"):
            out.append(ExVoice(vid, label.replace(" (my voice)", ""), "Your voice profile", "made in Voice Builder", 0))
    return out


class VoiceRow(QWidget):
    """One voice: name, accent, quality, and Try / Use buttons."""

    def __init__(self, page: "VoicesPage", voice: lib.Voice) -> None:
        super().__init__()
        self.page, self.voice = page, voice
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 2, 4, 2)
        name = QLabel(f"<b>{voice.name}</b>&nbsp;&nbsp;<span style='color:{C['muted']}'>"
                      f"{voice.accent} · {voice.gender}</span>")
        name.setTextFormat(Qt.RichText)
        q = QLabel(stars(voice.stars))
        q.setTextFormat(Qt.RichText)
        q.setToolTip("Our quality pick: ★★★ best, ☆☆☆ weaker")
        q.setFixedWidth(58)
        self.try_b = QPushButton(icon("play"), " Try")
        self.try_b.setIconSize(QSize(14, 14))
        self.try_b.setToolTip("Hear a short sample")
        self.try_b.clicked.connect(lambda: page.try_voice(self))
        self.use_b = QPushButton("Use")
        self.use_b.setToolTip("Read books with this voice")
        self.use_b.clicked.connect(lambda: page.use_voice(voice))
        lay.addWidget(name, 1)
        lay.addWidget(q)
        lay.addWidget(self.try_b)
        lay.addWidget(self.use_b)

    def refresh(self, installed: bool, current: bool) -> None:
        self.try_b.setEnabled(installed)
        self.use_b.setEnabled(installed and not current)
        self.use_b.setText("✓ In use" if current else "Use")


class PackCard(QFrame):
    """A downloadable pack: its details, a Download button or progress, and its voices."""

    def __init__(self, page: "VoicesPage", pack: lib.Pack) -> None:
        super().__init__()
        self.setObjectName("Card")
        self.setMaximumWidth(900)
        self.page, self.pack = page, pack
        self.cancel_ev: threading.Event | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)

        top = QHBoxLayout()
        title = QLabel(pack.title)
        title.setObjectName("H2")
        top.addWidget(title, 1)
        self.state = QLabel()
        self.state.setObjectName("Muted")
        top.addWidget(self.state)
        self.dl = QPushButton(icon("download", "white"), f" Download ({pack.size_mb} MB)")
        self.dl.setIconSize(QSize(14, 14))
        self.dl.setObjectName("Primary")
        self.dl.clicked.connect(self.start)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.stop)
        top.addWidget(self.dl)
        top.addWidget(self.cancel)
        lay.addLayout(top)

        info = QLabel(f"{pack.blurb}<br><span style='color:{C['muted']}'>Licence: {pack.licence}</span>")
        info.setTextFormat(Qt.RichText)
        info.setWordWrap(True)
        lay.addWidget(info)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(6)
        lay.addWidget(self.bar)
        self.bar_lbl = QLabel()
        self.bar_lbl.setObjectName("Muted")
        lay.addWidget(self.bar_lbl)

        self.rows: list[VoiceRow] = []
        if pack.kind == "kokoro":
            for v in pack.voices:
                r = VoiceRow(page, v)
                self.rows.append(r)
                lay.addWidget(r)
        else:                                   # one voice: put Try / Use on the card itself
            r = VoiceRow(page, pack.voices[0])
            r.layout().itemAt(0).widget().setText(
                f"<span style='color:{C['muted']}'>Quality</span>")
            self.rows.append(r)
            lay.addWidget(r)
        self.busy = False
        self.refresh()

    # -- state -----------------------------------------------------------------
    def refresh(self) -> None:
        installed = lib.is_installed(self.pack)
        cur = self.page.current_voice_id()
        self.dl.setVisible(not installed and not self.busy)
        self.cancel.setVisible(self.busy)
        self.bar.setVisible(self.busy)
        self.bar_lbl.setVisible(self.busy)
        self.state.setText("Downloaded ✓" if installed else "")
        for r in self.rows:
            r.refresh(installed, r.voice.id == cur)

    def matches(self, accent: str, gender: str) -> bool:
        ok = [v for v in self.pack.voices
              if (accent == "all" or (v.accent == accent if accent in ("US", "UK") else v.accent not in ("US", "UK")))
              and (gender == "all" or v.gender == gender)]
        for r in self.rows:
            r.setVisible(r.voice in ok)
        return bool(ok)

    # -- download --------------------------------------------------------------
    def start(self) -> None:
        self.busy = True
        self.cancel_ev = threading.Event()
        self.bar.setValue(0)
        self.bar_lbl.setText("Starting download…")
        self.refresh()
        t = run_task(lib.download, self.pack, cancel=self.cancel_ev, on_done=self._done,
                     on_error=self._failed, label=f"Downloading {self.pack.title}")
        t.signals.progress.connect(self._progress)

    def stop(self) -> None:
        if self.cancel_ev:
            self.cancel_ev.set()
        self.bar_lbl.setText("Stopping…")

    def _progress(self, f: float, msg: str) -> None:
        self.bar.setValue(int(f * 1000))
        if msg:
            self.bar_lbl.setText(msg)

    def _done(self, _p) -> None:
        self.busy = False
        self.page.installed_changed(self.pack)

    def _failed(self, msg: str) -> None:
        self.busy = False
        self.refresh()
        if self.cancel_ev and self.cancel_ev.is_set():
            self.page.win.flash("Download stopped. Press Download again to carry on where it left off.")
            return
        QMessageBox.warning(self, "Download", f"Couldn't download {self.pack.title}.\n\n{msg}\n\n"
                            "Check the internet connection and try again; it carries on where it stopped.")


class ExpressiveCard(QFrame):
    """Chatterbox Turbo: one download, then the narrators and your own voice profiles."""

    def __init__(self, page: "VoicesPage") -> None:
        super().__init__()
        self.setObjectName("Card")
        self.setMaximumWidth(900)
        self.page = page
        self.cancel_ev: threading.Event | None = None
        self.busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)
        top = QHBoxLayout()
        title = QLabel(ex.TITLE)
        title.setObjectName("H2")
        top.addWidget(title, 1)
        self.state = QLabel()
        self.state.setObjectName("Muted")
        top.addWidget(self.state)
        self.dl = QPushButton(icon("download", "white"), f" Download ({ex.SIZE_MB / 1000:.1f} GB, one time)")
        self.dl.setIconSize(QSize(14, 14))
        self.dl.setObjectName("Primary")
        self.dl.clicked.connect(self.start)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.stop)
        top.addWidget(self.dl)
        top.addWidget(self.cancel)
        lay.addLayout(top)
        info = QLabel(
            "Reads like an audiobook narrator: more feeling, livelier dialogue and natural rises and falls. "
            "It can also read in any voice you made in the Voice Builder. It uses your graphics card if you "
            "have one (any make) and the processor otherwise. It takes a few seconds to start, and on a "
            "PC without a graphics card it may pause now and then to catch up; exports are never affected.<br><span style='color:{C['muted']}'>Licence: {ex.LICENCE}"
            " · Made by Resemble AI</span>")
        info.setTextFormat(Qt.RichText)
        info.setWordWrap(True)
        lay.addWidget(info)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setFixedHeight(6)
        lay.addWidget(self.bar)
        self.bar_lbl = QLabel()
        self.bar_lbl.setObjectName("Muted")
        lay.addWidget(self.bar_lbl)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(0)
        lay.addLayout(self.rows_box)
        self.rows: list[VoiceRow] = []
        self._build_rows()
        self.refresh()

    def _build_rows(self) -> None:
        for r in self.rows:
            r.setParent(None)
            r.deleteLater()
        self.rows = []
        for v in expressive_voices():
            r = VoiceRow(self.page, v)
            self.rows.append(r)
            self.rows_box.addWidget(r)

    def refresh(self) -> None:
        if len(self.rows) != len(expressive_voices()):
            self._build_rows()
        installed = ex.is_installed()
        cur = self.page.current_voice_id()
        self.dl.setVisible(not installed and not self.busy)
        self.cancel.setVisible(self.busy)
        self.bar.setVisible(self.busy)
        self.bar_lbl.setVisible(self.busy)
        self.state.setText("Downloaded ✓" if installed else "")
        for r in self.rows:
            r.refresh(installed and ex.onnxruntime_available(), r.voice.id == cur)

    def matches(self, accent: str, gender: str) -> bool:
        any_ok = False
        for r in self.rows:
            v = r.voice
            ok = ((accent == "all" or v.accent == accent or v.stars == 0)
                  and (gender == "all" or v.gender == gender or v.stars == 0))
            r.setVisible(ok)
            any_ok |= ok
        return any_ok or accent == "all"

    def start(self) -> None:
        self.busy = True
        self.cancel_ev = threading.Event()
        self.bar.setValue(0)
        self.bar_lbl.setText("Starting download…")
        self.refresh()
        t = run_task(ex.download, cancel=self.cancel_ev, on_done=self._done, on_error=self._failed,
                     label=f"Downloading {ex.TITLE}")
        t.signals.progress.connect(self._progress)

    def stop(self) -> None:
        if self.cancel_ev:
            self.cancel_ev.set()
        self.bar_lbl.setText("Stopping…")

    def _progress(self, f: float, msg: str) -> None:
        self.bar.setValue(int(f * 1000))
        if msg:
            self.bar_lbl.setText(msg)

    def _done(self, _p) -> None:
        self.busy = False
        self.page.refresh()
        self.page.win.voices_changed()
        self.page.win.flash("Expressive narrator downloaded. Press Try to hear a voice, or Use to read with it.")

    def _failed(self, msg: str) -> None:
        self.busy = False
        self.refresh()
        if self.cancel_ev and self.cancel_ev.is_set():
            self.page.win.flash("Download stopped. Press Download again to carry on where it left off.")
            return
        QMessageBox.warning(self, "Download", f"Couldn't download {ex.TITLE}.\n\n{msg}\n\n"
                            "Check the internet connection and try again; it carries on where it stopped.")


class VoicesPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.win = window
        self.player = QMediaPlayer(self)
        self.audio_out = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_out)
        self._trying: VoiceRow | None = None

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
        lay.setSpacing(14)
        h = QLabel("Voices")
        h.setObjectName("H1")
        sub = QLabel("Free, open-source voices that sound far more human than the Windows ones. "
                     "Download the ones you like; they then work offline. The expressive narrator "
                     "reads with the most feeling; Kokoro is the best quick all-rounder.")
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        sub.setMaximumWidth(900)
        lay.addWidget(h)
        lay.addWidget(sub)

        filt = QHBoxLayout()
        self.accent = QComboBox()
        for k, v in (("all", "All accents"), ("US", "American"), ("UK", "British"), ("other", "Scottish & Irish")):
            self.accent.addItem(v, k)
        self.gender = QComboBox()
        for k, v in (("all", "Women and men"), ("female", "Women"), ("male", "Men")):
            self.gender.addItem(v, k)
        self.accent.currentIndexChanged.connect(self._filter)
        self.gender.currentIndexChanged.connect(self._filter)
        self.disk = QLabel()
        self.disk.setObjectName("Muted")
        folder = QPushButton(icon("open"), " Open voices folder")
        folder.setIconSize(QSize(14, 14))
        folder.clicked.connect(lambda: open_folder(lib.voices_dir()))
        filt.addWidget(self.accent)
        filt.addWidget(self.gender)
        filt.addStretch()
        filt.addWidget(self.disk)
        filt.addWidget(folder)
        w = QWidget()
        w.setLayout(filt)
        w.setMaximumWidth(900)
        lay.addWidget(w)

        if not lib.sherpa_available():
            warn = QLabel("The speech library (sherpa-onnx) isn't installed, so these voices can't play yet. "
                          "Run setup.bat again, or use the latest VivaVoce.exe.")
            warn.setStyleSheet(f"color:{C['warn']}")
            warn.setWordWrap(True)
            lay.addWidget(warn)

        self.cards: list = []
        lay.addWidget(self._caption("Most expressive: an audiobook narrator"))
        self.cards.append(ExpressiveCard(self))
        lay.addWidget(self.cards[-1])
        lay.addWidget(self._caption("Best quality, quick on any PC"))
        self.cards.append(PackCard(self, lib.KOKORO))
        lay.addWidget(self.cards[-1])
        lay.addWidget(self._caption("Piper voices: one voice per download, very fast on any PC"))
        for p in lib.PIPER:
            self.cards.append(PackCard(self, p))
            lay.addWidget(self.cards[-1])
        note = QLabel("Voices marked “personal use only” are fine for listening yourself, "
                      "but don't sell or publish recordings made with them.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        note.setMaximumWidth(900)
        lay.addWidget(note)
        lay.addStretch()
        self._update_disk()

    def _caption(self, text: str) -> QLabel:
        c = QLabel(text)
        c.setObjectName("Caption")
        return c

    # -- helpers ---------------------------------------------------------------
    def current_voice_id(self) -> str:
        s = settings()
        if s.tts_engine == "expressive":
            return f"expressive|{s.expressive_voice}"
        if s.tts_engine != "natural":
            return ""
        v = lib.find_voice(s.natural_voice)
        return v.id if v else ""

    def _filter(self) -> None:
        a, g = self.accent.currentData(), self.gender.currentData()
        for c in self.cards:
            c.setVisible(c.matches(a, g))

    def _update_disk(self) -> None:
        n = len(lib.installed_voices()) + (len(ex.NARRATORS) if ex.is_installed() else 0)
        self.disk.setText(f"{n} voice{'s' if n != 1 else ''} downloaded · {lib.disk_used_mb():,.0f} MB"
                          if n else "No voices downloaded yet")

    def refresh(self) -> None:
        for c in self.cards:
            c.refresh()
        self._update_disk()

    def installed_changed(self, pack: lib.Pack) -> None:
        self.refresh()
        self.win.voices_changed()
        self.win.flash(f"{pack.title} downloaded. Press Try to hear it, or Use to read with it.")

    # -- actions ---------------------------------------------------------------
    def try_voice(self, row: VoiceRow) -> None:
        if self._trying is row and self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.stop()
            return
        self.player.stop()
        self._trying = row
        row.try_b.setEnabled(False)
        row.try_b.setText(" Loading…")

        def make():
            from readby.core.tts import write_wav
            safe = row.voice.id.replace(':', '_').replace('|', '_')
            out = settings().cache_dir / "voice_samples" / f"{safe}.wav"
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                if isinstance(row.voice, ExVoice):
                    samples, sr = ex.speak(row.voice.vid, EXPRESSIVE_SAMPLE)
                else:
                    samples, sr = lib.speak(row.voice, f"Hello, I'm {row.voice.name}. {SAMPLE}")
                tmp = out.with_suffix(".part.wav")
                write_wav(tmp, samples, sr)
                tmp.replace(out)
            return out

        def play(path):
            row.try_b.setText(" Try")
            row.try_b.setEnabled(True)
            self.player.setSource(QUrl.fromLocalFile(str(path)))
            self.player.play()

        def failed(msg):
            row.try_b.setText(" Try")
            row.try_b.setEnabled(True)
            QMessageBox.warning(self, "Try voice", f"Couldn't play {row.voice.name}.\n\n{msg}")

        run_task(make, on_done=play, on_error=failed, label=f"Loading {row.voice.name}")

    def use_voice(self, voice) -> None:
        if isinstance(voice, ExVoice):
            self.win.player.use_voice("expressive", voice.vid)
        else:
            self.win.player.use_voice("natural", voice.id)
        self.refresh()
        self.win.flash(f"Now reading with {voice.name}")

    def shutdown(self) -> None:
        self.player.stop()
        for c in self.cards:
            if c.cancel_ev:
                c.cancel_ev.set()

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)
