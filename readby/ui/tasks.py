"""Run slow work (FFmpeg, model inference) off the UI thread.

    run_task(fn, *args, on_done=..., on_error=..., label="Building profile")

``fn`` may accept a ``progress`` keyword (callable(fraction, message)); if it
does, its updates are forwarded to the main window's status bar.
"""

from __future__ import annotations

import inspect
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class TaskSignals(QObject):
    done = Signal(object)
    error = Signal(str)
    progress = Signal(float, str)


class Task(QRunnable):
    def __init__(self, fn: Callable, *args, **kwargs) -> None:
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.setAutoDelete(False)          # Python owns the lifetime (TaskHub._live)
        self.signals = TaskSignals()
        self.cancelled = False
        try:
            if "progress" in inspect.signature(fn).parameters:
                self.kwargs.setdefault("progress", lambda f, m="": self.signals.progress.emit(float(f), str(m)))
        except (TypeError, ValueError):
            pass

    def run(self) -> None:
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as e:  # noqa: BLE001 - report everything to the UI
            traceback.print_exc()
            self.signals.error.emit(str(e) or e.__class__.__name__)
        else:
            self.signals.done.emit(result)


class TaskHub(QObject):
    """Tracks running tasks so the status bar can show what's happening."""
    started = Signal(str)
    progressed = Signal(float, str)
    finished = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.pool = QThreadPool.globalInstance()
        self._live: set[Task] = set()

    def run(self, fn: Callable, *args, on_done: Callable[[Any], None] | None = None,
            on_error: Callable[[str], None] | None = None, label: str = "Working", **kwargs) -> Task:
        t = Task(fn, *args, **kwargs)
        self._live.add(t)
        self.started.emit(label)

        def finish(_=None):
            self._live.discard(t)
            self.finished.emit(label)

        if on_done:
            t.signals.done.connect(on_done)
        if on_error:
            t.signals.error.connect(on_error)
        t.signals.done.connect(finish)
        t.signals.error.connect(finish)
        t.signals.progress.connect(self.progressed)
        self.pool.start(t)
        return t


hub: TaskHub | None = None


def tasks() -> TaskHub:
    global hub
    if hub is None:
        hub = TaskHub()
    return hub


def run_task(fn: Callable, *args, **kwargs) -> Task:
    return tasks().run(fn, *args, **kwargs)
