# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Exercise the real queue model, tree selection and drop handlers offscreen."""

from pathlib import Path

import pytest
from PySide6.QtCore import (
    QBuffer,
    QIODevice,
    QItemSelectionModel,
    QMimeData,
    QPersistentModelIndex,
    QPointF,
    Qt,
    QUrl,
)
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QPixmap
from PySide6.QtWidgets import QApplication, QProgressBar

from benchmarks.ui_compare.qt_queue import QueueView


@pytest.fixture
def view(qtbot, qtmodeltester):
    view = QueueView()
    qtbot.addWidget(view)
    qtmodeltester.check(view.model())
    view.resize(850, 540)
    view.show()
    return view


def test_previews_selection_and_keyboard_navigation(view, qtbot):
    preview = QPixmap(40, 40)
    preview.fill(Qt.red)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert preview.save(buffer, "PNG")
    view.add_group("Album", ["a", "b", "b"], {"a": bytes(buffer.data())})
    view.add_group("Other", ["b", "c"], {})
    assert view.paths() == ["a", "b", "c"]
    model = view.model()
    album = model.index(0, 0)
    first = model.index(0, 0, album)
    assert first.data(Qt.DecorationRole).toImage() == preview.toImage()
    assert model.index(1, 0, album).data(Qt.DecorationRole) is None
    assert view.isExpanded(album)
    view.setCurrentIndex(first)
    qtbot.keyClick(view, Qt.Key_Down, Qt.ShiftModifier)
    assert view.selected_paths() == ["a", "b"]
    assert not view.grab().isNull()
    assert not view.findChildren(QProgressBar)


def test_multiselect_drag_order_and_cross_group_move(view):
    view.add_group("Album", ["a", "b", "c", "d"], {})
    view.add_group("Other", ["e", "f"], {})
    model = view.model()
    album, other = model.index(0, 0), model.index(1, 0)
    current = QPersistentModelIndex(model.index(1, 0, album))
    view.setCurrentIndex(model.index(1, 0, album))
    selection = view.selectionModel()
    selection.select(
        model.index(3, 0, album), QItemSelectionModel.Select | QItemSelectionModel.Rows
    )

    def move(parent, row):
        data = model.mimeData(selection.selectedIndexes())
        assert model.canDropMimeData(data, Qt.MoveAction, row, 0, parent)
        assert model.dropMimeData(data, Qt.MoveAction, row, 0, parent)
        assert not model.dropMimeData(data, Qt.MoveAction, row, 0, parent)
        assert view.selected_paths() == ["b", "d"]
        assert current.data() == "b"

    move(album, 0)
    assert view.batches[0].pending() == ["b", "d", "a", "c"]
    move(album, -1)
    assert view.batches[0].pending() == ["a", "c", "b", "d"]
    move(other, 1)
    assert current.parent() == other and current.row() == 1
    assert view.batches[0].pending() == ["a", "c"]
    assert view.batches[1].pending() == ["e", "b", "d", "f"]
    assert view.start() == ["a", "c", "e", "b", "d", "f"]
    assert not model.dropMimeData(
        model.mimeData(selection.selectedIndexes()), Qt.MoveAction, 0, 0, album
    )
    view.apply_events([("result", "b", ("link", "")), ("status", "b", "Done")])
    assert view.batches[0].progress.finished == 0
    assert view.batches[1].results() == {"b": ("link", "")}


def test_completed_batch_does_not_block_moves_between_new_groups(view):
    view.add_group("Finished", ["a"], {})
    view.start()
    view.apply_events([("result", "a", ("viewer", "")), ("status", "a", "Done")])
    view.add_group("Second", ["b"], {})
    view.add_group("Third", ["c"], {})
    model = view.model()
    data = model.mimeData([model.index(0, 0, model.index(1, 0))])
    assert not model.dropMimeData(data, Qt.MoveAction, -1, 0, model.index(0, 0))
    assert model.dropMimeData(data, Qt.MoveAction, -1, 0, model.index(2, 0))
    assert view.start() == ["c", "b"]
    assert view.batches[0].progress.ready


def test_stop_retry_and_late_or_duplicate_events(view):
    view.add_group("Album", ["a", "b", "c"], {})
    model = view.model()
    album = model.index(0, 0)
    batch = view.batches[0]
    assert view.start() == ["a", "b", "c"]
    assert view.start() == []
    view.apply_events([("prog", "a", 0.55), ("status", "a", "Uploaded")])
    assert model.index(0, 1, album).data(Qt.UserRole) == 55
    assert model.index(0, 2, album).data() == "Processing"
    assert not batch.progress.finished
    view.apply_events(
        [
            ("result", "a", ("viewer", "thumb")),
            ("status", "a", "Done"),
            ("status", "a", "Failed"),
            ("prog", "a", 0.01),
            ("status", "b", "Done"),
        ]
    )
    assert model.index(0, 1, album).data(Qt.UserRole) == 100
    assert model.index(0, 2, album).data() == "Uploaded"
    assert "no link" in model.index(1, 2, album).data()
    assert album.data() == "Album (2/3)"
    view.stop()
    assert batch.progress.unsuccessful == 2
    assert view.retry() == ["b", "c"]
    assert batch.progress.finished == 1
    assert model.index(1, 1, album).data(Qt.UserRole) == 0
    assert batch.results() == {"a": ("viewer", "thumb")}
    view.clear_queue()
    view.apply_events([("status", "c", "Failed")])
    assert model.rowCount() == 0


def test_native_drop_requests_copy_of_local_paths_only(view, tmp_path):
    urls = QMimeData()
    paths = [tmp_path, tmp_path / "file name.png"]
    urls.setUrls([QUrl.fromLocalFile(str(p)) for p in paths] + [QUrl("https://example.invalid")])
    dropped = []
    view.files_dropped.connect(dropped.append)
    point = QPointF(10, 10)
    for event_type in (QDragEnterEvent, QDragMoveEvent, QDropEvent):
        event = event_type(
            point, Qt.CopyAction | Qt.MoveAction, urls, Qt.LeftButton, Qt.ShiftModifier
        )
        QApplication.sendEvent(view.viewport(), event)
        assert event.isAccepted() and event.dropAction() == Qt.CopyAction
    assert len(dropped) == 1 and list(map(Path, dropped[0])) == paths
    move_only = QDragEnterEvent(point, Qt.MoveAction, urls, Qt.LeftButton, Qt.ShiftModifier)
    QApplication.sendEvent(view.viewport(), move_only)
    assert not move_only.isAccepted()
