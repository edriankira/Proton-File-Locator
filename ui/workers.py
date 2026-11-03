"""Background execution so the GUI never blocks on filesystem work."""

from __future__ import annotations

import threading
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Signal

from utils.logger import get_logger

log = get_logger("ui.workers")


class WorkerSignals(QObject):
    result = Signal(object)
    error = Signal(str)
    progress = Signal(str)
    finished = Signal()


class Worker(QRunnable):
    """Runs ``fn(*args, **kwargs)`` on the thread pool.

    If ``fn`` accepts ``progress`` or ``cancel_event`` keyword arguments, pass
    ``with_progress=True`` / ``cancellable=True`` to have them injected.
    """

    def __init__(self, fn: Callable[..., Any], *args, with_progress: bool = False,
                 cancellable: bool = False, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = WorkerSignals()
        self.cancel_event = threading.Event()
        if with_progress:
            self.kwargs["progress"] = self.signals.progress.emit
        if cancellable:
            self.kwargs["cancel_event"] = self.cancel_event

    def run(self) -> None:
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as exc:  # report every failure to the UI
            log.error("Background task failed:\n%s", traceback.format_exc())
            self._emit(self.signals.error, f"{type(exc).__name__}: {exc}")
        else:
            self._emit(self.signals.result, result)
        finally:
            self._emit(self.signals.finished)

    @staticmethod
    def _emit(signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:
            pass  # receiver already destroyed (application shutting down)
