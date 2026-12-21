# SPDX-License-Identifier: MIT
"""Exercise the model/view queue and its queued connection in a real window."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication

from .qt_demo import EventBridge
from .qt_queue import QueueView


class _Probe(QEvent):
    kind = QEvent.Type(QEvent.registerEventType())

    def __init__(self, callback):
        super().__init__(self.kind)
        self.callback = callback


class _View(QueueView):
    painted = False

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.queue.rows:
            self.painted = True

    def event(self, event):
        if event.type() == _Probe.kind:
            event.callback()
            return True
        return super().event(event)


class QtBench:
    def __init__(self):
        self.app = QApplication([])
        self.view = _View()
        self.bridge = EventBridge(self.view)
        # Moving a native window outside the desktop alone can suppress
        # paint events entirely. Ask Qt to draw to its backing store.
        self.view.setAttribute(Qt.WA_DontShowOnScreen)
        self.view.setAttribute(Qt.WA_ShowWithoutActivating)
        self.view.setWindowFlag(Qt.FramelessWindowHint)
        self.view.resize(1000, 650)
        self.view.move(30000, 30000)
        self.view.show()
        self.pump()

    def pump(self):
        self.app.processEvents()
        # Queued signals and model changes can themselves schedule a repaint.
        self.app.processEvents()

    def send_probe(self, callback):
        self.app.postEvent(self.view, _Probe(callback))

    def begin_import(self, groups, previews):
        for title, paths in groups.items():
            self.view.add_group(title, paths, previews)

    def import_tick(self):
        return True

    def loaded(self):
        return len(self.view.queue.rows)

    def first_visible(self):
        model = self.view.queue
        first = model.index(0, 0, model.index(0, 0))
        return self.view.painted and self.view.visualRect(first).isValid()

    def start(self):
        self.view.start()

    def replay(self, events):
        self.bridge.post(self.bridge.generation, events)

    def batches(self):
        if not all(row.preview is not None for row in self.view.queue.rows.values()):
            raise AssertionError("Missing Qt thumbnails")
        return self.view.batches

    def close(self):
        self.view.close()
        self.app.quit()
