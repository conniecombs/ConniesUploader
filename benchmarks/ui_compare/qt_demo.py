# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Interactive offline prototype. Run python -m benchmarks.ui_compare.qt_demo."""

import os
import sys
from pathlib import Path
from threading import Event

from PySide6.QtCore import QBuffer, QIODevice, QObject, QSize, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QImageReader, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from benchmarks.ui_compare.qt_queue import QueueView

IMAGE_TYPES = (".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".png")
IMPORT_LIMIT = 1000


class EventBridge(QObject):
    """Apply a worker's ordered event bursts on the view's thread."""

    _events = Signal(int, object)
    applied = Signal()

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.generation = 0
        self._events.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    def invalidate(self):
        self.generation += 1

    def post(self, generation, events):
        self._events.emit(generation, list(events))

    @Slot(int, object)
    def _deliver(self, generation, events):
        if generation == self.generation:
            self.view.apply_events(events)
            self.applied.emit()


def _replay(paths, bridge, generation, cancelled):
    for offset in range(0, len(paths), 20):
        chunk = paths[offset : offset + 20]
        bridge.post(generation, [("status", path, "Simulating") for path in chunk])
        for step in range(1, 6):
            if cancelled.wait(0.06):
                return
            bridge.post(generation, [("prog", path, step / 5) for path in chunk])
        bridge.post(generation, [("status", path, "Uploaded") for path in chunk])
        if cancelled.wait(0.06):
            return
        events = []
        for index, path in enumerate(chunk, offset + 1):
            events.extend(
                [
                    ("result", path, (f"https://example.invalid/demo/{index}", "")),
                    ("status", path, "Done"),
                ]
            )
        bridge.post(generation, events)


def _files(inputs, cancelled):
    for path in inputs:
        if path.is_dir():
            for root, folders, names in os.walk(path):
                if cancelled.is_set():
                    return
                folders.sort()
                for name in sorted(names):
                    yield Path(root, name)
        else:
            yield path


def _scan(inputs, known, cancelled):
    """Decode only local previews in the worker. Keep QPixmap on the GUI thread."""
    groups = {}
    added = 0
    for path in _files(inputs, cancelled):
        if cancelled.is_set():
            break
        if path in known or path.suffix.lower() not in IMAGE_TYPES or not path.is_file():
            continue
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        reader.setScaledSize(
            reader.size().scaled(QSize(40, 40), Qt.AspectRatioMode.KeepAspectRatio)
        )
        image = reader.read()
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if image.isNull() or not image.save(buffer, "PNG"):
            continue
        known.add(path)
        groups.setdefault(path.parent, {})[str(path)] = bytes(buffer.data())
        added += 1
        if added >= IMPORT_LIMIT:
            break
    return groups


class DemoWindow(QMainWindow):
    _scanned = Signal(int, object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("ConniesUploader · Offline queue prototype")
        self.resize(960, 600)
        panel = QWidget()
        self.setCentralWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(12)
        imports = QHBoxLayout()
        layout.addLayout(imports)
        message = QLabel(
            "<b>Offline simulation</b><br>Drop images or folders here. No files are uploaded."
        )
        message.setWordWrap(True)
        imports.addWidget(message, 1)
        self.view = QueueView()
        layout.addWidget(self.view)
        actions = QHBoxLayout()
        layout.addLayout(actions)

        def button(row, text, shortcut, callback):
            control = QPushButton(text)
            control.setShortcut(shortcut)
            control.setToolTip(
                f"{text} ({control.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})"
            )
            control.clicked.connect(callback)
            row.addWidget(control)
            return control

        self.files = button(
            imports, "Add files…", QKeySequence.StandardKey.Open, self._choose_files
        )
        self.folder = button(imports, "Add folder…", "Ctrl+Shift+O", self._choose_folder)
        self.copy = button(actions, "Copy paths", QKeySequence.StandardKey.Copy, self._copy_paths)
        self.reset = button(actions, "Clear list", "Ctrl+Delete", self.clear)
        actions.addStretch()
        self.again = button(actions, "Retry", "Ctrl+R", self.retry)
        self.cancel = button(actions, "Stop", "Esc", self.stop)
        self.simulate = button(actions, "Simulate upload", "Ctrl+Return", self.start)

        self.bridge = EventBridge(self.view)
        self.bridge.applied.connect(self._refresh)
        self._scanned.connect(self._receive, Qt.ConnectionType.QueuedConnection)
        self.view.files_dropped.connect(self.import_paths)
        self.view.selectionModel().selectionChanged.connect(self._selection)
        self._selection()
        self._worker = None
        self._importing = False
        self.count = QLabel()
        self.statusBar().addPermanentWidget(self.count)
        self._setup_tray()
        self._refresh()
        self.view.setFocus()

    def _setup_tray(self):
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogListView)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(self.windowTitle())
        menu = QMenu(self)
        menu.addAction("Restore", self._restore)
        menu.addAction("Quit", self._quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._restore)
        self.to_tray = QCheckBox("Close to tray")
        self.to_tray.setEnabled(self.tray.isSystemTrayAvailable() and not icon.isNull())
        self.to_tray.toggled.connect(self.tray.setVisible)
        self.statusBar().addPermanentWidget(self.to_tray)

    def _restore(self, reason=QSystemTrayIcon.ActivationReason.Trigger):
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def _quit(self):
        self.to_tray.setChecked(False)
        self.close()
        # Closing an already hidden window does not trigger lastWindowClosed.
        QApplication.quit()

    def closeEvent(self, event):
        if self.to_tray.isChecked() and self.tray.isSystemTrayAvailable():
            self.hide()
            event.ignore()
            return
        self._invalidate()
        self.tray.hide()
        super().closeEvent(event)

    def _selection(self):
        self.copy.setEnabled(bool(self.view.selected_paths()))

    def _copy_paths(self):
        paths = self.view.selected_paths()
        if paths:
            QApplication.clipboard().setText("\n".join(paths))
            self.statusBar().showMessage(f"Copied {len(paths)} paths", 3000)

    def _choose_files(self):
        patterns = " ".join("*" + ext for ext in IMAGE_TYPES)
        paths, _ = QFileDialog.getOpenFileNames(self, "Add images", "", f"Images ({patterns})")
        self.import_paths(paths)

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Add folder")
        if folder:
            self.import_paths([folder])

    def import_paths(self, paths):
        if not paths or self._worker:
            return
        inputs = [Path(os.path.abspath(path)) for path in paths]
        known = set(map(Path, self.view.paths()))
        self._importing = True
        self._worker = cancel = Event()
        generation = self.bridge.generation
        self._refresh()
        self.statusBar().showMessage("Reading local previews…")

        def work():
            try:
                groups = _scan(inputs, known, cancel)
            except (OSError, ValueError, RuntimeError):
                groups = None
            if not cancel.is_set():
                self._scanned.emit(generation, groups)

        QThreadPool.globalInstance().start(work)

    @Slot(int, object)
    def _receive(self, generation, groups):
        if generation != self.bridge.generation:
            return
        for folder, previews in (groups or {}).items():
            self.view.add_group(folder.name or str(folder), list(previews), previews)
        self._importing = False
        self._worker = None
        self._refresh()
        if groups is None:
            note = "Could not read previews. Try importing a different file."
        else:
            added = sum(map(len, groups.values()))
            note = f"Added {added} new images (limit {IMPORT_LIMIT:,} per import)"
        self.statusBar().showMessage(note, 5000)

    def _refresh(self):
        progress = [batch.progress for batch in self.view.batches]
        total = sum(p.total for p in progress)
        finished = sum(p.finished for p in progress)
        failed = sum(p.unsuccessful for p in progress)
        if self._worker and not self._importing and finished == total:
            self._worker = None
        busy = self._worker is not None
        self.files.setEnabled(not busy)
        self.folder.setEnabled(not busy)
        self.simulate.setEnabled(not busy and finished < total)
        self.cancel.setEnabled(busy)
        self.again.setEnabled(not busy and bool(failed))
        self.reset.setEnabled(busy or bool(total))
        self.count.setText(f"{finished} / {total} finished   ·   {failed} unsuccessful")

    def start(self):
        self._run(self.view.start)

    def retry(self):
        self._run(self.view.retry)

    def _run(self, queue):
        if self._worker:
            return
        paths = queue()
        if not paths:
            return
        self.statusBar().clearMessage()
        self._worker = cancel = Event()
        bridge = self.bridge
        bridge.invalidate()
        generation = bridge.generation
        self._refresh()
        QThreadPool.globalInstance().start(lambda: _replay(paths, bridge, generation, cancel))

    def _invalidate(self):
        self.bridge.invalidate()
        if self._worker:
            self._worker.set()
            self._worker = None
        self._importing = False
        self.statusBar().clearMessage()

    def stop(self):
        self._invalidate()
        self.view.stop()
        self._refresh()

    def clear(self):
        self._invalidate()
        self.view.clear_queue()
        self._selection()
        self._refresh()


def main():
    app = QApplication(sys.argv)
    window = DemoWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
