"""Waveform view with clip regions, a playhead, and drag-to-select."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from readby.ui.theme import C


class Waveform(QWidget):
    clipClicked = Signal(str)                 # clip id
    rangeSelected = Signal(float, float)      # seconds
    seekRequested = Signal(float)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setMouseTracking(True)
        self.peaks = np.zeros(0)
        self.duration = 0.0
        self.regions: list[tuple[str, float, float, bool]] = []   # (id, start, end, keep)
        self.selected: str | None = None
        self.playhead: float | None = None
        self._drag_from: float | None = None
        self._drag_to: float | None = None
        self.message = "Import a recording to see its waveform"

    # -- data ------------------------------------------------------------------
    def set_audio(self, peaks: np.ndarray, duration: float) -> None:
        self.peaks, self.duration = peaks, duration
        self.update()

    def set_regions(self, regions) -> None:
        self.regions = list(regions)
        self.update()

    def clear(self, message: str = "") -> None:
        self.peaks, self.duration, self.regions, self.playhead = np.zeros(0), 0.0, [], None
        self.message = message or self.message
        self.update()

    # -- geometry --------------------------------------------------------------
    def _x(self, t: float) -> float:
        return 0 if self.duration <= 0 else t / self.duration * self.width()

    def _t(self, x: float) -> float:
        return max(0.0, min(self.duration, x / max(1, self.width()) * self.duration))

    # -- painting --------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        p.fillRect(r, QColor(C["bg"]))
        if self.peaks.size == 0:
            p.setPen(QColor(C["faint"]))
            p.drawText(r, Qt.AlignCenter, self.message)
            return
        h, mid = r.height(), r.height() / 2

        for cid, s, e, keep in self.regions:
            rect = QRectF(self._x(s), 0, max(2.0, self._x(e) - self._x(s)), h)
            col = QColor(C["accent"] if keep else C["faint"])
            col.setAlpha(70 if cid == self.selected else 28)
            p.fillRect(rect, col)
            if cid == self.selected:
                p.setPen(QPen(QColor(C["accent"]), 1.5))
                p.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))

        # Mirror-image waveform.
        n = self.peaks.size
        w = r.width()
        xs = np.linspace(0, w, n)
        top = QPainterPath(QPointF(0, mid))
        for x, v in zip(xs, self.peaks):
            top.lineTo(QPointF(float(x), mid - float(v) * (mid - 6)))
        for x, v in zip(xs[::-1], self.peaks[::-1]):
            top.lineTo(QPointF(float(x), mid + float(v) * (mid - 6)))
        top.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["muted"]))
        p.drawPath(top)

        if self._drag_from is not None and self._drag_to is not None:
            a, b = sorted((self._drag_from, self._drag_to))
            col = QColor(C["text"])
            col.setAlpha(40)
            p.fillRect(QRectF(self._x(a), 0, self._x(b) - self._x(a), h), col)

        if self.playhead is not None:
            x = self._x(self.playhead)
            p.setPen(QPen(QColor(C["accent_hi"]), 2))
            p.drawLine(QPointF(x, 0), QPointF(x, h))

    # -- interaction -----------------------------------------------------------
    def mousePressEvent(self, ev):
        if self.duration <= 0:
            return
        self._drag_from = self._drag_to = self._t(ev.position().x())

    def mouseMoveEvent(self, ev):
        if self._drag_from is not None and ev.buttons() & Qt.LeftButton:
            self._drag_to = self._t(ev.position().x())
            self.update()

    def mouseReleaseEvent(self, ev):
        if self._drag_from is None:
            return
        a, b = sorted((self._drag_from, self._drag_to or self._drag_from))
        self._drag_from = self._drag_to = None
        if b - a > 0.3:
            self.rangeSelected.emit(a, b)
        else:
            hit = next((cid for cid, s, e, _ in self.regions if s <= a <= e), None)
            if hit:
                self.selected = hit
                self.clipClicked.emit(hit)
            else:
                self.seekRequested.emit(a)
        self.update()
