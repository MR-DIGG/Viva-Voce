"""Playback controller shared by audio books and voice-read text books.

Audio books play the source file directly and track chapter boundaries.
Text books are spoken chunk by chunk: a background thread synthesizes a few
chunks ahead of the listener, and each finished chunk is played in turn, so
reading starts within a second or two and never waits on a whole chapter.
"""

from __future__ import annotations

import queue
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from readby.core.book import Book
from readby.core.tts import TTSEngine

LOOKAHEAD = 3


class SpeechWorker(QObject):
    ready = Signal(int, int, int, str)       # generation, chapter, chunk, wav path
    failed = Signal(int, str)

    def __init__(self) -> None:
        super().__init__()
        self.q: queue.Queue = queue.Queue()
        self.engine: TTSEngine | None = None
        self.generation = 0
        # Two speakers: an engine with separate stages (the expressive voice
        # writes one sentence while voicing the previous one) can overlap them.
        # Engines without that just take turns behind their own lock.
        self._threads = [threading.Thread(target=self._loop, daemon=True, name=f"speech{i}") for i in range(2)]
        for t in self._threads:
            t.start()

    def request(self, gen: int, ch: int, idx: int, text: str, brk: str = "sentence") -> None:
        self.q.put((gen, ch, idx, text, brk))

    def _loop(self) -> None:
        while True:
            gen, ch, idx, text, brk = self.q.get()
            if gen != self.generation or self.engine is None:
                continue                          # stale request (user jumped)
            try:
                path = self.engine.render(text, brk)       # trimmed + speaker's pause after
            except Exception as e:  # noqa: BLE001
                self.failed.emit(gen, str(e))
                continue
            self.ready.emit(gen, ch, idx, str(path))


class Reader(QObject):
    """Position model + transport for one open book."""

    chapterChanged = Signal(int)
    chunkChanged = Signal(int, int)          # chapter, chunk (text books)
    positionChanged = Signal(float, float)   # seconds into chapter, chapter length
    stateChanged = Signal(bool)              # playing?
    message = Signal(str)
    finished = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.positionChanged.connect(self._on_pos)
        self.player.mediaStatusChanged.connect(self._on_status)
        # Text books stop the player between chunks, so the UI follows the
        # listener's intent (want_playing) rather than the raw player state.
        self.player.playbackStateChanged.connect(
            lambda s: self.book and self.book.is_audio and self.stateChanged.emit(s == QMediaPlayer.PlayingState))
        self.player.errorOccurred.connect(lambda _e, msg: msg and self.message.emit(msg))

        self.worker = SpeechWorker()
        self.worker.ready.connect(self._on_chunk_ready)
        self.worker.failed.connect(self._on_chunk_failed)

        self.book: Book | None = None
        self.chapter = 0
        self.chunk = 0
        self.want_playing = False
        self._ready: dict[tuple[int, int], str] = {}
        self._requested: set[tuple[int, int]] = set()
        self._current_file: Path | None = None
        self.rate = 1.0

    # ------------------------------------------------------------------ setup
    def load(self, book: Book, chapter: int = 0, offset: float = 0.0) -> None:
        self.stop()
        self.book = book
        self.chapter = max(0, min(chapter, len(book.chapters) - 1))
        self._current_file = None
        self._reset_speech()
        if book.is_audio:
            self._seek_audio(self.chapter, offset)
        else:
            self.chunk = int(offset)
            self.chunkChanged.emit(self.chapter, self.chunk)
        self.chapterChanged.emit(self.chapter)

    def set_engine(self, engine: TTSEngine | None) -> None:
        was = self.want_playing
        self.player.stop()
        self.worker.engine = engine
        self._reset_speech()
        if was and self.book and not self.book.is_audio:
            self.play()

    def _reset_speech(self) -> None:
        self.worker.generation += 1
        self._ready.clear()
        self._requested.clear()

    # ------------------------------------------------------------------ transport
    def play(self) -> None:
        if not self.book:
            return
        self.want_playing = True
        if self.book.is_audio:
            self.player.play()
        else:
            if self.worker.engine is None:
                self.message.emit("Choose a voice to read this book.")
                self.want_playing = False
                return
            self.stateChanged.emit(True)
            if self.player.playbackState() == QMediaPlayer.PausedState:
                self.player.play()
            else:
                self._play_chunk()

    def pause(self) -> None:
        self.want_playing = False
        self.player.pause()
        if self.book and not self.book.is_audio:
            self.stateChanged.emit(False)

    def toggle(self) -> None:
        if self.want_playing:
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        self.want_playing = False
        self.player.stop()
        self.stateChanged.emit(False)

    def set_rate(self, r: float) -> None:
        self.rate = r
        self.player.setPlaybackRate(r)

    def set_volume(self, v: float) -> None:
        self.audio.setVolume(v)

    def goto_chapter(self, idx: int) -> None:
        if not self.book or not (0 <= idx < len(self.book.chapters)):
            return
        self.chapter = idx
        if self.book.is_audio:
            self._seek_audio(idx, 0.0)
        else:
            self.goto_chunk(0)
        self.chapterChanged.emit(idx)

    def next_chapter(self) -> None:
        self.goto_chapter(self.chapter + 1)

    def prev_chapter(self) -> None:
        if self.book and self.book.is_audio and self.chapter_pos() > 5:
            self._seek_audio(self.chapter, 0.0)
        else:
            self.goto_chapter(self.chapter - 1)

    def skip(self, seconds: float) -> None:
        if not self.book:
            return
        if self.book.is_audio:
            ch = self.book.chapters[self.chapter]
            target = self.chapter_pos() + seconds
            if target < 0 and self.chapter > 0:
                self.goto_chapter(self.chapter - 1)
            elif target > ch.duration:
                self.next_chapter()
            else:
                self._seek_audio(self.chapter, max(0.0, target))
        else:
            step = 1 if seconds > 0 else -1
            n = max(1, int(abs(seconds) / 12))      # ~12 s per chunk
            self.goto_chunk(self.chunk + step * n)

    def seek_fraction(self, f: float) -> None:
        if not self.book:
            return
        ch = self.book.chapters[self.chapter]
        if self.book.is_audio:
            self._seek_audio(self.chapter, f * ch.duration)
        else:
            self.goto_chunk(int(f * max(0, len(ch.chunks) - 1)))

    def goto_chunk(self, idx: int) -> None:
        if not self.book or self.book.is_audio:
            return
        n = len(self.book.chapters[self.chapter].chunks)
        if idx >= n:
            if self.chapter + 1 < len(self.book.chapters):
                self.chapter += 1
                self.chapterChanged.emit(self.chapter)
                idx = 0
            else:
                idx = n - 1
        if idx < 0:
            if self.chapter > 0:
                self.chapter -= 1
                self.chapterChanged.emit(self.chapter)
                idx = len(self.book.chapters[self.chapter].chunks) - 1
            else:
                idx = 0
        self.chunk = idx
        self.player.stop()
        self._reset_speech()
        self.chunkChanged.emit(self.chapter, idx)
        self._emit_text_pos()
        if self.want_playing:
            self._play_chunk()

    # ------------------------------------------------------------------ position
    def chapter_pos(self) -> float:
        if not self.book:
            return 0.0
        if self.book.is_audio:
            return self.player.position() / 1000 - self.book.chapters[self.chapter].start
        return float(self.chunk)

    def bookmark(self) -> dict:
        return {"chapter": self.chapter,
                "offset": self.chapter_pos() if self.book and self.book.is_audio else self.chunk}

    # ------------------------------------------------------------------ audio books
    def _seek_audio(self, idx: int, offset: float) -> None:
        ch = self.book.chapters[idx]
        if ch.file != self._current_file:
            self._current_file = ch.file
            self.player.setSource(QUrl.fromLocalFile(str(ch.file)))
            self.player.setPlaybackRate(self.rate)
        self.player.setPosition(int((ch.start + offset) * 1000))
        if self.want_playing:
            self.player.play()

    def _on_pos(self, ms: int) -> None:
        if not self.book or not self.book.is_audio:
            return
        t = ms / 1000
        ch = self.book.chapters[self.chapter]
        # Crossed into the next chapter of the same file?
        if t >= ch.end - 0.05 and self.chapter + 1 < len(self.book.chapters):
            nxt = self.book.chapters[self.chapter + 1]
            if nxt.file == ch.file:
                self.chapter += 1
                self.chapterChanged.emit(self.chapter)
                ch = nxt
        self.positionChanged.emit(max(0.0, t - ch.start), ch.duration)

    def _on_status(self, status) -> None:
        if status != QMediaPlayer.EndOfMedia or not self.book:
            return
        if self.book.is_audio:
            if self.chapter + 1 < len(self.book.chapters):
                self.goto_chapter(self.chapter + 1)
            else:
                self.want_playing = False
                self.finished.emit()
        elif self.want_playing:
            self._advance_chunk()

    # ------------------------------------------------------------------ text books
    def _emit_text_pos(self) -> None:
        n = len(self.book.chapters[self.chapter].chunks)
        self.positionChanged.emit(float(self.chunk), float(max(1, n - 1)))

    def _queue_ahead(self) -> None:
        chs = self.book.chapters
        c, i = self.chapter, self.chunk
        for _ in range(LOOKAHEAD + 1):
            if c >= len(chs):
                break
            if i >= len(chs[c].chunks):
                c, i = c + 1, 0
                continue
            key = (c, i)
            if key not in self._requested:
                self._requested.add(key)
                self.worker.request(self.worker.generation, c, i, chs[c].chunks[i], chs[c].breaks[i])
            i += 1

    def _play_chunk(self) -> None:
        self._queue_ahead()
        path = self._ready.get((self.chapter, self.chunk))
        if path:
            self.player.setSource(QUrl.fromLocalFile(path))
            self.player.setPlaybackRate(self.rate)
            self.player.play()
            self._emit_text_pos()
        else:
            self.message.emit("Preparing voice…")

    def _advance_chunk(self) -> None:
        chs = self.book.chapters
        self._ready.pop((self.chapter, self.chunk), None)
        if self.chunk + 1 < len(chs[self.chapter].chunks):
            self.chunk += 1
        elif self.chapter + 1 < len(chs):
            self.chapter += 1
            self.chunk = 0
            self.chapterChanged.emit(self.chapter)
        else:
            self.want_playing = False
            self.stateChanged.emit(False)
            self.finished.emit()
            return
        self.chunkChanged.emit(self.chapter, self.chunk)
        self._play_chunk()

    def _on_chunk_ready(self, gen: int, ch: int, idx: int, path: str) -> None:
        if gen != self.worker.generation:
            return
        self._ready[(ch, idx)] = path
        if self.want_playing and (ch, idx) == (self.chapter, self.chunk) \
                and self.player.playbackState() != QMediaPlayer.PlayingState:
            self.message.emit("")
            self._play_chunk()

    def _on_chunk_failed(self, gen: int, msg: str) -> None:
        if gen == self.worker.generation:
            self.want_playing = False
            self.message.emit(f"Voice error: {msg}")
            self.stateChanged.emit(False)
