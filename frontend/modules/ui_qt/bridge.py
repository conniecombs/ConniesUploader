# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Adapt UploadManager's two queue writers to one ordered Qt event stream."""

from collections import deque
from threading import Lock

from PySide6.QtCore import QObject, Qt, Signal, Slot


class _Results:
    def __init__(self, inbox, generation):
        self.inbox = inbox
        self.generation = generation

    def put(self, item, timeout=None):
        path, viewer, thumb = item
        self.inbox.put(("result", path, (viewer, thumb), self.generation))


class UploadInbox(QObject):
    """One wake-up per burst. Workers never access widgets or drive progress."""

    _wake = Signal()
    events = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.generation = 0
        self._lock = Lock()
        self._pending = deque()
        self._closed = False
        self._wake.connect(self._drain, Qt.QueuedConnection)

    def next_generation(self):
        with self._lock:
            self.generation += 1
            self._pending.clear()
            return _Results(self, self.generation)

    def put(self, item, timeout=None):
        # Explicitly queued even when a synchronous test manager writes from the GUI.
        with self._lock:
            if self._closed or len(item) != 4 or item[3] != self.generation:
                return
            wake = not self._pending
            self._pending.append(item[:3])
            if wake:
                self._wake.emit()

    @Slot()
    def _drain(self):
        with self._lock:
            items = [self._pending.popleft() for _ in range(min(len(self._pending), 512))]
            if self._pending:
                self._wake.emit()
        if items:
            self.events.emit(items)

    def retire(self, *, close=False):
        """Discard stale rows but retain cleanup obligations already delivered."""
        with self._lock:
            self._closed = close
            self.generation += 1
            galleries = [value for kind, _, value in self._pending if kind == "register_pix_gal"]
            self._pending.clear()
            return galleries
