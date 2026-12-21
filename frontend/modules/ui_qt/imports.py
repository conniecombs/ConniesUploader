# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Scan in a worker and stream bounded groups of thumbnails to Qt."""

import os
from threading import Event

from PySide6.QtCore import QBuffer, QIODevice, QObject, QThreadPool, Qt, Signal
from PySide6.QtGui import QImageReader

from modules import config, queue_inputs


def preview(path):
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid():
        return None
    size.scale(*config.UI_THUMB_SIZE, Qt.KeepAspectRatio)
    reader.setScaledSize(size)
    image = reader.read()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    if not image.isNull() and image.save(buf, "PNG"):
        return bytes(buf.data())
    return None


class Importer(QObject):
    _rows = Signal(object, str, list)
    _previews = Signal(object, str, dict)
    _finished = Signal(object, list)
    changed = Signal()
    activity = Signal(str)

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.token = None
        self._rows.connect(self._add, Qt.QueuedConnection)
        self._previews.connect(self._apply, Qt.QueuedConnection)
        self._finished.connect(self._done, Qt.QueuedConnection)
        self.groups = {}

    @property
    def busy(self):
        return self.token is not None

    def start(self, paths, *, mode, separate, previews, covers):
        if self.busy or not paths:
            return
        self.covers = covers
        self.count = 0
        self.token = token = Event()
        known = set(self.view.paths())
        self.view.set_busy(True)
        self.changed.emit()

        def work():
            issues = []
            try:
                scan = queue_inputs.scan_import_inputs(paths, mode, cancelled=token)
                issues.extend(scan["rejected_details"])
                issues.extend(f"No images in {name}" for name in scan["empty_folders"])
                groups = scan["folder_batches"]
                if separate:
                    groups.extend((os.path.basename(p), [p]) for p in scan["misc_files"])
                elif scan["misc_files"]:
                    groups.append(("Miscellaneous", scan["misc_files"]))
                preview_groups = []
                for title, files in groups:
                    if token.is_set():
                        return
                    fresh = list(dict.fromkeys(p for p in files if p not in known))
                    if not fresh:
                        continue
                    known.update(fresh)
                    self._rows.emit(token, title, fresh)
                    if previews:
                        preview_groups.append(fresh)
                # A bad decoder or unreadable preview must never truncate the queue.
                for fresh in preview_groups:
                    for offset in range(0, len(fresh), 24):
                        images = {}
                        for path in fresh[offset : offset + 24]:
                            if token.is_set():
                                return
                            try:
                                if data := preview(path):
                                    images[path] = data
                            except (OSError, RuntimeError, ValueError):
                                issues.append(f"No preview for {os.path.basename(path)}.")
                        if images:
                            self._previews.emit(token, fresh[0], images)
            except Exception as exc:
                issues.append(f"Could not finish importing. {exc}")
            finally:
                self._finished.emit(token, issues)

        self.pool.start(work)

    def _add(self, token, title, paths):
        if token is self.token:
            self.groups[paths[0]] = self.view.add_group(title, paths, {}, self.covers)
            self.count += len(paths)

    def _apply(self, token, key, images):
        if token is self.token and (group := self.groups.get(key)):
            self.view.update_thumbnails(group, images)

    def _done(self, token, issues):
        if token is not self.token:
            return
        self.activity.emit(f"Added {self.count} new image(s).")
        if issues:
            self.activity.emit("\n".join(issues[:5]))
            if len(issues) > 5:
                self.activity.emit(f"{len(issues)-5} more import issues.")
        self.stop()

    def stop(self):
        if self.token:
            self.token.set()
            self.token = None
            self.groups.clear()
            self.view.set_busy(False)
            self.changed.emit()

    def close(self):
        self.stop()
        self.pool.waitForDone()
