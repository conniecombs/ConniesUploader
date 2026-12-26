# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Grouped Qt upload queue with painted thumbnails and progress bars."""

from collections import defaultdict
from dataclasses import dataclass, field
from os.path import basename
from uuid import uuid4

from PySide6.QtCore import (
    QAbstractItemModel,
    QMetaMethod,
    QMimeData,
    QModelIndex,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionProgressBar,
    QTreeView,
)

from modules.upload_queue import (
    IN_FLIGHT,
    UploadBatch,
    UploadItem,
    normalize_progress_value,
    terminal_state,
)

from .queue_actions import QueueActions


@dataclass(eq=False)
class QueueGroup:
    """Identity, file order and upload inputs shared with the upload manager."""

    title: str
    files: list[str]
    batch: UploadBatch = field(default_factory=UploadBatch)
    cover_files: set[str] = field(default_factory=set)
    cover_selection_manual: bool = False
    selected_template: str = ""
    selected_thread: str = ""
    loose_files: bool = False

    def cover_filepaths(self) -> list[str]:
        return [path for path in self.files if path in self.cover_files]

    def auto_select_covers(self, count: int):
        if not self.cover_selection_manual:
            self.cover_files = set(self.files[: max(0, count)])

    @property
    def pending(self):
        return self.batch.pending_count == len(self.files)


@dataclass
class _Row:
    group: int
    position: int
    preview: QPixmap | None = None
    status: str = ""
    percent: int = 0
    before_start: UploadItem | None = None


class _QueueModel(QAbstractItemModel):
    """A child's internal ID stays stable when a preceding group is removed."""

    headers = ("Cover · Image", "Progress", "Status")
    drag_type = "application/x-conniesuploader-queue"
    edited = Signal()

    # Qt asks for flags repeatedly while laying out an expanded tree. Reuse
    # the flag sets, but choose between them using the current queue state.
    _base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
    _batch = _base | Qt.ItemIsDragEnabled | Qt.ItemIsDropEnabled
    _title = _batch | Qt.ItemIsEditable
    _image = _base | Qt.ItemNeverHasChildren
    _cover = _image | Qt.ItemIsUserCheckable
    _pending_image = _image | Qt.ItemIsDragEnabled
    _pending_cover = _cover | Qt.ItemIsDragEnabled

    def __init__(self, parent):
        super().__init__(parent)
        self.groups: list[QueueGroup] = []
        self.positions: dict[int, int] = {}
        self.busy = False
        self.heading = parent.font()
        self.heading.setBold(True)
        self.rows: dict[str, _Row] = {}
        self.cancel_drag()

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers)

    def rowCount(self, parent=QModelIndex()):
        if not parent.isValid():
            return len(self.groups)
        if parent.column() or parent.internalId():
            return 0
        return len(self.groups[parent.row()].files)

    def index(self, row, column, parent=QModelIndex()):
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        parent_id = id(self.groups[parent.row()]) if parent.isValid() else 0
        return self.createIndex(row, column, parent_id)

    def parent(self, index):
        if index.isValid() and index.internalId():
            return self.createIndex(self.positions[index.internalId()], 0, 0)
        return QModelIndex()

    def headerData(self, section, orientation, role):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.headers[section]
        return None

    def path(self, index):
        return self.groups[self.positions[index.internalId()]].files[index.row()]

    def ordered_paths(self, indexes):
        # A single selection or header action need not scan a large queue.
        rows = {(self.positions[i.internalId()], i.row()) for i in indexes if i.internalId()}
        return [self.groups[group].files[row] for group, row in sorted(rows)]

    def flags(self, index):
        if not index.isValid():
            return Qt.NoItemFlags if self.busy else Qt.ItemIsDropEnabled
        batch_id = index.internalId()
        if not batch_id:
            if self.busy or not self.groups[index.row()].pending:
                return self._base
            return self._title if index.column() == 0 else self._batch
        if self.busy:
            return self._image
        group = self.groups[self.positions[batch_id]]
        if group.pending:
            return self._pending_cover if index.column() == 0 else self._pending_image
        if index.column() == 0 and group.batch[group.files[index.row()]].state not in IN_FLIGHT:
            return self._cover
        return self._image

    def supportedDropActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [self.drag_type]

    def cancel_drag(self):
        self.drag_token = None
        self.dragged = []
        self.dragged_groups = []

    def mimeData(self, indexes):
        # Keep paths inside the app. External drags cannot mutate the queue.
        self.cancel_drag()
        self.drag_token = uuid4().bytes
        self.dragged = self.ordered_paths(indexes)
        if not self.dragged:
            self.dragged_groups = [self.groups[n] for n in sorted({i.row() for i in indexes})]
        mime = QMimeData()
        mime.setData(self.drag_type, self.drag_token)
        return mime

    def canDropMimeData(self, mime, action, row, column, parent):
        if (
            self.busy
            or action != Qt.MoveAction
            or self.drag_token != bytes(mime.data(self.drag_type))
        ):
            return False
        if self.dragged_groups:
            if not all(group.pending for group in self.dragged_groups):
                return False
            if not parent.isValid():
                return -1 <= row <= len(self.groups)
            return (
                not parent.internalId()
                and row == -1
                and self.groups[parent.row()] not in self.dragged_groups
            )
        if not self.dragged or not parent.isValid() or parent.internalId():
            return False
        if not -1 <= row <= len(self.groups[parent.row()].files):
            return False
        affected = {self.rows[p].group for p in self.dragged} | {parent.row()}
        return all(self.groups[i].pending for i in affected)

    def dropMimeData(self, mime, action, row, column, parent):
        if not self.canDropMimeData(mime, action, row, column, parent):
            return False
        paths, groups = self.dragged, self.dragged_groups
        self.cancel_drag()
        if groups:
            moving = set(groups)
            if parent.isValid():
                # Dropping on a heading moves past it in the drag direction.
                row = parent.row() + int(self.positions[id(groups[0])] < parent.row())
            elif row == -1:
                row = len(self.groups)
            row -= sum(group in moving for group in self.groups[:row])
            order = [group for group in self.groups if group not in moving]
            order[row:row] = groups
            return self.reorder_groups(order)

        target = self.groups[parent.row()]
        moving = set(paths)
        if row == -1:
            row = len(target.files)
        row -= sum(p in moving for p in target.files[:row])

        affected = {self.rows[p].group for p in paths} | {parent.row()}
        orders = {
            self.groups[n]: [p for p in self.groups[n].files if p not in moving] for n in affected
        }
        orders[target][row:row] = paths
        return self.reorder_files(orders)

    def reorder_groups(self, order):
        if (
            self.busy
            or order == self.groups
            or len(order) != len(self.groups)
            or set(order) != set(self.groups)
        ):
            return False
        self.cancel_drag()
        self.layoutAboutToBeChanged.emit()
        old = [i for i in self.persistentIndexList() if not i.internalId()]
        tracked = [(self.groups[i.row()], i.column()) for i in old]
        self.groups[:] = order
        for number, group in enumerate(order):
            self.positions[id(group)] = number
            for path in group.files:
                self.rows[path].group = number
        # Children keep their parent identity. Only heading indexes change.
        self.changePersistentIndexList(
            old, [self.index(self.positions[id(group)], column) for group, column in tracked]
        )
        self.layoutChanged.emit()
        self.edited.emit()
        return True

    def reorder_files(self, orders):
        if self.busy or any(not g.pending or id(g) not in self.positions for g in orders):
            return False
        if all(group.files == files for group, files in orders.items()):
            return False
        # Reject stale or incomplete sorts before touching live rows.
        expected = {path for group in orders for path in group.files}
        if sum(map(len, orders.values())) != len(expected) or expected != {
            path for files in orders.values() for path in files
        }:
            return False
        self.cancel_drag()
        # A multi-selection can span several parents. Keep current and selected
        # indexes attached to their file as we change both parent and row.
        self.layoutAboutToBeChanged.emit()
        old = [i for i in self.persistentIndexList() if i.internalId()]
        tracked = [(self.rows[self.path(i)], i.column()) for i in old]
        affected = [self.positions[id(group)] for group in orders]
        for target, files in orders.items():
            target.files[:] = files
            for path in files:
                source = self.groups[self.rows[path].group]
                if source is not target:
                    if path in source.cover_files:
                        source.cover_files.remove(path)
                        target.cover_files.add(path)
                        target.cover_selection_manual = True
                    source.batch.remove(path)
                    target.batch.add(path)
        for number in affected:
            group = self.groups[number]
            group.batch.reorder(group.files)
            for position, path in enumerate(group.files):
                self.rows[path].group = number
                self.rows[path].position = position
        self.changePersistentIndexList(
            old, [self.createIndex(r.position, c, id(self.groups[r.group])) for r, c in tracked]
        )
        self.layoutChanged.emit()
        for number in sorted(affected, reverse=True):
            if not self.groups[number].files:
                self._remove_group(number)
        self.edited.emit()
        return True

    def setData(self, index, value, role=Qt.EditRole):
        if self.busy or not index.isValid() or index.column() != 0:
            return False
        if role == Qt.CheckStateRole and index.internalId():
            # QStyledItemDelegate passes the integer value on some Qt versions.
            if value not in (Qt.Checked, Qt.Unchecked, Qt.Checked.value, Qt.Unchecked.value):
                return False
            checked = value in (Qt.Checked, Qt.Checked.value)
            return bool(self.set_covers([self.path(index)], checked))
        if role != Qt.EditRole or index.internalId() or not isinstance(value, str):
            return False
        group = self.groups[index.row()]
        title = value.strip()
        if not group.pending or not title or title == group.title:
            return False
        # Change only the local title. Explicit remote gallery choices belong
        # to the same batch, and automatic galleries use this title at Start.
        group.title = title
        self.dataChanged.emit(index, self.index(index.row(), 2))
        self.edited.emit()
        return True

    def set_covers(self, paths, enabled):
        if self.busy:
            return 0
        changed = 0
        affected = defaultdict(list)
        for path in paths:
            number = self.rows[path].group
            group = self.groups[number]
            if group.batch[path].state in IN_FLIGHT:
                continue
            group.cover_selection_manual = True
            if (path in group.cover_files) == enabled:
                continue
            if enabled:
                group.cover_files.add(path)
            else:
                group.cover_files.discard(path)
            changed += 1
            affected[number].append(self.rows[path].position)
        for number, positions in affected.items():
            self.refresh(number, positions)
        if changed:
            self.edited.emit()
        return changed

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        column = index.column()
        if not index.internalId():
            group = self.groups[index.row()]
            if role == Qt.FontRole:
                return self.heading
            if role == Qt.EditRole and column == 0:
                return group.title
            progress = group.batch.progress
            if role == Qt.ToolTipRole or (role == Qt.DisplayRole and column == 2):
                details = []
                if progress.unsuccessful:
                    details.append(f"{progress.unsuccessful} unsuccessful")
                if group.selected_thread:
                    details.append(f"Post to {group.selected_thread}")
                if group.selected_template:
                    details.append(group.selected_template)
                if getattr(group, "gallery_name", ""):
                    details.append(
                        f"{group.gallery_name} ({getattr(group, 'gallery_service', '')})"
                    )
                if role == Qt.ToolTipRole:
                    return "\n".join([group.title, *details])
                return " · ".join(details) or None
            if role == Qt.DisplayRole:
                if column == 0:
                    return f"{group.title} ({progress.finished}/{progress.total})"
            if column == 1 and role in (Qt.UserRole, Qt.AccessibleTextRole):
                percent = round(100 * progress.finished / max(1, progress.total))
                return percent if role == Qt.UserRole else f"{percent}%"
            return None

        path = self.path(index)
        row = self.rows[path]
        item = self.groups[row.group].batch[path]
        if role == Qt.CheckStateRole and column == 0:
            return Qt.Checked if path in self.groups[row.group].cover_files else Qt.Unchecked
        if role == Qt.AccessibleDescriptionRole and column == 0:
            return "Check to mark as a cover image"
        if role == Qt.DecorationRole and column == 0:
            return row.preview
        if role == Qt.ToolTipRole:
            return item.error or path
        if column == 1 and role in (Qt.UserRole, Qt.AccessibleTextRole):
            percent = 100 if item.finished else row.percent
            return percent if role == Qt.UserRole else f"{percent}%"
        if role == Qt.DisplayRole:
            if column == 0:
                name = basename(path)
                return f"[Cover] {name}" if path in self.groups[row.group].cover_files else name
            if column == 2:
                if item.state == "failed":
                    return f"Failed — {item.error}"
                if item.state == "success":
                    return "Uploaded"
                if item.state in IN_FLIGHT:
                    return row.status or "Queued"
                return "Cancelled" if item.state == "cancelled" else "Waiting"
        return None

    def append_files(self, group, paths, cover_count):
        """Append to a pending batch without replacing its heading or existing rows."""
        number = self.positions.get(id(group))
        if number is None or not group.pending:
            return []
        fresh = list(dict.fromkeys(path for path in paths if path not in self.rows))
        if not fresh:
            return []
        first = len(group.files)
        self.beginInsertRows(self.index(number, 0), first, first + len(fresh) - 1)
        group.files.extend(fresh)
        for pos, path in enumerate(fresh, first):
            group.batch.add(path)
            self.rows[path] = _Row(number, pos, None)
        group.auto_select_covers(cover_count)
        self.endInsertRows()
        self.refresh(number)
        self.edited.emit()
        return fresh

    def add_groups(self, batches, thumbnails, cover_count):
        first = len(self.groups)
        added = []
        rows = {}
        for title, paths in batches:
            files = list(dict.fromkeys(p for p in paths if p not in self.rows and p not in rows))
            if not files:
                continue
            number = first + len(added)
            group = QueueGroup(title, files)
            group.auto_select_covers(cover_count)
            for pos, path in enumerate(files):
                group.batch.add(path)
                rows[path] = _Row(number, pos, self._preview(thumbnails.get(path)))
            added.append(group)
        if not added:
            return []
        self.beginInsertRows(QModelIndex(), first, first + len(added) - 1)
        self.rows.update(rows)
        self.groups.extend(added)
        self.positions.update((id(group), i) for i, group in enumerate(added, first))
        self.endInsertRows()
        return added

    @staticmethod
    def _preview(data):
        if isinstance(data, QImage):
            # Only the UI thread creates pixmaps. The demo also supplies encoded thumbnails.
            return QPixmap.fromImage(data)
        if data:
            image = QPixmap()
            if image.loadFromData(data):
                return image
        return None

    def update_thumbnails(self, group, thumbnails):
        number = self.positions.get(id(group))
        if number is None:
            return
        changed = []
        for path, data in thumbnails.items():
            row = self.rows.get(path)
            if row and row.group == number:
                row.preview = self._preview(data)
                changed.append(row.position)
        if changed:
            parent = self.index(number, 0)
            self.dataChanged.emit(
                self.index(min(changed), 0, parent),
                self.index(max(changed), 0, parent),
                [Qt.DecorationRole],
            )

    def refresh(self, number, positions=None):
        parent = self.index(number, 0)
        self.dataChanged.emit(parent, self.index(number, 2))
        count = self.rowCount(parent)
        if count:
            # Avoid invalidating a large batch for a single progress or cover edit.
            first, last = (min(positions), max(positions)) if positions else (0, count - 1)
            self.dataChanged.emit(self.index(first, 0, parent), self.index(last, 2, parent))

    def start(self, retry, paths=None):
        requested = set(paths) if paths is not None else None
        queued = []
        for i, group in enumerate(self.groups):
            batch = group.batch
            before = len(queued)
            for path in group.files:
                if requested is not None and path not in requested:
                    continue
                item = batch[path]
                if retry and item.unsuccessful:
                    batch.reset(path)
                elif item.state != "pending":
                    continue
                row = self.rows[path]
                row.before_start = item
                batch.queue(path)
                row.status = ""
                row.percent = 0
                queued.append(path)
            if len(queued) > before:
                self.refresh(i)
        return queued

    def rollback(self, paths):
        changed = set()
        for path in paths:
            row = self.rows.get(path)
            if row and row.before_start is not None:
                self.groups[row.group].batch.rollback(path, row.before_start)
                row.before_start = None
                row.status = ""
                row.percent = 0
                changed.add(row.group)
        for number in changed:
            self.refresh(number)

    def _remove_group(self, number):
        self.beginRemoveRows(QModelIndex(), number, number)
        group = self.groups.pop(number)
        del self.positions[id(group)]
        for path in group.files:
            del self.rows[path]
        for i in range(number, len(self.groups)):
            sibling = self.groups[i]
            self.positions[id(sibling)] = i
            for path in sibling.files:
                self.rows[path].group = i
        self.endRemoveRows()

    def _remove_files(self, number, selected):
        group = self.groups[number]
        parent = self.index(number, 0)
        # Remove contiguous spans in reverse order so unaffected indexes survive.
        positions = sorted(selected)
        while positions:
            first = last = positions.pop()
            while positions and positions[-1] == first - 1:
                first = positions.pop()
            self.beginRemoveRows(parent, first, last)
            for path in group.files[first : last + 1]:
                del self.rows[path]
                group.cover_files.discard(path)
                group.batch.remove(path)
            del group.files[first : last + 1]
            for i in range(first, len(group.files)):
                self.rows[group.files[i]].position = i
            self.endRemoveRows()
        self.refresh(number)

    def remove_selected(self, indexes):
        if self.busy:
            return []
        groups = set()
        files = {}
        for index in indexes:
            if index.internalId():
                number = self.positions[index.internalId()]
                files.setdefault(number, set()).add(index.row())
            else:
                groups.add(index.row())
        # Shift-selection spanning groups also selects their headers. Only
        # delete a whole group by header when no individual files are selected.
        if files:
            groups = set(files)
        removed = [
            path
            for n in sorted(groups)
            for i, path in enumerate(self.groups[n].files)
            if not files or i in files[n]
        ]
        if any(self.groups[self.rows[p].group].batch[p].state in IN_FLIGHT for p in removed):
            return []
        self.cancel_drag()
        for n in sorted(groups, reverse=True):
            if not files or len(files[n]) == len(self.groups[n].files):
                self._remove_group(n)
            else:
                self._remove_files(n, files[n])
        return removed

    def apply_events(self, events):
        """Keep every transition in arrival order, coalescing only the repaints."""
        changed = defaultdict(list)
        for kind, path, value in events:
            row = self.rows.get(path)
            if row is None:
                continue
            batch = self.groups[row.group].batch
            if kind == "result":
                batch.record_result(path, *value)
            elif kind == "status" and terminal_state(value):
                if batch.finish(path, value).finished:
                    row.before_start = None
            elif batch[path].state in IN_FLIGHT:
                if kind == "prog":
                    progress = normalize_progress_value(value)
                    if progress is None:
                        continue
                    row.percent = round(100 * progress)
                elif kind == "status":
                    row.status = "Processing" if value == "Uploaded" else value
            else:
                continue
            changed[row.group].append(row.position)
        for number, positions in changed.items():
            self.refresh(number, positions)


class _QueueDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(max(size.height(), 44))
        return size

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if index.column() == 1:
            bar = QStyleOptionProgressBar()
            bar.initFrom(option.widget)
            bar.state |= QStyle.State_Horizontal
            bar.rect = option.rect.adjusted(6, 10, -6, -10)
            bar.minimum, bar.maximum = 0, 100
            bar.progress = index.data(Qt.UserRole)
            bar.text = f"{bar.progress}%"
            bar.textVisible = True
            bar.textAlignment = Qt.AlignCenter
            option.widget.style().drawControl(QStyle.CE_ProgressBar, bar, painter, option.widget)


class QueueView(QTreeView):
    files_dropped = Signal(list)
    files_dropped_on_batch = Signal(list, object)
    queue_changed = Signal()
    retry_requested = Signal(list)
    remove_requested = Signal()
    options_requested = Signal()
    activity = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.queue = _QueueModel(self)
        self.setModel(self.queue)
        self.queue.edited.connect(self.queue_changed)
        self.setItemDelegate(_QueueDelegate(self))
        self.setIconSize(QSize(40, 40))
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        # Keep double-click available for expanding and collapsing batches.
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDropIndicatorShown(True)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.setColumnWidth(1, 170)
        self.setColumnWidth(2, 220)
        self._compact = False
        self.commands = QueueActions(self)

    def contextMenuEvent(self, event):
        self.commands.show_menu(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.viewport().width() < 690
        if compact != self._compact:
            self._compact = compact
            self.setColumnWidth(1, 100 if compact else 170)
            self.setColumnWidth(2, 145 if compact else 220)

    def has_handler(self, signal):
        # The standalone benchmark omits several main-window actions.
        return self.isSignalConnected(QMetaMethod.fromSignal(signal))

    def _external_drag(self, event, *, drop=False):
        if self.queue.busy:
            event.ignore()
            return True
        if not event.mimeData().hasUrls():
            return False
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths and event.possibleActions() & Qt.CopyAction:
            # The original file must remain on disk after the import.
            event.setDropAction(Qt.CopyAction)
            event.accept()
            if drop:
                index = self.indexAt(event.position().toPoint())
                if index.isValid() and self.has_handler(self.files_dropped_on_batch):
                    heading = index.parent() if index.internalId() else index
                    group = self.queue.groups[heading.row()]
                    if group.pending:
                        self.files_dropped_on_batch.emit(paths, group)
                        return True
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
        return [path for group in self.queue.groups for path in group.files]

    def selected_paths(self) -> list[str]:
        return self.queue.ordered_paths(self.selectionModel().selectedRows())

    @property
    def groups(self) -> list[QueueGroup]:
        return list(self.queue.groups)

    def selected_groups(self) -> list[QueueGroup]:
        numbers = sorted(
            i.row() for i in self.selectionModel().selectedRows() if not i.internalId()
        )
        return [self.queue.groups[i] for i in numbers]

    def affected_groups(self) -> list[QueueGroup]:
        """Batch options apply once to each selected heading or image's parent."""
        indexes = self.selectionModel().selectedRows()
        rows = {i.parent().row() if i.internalId() else i.row() for i in indexes}
        return [self.queue.groups[i] for i in sorted(rows)]

    def refresh_headings(self):
        if self.queue.groups:
            first = self.queue.index(0, 0)
            last = self.queue.index(len(self.queue.groups) - 1, 2)
            self.queue.dataChanged.emit(first, last)

    def add_group(
        self, title: str, paths: list[str], thumbnails: dict[str, bytes], cover_count: int = 0
    ) -> QueueGroup | None:
        groups = self.add_groups([(title, paths)], thumbnails, cover_count)
        return groups[0] if groups else None

    def add_groups(self, batches, thumbnails, cover_count=0) -> list[QueueGroup]:
        """Insert a block of headings with one model change and one summary refresh."""
        first = len(self.queue.groups)
        added = self.queue.add_groups(batches, thumbnails, cover_count)
        if added:
            for i in range(first, first + len(added)):
                self.expand(self.queue.index(i, 0))
            self.queue_changed.emit()
        return added

    def update_thumbnails(self, group: QueueGroup, thumbnails: dict[str, QImage | bytes]):
        """Apply a worker's preview batch only to the matching import."""
        self.queue.update_thumbnails(group, thumbnails)

    def set_busy(self, busy: bool):
        self.queue.busy = busy
        self.queue.cancel_drag()
        self.commands.cancel_sort()
        self.setDragEnabled(not busy)
        self.setAcceptDrops(not busy)

    def set_covers(self, enabled: bool) -> int:
        return self.queue.set_covers(self.selected_paths(), enabled)

    def set_auto_covers(self, count: int):
        if self.queue.busy:
            return
        for number, group in enumerate(self.queue.groups):
            if not group.cover_selection_manual:
                group.auto_select_covers(count)
                self.queue.refresh(number)
        self.queue_changed.emit()

    def remove_selected(self) -> list[str]:
        removed = self.queue.remove_selected(self.selectionModel().selectedRows())
        if removed:
            self.queue_changed.emit()
        return removed

    def queue_paths(self, paths: list[str]) -> list[str]:
        return self.queue.start(retry=True, paths=paths)

    def rollback(self, paths: list[str]):
        self.queue.rollback(paths)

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
        self.queue.cancel_drag()
        self.queue.groups.clear()
        self.queue.positions.clear()
        self.queue.rows.clear()
        self.queue.endResetModel()
        self.queue_changed.emit()
