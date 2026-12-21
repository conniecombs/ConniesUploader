# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Qt queue experiment. UploadBatch owns file state, the view owns presentation."""

from dataclasses import dataclass, field
from os.path import basename
from uuid import uuid4

from PySide6.QtCore import QAbstractItemModel, QMimeData, QModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionProgressBar,
    QTreeView,
)

from modules.upload_queue import IN_FLIGHT, UploadBatch, terminal_state


@dataclass
class _Group:
    title: str
    paths: list[str]
    batch: UploadBatch = field(default_factory=UploadBatch)


@dataclass
class _Row:
    group: int
    position: int
    preview: QPixmap | None = None
    status: str = ""
    percent: int = 0


class _QueueModel(QAbstractItemModel):
    """Group indexes have ID zero. A file's ID is its parent row plus one."""

    headers = ("Image", "Progress", "Status")
    drag_type = "application/x-conniesuploader-queue"

    def __init__(self, parent):
        super().__init__(parent)
        self.groups: list[_Group] = []
        self.rows: dict[str, _Row] = {}
        self.drag_token = None
        self.dragged = []

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers)

    def rowCount(self, parent=QModelIndex()):
        if not parent.isValid():
            return len(self.groups)
        if parent.column() or parent.internalId():
            return 0
        return len(self.groups[parent.row()].paths)

    def index(self, row, column, parent=QModelIndex()):
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        return self.createIndex(row, column, parent.row() + 1)

    def parent(self, index):
        if index.isValid() and index.internalId():
            return self.createIndex(index.internalId() - 1, 0, 0)
        return QModelIndex()

    def headerData(self, section, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.headers[section]
        return None

    def path(self, index):
        return self.groups[index.internalId() - 1].paths[index.row()]

    def ordered_paths(self, indexes):
        selected = {self.path(i) for i in indexes if i.internalId()}
        return [path for group in self.groups for path in group.paths if path in selected]

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags
        if not index.internalId():
            return Qt.ItemIsEnabled | Qt.ItemIsDropEnabled
        flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if self.groups[index.internalId() - 1].batch[self.path(index)].state == "pending":
            flags |= Qt.ItemIsDragEnabled
        return flags

    def supportedDropActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [self.drag_type]

    def mimeData(self, indexes):
        # Keep paths inside the app. External drags cannot mutate the queue.
        self.drag_token = uuid4().bytes
        self.dragged = self.ordered_paths(indexes)
        mime = QMimeData()
        mime.setData(self.drag_type, self.drag_token)
        return mime

    def canDropMimeData(self, mime, action, row, column, parent):
        if (
            action != Qt.MoveAction
            or not parent.isValid()
            or parent.internalId()
            or not self.dragged
            or self.drag_token != bytes(mime.data(self.drag_type))
        ):
            return False
        if not -1 <= row <= len(self.groups[parent.row()].paths):
            return False
        affected = {self.rows[p].group for p in self.dragged} | {parent.row()}
        return all(
            self.groups[i].batch.pending_count == len(self.groups[i].paths) for i in affected
        )

    def dropMimeData(self, mime, action, row, column, parent):
        if not self.canDropMimeData(mime, action, row, column, parent):
            return False
        paths, self.dragged = self.dragged, []
        target = self.groups[parent.row()]
        moving = set(paths)
        if row == -1:
            row = len(target.paths)
        row -= sum(p in moving for p in target.paths[:row])

        # A multi-selection can span several parents. Keep current and selected
        # indexes attached to their file as we change both parent and row.
        self.layoutAboutToBeChanged.emit()
        old = [i for i in self.persistentIndexList() if i.internalId()]
        tracked = [(self.rows[self.path(i)], i.column()) for i in old]
        affected = {self.rows[p].group for p in paths} | {parent.row()}
        for number in affected:
            group = self.groups[number]
            group.paths = [p for p in group.paths if p not in moving]
        for path in paths:
            source = self.groups[self.rows[path].group]
            if source is not target:
                source.batch.remove(path)
                target.batch.add(path)
        target.paths[row:row] = paths
        for number in affected:
            group = self.groups[number]
            group.batch.reorder(group.paths)
            for position, path in enumerate(group.paths):
                self.rows[path].group = number
                self.rows[path].position = position
        self.changePersistentIndexList(
            old, [self.createIndex(r.position, c, r.group + 1) for r, c in tracked]
        )
        self.layoutChanged.emit()
        return True

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        column = index.column()
        if not index.internalId():
            group = self.groups[index.row()]
            progress = group.batch.progress
            if role == Qt.DisplayRole:
                if column == 0:
                    return f"{group.title} ({progress.finished}/{progress.total})"
                if column == 2 and progress.unsuccessful:
                    return f"{progress.unsuccessful} unsuccessful"
            if role == Qt.UserRole and column == 1:
                return round(100 * progress.finished / max(1, progress.total))
            return None

        path = self.path(index)
        row = self.rows[path]
        item = self.groups[row.group].batch[path]
        if role == Qt.DecorationRole and column == 0:
            return row.preview
        if role == Qt.ToolTipRole:
            return item.error or path
        if role == Qt.UserRole and column == 1:
            return 100 if item.finished else row.percent
        if role == Qt.DisplayRole:
            if column == 0:
                return basename(path)
            if column == 2:
                if item.state == "failed":
                    return f"Failed — {item.error}"
                if item.state == "success":
                    return "Uploaded"
                if item.state in IN_FLIGHT:
                    return row.status or "Queued"
                return "Cancelled" if item.state == "cancelled" else "Waiting"
        return None

    def add_group(self, title, paths, thumbnails):
        files = list(dict.fromkeys(p for p in paths if p not in self.rows))
        if not files:
            return
        number = len(self.groups)
        group = _Group(title, files)
        for pos, path in enumerate(files):
            group.batch.add(path)
            row = self.rows[path] = _Row(number, pos)
            if thumbnails.get(path):
                image = QPixmap()
                if image.loadFromData(thumbnails[path]):
                    row.preview = image
        self.beginInsertRows(QModelIndex(), number, number)
        self.groups.append(group)
        self.endInsertRows()

    def refresh(self, number):
        parent = self.index(number, 0)
        self.dataChanged.emit(parent, self.index(number, 2))
        count = self.rowCount(parent)
        if count:
            self.dataChanged.emit(self.index(0, 1, parent), self.index(count - 1, 2, parent))

    def start(self, retry):
        queued = []
        for i, group in enumerate(self.groups):
            batch = group.batch
            if retry:
                for path in group.paths:
                    if batch[path].unsuccessful:
                        batch.reset(path)
            paths = batch.pending()
            for path in paths:
                batch.queue(path)
                row = self.rows[path]
                row.status = ""
                row.percent = 0
            if paths:
                queued.extend(paths)
                self.refresh(i)
        return queued

    def apply_events(self, events):
        """Keep every transition in arrival order, coalescing only the repaints."""
        changed = set()
        for kind, path, value in events:
            row = self.rows.get(path)
            if row is None:
                continue
            batch = self.groups[row.group].batch
            if kind == "result":
                batch.record_result(path, *value)
            elif kind == "status" and terminal_state(value):
                batch.finish(path, value)
            elif batch[path].state in IN_FLIGHT:
                if kind == "prog":
                    row.percent = round(100 * max(0.0, min(1.0, value)))
                elif kind == "status":
                    row.status = "Processing" if value == "Uploaded" else value
            else:
                continue
            changed.add(row.group)
        for number in changed:
            self.refresh(number)


class _QueueDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(max(size.height(), 44))
        return size

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if index.column() == 1:
            bar = QStyleOptionProgressBar()
            bar.rect = option.rect.adjusted(6, 10, -6, -10)
            bar.minimum, bar.maximum = 0, 100
            bar.progress = index.data(Qt.UserRole)
            bar.text = f"{bar.progress}%"
            bar.textVisible = True
            bar.textAlignment = Qt.AlignCenter
            option.widget.style().drawControl(QStyle.CE_ProgressBar, bar, painter, option.widget)


class QueueView(QTreeView):
    files_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.queue = _QueueModel(self)
        self.setModel(self.queue)
        self.setItemDelegate(_QueueDelegate(self))
        self.setIconSize(QSize(40, 40))
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.setColumnWidth(1, 170)
        self.setColumnWidth(2, 220)

    def _external_drag(self, event, *, drop=False):
        if not event.mimeData().hasUrls():
            return False
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths and event.possibleActions() & Qt.CopyAction:
            # The original file must remain on disk after the import.
            event.setDropAction(Qt.CopyAction)
            event.accept()
            if drop:
                self.files_dropped.emit(paths)
        else:
            event.ignore()
        return True

    def dragEnterEvent(self, event):
        if not self._external_drag(event):
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if not self._external_drag(event):
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if not self._external_drag(event, drop=True):
            super().dropEvent(event)

    @property
    def batches(self) -> list[UploadBatch]:
        return [group.batch for group in self.queue.groups]

    def paths(self) -> list[str]:
        return [path for group in self.queue.groups for path in group.paths]

    def selected_paths(self) -> list[str]:
        return self.queue.ordered_paths(self.selectionModel().selectedRows())

    def add_group(self, title: str, paths: list[str], thumbnails: dict[str, bytes]):
        number = len(self.queue.groups)
        self.queue.add_group(title, paths, thumbnails)
        if len(self.queue.groups) > number:
            self.expand(self.queue.index(number, 0))

    def start(self) -> list[str]:
        return self.queue.start(retry=False)

    def retry(self) -> list[str]:
        return self.queue.start(retry=True)

    def apply_events(self, events: list[tuple[str, str, object]]):
        self.queue.apply_events(events)

    def stop(self):
        self.apply_events([("status", path, "Cancelled") for path in self.paths()])

    def clear_queue(self):
        self.queue.beginResetModel()
        self.queue.dragged.clear()
        self.queue.groups.clear()
        self.queue.rows.clear()
        self.queue.endResetModel()
