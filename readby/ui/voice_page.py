"""Voice Builder: turn your recordings into a reusable voice profile."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QRadioButton, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFrame, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPlainTextEdit, QPushButton, QSlider, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from readby.config import settings
from readby.core import ffmpeg
from readby.core.book import fmt_time
from readby.core.tts import CloneEngine
from readby.core.voice import processing, transcribe
from readby.core.voice.processing import CleanOptions
from readby.core.voice.profile import build_profile, delete_profile, list_profiles, load_profile
from readby.core.voice.project import Clip, VoiceProject, list_projects, new_id
from readby.ui.icons import icon
from readby.ui.tasks import run_task
from readby.ui.theme import C
from readby.ui.waveform import Waveform

IMPORT_FILTER = ("Media & text (" + " ".join(f"*{e}" for e in sorted(processing.IMPORTABLE)) + ");;"
                 "All files (*)")
KIND_ICON = {"audio": "wave", "video": "film", "text": "text"}


def caption(text: str) -> QLabel:
    l = QLabel(text)
    l.setObjectName("Caption")
    return l


def card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("Card")
    l = QVBoxLayout(f)
    l.setContentsMargins(16, 14, 16, 14)
    l.setSpacing(8)
    return f, l


class VoicePage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.win = window
        self.project: VoiceProject | None = None
        self.clean = CleanOptions()
        self._src_id: str | None = None
        self._stop_at: float | None = None
        self._save_timer = QTimer(self, singleShot=True, interval=600)
        self._save_timer.timeout.connect(lambda: self.project and self.project.save())

        self.player = QMediaPlayer(self)
        self.audio_out = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_out)
        self.player.positionChanged.connect(self._on_play_pos)

        self.setAcceptDrops(True)
        self._build()
        self.reload_projects()

    # ================================================================== layout
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(14)

        head = QHBoxLayout()
        tl = QVBoxLayout()
        h = QLabel("Voice Builder")
        h.setObjectName("H1")
        sub = QLabel("Turn recordings of a voice into a profile that can read your books.")
        sub.setObjectName("Muted")
        tl.addWidget(h)
        tl.addWidget(sub)
        head.addLayout(tl, 1)
        self.proj_combo = QComboBox()
        self.proj_combo.setMinimumWidth(220)
        self.proj_combo.setToolTip("Voice project")
        self.btn_new = QPushButton(icon("plus"), "  New project")
        head.addWidget(self.proj_combo)
        head.addWidget(self.btn_new)
        root.addLayout(head)

        # Steps -----------------------------------------------------------------
        steps = QHBoxLayout()
        steps.setSpacing(26)
        self.step_labels = []
        for i, name in enumerate(("Gather sources", "Clean & split", "Review clips", "Build profile"), 1):
            l = QLabel(f"{i}   {name}")
            l.setObjectName("StepOff")
            self.step_labels.append(l)
            steps.addWidget(l)
        steps.addStretch()
        root.addLayout(steps)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(10)
        split.setStyleSheet("QSplitter::handle { background: transparent; }")

        # Left: sources ---------------------------------------------------------
        left, ll = card()
        row = QHBoxLayout()
        row.addWidget(caption("Sources"))
        row.addStretch()
        self.btn_import = QPushButton(icon("plus"), " Import")
        self.btn_import.setToolTip("Add video, audio, transcripts (.txt) or subtitles (.srt/.vtt)")
        row.addWidget(self.btn_import)
        ll.addLayout(row)
        self.sources = QListWidget()
        self.sources.setIconSize(QSize(18, 18))
        ll.addWidget(self.sources, 1)
        hint = QLabel("Drop files here. Video audio is extracted automatically; a matching .srt "
                      "or .txt is attached as its transcript.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        ll.addWidget(hint)
        src_btns = QHBoxLayout()
        self.btn_clean = QPushButton("Cleaning…")
        self.btn_clean.setToolTip("Noise reduction, rumble filter and loudness normalization")
        self.btn_remove_src = QPushButton(icon("trash"), "")
        self.btn_remove_src.setToolTip("Remove source from project")
        src_btns.addWidget(self.btn_clean, 1)
        src_btns.addWidget(self.btn_remove_src)
        ll.addLayout(src_btns)
        ll.addSpacing(6)
        ll.addWidget(caption("Speaker"))
        self.note = QLineEdit()
        self.note.setPlaceholderText("Who is speaking? (notes)")
        ll.addWidget(self.note)
        self.consent = QCheckBox("I have the right to use this voice")
        self.consent.setToolTip("It's your own voice, or you have the speaker's permission")
        ll.addWidget(self.consent)
        left.setMinimumWidth(250)
        left.setMaximumWidth(330)

        # Centre: waveform + clips ---------------------------------------------
        mid, ml = card()
        tools = QHBoxLayout()
        self.btn_split = QPushButton(icon("scissors"), " Split at pauses")
        self.btn_split.setToolTip("Cut the selected source into clips wherever the speaker pauses")
        self.btn_subs = QPushButton(icon("text"), " Use subtitles")
        self.btn_subs.setToolTip("Cut clips on the attached .srt/.vtt timings, with their text")
        self.btn_trans = QPushButton(icon("sparkle"), " Transcribe")
        self.btn_trans.setToolTip("Whisper speech recognition: sentence-accurate clips with text")
        self.btn_play_src = QPushButton(icon("play"), "")
        self.btn_play_src.setToolTip("Play / stop")
        for b in (self.btn_split, self.btn_subs, self.btn_trans):
            tools.addWidget(b)
        tools.addStretch()
        tools.addWidget(self.btn_play_src)
        ml.addLayout(tools)
        self.wave = Waveform()
        ml.addWidget(self.wave)
        wl = QLabel("Click a clip to select it · drag across the waveform to add a clip by hand · "
                    "click empty space to play from there")
        wl.setObjectName("Muted")
        wl.setWordWrap(True)
        ml.addWidget(wl)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Keep", "Ref ★", "Start", "Length", "Quality", "Transcript"])
        self.table.horizontalHeaderItem(1).setToolTip(
            "Pin clips as the profile's reference audio (the ~10 s the cloned voice imitates). "
            "If none are pinned, the best-scoring clips are used.")
        hh = self.table.horizontalHeader()
        for i in range(5):
            hh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        ml.addWidget(self.table, 1)
        cb = QHBoxLayout()
        self.btn_play_clip = QPushButton(icon("play"), " Play clip")
        self.btn_del_clip = QPushButton(icon("trash"), " Delete")
        self.btn_best = QPushButton(icon("check"), " Keep best…")
        self.btn_best.setToolTip("Keep only clips at or above a quality score")
        self.clip_stats = QLabel("")
        self.clip_stats.setObjectName("Muted")
        for b in (self.btn_play_clip, self.btn_del_clip, self.btn_best):
            cb.addWidget(b)
        cb.addStretch()
        cb.addWidget(self.clip_stats)
        ml.addLayout(cb)

        # Right: build + test --------------------------------------------------
        right, rl = card()
        rl.addWidget(caption("Build profile"))
        self.prof_name = QLineEdit()
        self.prof_name.setPlaceholderText("Profile name")
        rl.addWidget(self.prof_name)
        self.build_stats = QLabel("")
        self.build_stats.setWordWrap(True)
        rl.addWidget(self.build_stats)
        self.meter = QLabel("")
        self.meter.setWordWrap(True)
        self.meter.setObjectName("Muted")
        rl.addWidget(self.meter)
        self.btn_build = QPushButton(icon("mic", "white"), "  Build voice profile")
        self.btn_build.setObjectName("Primary")
        rl.addWidget(self.btn_build)
        rl.addSpacing(12)
        rl.addWidget(caption("Test a profile"))
        self.test_profile = QComboBox()
        rl.addWidget(self.test_profile)
        self.prof_info = QLabel("")
        self.prof_info.setObjectName("Muted")
        self.prof_info.setWordWrap(True)
        rl.addWidget(self.prof_info)
        self.ex_label = QLabel()
        self.ex_slider = QSlider(Qt.Horizontal)
        self.ex_slider.setRange(25, 100)
        self.ex_slider.setToolTip("Expressiveness. 0.5 suits narration; higher is more dramatic (and a bit faster).")
        self.cfg_label = QLabel()
        self.cfg_slider = QSlider(Qt.Horizontal)
        self.cfg_slider.setRange(20, 80)
        self.cfg_slider.setToolTip("How tightly delivery follows the reference. Lower = slower, more deliberate "
                                   "pacing — use ~0.3 for a fast-talking reference.")
        knob_row = QHBoxLayout()
        self.btn_fast = QPushButton("Fast talker")
        self.btn_fast.setToolTip("Chatterbox's advice for fast-speaking references: pace control 0.3")
        self.btn_reset_knobs = QPushButton("Defaults")
        knob_row.addWidget(self.btn_fast)
        knob_row.addWidget(self.btn_reset_knobs)
        for w in (self.ex_label, self.ex_slider, self.cfg_label, self.cfg_slider):
            rl.addWidget(w)
        rl.addLayout(knob_row)
        self.test_text = QPlainTextEdit("It was a bright cold day in April, and the clocks were striking thirteen.")
        self.test_text.setMaximumHeight(70)
        rl.addWidget(self.test_text)
        trow = QHBoxLayout()
        self.btn_test = QPushButton(icon("play"), " Speak")
        self.btn_del_prof = QPushButton(icon("trash"), "")
        self.btn_del_prof.setToolTip("Delete this profile")
        trow.addWidget(self.btn_test, 1)
        trow.addWidget(self.btn_del_prof)
        rl.addLayout(trow)
        self.test_status = QLabel("")
        self.test_status.setObjectName("Muted")
        self.test_status.setWordWrap(True)
        rl.addWidget(self.test_status)
        rl.addStretch()
        right.setMinimumWidth(250)
        right.setMaximumWidth(320)

        split.addWidget(left)
        split.addWidget(mid)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        root.addWidget(split, 1)

        # Wiring ----------------------------------------------------------------
        self.btn_new.clicked.connect(self.new_project)
        self.proj_combo.activated.connect(self._on_project_chosen)
        self.btn_import.clicked.connect(self.import_dialog)
        self.btn_clean.clicked.connect(self.cleaning_dialog)
        self.btn_remove_src.clicked.connect(self.remove_source)
        self.sources.currentRowChanged.connect(self._on_source_selected)
        self.btn_split.clicked.connect(self.split_pauses)
        self.btn_subs.clicked.connect(self.split_subs)
        self.btn_trans.clicked.connect(self.run_transcribe)
        self.btn_play_src.clicked.connect(self.toggle_source_play)
        self.wave.clipClicked.connect(self._select_clip_row)
        self.wave.rangeSelected.connect(self.add_manual_clip)
        self.wave.seekRequested.connect(self.play_from)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.doubleClicked.connect(lambda idx: idx.column() != 5 and self.play_clip())
        self.btn_play_clip.clicked.connect(self.play_clip)
        self.btn_del_clip.clicked.connect(self.delete_clips)
        self.btn_best.clicked.connect(self.keep_best)
        self.btn_build.clicked.connect(self.build)
        self.btn_test.clicked.connect(self.test_voice)
        self.btn_del_prof.clicked.connect(self.remove_profile)
        self.test_profile.currentIndexChanged.connect(lambda _: self._show_profile())
        self.ex_slider.valueChanged.connect(lambda _: self._knob_labels())
        self.cfg_slider.valueChanged.connect(lambda _: self._knob_labels())
        self.ex_slider.sliderReleased.connect(self._save_knobs)
        self.cfg_slider.sliderReleased.connect(self._save_knobs)
        self.btn_fast.clicked.connect(lambda: (self.cfg_slider.setValue(30), self._save_knobs()))
        self.btn_reset_knobs.clicked.connect(lambda: (self.ex_slider.setValue(50), self.cfg_slider.setValue(50),
                                                      self._save_knobs()))
        self.consent.toggled.connect(self._on_consent)
        self.note.textEdited.connect(self._on_note)
        self._refresh_all()

    # ================================================================== projects
    def reload_projects(self, select: str | None = None) -> None:
        projs = list_projects()
        self.proj_combo.blockSignals(True)
        self.proj_combo.clear()
        for p in projs:
            self.proj_combo.addItem(p.name, str(p.folder))
        if not projs:
            self.proj_combo.addItem("No projects yet", None)
        self.proj_combo.blockSignals(False)
        if select:
            i = self.proj_combo.findData(select)
            self.proj_combo.setCurrentIndex(max(0, i))
        if projs:
            self._load_project(self.proj_combo.currentData())
        else:
            self.project = None
            self._refresh_all()
        self._reload_profiles()

    def _on_project_chosen(self, _i) -> None:
        if self.proj_combo.currentData():
            self._load_project(self.proj_combo.currentData())

    def _load_project(self, folder: str) -> None:
        self.player.stop()
        self.project = VoiceProject.load(folder)
        self._src_id = None
        self.prof_name.setText(self.project.name)
        self.consent.blockSignals(True)
        self.consent.setChecked(self.project.consent)
        self.consent.blockSignals(False)
        self.note.setText(self.project.speaker_note)
        self._refresh_all()
        if self.project.sources:
            self.sources.setCurrentRow(0)

    def new_project(self) -> None:
        name, ok = QInputDialog.getText(self, "New voice project", "Name this voice:")
        if ok and name.strip():
            p = VoiceProject.create(name.strip())
            self.reload_projects(select=str(p.folder))

    def _require_project(self) -> bool:
        if self.project is None:
            self.new_project()
        return self.project is not None

    # ================================================================== sources
    def import_dialog(self) -> None:
        if not self._require_project():
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Import media or text", "", IMPORT_FILTER)
        if paths:
            self.import_paths(paths)

    def import_paths(self, paths: list[str]) -> None:
        if not self._require_project():
            return
        # Media first, so text files can attach to the media they belong to.
        paths = sorted(paths, key=lambda p: Path(p).suffix.lower() in processing.TEXT_SOURCE_EXTS)
        media = [p for p in paths if Path(p).suffix.lower() not in processing.TEXT_SOURCE_EXTS]
        plan: dict[str, list | None] = {}           # path -> ranges (None = whole file)
        clean = self.clean
        if media:
            durations = {}
            for p in media:
                try:
                    durations[p] = ffmpeg.probe(p).duration
                except ffmpeg.FFmpegError as e:
                    QMessageBox.warning(self, "Import failed", str(e))
                    return
            dlg = ImportDialog(self, durations, self.clean)
            if dlg.exec() != QDialog.Accepted:
                return
            clean = self.clean = dlg.clean_options()
            try:
                plan = {p: dlg.ranges_for(p, d) for p, d in durations.items()}
            except ValueError as e:
                QMessageBox.warning(self, "Import", str(e))
                return
        proj = self.project

        def work(progress):
            done = []
            for i, p in enumerate(paths, 1):
                progress((i - 1) / len(paths), f"Importing {Path(p).name}")
                ranges = plan.get(p)
                if ranges:
                    done += processing.import_parts(proj, p, ranges, clean)
                else:
                    done.append(processing.import_file(proj, p, clean))
            return done

        run_task(work, label="Importing", on_done=lambda _: self._after_import(),
                 on_error=lambda e: (QMessageBox.warning(self, "Import failed", e), self._after_import()))

    def _after_import(self) -> None:
        self._refresh_all()
        if self.sources.count():
            self.sources.setCurrentRow(self.sources.count() - 1)
        self.win.flash("Import finished")

    def remove_source(self) -> None:
        src = self._source()
        if not src:
            return
        if QMessageBox.question(self, "Remove source",
                                f"Remove “{src.name}” and its clips from this project?\n"
                                "(Your original file is not touched.)") == QMessageBox.Yes:
            self.player.stop()
            self.project.remove_source(src.id)
            self.project.save()
            self._src_id = None
            self._refresh_all()

    def cleaning_dialog(self) -> None:
        dlg = CleanDialog(self, self.clean, has_source=self._source() is not None
                          and self._source().kind != "text")
        if dlg.exec() != QDialog.Accepted:
            return
        self.clean = dlg.options()
        if dlg.apply_now and self._source():
            src, proj = self._source(), self.project
            run_task(processing.reclean, proj, src, self.clean, label="Cleaning audio",
                     on_done=lambda _: (self._show_source(), self.win.flash("Source re-cleaned")),
                     on_error=lambda e: QMessageBox.warning(self, "Cleaning failed", e))

    def _source(self):
        return self.project.source(self._src_id) if self.project and self._src_id else None

    def _on_source_selected(self, row: int) -> None:
        if not self.project or row < 0 or row >= len(self.project.sources):
            self._src_id = None
        else:
            self._src_id = self.project.sources[row].id
        self.player.stop()
        self._show_source()

    def _show_source(self) -> None:
        src = self._source()
        self._refresh_buttons()
        if not src or not src.wav:
            self.wave.clear("Select an audio or video source" if src is None else
                            "Text source — import the matching recording to use it")
            self._fill_table()
            return
        self.wave.clear("Loading waveform…")
        run_task(ffmpeg.peaks, src.wav, 1600, label="Reading audio",
                 on_done=lambda pk, sid=src.id: sid == self._src_id and (
                     self.wave.set_audio(pk, src.duration), self._sync_regions()))
        self.player.setSource(QUrl.fromLocalFile(src.wav))
        self._fill_table()

    # ================================================================== segmentation
    def _run_segmenter(self, fn, label: str) -> None:
        src = self._source()
        if not src or not src.wav:
            return
        if self.project.clips_for(src.id) and QMessageBox.question(
                self, label, "Replace this source's existing clips?") != QMessageBox.Yes:
            return
        run_task(fn, self.project, src, label=label,
                 on_done=lambda clips: (self._fill_table(), self._sync_regions(), self._refresh_all(keep_sel=True),
                                        self.win.flash(f"{len(clips)} clips created")),
                 on_error=lambda e: QMessageBox.warning(self, label, e))

    def split_pauses(self) -> None:
        self._run_segmenter(processing.segment_by_silence, "Split at pauses")

    def split_subs(self) -> None:
        self._run_segmenter(processing.segment_by_subtitles, "Use subtitles")

    def run_transcribe(self) -> None:
        ok, why = transcribe.is_available()
        if not ok:
            QMessageBox.information(self, "Transcription not installed",
                                    "Transcription uses faster-whisper, an optional add-on.\n\n"
                                    "Run setup.bat and choose “voice tools”, or:\n  pip install faster-whisper")
            return
        self._run_segmenter(transcribe.transcribe_source, "Transcribing")

    def add_manual_clip(self, a: float, b: float) -> None:
        src = self._source()
        if not src:
            return
        c = Clip(id=new_id(), source_id=src.id, start=round(a, 3), end=round(b, 3))
        processing.score_clips(src, [c])
        c.keep = True
        self.project.clips.append(c)
        self.project.clips.sort(key=lambda x: (x.source_id, x.start))
        self.project.save()
        self._fill_table(select=c.id)
        self._sync_regions()
        self._refresh_all(keep_sel=True)

    # ================================================================== clip table
    def _clips(self) -> list[Clip]:
        return self.project.clips_for(self._src_id) if self.project and self._src_id else []

    def _fill_table(self, select: str | None = None) -> None:
        clips = self._clips()
        self.table.blockSignals(True)
        self.table.setRowCount(len(clips))
        for r, c in enumerate(clips):
            keep = QTableWidgetItem()
            keep.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            keep.setCheckState(Qt.Checked if c.keep else Qt.Unchecked)
            keep.setData(Qt.UserRole, c.id)
            start = QTableWidgetItem(fmt_time(c.start) + f".{int((c.start % 1) * 10)}")
            length = QTableWidgetItem(f"{c.duration:.1f} s")
            q = QTableWidgetItem(self._quality(c))
            q.setForeground(QColor(C["ok"] if c.score >= 0.6 else C["warn"] if c.score >= 0.35 else C["faint"]))
            q.setToolTip(f"Score {c.score:.2f} · level {c.level_db} dBFS · peak {c.peak}")
            text = QTableWidgetItem(c.text)
            text.setToolTip("Double-click to edit the transcript")
            ref = QTableWidgetItem()
            ref.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            ref.setCheckState(Qt.Checked if c.ref else Qt.Unchecked)
            ref.setToolTip("Use this clip in the reference audio")
            for it in (start, length, q):
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            for col, it in enumerate((keep, ref, start, length, q, text)):
                self.table.setItem(r, col, it)
        self.table.blockSignals(False)
        if select:
            self._select_clip_row(select)
        self._update_clip_stats()

    @staticmethod
    def _quality(c: Clip) -> str:
        bars = int(round(c.score * 5))
        return "●" * bars + "○" * (5 - bars)

    def _clip_at(self, row: int) -> Clip | None:
        it = self.table.item(row, 0)
        if not it:
            return None
        cid = it.data(Qt.UserRole)
        return next((c for c in self.project.clips if c.id == cid), None)

    def _selected_clips(self) -> list[Clip]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [c for c in (self._clip_at(r) for r in rows) if c]

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        c = self._clip_at(item.row())
        if not c:
            return
        if item.column() == 0:
            c.keep = item.checkState() == Qt.Checked
            self._sync_regions()
            self._refresh_all(keep_sel=True)
        elif item.column() == 1:
            c.ref = item.checkState() == Qt.Checked
            if c.ref and not c.keep:              # a reference clip must be in the profile
                c.keep = True
                self.table.blockSignals(True)
                self.table.item(item.row(), 0).setCheckState(Qt.Checked)
                self.table.blockSignals(False)
                self._sync_regions()
            self._refresh_all(keep_sel=True)
        elif item.column() == 5:
            c.text = item.text()
        self._save_timer.start()

    def _on_row_selected(self) -> None:
        sel = self._selected_clips()
        self.wave.selected = sel[0].id if sel else None
        self.wave.update()
        self._refresh_buttons()

    def _select_clip_row(self, cid: str) -> None:
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).data(Qt.UserRole) == cid:
                self.table.selectRow(r)
                self.table.scrollToItem(self.table.item(r, 0))
                break

    def _sync_regions(self) -> None:
        self.wave.set_regions([(c.id, c.start, c.end, c.keep) for c in self._clips()])

    def delete_clips(self) -> None:
        ids = {c.id for c in self._selected_clips()}
        if not ids:
            return
        self.project.clips = [c for c in self.project.clips if c.id not in ids]
        self.project.save()
        self._fill_table()
        self._sync_regions()
        self._refresh_all(keep_sel=True)

    def keep_best(self) -> None:
        if not self.project or not self.project.clips:
            return
        val, ok = QInputDialog.getDouble(self, "Keep best clips",
                                         "Keep clips with a quality score of at least (0–1):", 0.5, 0, 1, 2)
        if not ok:
            return
        for c in self.project.clips:
            c.keep = c.score >= val
        self.project.save()
        self._fill_table()
        self._sync_regions()
        self._refresh_all(keep_sel=True)

    def _update_clip_stats(self) -> None:
        clips = self._clips()
        kept = [c for c in clips if c.keep]
        self.clip_stats.setText(f"{len(kept)} of {len(clips)} kept · {fmt_time(sum(c.duration for c in kept))}"
                                if clips else "")

    # ================================================================== playback
    def play_clip(self) -> None:
        sel = self._selected_clips()
        src = self._source()
        if not sel or not src:
            return
        c = sel[0]
        self._use_source_audio()
        self._stop_at = c.end
        self.player.setPosition(int(c.start * 1000))
        self.player.play()

    def play_from(self, t: float) -> None:
        if not self._source():
            return
        self._use_source_audio()
        self._stop_at = None
        self.player.setPosition(int(t * 1000))
        self.player.play()

    def toggle_source_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        elif self._source():
            self._use_source_audio()
            self._stop_at = None
            self.player.play()

    def _use_source_audio(self) -> None:
        """Point the player back at the selected source (the profile test may have swapped it)."""
        src = self._source()
        if src and src.wav and self.player.source().toLocalFile() != str(Path(src.wav)):
            self.player.stop()
            self.player.setSource(QUrl.fromLocalFile(src.wav))

    def _on_play_pos(self, ms: int) -> None:
        t = ms / 1000
        if self._stop_at is not None and t >= self._stop_at:
            self.player.pause()
            self._stop_at = None
        if self._source() and self.player.source().toLocalFile() == str(Path(self._source().wav)):
            self.wave.playhead = t
            self.wave.update()
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.btn_play_src.setIcon(icon("pause" if playing else "play"))

    # ================================================================== build + test
    def _on_consent(self, on: bool) -> None:
        if self.project:
            self.project.consent = on
            self.project.save()
        self._refresh_buttons()

    def _on_note(self, text: str) -> None:
        if self.project:
            self.project.speaker_note = text
            self._save_timer.start()

    def build(self) -> None:
        if not self.project:
            return
        if not self.project.consent:
            QMessageBox.information(self, "Confirm permission",
                                    "Tick “I have the right to use this voice” before building a profile.")
            return
        name = self.prof_name.text().strip() or self.project.name
        self.project.save()
        run_task(build_profile, self.project, name, label="Building profile",
                 on_done=lambda p: (self._reload_profiles(select=p.folder.name), self._refresh_all(keep_sel=True),
                                    self.win.voices_changed(),
                                    self.win.flash(f"Profile “{p.name}” built · {p.clip_count} clips")),
                 on_error=lambda e: QMessageBox.warning(self, "Build failed", e))

    def _reload_profiles(self, select: str | None = None) -> None:
        self.test_profile.clear()
        for p in list_profiles():
            self.test_profile.addItem(f"{p.name}  ·  {p.reference_seconds:.0f}s ref, {p.clip_count} clips", p.folder.name)
        if select:
            self.test_profile.setCurrentIndex(max(0, self.test_profile.findData(select)))
        if self.test_profile.count() == 0:
            self.test_profile.addItem("No profiles built yet", None)
        has = self.test_profile.currentData() is not None
        self.btn_test.setEnabled(has)
        self.btn_del_prof.setEnabled(has)
        self._show_profile()

    def _current_profile(self):
        name = self.test_profile.currentData()
        if not name:
            return None
        try:
            return load_profile(name)
        except (OSError, ValueError, TypeError):
            return None

    def _show_profile(self) -> None:
        prof = self._current_profile()
        for w in (self.ex_slider, self.cfg_slider, self.btn_fast, self.btn_reset_knobs):
            w.setEnabled(prof is not None)
        if prof is None:
            self.prof_info.setText("")
            self._knob_labels()
            return
        lines = [prof.pause_profile.describe()]
        if prof.reference_spans:
            spans = ", ".join(f"{processing.fmt_range(a, b)}" for _, a, b in prof.reference_spans)
            kind = "one continuous take" if len(prof.reference_spans) == 1 else f"{len(prof.reference_spans)} takes joined"
            lines.append(f"Reference: {prof.reference_seconds:.1f}s, {kind} ({spans})")
        self.prof_info.setText("\n".join(lines))
        for sl, v in ((self.ex_slider, prof.exaggeration), (self.cfg_slider, prof.cfg_weight)):
            sl.blockSignals(True)
            sl.setValue(int(round(v * 100)))
            sl.blockSignals(False)
        self._knob_labels()

    def _knob_labels(self) -> None:
        self.ex_label.setText(f"Expression  {self.ex_slider.value() / 100:.2f}")
        self.cfg_label.setText(f"Pace control  {self.cfg_slider.value() / 100:.2f}  · lower = slower")

    def _save_knobs(self) -> None:
        prof = self._current_profile()
        if prof is None:
            return
        prof.exaggeration = self.ex_slider.value() / 100
        prof.cfg_weight = self.cfg_slider.value() / 100
        prof.save()
        self.test_status.setText("Saved — narration with this voice will use these settings.")

    def remove_profile(self) -> None:
        name = self.test_profile.currentData()
        if name and QMessageBox.question(self, "Delete profile", f"Delete the voice profile “{name}”?") == QMessageBox.Yes:
            delete_profile(name)
            self._reload_profiles()
            self._refresh_all(keep_sel=True)
            self.win.voices_changed()

    def test_voice(self) -> None:
        name = self.test_profile.currentData()
        text = self.test_text.toPlainText().strip()
        if not name or not text:
            return
        ok, why = CloneEngine.is_available()
        if not ok:
            ref = Path(settings().profiles_dir) / name / "reference.wav"
            self.test_status.setText("Voice cloning engine isn't installed yet — playing the profile's "
                                     "reference audio instead. See docs/VOICE_PROFILES.md.")
            self._stop_at = None
            self.player.setSource(QUrl.fromLocalFile(str(ref)))
            self.player.play()
            return
        eng = CloneEngine()
        eng.voice = name
        self.test_status.setText("Synthesizing… (the first run loads the model and can take a minute)")
        self.btn_test.setEnabled(False)

        def done(path):
            self.btn_test.setEnabled(True)
            self.test_status.setText("")
            self._stop_at = None
            self.player.setSource(QUrl.fromLocalFile(str(path)))
            self.player.play()

        def fail(e):
            self.btn_test.setEnabled(True)
            self.test_status.setText(f"Couldn't synthesize: {e}")

        run_task(eng.render, text, "paragraph", label="Speaking", on_done=done, on_error=fail)

    # ================================================================== refresh
    def _refresh_all(self, keep_sel: bool = False) -> None:
        p = self.project
        row = self.sources.currentRow()
        self.sources.blockSignals(True)
        self.sources.clear()
        if p:
            for s in p.sources:
                n = len(p.clips_for(s.id))
                extra = []
                if s.duration:
                    extra.append(fmt_time(s.duration))
                if s.subtitles:
                    extra.append("subtitles")
                elif s.transcript:
                    extra.append("transcript")
                if n:
                    extra.append(f"{n} clips")
                it = QListWidgetItem(icon(KIND_ICON.get(s.kind, "wave"), C["muted"]),
                                     f"{s.name}\n" + "  ·  ".join(extra))
                it.setToolTip(f"{s.original}\nCleaning: {s.cleaned_with or '—'}")
                self.sources.addItem(it)
        if keep_sel and 0 <= row < self.sources.count():
            self.sources.setCurrentRow(row)
        self.sources.blockSignals(False)

        kept = p.kept_clips() if p else []
        secs = sum(c.duration for c in kept)
        profiles = {pr.source_project for pr in list_profiles()}
        done = [bool(p and p.sources), bool(p and p.clips), bool(kept),
                bool(p and p.folder.name in profiles)]
        for lab, on in zip(self.step_labels, done):
            lab.setObjectName("StepOn" if on else "StepOff")
            lab.setText(("✓  " if on else "") + lab.text().lstrip("✓ ").strip())
            lab.style().unpolish(lab)
            lab.style().polish(lab)

        self.build_stats.setText(f"<b>{len(kept)}</b> clips kept · <b>{fmt_time(secs)}</b> of speech" if p else
                                 "Create a project to begin.")
        if secs < 10:
            hint = "Aim for at least 10 seconds of clean, single-speaker speech."
        elif secs < 60:
            hint = "Enough for zero-shot cloning. More varied clips give a steadier voice."
        elif secs < 600:
            hint = "Great for cloning. 10+ minutes also makes a solid fine-tuning dataset."
        else:
            hint = "Excellent — plenty for cloning and for fine-tuning a custom model."
        refs = [c for c in kept if c.ref]
        if refs:
            rs = sum(c.duration for c in refs)
            hint += (f"<br><br><b>Reference:</b> {len(refs)} pinned clip(s), {rs:.1f} s"
                     + (" — the model only hears the first 10 s." if rs > 11 else
                        " — aim for 8–10 s." if rs < 6 else "."))
        elif kept:
            hint += "<br><br><b>Reference:</b> automatic (best clips, ~10 s). Pin ★ clips to choose it yourself."
        self.meter.setText(hint)
        self._update_clip_stats()
        self._refresh_buttons()

    def _refresh_buttons(self) -> None:
        p, src = self.project, self._source()
        media = bool(src and src.wav)
        for b in (self.btn_split, self.btn_trans, self.btn_play_src):
            b.setEnabled(media)
        self.btn_subs.setEnabled(media and bool(src.subtitles))
        self.btn_remove_src.setEnabled(src is not None)
        self.btn_import.setEnabled(True)
        has_sel = bool(self.table.selectedIndexes())
        self.btn_play_clip.setEnabled(has_sel)
        self.btn_del_clip.setEnabled(has_sel)
        self.btn_best.setEnabled(bool(p and p.clips))
        self.btn_build.setEnabled(bool(p and p.kept_clips() and p.consent))
        for w in (self.consent, self.note, self.prof_name):
            w.setEnabled(p is not None)

    # ================================================================== drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        paths = [p for p in paths if Path(p).suffix.lower() in processing.IMPORTABLE]
        if paths:
            self.import_paths(paths)

    def shutdown(self) -> None:
        if self.project:
            self.project.save()
        self.player.stop()


class CleanDialog(QDialog):
    def __init__(self, parent, opts: CleanOptions, has_source: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle("Audio cleaning")
        self.apply_now = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        h = QLabel("Audio cleaning")
        h.setObjectName("H2")
        sub = QLabel("Applied when audio is extracted from your media. Gentle settings work best — "
                     "heavy processing can make a cloned voice sound artificial.")
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        lay.addWidget(h)
        lay.addWidget(sub)
        self.hp = QCheckBox("Remove low rumble (high-pass at 80 Hz)")
        self.dn = QCheckBox("Reduce steady background noise (hiss, hum, fans)")
        self.nm = QCheckBox("Set a consistent level (−20 LUFS, one fixed gain — dynamics untouched)")
        self.tr = QCheckBox("Trim silence at the start and end")
        for cb, on in ((self.hp, opts.highpass), (self.dn, opts.denoise), (self.nm, opts.normalize),
                       (self.tr, opts.trim_silence)):
            cb.setChecked(on)
            lay.addWidget(cb)
        natural = QPushButton("Keep the recording's natural sound (level only)")
        natural.setToolTip("For a consistent environment you want the voice to carry: no filtering, "
                           "just one fixed volume adjustment")
        natural.clicked.connect(lambda: [cb.setChecked(on) for cb, on in
                                         ((self.hp, False), (self.dn, False), (self.nm, True), (self.tr, False))])
        lay.addWidget(natural)
        bb = QDialogButtonBox()
        save = bb.addButton("Use for new imports", QDialogButtonBox.AcceptRole)
        if has_source:
            again = bb.addButton("Re-clean selected source", QDialogButtonBox.AcceptRole)
            again.setObjectName("Primary")
            again.clicked.connect(lambda: setattr(self, "apply_now", True))
        bb.addButton(QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        save.clicked.connect(self.accept)
        lay.addSpacing(8)
        lay.addWidget(bb)

    def options(self) -> CleanOptions:
        return CleanOptions(self.hp.isChecked(), self.dn.isChecked(), self.nm.isChecked(), self.tr.isChecked())


class ImportDialog(QDialog):
    """Asks how to treat the sound and, for long recordings, which parts to import."""

    LONG = 8 * 60

    def __init__(self, parent, durations: dict[str, float], clean: CleanOptions) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import")
        self.setMinimumWidth(500)
        self.durations = durations
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(8)
        names = ", ".join(Path(p).name for p in durations)
        h = QLabel("Import recordings")
        h.setObjectName("H2")
        sub = QLabel(names)
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        lay.addWidget(h)
        lay.addWidget(sub)

        lay.addSpacing(6)
        lay.addWidget(caption("Sound"))
        self.s_clean = QRadioButton("Clean up — remove rumble and steady background noise")
        self.s_natural = QRadioButton("Keep the natural sound — same room/mic I want the voice to have")
        self.s_natural.setToolTip("No filtering. Only one fixed volume adjustment so levels match.")
        (self.s_natural if not (clean.highpass or clean.denoise) else self.s_clean).setChecked(True)
        lay.addWidget(self.s_clean)
        lay.addWidget(self.s_natural)
        self._clean = clean

        self.long = {p: d for p, d in durations.items() if d > self.LONG}
        self.p_whole = self.p_ends = self.p_custom = None
        if self.long:
            lay.addSpacing(6)
            lay.addWidget(caption("Which parts"))
            longest = max(self.long.values())
            note = QLabel(f"{len(self.long)} recording(s) are long (up to {processing.fmt_clock(longest)}). "
                          "Importing only the parts you need is faster to transcribe and easier to review.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            lay.addWidget(note)
            self.p_ends = QRadioButton("The beginning and the end")
            self.p_ends.setChecked(True)
            row = QHBoxLayout()
            row.addSpacing(26)
            self.minutes = QDoubleSpinBox()
            self.minutes.setRange(0.5, 30)
            self.minutes.setSingleStep(0.5)
            self.minutes.setValue(2.5)
            self.minutes.setSuffix(" min from each end")
            self.total = QLabel("")
            self.total.setObjectName("Muted")
            row.addWidget(self.minutes)
            row.addWidget(self.total, 1)
            self.p_custom = QRadioButton("Custom time ranges")
            crow = QHBoxLayout()
            crow.addSpacing(26)
            self.custom = QLineEdit()
            self.custom.setPlaceholderText("e.g.  0:30-3:00, 26:15-29:40, 12:00-end")
            crow.addWidget(self.custom)
            self.p_whole = QRadioButton("The whole recording")
            lay.addWidget(self.p_ends)
            lay.addLayout(row)
            lay.addWidget(self.p_custom)
            lay.addLayout(crow)
            lay.addWidget(self.p_whole)
            self.minutes.valueChanged.connect(self._update_total)
            self.custom.textEdited.connect(lambda _: self.p_custom.setChecked(True))
            self.minutes.valueChanged.connect(lambda _: self.p_ends.setChecked(True))
            self._update_total()

        bb = QDialogButtonBox()
        go = bb.addButton("Import", QDialogButtonBox.AcceptRole)
        go.setObjectName("Primary")
        bb.addButton(QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addSpacing(8)
        lay.addWidget(bb)

    def _update_total(self) -> None:
        self.total.setText(f"= {processing.fmt_clock(self.minutes.value() * 120)} of audio per recording")

    def _accept(self) -> None:
        try:
            for p, d in self.durations.items():
                self.ranges_for(p, d)
        except ValueError as e:
            QMessageBox.warning(self, "Import", str(e))
            return
        self.accept()

    def clean_options(self) -> CleanOptions:
        if self.s_natural.isChecked():
            return CleanOptions.natural()
        c = self._clean
        if not (c.highpass or c.denoise):            # coming from "natural": restore the clean-up defaults
            return CleanOptions(trim_silence=c.trim_silence)
        return c

    def ranges_for(self, path: str, duration: float):
        """None = whole file, else [(start, end), ...] clipped to the file."""
        if path not in self.long or self.p_whole is None or self.p_whole.isChecked():
            return None
        if self.p_ends.isChecked():
            return processing.head_tail_ranges(duration, self.minutes.value())
        ranges = [(a, min(b, duration)) for a, b in processing.parse_ranges(self.custom.text())]
        bad = [processing.fmt_range(a, b) for a, b in ranges if b - a < 1 or a >= duration]
        if bad:
            raise ValueError(f"{Path(path).name} is only {processing.fmt_clock(duration)} long — "
                             f"check {', '.join(bad)}.")
        return ranges
