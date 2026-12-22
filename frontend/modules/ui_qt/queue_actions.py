# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Keyboard and context commands for the upload queue."""

from functools import partial
from os.path import basename, getmtime
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QMetaMethod, QObject, Qt, QUrl, Slot
from PySide6.QtGui import QContextMenuEvent, QDesktopServices, QShortcut
from PySide6.QtWidgets import QApplication, QMenu

from modules.config import natural_sort_key

from .tasks import Task

_MOVES = (
    ("top", "Move to top", "Ctrl+Home"),
    ("up", "Move up", "Ctrl+Up"),
    ("down", "Move down", "Ctrl+Down"),
    ("bottom", "Move to bottom", "Ctrl+End"),
)


def _move(items, selected, direction):
    """Move each selected run one place, or collect selected rows at an edge."""
    if direction in {"top", "bottom"}:
        return sorted(items, key=selected.__contains__, reverse=direction == "top")
    result = items.copy()
    down = direction == "down"
    if down:
        result.reverse()
    for i in range(1, len(result)):
        if result[i] in selected and result[i - 1] not in selected:
            result[i - 1], result[i] = result[i], result[i - 1]
    if down:
        result.reverse()
    return result


def _name(path):
    return natural_sort_key(basename(path))


def _modified(task, snapshot):
    """Stat files off the UI thread. Match Tk's oldest-first and name tie-break."""
    orders = {}
    for group, files in snapshot.items():
        times = {}
        for path in files:
            if task.cancelled.is_set():
                return {}
            try:
                times[path] = getmtime(path)
            except OSError:
                times[path] = 0
        orders[group] = sorted(files, key=lambda path: (times[path], _name(path)))
    return orders


class QueueActions(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.model = view.queue
        self.sort_task = None
        view.queue_changed.connect(self.cancel_sort)
        for direction, _, shortcut in _MOVES:
            QShortcut(shortcut, view, partial(self.move, direction), context=Qt.WidgetShortcut)
        QShortcut("C", view, self.toggle_covers, context=Qt.WidgetShortcut)
        QShortcut("F2", view, self.rename, context=Qt.WidgetShortcut)
        QShortcut("Backspace", view, self.remove, context=Qt.WidgetShortcut)

    def _groups(self, paths):
        # Shift-selection spanning two batches also selects intervening headers.
        # When image rows are selected, only those images count for image actions.
        if paths:
            return [self.model.groups[n] for n in sorted({self.model.rows[p].group for p in paths})]
        return self.view.selected_groups()

    def move(self, direction):
        if self.model.busy:
            return
        paths = self.view.selected_paths()
        groups = self._groups(paths)
        if not groups or not all(group.pending for group in groups):
            return
        if paths:
            selected = set(paths)
            moved = self.model.reorder_files(
                {g: _move(g.files, selected, direction) for g in groups}
            )
        else:
            moved = self.model.reorder_groups(_move(self.model.groups, set(groups), direction))
        if moved:
            self.view.scrollTo(self.view.currentIndex())

    def _covers(self, paths):
        return all(p in self.model.groups[self.model.rows[p].group].cover_files for p in paths)

    def toggle_covers(self):
        paths = self.view.selected_paths()
        if paths and not self.model.busy:
            self.view.set_covers(not self._covers(paths))

    def rename(self):
        groups = self.view.affected_groups()
        if self.model.busy or len(groups) != 1 or not groups[0].pending:
            return
        index = self.model.index(self.model.positions[id(groups[0])], 0)
        # Keep the original selection. A subsequent Delete must not remove
        # the entire batch when the user started from an image.
        self.view.scrollTo(index)
        self.view.edit(index)

    def remove(self):
        if not self.model.busy and self.view.selectionModel().hasSelection():
            self.view.remove_requested.emit()

    @Slot()
    def cancel_sort(self):
        if self.sort_task:
            self.sort_task.cancel()
            self.sort_task = None

    def sort(self, mode):
        self.cancel_sort()
        groups = self._groups(self.view.selected_paths())
        if self.model.busy or not groups or not all(group.pending for group in groups):
            return
        if mode == "modified":
            self.sort_task = Task()
            self.sort_task.finished.connect(self._sorted)
            self.sort_task.failed.connect(self._sort_failed)
            self.view.activity.emit("Reading file modification dates…")
            self.sort_task.start(partial(_modified, snapshot={g: g.files.copy() for g in groups}))
        elif mode == "name":
            self._sorted({g: sorted(g.files, key=_name) for g in groups})
        else:
            self._sorted({g: list(reversed(g.files)) for g in groups})

    @Slot(object)
    def _sorted(self, orders):
        self.sort_task = None
        if self.model.reorder_files(orders):
            self.view.activity.emit("Updated image order.")
        else:
            self.view.activity.emit("Image order unchanged.")

    @Slot(object)
    def _sort_failed(self, error):
        self.sort_task = None
        self.view.activity.emit("Could not sort the selected batches.")

    def _retry(self, paths):
        if not self.model.busy:
            self.view.retry_requested.emit(paths)

    def _copy_errors(self, errors):
        text = (
            errors[0][1]
            if len(errors) == 1
            else "\n".join(f"{basename(path)}: {reason}" for path, reason in errors)
        )
        QApplication.clipboard().setText(text)
        self.view.activity.emit("Copied upload error details.")

    def _open_folder(self, path):
        folder = Path(path).absolute().parent
        if not folder.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.view.activity.emit("Could not open the containing folder.")

    def show_menu(self, event):
        view = self.view
        keyboard = event.reason() == QContextMenuEvent.Keyboard
        index = view.currentIndex() if keyboard else view.indexAt(event.pos())
        if not index.isValid():
            return
        if not view.selectionModel().isSelected(index):
            view.selectionModel().setCurrentIndex(
                index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
            )
        pos = (
            view.viewport().mapToGlobal(view.visualRect(index).center())
            if keyboard
            else event.globalPos()
        )
        menu = self.menu()
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(pos)
        event.accept()

    def _connected(self, signal):
        # The standalone benchmark has no batch editor or upload controller.
        return self.view.isSignalConnected(QMetaMethod.fromSignal(signal))

    def menu(self):
        menu = QMenu(self.view)
        paths = self.view.selected_paths()
        groups = self._groups(paths)
        editable = not self.model.busy and bool(groups)
        pending = editable and all(g.pending for g in groups)

        if self._connected(self.view.options_requested):
            menu.addAction("Batch options…", self.view.options_requested.emit).setEnabled(editable)
        menu.addAction("Rename batch\tF2", self.rename).setEnabled(
            pending and len(self.view.affected_groups()) == 1
        )
        menu.addSeparator()
        for direction, label, keys in _MOVES:
            menu.addAction(f"{label}\t{keys}", partial(self.move, direction)).setEnabled(pending)
        menu.addSeparator()
        for mode, label in (
            ("name", "Sort batch by name"),
            ("modified", "Sort batch by modified date"),
            ("reverse", "Reverse batch order"),
        ):
            menu.addAction(label, partial(self.sort, mode)).setEnabled(pending)
        menu.addSeparator()
        if paths:
            label = "Unmark cover" if self._covers(paths) else "Mark cover"
            menu.addAction(f"{label}\tC", self.toggle_covers).setEnabled(editable)
            if len(paths) == 1:
                menu.addAction("Open containing folder", partial(self._open_folder, paths[0]))
        unsuccessful = []
        errors = []
        for path in paths or [p for g in groups for p in g.files]:
            item = self.model.groups[self.model.rows[path].group].batch[path]
            if item.unsuccessful:
                unsuccessful.append(path)
            if item.error:
                errors.append((path, item.error))
        if unsuccessful and self._connected(self.view.retry_requested):
            label = "Retry image" if len(unsuccessful) == 1 else f"Retry {len(unsuccessful)} images"
            menu.addAction(label, partial(self._retry, unsuccessful)).setEnabled(editable)
        if errors:
            label = "Copy error" if len(errors) == 1 else "Copy errors"
            menu.addAction(label, partial(self._copy_errors, errors))
        if self._connected(self.view.remove_requested):
            if paths:
                label = "Remove image" if len(paths) == 1 else f"Remove {len(paths)} images"
            else:
                label = "Remove batch" if len(groups) == 1 else f"Remove {len(groups)} batches"
            menu.addAction(f"{label}\tDelete", self.remove).setEnabled(editable)
        return menu
