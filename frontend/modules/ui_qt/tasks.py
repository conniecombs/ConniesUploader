# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Run a single background operation and deliver its result on the GUI thread."""

from threading import Event

from PySide6.QtCore import QObject, QThreadPool, Qt, Signal, Slot


class Task(QObject):
    """Hold a reference until completion. Never access widgets inside the worker.

    Cancellation is cooperative. Even if a blocking operation is still in flight,
    cancel() on the GUI thread prevents further updates reaching the dialog.
    """

    finished = Signal(object)
    failed = Signal(object)
    progress = Signal(str)
    _outcome = Signal(bool, object)
    _message = Signal(str)

    def __init__(self):
        super().__init__()
        self.cancelled = Event()
        self._outcome.connect(self._deliver, Qt.QueuedConnection)
        self._message.connect(self._report, Qt.QueuedConnection)

    def start(self, operation):
        def run():
            if self.cancelled.is_set():
                return
            try:
                result = operation(self)
            except Exception as exc:
                self._outcome.emit(False, exc)
            else:
                self._outcome.emit(True, result)

        QThreadPool.globalInstance().start(run)

    def cancel(self):
        self.cancelled.set()

    def report(self, message):
        self._message.emit(message)

    @Slot(str)
    def _report(self, message):
        if not self.cancelled.is_set():
            self.progress.emit(message)

    @Slot(bool, object)
    def _deliver(self, success, value):
        if not self.cancelled.is_set():
            (self.finished if success else self.failed).emit(value)
