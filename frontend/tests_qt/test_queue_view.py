# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Production upload queue interactions on real Qt widgets."""

import pytest
from PySide6.QtCore import QBuffer, QIODevice, QItemSelectionModel, QPersistentModelIndex, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QProxyStyle, QStyle

from modules.ui_qt.queue_view import QueueView
from modules.upload_plan import GalleryUpdate, UploadGroup
from modules.upload_queue import normalize_progress_value


@pytest.fixture
def view(qtbot, qtmodeltester):
    tree = QueueView()
    qtbot.addWidget(tree)
    qtmodeltester.check(tree.model())
    tree.resize(900, 520)
    tree.show()
    return tree


def select(view, *indexes):
    selection = view.selectionModel()
    selection.clearSelection()
    for index in indexes:
        selection.select(index, QItemSelectionModel.Select | QItemSelectionModel.Rows)


def test_flags_follow_busy_and_per_image_status_without_changing_display(view):
    view.add_group("Album", ["a", "b"], {})
    model = view.model()
    album = model.index(0, 0)
    first = model.index(0, 0, album)
    second = model.index(1, 0, album)
    status = model.index(0, 2, album)
    assert album.flags() & Qt.ItemIsEditable
    assert not album.flags() & Qt.ItemNeverHasChildren
    assert first.flags() & Qt.ItemNeverHasChildren
    assert first.flags() & Qt.ItemIsDragEnabled
    assert first.flags() & Qt.ItemIsUserCheckable
    assert not status.flags() & Qt.ItemIsUserCheckable
    view.set_busy(True)
    assert not album.flags() & (Qt.ItemIsEditable | Qt.ItemIsDropEnabled)
    assert not first.flags() & (Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
    assert first.flags() & Qt.ItemIsSelectable
    view.start()
    view.set_busy(False)
    view.apply_events([("status", "a", "Failed")])
    assert first.flags() & Qt.ItemIsUserCheckable
    assert not second.flags() & Qt.ItemIsUserCheckable
    assert not first.flags() & Qt.ItemIsDragEnabled
    assert not album.flags() & Qt.ItemIsEditable
    assert first.data() == "a"


def test_cover_order_manual_overrides_and_upload_snapshot(view):
    first = view.add_group("Album", ["a", "b", "a", "c"], {}, cover_count=1)
    assert view.add_group("Duplicates", ["a"], {}) is None
    second = view.add_group("Album", ["d", "e"], {})
    assert view.groups == [first, second] and len({first, second}) == 2
    assert first.cover_filepaths() == ["a"]
    model = view.model()
    parent = model.index(0, 0)
    select(view, model.index(2, 0, parent), model.index(0, 0, parent))
    assert view.set_covers(True) == 1
    assert "Cover" in model.index(2, 0, parent).data()
    view.set_auto_covers(2)
    assert first.cover_filepaths() == ["a", "c"]
    assert second.cover_filepaths() == ["d", "e"]
    first.gallery_id = "original"
    snapshot = UploadGroup(first)
    GalleryUpdate({"gallery_id": "prepared"}).apply_to(first)
    assert snapshot.gallery_id == "original" and first.gallery_id == "prepared"
    assert view.set_covers(False) == 2 and not first.cover_filepaths()
    assert snapshot.files == ["a", "b", "c"] and snapshot.cover_files == ["a", "c"]


def test_bulk_append_keeps_collapsed_groups_selection_and_row_identity(view):
    view.add_group("Before", ["old"], {})
    model = view.model()
    first = model.index(0, 0)
    view.collapse(first)
    view.setCurrentIndex(first)
    original = QPersistentModelIndex(first)
    updates = []
    view.queue_changed.connect(lambda: updates.append(view.paths()))
    groups = view.add_groups(
        [("One", ["a", "a", "old"]), ("Duplicate", ["a"]), ("Two", ["b", "c"])], {}, 1
    )
    assert [group.title for group in groups] == ["One", "Two"]
    assert updates == [["old", "a", "b", "c"]]
    assert original == view.currentIndex() and not view.isExpanded(first)
    for i, path in enumerate(("a", "b"), start=1):
        heading = model.index(i, 0)
        assert (
            view.isExpanded(heading)
            and model.index(0, 0, heading).data(Qt.CheckStateRole) == Qt.Checked
        )
        assert groups[i - 1].cover_filepaths() == [path]
    assert not view.add_groups([("Repeated", ["old", "b"])], {})
    assert len(updates) == 1


def test_covers_move_with_files_and_busy_blocks_edits(view):
    src = view.add_group("A", ["a", "b"], {}, 1)
    dst = view.add_group("B", ["c"], {})
    model = view.model()
    select(view, model.index(0, 0, model.index(0, 0)))
    target = model.index(1, 0)
    pending = model.mimeData(view.selectedIndexes())
    view.set_busy(True)
    assert not view.acceptDrops()
    assert view.set_covers(False) == 0
    assert view.remove_selected() == []
    assert not model.dropMimeData(pending, Qt.MoveAction, 0, 0, target)
    view.set_busy(False)
    assert view.acceptDrops()
    assert not model.dropMimeData(pending, Qt.MoveAction, 0, 0, target)
    assert model.dropMimeData(model.mimeData(view.selectedIndexes()), Qt.MoveAction, 0, 0, target)
    assert src.files == ["b"] and not src.cover_filepaths()
    assert dst.files == ["a", "c"] and dst.cover_filepaths() == ["a"]
    assert view.selected_paths() == ["a"]


def test_remove_scattered_rows_and_entire_groups_keeps_other_indexes(view):
    first = view.add_group("A", list("abcdef"), {}, 3)
    middle = view.add_group("B", ["g", "h"], {})
    last = view.add_group("C", ["i", "j"], {})
    m = view.model()
    a = m.index(0, 0)
    tracked = QPersistentModelIndex(m.index(4, 0, a))
    tail = QPersistentModelIndex(m.index(1, 0, m.index(2, 0)))
    select(view, *(m.index(n, 0, a) for n in (0, 2, 3, 5)))
    assert view.remove_selected() == ["a", "c", "d", "f"]
    assert first.files == first.batch.pending() == ["b", "e"]
    assert first.cover_filepaths() == ["b"]
    assert tracked.data() == "e" and tracked.row() == 1
    select(view, m.index(1, 0), a)
    assert view.selected_groups() == [first, middle]
    assert view.remove_selected() == ["b", "e", "g", "h"]
    assert view.groups == [last] and view.paths() == ["i", "j"]
    assert not tracked.isValid()
    assert tail.data() == "j" and tail.parent().row() == 0
    assert view.isExpanded(m.index(0, 0))
    assert view.start() == ["i", "j"]


def test_moving_last_row_removes_empty_group_and_keeps_file_selected(view):
    view.add_group("A", ["a"], {})
    target = view.add_group("B", ["b"], {})
    model = view.model()
    view.setCurrentIndex(model.index(0, 0, model.index(0, 0)))
    mime = model.mimeData(view.selectedIndexes())
    assert model.dropMimeData(mime, Qt.MoveAction, -1, 0, model.index(1, 0))
    assert view.groups == [target] and target.files == ["b", "a"]
    assert view.selected_paths() == ["a"]
    assert view.currentIndex().parent().row() == 0
    view.set_auto_covers(2)
    assert target.cover_filepaths() == ["b", "a"]


def test_range_crossing_header_does_not_delete_unselected_files(view):
    view.add_group("A", ["a", "b"], {})
    view.add_group("B", ["c", "d"], {})
    m = view.model()
    a, b = m.index(0, 0), m.index(1, 0)
    select(view, m.index(1, 0, a), b, m.index(0, 0, b))
    assert view.remove_selected() == ["b", "c"]
    assert view.paths() == ["a", "d"]


def test_remove_finished_files_updates_results_and_counts(view):
    group = view.add_group("A", ["a", "b", "c"], {})
    m = view.model()
    album = m.index(0, 0)
    view.start()
    select(view, m.index(0, 0, album))
    assert not view.remove_selected()
    view.apply_events(
        [
            ("status", "a", "Failed"),
            ("status", "a", "Error: host unavailable"),
            ("result", "b", ("link-b", "")),
            ("status", "b", "Done"),
            ("result", "c", ("link-c", "")),
            ("status", "c", "Done"),
        ]
    )
    assert m.index(0, 2, album).data(Qt.ToolTipRole) == "host unavailable"
    select(view, m.index(0, 0, album), m.index(1, 0, album))
    assert view.remove_selected() == ["a", "b"]
    assert album.data() == "A (1/1)"
    assert group.batch.progress.ready and not group.batch.progress.unsuccessful
    assert group.batch.results() == {"c": ("link-c", "")}
    select(view, m.index(0, 0, album))
    assert view.remove_selected() == ["c"]
    assert not view.groups


def test_exact_dispatch_and_rollback_preserve_failures(view):
    group = view.add_group("A", ["a", "b", "c", "d"], {})
    batch = group.batch
    assert view.queue_paths(["b", "unknown", "a", "b", "d"]) == ["a", "b", "d"]
    view.apply_events([("status", "a", "Error: timed out"), ("status", "b", "Cancelled")])
    previous = batch["a"]
    assert view.queue_paths(["a"]) == ["a"]
    view.apply_events([("prog", "a", {"percentage": 72}), ("result", "a", ("unused", ""))])
    view.rollback(["a", "b", "unknown"])
    assert batch["a"] == previous and batch["b"].state == "cancelled"
    assert batch.pending() == ["c"] and batch["d"].state == "queued"
    assert batch.progress.unsuccessful == 2 and not batch.results()
    view.rollback(["d"])
    assert batch.pending() == ["c", "d"]
    assert view.queue_paths(["d"]) == ["d"]
    view.apply_events([("result", "d", ("link", "")), ("status", "d", "Done")])
    view.rollback(["d"])
    assert batch["d"].state == "success" and batch.results()["d"] == ("link", "")


def test_progress_payloads_and_incremental_previews(view):
    group = view.add_group("A", ["a"], {})
    model = view.model()
    album = model.index(0, 0)
    image = model.index(0, 0, album)
    progress = model.index(0, 1, album)
    assert image.data(Qt.DecorationRole) is None
    preview = QPixmap(40, 40)
    preview.fill(Qt.red)
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    assert preview.save(buffer, "PNG")
    data = {"a": bytes(buffer.data())}
    view.update_thumbnails(group, data)
    assert image.data(Qt.DecorationRole).toImage() == preview.toImage()
    view.start()
    for value, expected in [
        ({"percentage": 1}, 1),
        ({"bytes_transferred": 3, "total_bytes": 4}, 75),
        ({"progress": 0.9}, 90),
        ({"progress": 94}, 94),
        ({"percentage": "NaN"}, 94),
    ]:
        view.apply_events([("prog", "a", value)])
        assert progress.data(Qt.UserRole) == expected
    view.clear_queue()
    view.add_group("New", ["a"], {})
    view.update_thumbnails(group, data)
    assert model.index(0, 0, model.index(0, 0)).data(Qt.DecorationRole) is None


def test_progress_delegate_paints_horizontal_row_bar(view):
    bars = []

    class InspectStyle(QProxyStyle):
        def drawControl(self, element, option, painter, widget=None):
            if element == QStyle.CE_ProgressBar:
                bars.append((option.progress, bool(option.state & QStyle.State_Horizontal)))
            super().drawControl(element, option, painter, widget)

    style = InspectStyle()
    style.setParent(view)
    view.setStyle(style)
    view.add_group("Set", ["a"], {})
    view.start()
    view.apply_events([("prog", "a", 0.42)])
    view.grab()
    assert (42, True) in bars


def test_large_batch_progress_updates_only_changed_rows(qtbot):
    view = QueueView()
    qtbot.addWidget(view)
    paths = [f"image-{i}.png" for i in range(1000)]
    view.add_group("Album", paths, {})
    view.start()
    model = view.model()
    updates = []

    def record(first, last, roles):
        if first.parent().isValid():
            updates.append((first.row(), last.row()))

    model.dataChanged.connect(record)
    view.apply_events(
        [("prog", paths[600], 0.1), ("prog", paths[601], 0.6), ("prog", paths[600], 0.4)]
    )
    assert updates == [(600, 601)]
    progress = model.index(600, 1, model.index(0, 0))
    assert progress.data(Qt.AccessibleTextRole) == "40%"
    assert model.index(0, 1).data(Qt.AccessibleTextRole) == "0%"


@pytest.mark.parametrize(
    "payload, fraction",
    [
        (0.5, 0.5),
        (25, 0.25),
        ({"percentage": 0.5}, 0.005),
        ({"bytes_transferred": 1, "total_bytes": 200}, 0.005),
        ({"bytes_transferred": 1, "total_bytes": 0}, None),
        ({"progress": "invalid"}, None),
        ({"percentage": 110}, 1.0),
        (-0.5, 0.0),
    ],
)
def test_progress_fraction(payload, fraction):
    assert normalize_progress_value(payload) == fraction
