"""Listen: open, play, read aloud and export audiobooks."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap, QTextCharFormat, QColor, QTextCursor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QSlider, QSpinBox, QSplitter, QStackedWidget, QTextEdit, QToolButton, QVBoxLayout,
    QWidget,
)

from readby.config import settings
from readby.core import exporter, voice_library
from readby.core.book import AUDIO_EXTS, TEXT_EXTS, Book, fmt_time
from readby.core.loaders import open_book
from readby.core.tts import ENGINES, TTSUnavailable, make_engine
from readby.ui.icons import icon
from readby.ui.reader import Reader
from readby.ui.tasks import run_task
from readby.ui.theme import C

OPEN_FILTER = ("Audiobooks & ebooks (" + " ".join(f"*{e}" for e in sorted(AUDIO_EXTS | TEXT_EXTS)) + ");;"
               "Audio (" + " ".join(f"*{e}" for e in sorted(AUDIO_EXTS)) + ");;"
               "Text (" + " ".join(f"*{e}" for e in sorted(TEXT_EXTS)) + ");;All files (*)")


def tool(name: str, tip: str, size: int = 20) -> QToolButton:
    b = QToolButton()
    b.setIcon(icon(name))
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class PlayerPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.win = window
        self.book: Book | None = None
        self.reader = Reader(self)
        self._chunk_spans: list[tuple[int, int]] = []
        self._slider_held = False
        self.setAcceptDrops(True)
        self._build()
        self._wire()
        self.refresh_voices()
        QTimer.singleShot(0, self._restore_last)

    # ================================================================== layout
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header ---------------------------------------------------------------
        head = QHBoxLayout()
        head.setContentsMargins(28, 22, 28, 14)
        titles = QVBoxLayout()
        self.h_title = QLabel("Listen")
        self.h_title.setObjectName("H1")
        self.h_sub = QLabel("Open an audiobook, or an ebook to have it read aloud.")
        self.h_sub.setObjectName("Muted")
        titles.addWidget(self.h_title)
        titles.addWidget(self.h_sub)
        head.addLayout(titles, 1)
        self.btn_open = QPushButton(icon("open"), "  Open")
        self.btn_open.setObjectName("Primary")
        open_menu = QMenu(self)
        open_menu.addAction("Open file…", self.open_file_dialog)
        open_menu.addAction("Open folder of audio files…", self.open_folder_dialog)
        self.recent_menu = open_menu.addMenu("Recent")
        self.btn_open.setMenu(open_menu)
        self.btn_export = QPushButton(icon("export"), "  Export")
        self.btn_export.setToolTip("Save the book (or chapters) as M4B / MP3 / WAV")
        self.btn_export.setEnabled(False)
        head.addWidget(self.btn_export)
        head.addSpacing(6)
        head.addWidget(self.btn_open)
        root.addLayout(head)

        # Body -----------------------------------------------------------------
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(14)
        split.setStyleSheet("QSplitter::handle { background: transparent; }")

        side = QFrame()
        side.setObjectName("Card")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 16, 16, 10)
        self.cover = QLabel()
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setFixedHeight(220)
        self.cover.setStyleSheet(f"background:{C['raised']}; border-radius:8px; color:{C['faint']};")
        self.b_title = QLabel("No book open")
        self.b_title.setObjectName("H2")
        self.b_title.setWordWrap(True)
        self.b_author = QLabel("")
        self.b_author.setObjectName("Muted")
        self.b_meta = QLabel("")
        self.b_meta.setObjectName("Muted")
        cap = QLabel("Chapters")
        cap.setObjectName("Caption")
        self.chapters = QListWidget()
        sl.addWidget(self.cover)
        sl.addSpacing(8)
        sl.addWidget(self.b_title)
        sl.addWidget(self.b_author)
        sl.addWidget(self.b_meta)
        sl.addSpacing(10)
        sl.addWidget(cap)
        sl.addWidget(self.chapters, 1)
        side.setMinimumWidth(260)
        side.setMaximumWidth(380)

        self.stage = QStackedWidget()
        # 0: empty state
        empty = QFrame()
        empty.setObjectName("Card")
        el = QVBoxLayout(empty)
        el.addStretch()
        big = QLabel()
        big.setPixmap(icon("book", C["faint"], 96).pixmap(64, 64))
        big.setAlignment(Qt.AlignCenter)
        t1 = QLabel("Drop a book here")
        t1.setObjectName("H2")
        t1.setAlignment(Qt.AlignCenter)
        t2 = QLabel("M4B · MP3 · M4A · FLAC · OGG · a folder of tracks\nEPUB · AZW3 · MOBI · PDF · TXT · HTML · DOCX — read aloud by a voice")
        t2.setObjectName("Muted")
        t2.setAlignment(Qt.AlignCenter)
        for w in (big, t1, t2):
            el.addWidget(w)
        el.addStretch()
        self.stage.addWidget(empty)
        # 1: text reader
        self.text = QPlainTextEdit()
        self.text.setObjectName("Reader")
        self.text.setReadOnly(True)
        self.text.viewport().setCursor(Qt.PointingHandCursor)
        self.text.setToolTip("Click any sentence to read from there")
        tf = QFrame()
        tf.setObjectName("Card")
        tl = QVBoxLayout(tf)
        tl.setContentsMargins(1, 1, 1, 1)
        tl.addWidget(self.text)
        self.stage.addWidget(tf)
        # 2: now playing (audio)
        now = QFrame()
        now.setObjectName("Card")
        nl = QVBoxLayout(now)
        nl.addStretch()
        self.big_cover = QLabel()
        self.big_cover.setAlignment(Qt.AlignCenter)
        self.np_chapter = QLabel("")
        self.np_chapter.setObjectName("H2")
        self.np_chapter.setAlignment(Qt.AlignCenter)
        self.np_left = QLabel("")
        self.np_left.setObjectName("Muted")
        self.np_left.setAlignment(Qt.AlignCenter)
        nl.addWidget(self.big_cover)
        nl.addSpacing(16)
        nl.addWidget(self.np_chapter)
        nl.addWidget(self.np_left)
        nl.addStretch()
        self.stage.addWidget(now)

        split.addWidget(side)
        split.addWidget(self.stage)
        split.setStretchFactor(1, 1)
        split.setSizes([300, 900])
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(28, 0, 28, 18)
        wl.addWidget(split)
        root.addWidget(wrap, 1)

        # Transport ------------------------------------------------------------
        bar = QWidget()
        bar.setObjectName("Transport")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(24, 12, 24, 12)
        bl.setSpacing(10)

        voice_box = QVBoxLayout()
        vcap = QLabel("Voice")
        vcap.setObjectName("Caption")
        self.voice = QComboBox()
        self.voice.setMinimumWidth(230)
        self.voice.setToolTip("Who reads text books aloud")
        voice_box.addWidget(vcap)
        voice_box.addWidget(self.voice)
        bl.addLayout(voice_box)
        bl.addSpacing(18)

        self.b_prev = tool("prev", "Previous chapter")
        self.b_back = tool("back", "Back 30 seconds", 24)
        self.b_play = tool("play", "Play / pause (Space)", 26)
        self.b_play.setObjectName("Play")
        self.b_play.setFixedSize(48, 48)
        self.b_fwd = tool("fwd", "Forward 30 seconds", 24)
        self.b_next = tool("next", "Next chapter")
        for b in (self.b_prev, self.b_back, self.b_play, self.b_fwd, self.b_next):
            bl.addWidget(b)
        bl.addSpacing(14)

        self.t_pos = QLabel("0:00")
        self.t_pos.setObjectName("Muted")
        self.t_pos.setMinimumWidth(52)
        self.t_pos.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.t_len = QLabel("0:00")
        self.t_len.setObjectName("Muted")
        self.t_len.setMinimumWidth(52)
        bl.addWidget(self.t_pos)
        bl.addWidget(self.slider, 1)
        bl.addWidget(self.t_len)
        bl.addSpacing(14)

        self.speed = QComboBox()
        for r in (0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0):
            self.speed.addItem(f"{r:g}×", r)
        self.speed.setCurrentIndex(2)
        self.speed.setToolTip("Playback speed")
        bl.addWidget(self.speed)
        vol_icon = QLabel()
        vol_icon.setPixmap(icon("volume", C["muted"]).pixmap(18, 18))
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(settings().volume * 100))
        self.vol.setFixedWidth(90)
        bl.addWidget(vol_icon)
        bl.addWidget(self.vol)
        root.addWidget(bar)
        self._set_transport_enabled(False)

    def _wire(self) -> None:
        r = self.reader
        self.b_play.clicked.connect(r.toggle)
        self.b_prev.clicked.connect(r.prev_chapter)
        self.b_next.clicked.connect(r.next_chapter)
        self.b_back.clicked.connect(lambda: r.skip(-30))
        self.b_fwd.clicked.connect(lambda: r.skip(30))
        self.speed.currentIndexChanged.connect(lambda: r.set_rate(self.speed.currentData()))
        self.vol.valueChanged.connect(self._on_volume)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_slider_held", True))
        self.slider.sliderReleased.connect(self._on_slider_release)
        self.chapters.currentRowChanged.connect(self._on_chapter_clicked)
        self.voice.activated.connect(self._on_voice_chosen)
        self.btn_export.clicked.connect(self.open_export)
        self.text.cursorPositionChanged.connect(self._on_text_click)

        r.stateChanged.connect(lambda p: self.b_play.setIcon(icon("pause" if p else "play")))
        r.chapterChanged.connect(self._on_chapter_changed)
        r.chunkChanged.connect(self._on_chunk_changed)
        r.positionChanged.connect(self._on_position)
        r.message.connect(lambda m: self.win.flash(m) if m else None)
        r.finished.connect(lambda: self.win.flash("End of book"))
        r.set_volume(settings().volume)

    # ================================================================== opening
    def open_file_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open book", "", OPEN_FILTER)
        if path:
            self.open_path(path)

    def open_folder_dialog(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Open folder of audio files")
        if path:
            self.open_path(path)

    def open_path(self, path: str, chapter: int | None = None, offset: float | None = None) -> None:
        self.win.flash(f"Opening {Path(path).name}…")
        run_task(open_book, path, label="Opening book",
                 on_done=lambda b: self._show_book(b, chapter, offset),
                 on_error=lambda e: QMessageBox.warning(self, "Couldn't open book", e))

    def _show_book(self, book: Book, chapter=None, offset=None) -> None:
        self._save_position()
        self.book = book
        s = settings()
        saved = s.positions.get(str(book.path), {})
        chapter = saved.get("chapter", 0) if chapter is None else chapter
        offset = saved.get("offset", 0.0) if offset is None else offset

        self.b_title.setText(book.title)
        self.b_author.setText(book.author)
        self.b_author.setVisible(bool(book.author))
        self.h_title.setText(book.title)
        self.h_sub.setText(book.author or ("Audiobook" if book.is_audio else "Read aloud"))
        if book.is_audio:
            self.b_meta.setText(f"{len(book.chapters)} chapters · {fmt_time(book.total_duration)}")
        else:
            words = book.word_count
            secs = words / max(60, s.speech_rate) * 60
            self.b_meta.setText(f"{len(book.chapters)} chapters · {words:,} words · ~{fmt_time(secs)} read aloud")
        self._set_cover(book.cover)

        self.chapters.blockSignals(True)
        self.chapters.clear()
        for i, c in enumerate(book.chapters, 1):
            label = f"{i:>2}   {c.title}"
            if c.is_audio:
                label += f"   ·   {fmt_time(c.duration)}"
            self.chapters.addItem(QListWidgetItem(label))
        self.chapters.blockSignals(False)

        self.voice.setEnabled(not book.is_audio)
        self.stage.setCurrentIndex(2 if book.is_audio else 1)
        self.reader.load(book, chapter, offset)
        if not book.is_audio:
            self._apply_voice(quiet=True)
        self._set_transport_enabled(True)
        self.btn_export.setEnabled(True)

        s.last_book = str(book.path)
        s.positions.setdefault(str(book.path), {})["opened"] = time.time()
        s.positions[str(book.path)]["title"] = book.title
        s.save()
        self._refresh_recent()
        self.win.flash(f"Opened {book.title}")

    def _set_cover(self, data: bytes | None) -> None:
        pm = QPixmap()
        if data and pm.loadFromData(data):
            self.cover.setPixmap(pm.scaled(QSize(200, 200), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.big_cover.setPixmap(pm.scaled(QSize(320, 320), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.cover.setPixmap(icon("book", C["faint"], 96).pixmap(72, 72))
            self.big_cover.setPixmap(icon("book", C["faint"], 160).pixmap(120, 120))

    def _restore_last(self) -> None:
        self._refresh_recent()
        last = settings().last_book
        if last and Path(last).exists():
            self.open_path(last)

    def _refresh_recent(self) -> None:
        self.recent_menu.clear()
        items = sorted(((p, v) for p, v in settings().positions.items() if isinstance(v, dict) and "opened" in v),
                       key=lambda kv: -kv[1]["opened"])[:10]
        for p, v in items:
            self.recent_menu.addAction(v.get("title") or Path(p).name, lambda p=p: self.open_path(p))
        self.recent_menu.setEnabled(bool(items))

    def _save_position(self) -> None:
        if self.book:
            s = settings()
            s.positions.setdefault(str(self.book.path), {}).update(self.reader.bookmark())
            s.save()

    def shutdown(self) -> None:
        self._save_position()
        self.reader.stop()

    # ================================================================== voices
    def refresh_voices(self) -> None:
        s = settings()
        self.voice.blockSignals(True)
        self.voice.clear()
        current = 0
        for eid, cls in ENGINES.items():
            ok, why = cls.is_available()
            if not ok:
                continue
            try:
                voices = cls().voices()
            except Exception:  # noqa: BLE001
                voices = []
            prefix = {"system": "System", "natural": "Natural", "expressive": "Expressive",
                      "clone": "My voice"}[eid]
            if eid == "system" and not voices:
                voices = [("", "Default voice")]
            for vid, name in voices:
                self.voice.addItem(f"{prefix}  ·  {name}", (eid, vid))
                chosen = {"system": s.system_voice, "natural": s.natural_voice, "expressive": s.expressive_voice,
                          "clone": s.clone_profile}[eid]
                if eid == "natural":                  # old settings stored bare Kokoro names
                    nv = voice_library.find_voice(chosen)
                    chosen = nv.id if nv else chosen
                if eid == s.tts_engine and vid == chosen:
                    current = self.voice.count() - 1
        if self.voice.count() == 0:
            self.voice.addItem("No voices available — see Settings", None)
        self.voice.insertSeparator(self.voice.count())
        self.voice.addItem("Get more natural voices…", "more")
        self.voice.setCurrentIndex(current)
        self.voice.blockSignals(False)

    def _on_voice_chosen(self, _i: int) -> None:
        data = self.voice.currentData()
        if data == "more":
            self.refresh_voices()              # put the real voice back in the box
            self.win.show_voices()
            return
        if not data:
            return
        eid, vid = data
        self.use_voice(eid, vid)

    def use_voice(self, eid: str, vid: str) -> None:
        """Read with this voice from now on (also used by the Voices page)."""
        s = settings()
        s.tts_engine = eid
        if eid == "system":
            s.system_voice = vid
        elif eid == "natural":
            s.natural_voice = vid
        elif eid == "expressive":
            s.expressive_voice = vid
        else:
            s.clone_profile = vid
        s.save()
        self.refresh_voices()
        self._apply_voice()

    def _apply_voice(self, quiet: bool = False) -> None:
        try:
            eng = make_engine()
        except TTSUnavailable as e:
            eng = None
            if not quiet:
                self.win.flash(str(e))
        self.reader.set_engine(eng)

    # ================================================================== reactions
    def _set_transport_enabled(self, on: bool) -> None:
        for w in (self.b_prev, self.b_back, self.b_play, self.b_fwd, self.b_next, self.slider, self.speed):
            w.setEnabled(on)

    def _on_volume(self, v: int) -> None:
        settings().volume = v / 100
        self.reader.set_volume(v / 100)

    def _on_slider_release(self) -> None:
        self._slider_held = False
        self.reader.seek_fraction(self.slider.value() / 1000)

    def _on_chapter_clicked(self, row: int) -> None:
        if row >= 0 and row != self.reader.chapter:
            self.reader.goto_chapter(row)

    def _on_chapter_changed(self, idx: int) -> None:
        self.chapters.blockSignals(True)
        self.chapters.setCurrentRow(idx)
        self.chapters.blockSignals(False)
        if not self.book:
            return
        ch = self.book.chapters[idx]
        self.np_chapter.setText(ch.title)
        if not self.book.is_audio:
            self._render_text(idx)
        self._save_position()

    def _render_text(self, idx: int) -> None:
        ch = self.book.chapters[idx]
        self.text.blockSignals(True)
        self.text.setPlainText(ch.text)
        self.text.blockSignals(False)
        spans, pos = [], 0
        for chunk in ch.chunks:
            at = ch.text.find(chunk[:40], pos)
            if at < 0:
                at = pos
            spans.append((at, at + len(chunk)))
            pos = at + max(1, len(chunk) - 5)
        self._chunk_spans = spans

    def _on_chunk_changed(self, ch: int, idx: int) -> None:
        if not self._chunk_spans or not (0 <= idx < len(self._chunk_spans)):
            return
        a, b = self._chunk_spans[idx]
        sel = QTextEdit.ExtraSelection()
        fmt = QTextCharFormat()
        hi = QColor(C["accent"])
        hi.setAlpha(55)
        fmt.setBackground(hi)
        sel.format = fmt
        cur = QTextCursor(self.text.document())
        cur.setPosition(a)
        cur.setPosition(min(b, len(self.text.toPlainText())), QTextCursor.KeepAnchor)
        sel.cursor = cur
        self.text.setExtraSelections([sel])
        view = QTextCursor(self.text.document())
        view.setPosition(a)
        self.text.blockSignals(True)
        self.text.setTextCursor(view)
        self.text.centerCursor()
        self.text.blockSignals(False)

    def _on_text_click(self) -> None:
        if not self.book or self.book.is_audio or not self._chunk_spans:
            return
        pos = self.text.textCursor().position()
        for i, (a, b) in enumerate(self._chunk_spans):
            if a <= pos <= b:
                if i != self.reader.chunk:
                    self.reader.goto_chunk(i)
                break

    def _on_position(self, pos: float, length: float) -> None:
        if not self.book:
            return
        if not self._slider_held and length > 0:
            self.slider.setValue(int(pos / length * 1000))
        if self.book.is_audio:
            self.t_pos.setText(fmt_time(pos))
            self.t_len.setText("-" + fmt_time(length - pos))
            ch_idx = self.reader.chapter
            rest = length - pos + sum(c.duration for c in self.book.chapters[ch_idx + 1:])
            self.np_left.setText(f"Chapter {ch_idx + 1} of {len(self.book.chapters)}  ·  "
                                 f"{fmt_time(rest / self.reader.rate)} left in book")
        else:
            ch = self.book.chapters[self.reader.chapter]
            done_words = sum(len(c.split()) for c in ch.chunks[: int(pos)])
            left_words = sum(len(c.split()) for c in ch.chunks[int(pos):])
            wpm = settings().speech_rate * self.reader.rate
            self.t_pos.setText(fmt_time(done_words / wpm * 60))
            self.t_len.setText("-" + fmt_time(left_words / wpm * 60))

    # ================================================================== export
    def open_export(self) -> None:
        if not self.book:
            return
        if not self.book.is_audio and self.reader.worker.engine is None:
            QMessageBox.information(self, "Choose a voice", "Pick a voice first — it will narrate the recording.")
            return
        ExportDialog(self, self.book, self.reader.chapter).exec()

    # ================================================================== drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            self.open_path(urls[0].toLocalFile())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and self.book:
            self.reader.toggle()
        elif e.key() == Qt.Key_Left and self.book:
            self.reader.skip(-30)
        elif e.key() == Qt.Key_Right and self.book:
            self.reader.skip(30)
        else:
            super().keyPressEvent(e)


class ExportDialog(QDialog):
    def __init__(self, page: PlayerPage, book: Book, current: int) -> None:
        super().__init__(page)
        self.page, self.book = page, book
        self.task = None
        self._cancel = False
        self.setWindowTitle("Export recording")
        self.setMinimumWidth(460)
        s = settings()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        h = QLabel("Export recording")
        h.setObjectName("H2")
        sub = QLabel("Narrated with the selected voice." if not book.is_audio
                     else "Convert, merge or split this audiobook.")
        sub.setObjectName("Muted")
        lay.addWidget(h)
        lay.addWidget(sub)
        lay.addSpacing(8)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.fmt = QComboBox()
        self.fmt.addItem("M4B — one file with chapters (best for audiobook apps)", ("m4b", "single"))
        self.fmt.addItem("MP3 — one file with chapters", ("mp3", "single"))
        self.fmt.addItem("MP3 — one file per chapter", ("mp3", "split"))
        self.fmt.addItem("M4A — one file per chapter", ("m4a", "split"))
        self.fmt.addItem("WAV — one file per chapter (lossless)", ("wav", "split"))
        idx = next((i for i in range(self.fmt.count()) if self.fmt.itemData(i)[0] == s.export_format), 0)
        self.fmt.setCurrentIndex(idx)
        self.which = QComboBox()
        self.which.addItems(["Whole book", "Current chapter", "Chapter range"])
        self.c_from = QSpinBox()
        self.c_to = QSpinBox()
        for sp in (self.c_from, self.c_to):
            sp.setRange(1, len(book.chapters))
        self.c_from.setValue(current + 1)
        self.c_to.setValue(len(book.chapters))
        rng = QHBoxLayout()
        rng.addWidget(self.c_from)
        rng.addWidget(QLabel("to"))
        rng.addWidget(self.c_to)
        self.rng_w = QWidget()
        self.rng_w.setLayout(rng)
        rng.setContentsMargins(0, 0, 0, 0)
        self.rng_w.setVisible(False)
        self.which.currentIndexChanged.connect(lambda i: self.rng_w.setVisible(i == 2))
        self.bitrate = QComboBox()
        self.bitrate.addItems(["48k", "64k", "96k", "128k", "192k"])
        self.bitrate.setCurrentText(s.export_bitrate)
        self.out = QLineEdit(str(Path(s.export_dir) / exporter.safe_name(book.title)))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        orow = QHBoxLayout()
        orow.addWidget(self.out, 1)
        orow.addWidget(browse)
        form.addRow("Format", self.fmt)
        form.addRow("Chapters", self.which)
        form.addRow("", self.rng_w)
        form.addRow("Bitrate", self.bitrate)
        form.addRow("Save to", orow)
        lay.addLayout(form)

        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setVisible(False)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        lay.addSpacing(6)
        lay.addWidget(self.prog)
        lay.addWidget(self.status)

        self.buttons = QDialogButtonBox()
        self.go = self.buttons.addButton("Export", QDialogButtonBox.AcceptRole)
        self.go.setObjectName("Primary")
        self.cancel = self.buttons.addButton("Close", QDialogButtonBox.RejectRole)
        self.go.clicked.connect(self._start)
        self.cancel.clicked.connect(self._close)
        lay.addWidget(self.buttons)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Export folder", self.out.text())
        if d:
            self.out.setText(d)

    def _chapters(self) -> list[int]:
        i = self.which.currentIndex()
        if i == 0:
            return list(range(len(self.book.chapters)))
        if i == 1:
            return [self.page.reader.chapter]
        a, b = sorted((self.c_from.value(), self.c_to.value()))
        return list(range(a - 1, b))

    def _start(self) -> None:
        fmt, mode = self.fmt.currentData()
        s = settings()
        s.export_format, s.export_bitrate = fmt, self.bitrate.currentText()
        s.save()
        engine = None
        if not self.book.is_audio:
            engine = make_engine()
        job = exporter.ExportJob(book=self.book, chapters=self._chapters(), fmt=fmt, mode=mode,
                                 out_dir=Path(self.out.text()), bitrate=self.bitrate.currentText(), engine=engine)
        self._cancel = False
        self.go.setEnabled(False)
        self.cancel.setText("Cancel")
        self.prog.setVisible(True)
        self.task = run_task(exporter.run_export, job, cancelled=lambda: self._cancel,
                             label="Exporting", on_done=self._done, on_error=self._error)
        self.task.signals.progress.connect(self._progress)

    def _progress(self, f: float, msg: str) -> None:
        self.prog.setValue(int(f * 1000))
        self.status.setText(msg)

    def _done(self, outs) -> None:
        self.task = None
        self.prog.setValue(1000)
        self.go.setEnabled(True)
        self.cancel.setText("Close")
        folder = Path(outs[0]).parent if outs else Path(self.out.text())
        self.status.setText(f"Saved {len(outs)} file(s) to {folder}")
        self.page.win.flash("Export finished")

    def _error(self, msg: str) -> None:
        self.task = None
        self.go.setEnabled(True)
        self.cancel.setText("Close")
        self.status.setText("Cancelled." if msg in ("Cancelled", "") else f"Export failed: {msg}")

    def _close(self) -> None:
        if self.task is not None:
            self._cancel = True
            self.status.setText("Cancelling…")
        else:
            self.reject()
