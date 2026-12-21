# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Keyboard, menu and heading drag commands on the real upload tree."""

import os
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QItemSelectionModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QMenu

from modules.ui_qt import queue_actions
from modules.ui_qt.queue_view import QueueView


@pytest.fixture
def tree(qtbot, qtmodeltester):
    view = QueueView()
    qtbot.addWidget(view)
    view.options_requested.connect(lambda: None)
    view.remove_requested.connect(lambda: None)
    view.retry_requested.connect(lambda paths: None)
    qtmodeltester.check(view.model())
    view.resize(850, 550)
    view.show()
    view.setFocus()
    qtbot.waitUntil(view.hasFocus)
    return view


def select(tree, *rows):
    tree.selectionModel().setCurrentIndex(
        rows[0], QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
    )
    for index in rows[1:]:
        tree.selectionModel().select(index, QItemSelectionModel.Select | QItemSelectionModel.Rows)


def test_demo_without_uploader_has_no_pending_controller_actions(qtbot):
    view = QueueView()
    qtbot.addWidget(view)
    view.add_group("Album", ["one"], {})
    view.start()
    view.apply_events([("status", "one", "Failed")])
    select(view, view.model().index(0, 0))
    labels = [a.text() for a in view.commands.menu().actions()]
    assert "Copy error" in labels
    assert not any(label.startswith(("Retry", "Batch options", "Remove")) for label in labels)


def action(menu, label):
    return next(a for a in menu.actions() if a.text().split("\t")[0] == label)


def test_keyboard_moves_preserve_file_order_cover_and_current_index(tree, qtbot):
    group = tree.add_group("Batch", list("abcdef"), {})
    model = tree.model()
    parent = model.index(0, 0)
    select(tree, *(model.index(n, 0, parent) for n in (1, 2, 4)))
    qtbot.keyClick(tree, Qt.Key_C)
    assert group.cover_filepaths() == list("bce")
    for key, order in (
        (Qt.Key_Up, "bcaedf"),
        (Qt.Key_Down, "abcdef"),
        (Qt.Key_End, "adfbce"),
        (Qt.Key_Home, "bceadf"),
    ):
        qtbot.keyClick(tree, key, Qt.ControlModifier)
        assert group.files == group.batch.pending() == list(order)
        assert tree.selected_paths() == list("bce")
        assert tree.currentIndex().data() == "[Cover] b"
    qtbot.keyClick(tree, Qt.Key_C)
    assert not group.cover_filepaths()
    with qtbot.waitSignal(tree.remove_requested, timeout=500):
        qtbot.keyClick(tree, Qt.Key_Backspace)


def test_header_drag_and_keyboard_follow_batch_identity_through_dispatch(tree, qtbot):
    first, middle, last = [tree.add_group(c, [c.lower()], {}) for c in "ABC"]
    model = tree.model()
    a, b, c = [model.index(n, 0) for n in range(3)]
    select(tree, a)
    tree.collapse(b)
    heading = QPersistentModelIndex(a)
    image = QPersistentModelIndex(model.index(0, 0, a))
    payload = model.mimeData(tree.selectedIndexes())
    assert model.dropMimeData(payload, Qt.MoveAction, -1, 0, c)
    assert not model.dropMimeData(payload, Qt.MoveAction, -1, 0, c)
    assert tree.groups == [middle, last, first]
    assert tree.currentIndex() == heading == model.index(2, 0)
    assert image.parent() == heading and image.data() == "a"
    assert not tree.isExpanded(model.index(0, 0)) and tree.isExpanded(heading)
    qtbot.keyClick(tree, Qt.Key_Up, Qt.ControlModifier)
    assert tree.groups == [middle, first, last]
    assert tree.selected_groups() == [first]
    assert image.parent().row() == 1
    assert tree.start() == ["b", "a", "c"]
    tree.apply_events([("result", "a", ("url", "thumb")), ("status", "a", "Done")])
    assert first.batch.results() == {"a": ("url", "thumb")}
    assert not middle.batch.results() and not last.batch.results()


def test_multi_header_order_and_stale_drop_after_busy_or_remove(tree):
    groups = [tree.add_group(c, [c.lower()], {}) for c in "ABCDE"]
    model = tree.model()
    select(tree, model.index(1, 0), model.index(3, 0))
    move = model.mimeData(tree.selectedIndexes())
    assert model.dropMimeData(move, Qt.MoveAction, 0, 0, QModelIndex())
    assert tree.paths() == list("bdace")
    assert tree.selected_groups() == [groups[1], groups[3]]
    for invalidate in (lambda: tree.set_busy(True), tree.remove_selected):
        stale = model.mimeData(tree.selectedIndexes())
        invalidate()
        tree.set_busy(False)
        assert not model.dropMimeData(stale, Qt.MoveAction, -1, 0, QModelIndex())
    assert tree.paths() == list("ace")


def test_context_sort_by_name_reverse_and_copy_errors(tree, monkeypatch, qtbot):
    batch = tree.add_group("Set", ["a10", "A2", "a1"], {}, 1)
    model = tree.model()
    select(tree, model.index(0, 0))
    menu = tree.commands.menu()
    with qtbot.waitSignal(tree.options_requested, timeout=500):
        action(menu, "Batch options…").trigger()
    action(menu, "Sort batch by name").trigger()
    assert batch.files == batch.batch.pending() == ["a1", "A2", "a10"]
    assert batch.cover_filepaths() == ["a10"]
    action(menu, "Reverse batch order").trigger()
    assert batch.files == ["a10", "A2", "a1"]
    tree.start()
    tree.apply_events([("status", "a10", "Error: refused"), ("status", "a1", "Error: timeout")])
    select(tree, model.index(0, 0, model.index(0, 0)))
    clipboard = Mock()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    menu = tree.commands.menu()
    action(menu, "Copy error").trigger()
    clipboard.setText.assert_called_once_with("refused")
    assert not action(menu, "Move down").isEnabled()
    assert not action(menu, "Sort batch by name").isEnabled()


def test_modified_time_sort_uses_name_tiebreak_and_keeps_missing_file(tree, qtbot, tmp_path):
    files = [str(tmp_path / name) for name in ("a10.jpg", "a2.jpg", "b.jpg", "missing.jpg")]
    for path, modified in zip(files, [20000, 20000, 10000]):
        with open(path, "wb") as output:
            output.write(b"x")
        os.utime(path, (modified, modified))
    batch = tree.add_group("Sort", files, {})
    select(tree, tree.model().index(0, 0))
    action(tree.commands.menu(), "Sort batch by modified date").trigger()
    qtbot.waitUntil(lambda: tree.commands.sort_task is None)
    assert batch.files == batch.batch.pending() == files[::-1]


def test_late_sort_cannot_reinsert_a_removed_file(tree, monkeypatch):
    batch = tree.add_group("Sort", ["b", "a"], {})
    select(tree, tree.model().index(0, 0, tree.model().index(0, 0)))
    pending = []
    monkeypatch.setattr(queue_actions.Task, "start", lambda task, fn: pending.append(task))
    tree.commands.sort("modified")
    assert tree.remove_selected() == ["b"]
    assert pending[0].cancelled.is_set()
    pending[0]._deliver(True, {batch: ["a", "b"]})
    assert tree.paths() == ["a"]


def test_menu_remove_count_matches_selected_images_even_across_headings(window):
    tree = window.view
    for title, files in (("First", "ab"), ("Middle", "cd"), ("Last", "ef")):
        tree.add_group(title, list(files), {})
    m = tree.model()
    select(
        tree,
        m.index(1, 0, m.index(0, 0)),
        m.index(1, 0),
        m.index(2, 0),
        m.index(0, 0, m.index(2, 0)),
    )
    action(tree.commands.menu(), "Remove 2 images").trigger()
    assert tree.paths() == list("acdf")
    assert [g.title for g in tree.groups] == ["First", "Middle", "Last"]
    select(tree, m.index(0, 0), m.index(2, 0))
    action(tree.commands.menu(), "Remove 2 batches").trigger()
    assert tree.paths() == list("cd")


def test_retry_limits_mixed_selection_and_blocks_edits_while_busy(tree, qtbot):
    tree.add_group("A", ["a", "b"], {})
    tree.add_group("B", ["c", "d"], {})
    tree.start()
    tree.apply_events([("status", p, "Failed" if p != "c" else "Cancelled") for p in tree.paths()])
    m = tree.model()
    select(tree, m.index(1, 0, m.index(0, 0)), m.index(1, 0), m.index(0, 0, m.index(1, 0)))
    with qtbot.waitSignal(tree.retry_requested, timeout=500) as result:
        action(tree.commands.menu(), "Retry 2 images").trigger()
    assert result.args == [["b", "c"]]
    select(tree, m.index(1, 0))
    with qtbot.waitSignal(tree.retry_requested, timeout=500) as result:
        action(tree.commands.menu(), "Retry 2 images").trigger()
    assert result.args == [["c", "d"]]
    tree.set_busy(True)
    menu = tree.commands.menu()
    for label in ("Retry 2 images", "Remove batch", "Batch options…", "Move up"):
        assert not action(menu, label).isEnabled()
    with qtbot.assertNotEmitted(tree.remove_requested):
        qtbot.keyClick(tree, Qt.Key_Backspace)


def test_context_on_unselected_row_opens_only_local_folder(tree, tmp_path, monkeypatch):
    folder = tmp_path / "a & b"
    folder.mkdir()
    paths = [str(folder / "photo.png"), str(folder / "next.png")]
    tree.add_group("Folder", paths, {})
    model = tree.model()
    parent = model.index(0, 0)
    first, second = [model.index(n, 0, parent) for n in range(2)]
    select(tree, first)
    menus = []
    monkeypatch.setattr(QMenu, "popup", lambda menu, pos: menus.append(menu))
    point = tree.visualRect(second).center()
    event = QContextMenuEvent(QContextMenuEvent.Mouse, point, tree.viewport().mapToGlobal(point))
    QApplication.sendEvent(tree.viewport(), event)
    assert tree.selected_paths() == paths[1:]
    opened = Mock(return_value=True)
    monkeypatch.setattr(queue_actions.QDesktopServices, "openUrl", opened)
    action(menus[0], "Open containing folder").trigger()
    url = opened.call_args.args[0]
    assert url.isLocalFile() and url.toLocalFile() == folder.as_posix()
    select(tree, first, second)
    key = QContextMenuEvent(QContextMenuEvent.Keyboard, point, tree.viewport().mapToGlobal(point))
    QApplication.sendEvent(tree.viewport(), key)
    assert len(menus) == 2 and tree.selected_paths() == paths
    assert action(menus[1], "Remove 2 images").isEnabled()
