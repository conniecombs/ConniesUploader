# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Exercise the prototype's real Qt widgets without touching the desktop."""

from threading import Event, Thread
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QThread, Qt
from PySide6.QtGui import QImage, QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog, QSystemTrayIcon

from benchmarks.ui_compare import qt_demo


@pytest.fixture
def window(qtbot):
    window = qt_demo.DemoWindow()
    qtbot.addWidget(window)
    window.show()
    return window


def image_file(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    image = QImage(48, 20, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.red)
    assert image.save(str(path))
    return str(path)


def test_dialog_paths_folder_drop_and_copy(window, qtbot, tmp_path, monkeypatch):
    first = image_file(tmp_path / "one.png")
    child = image_file(tmp_path / "album" / "two.png")
    third = image_file(tmp_path / "album" / "nested" / "three.png")
    (tmp_path / "invalid.png").write_bytes(b"corrupt")
    (tmp_path / "ignored.txt").touch()
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *args: ([first], ""))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    clipboard = Mock()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)

    window.files.click()
    qtbot.waitUntil(lambda: window.simulate.isEnabled())
    assert window.view.paths() == [first]
    window.folder.click()
    qtbot.waitUntil(lambda: window.simulate.isEnabled())
    assert window.view.paths() == [first, child, third]
    assert [b.pending_count for b in window.view.batches] == [1, 1, 1]
    window.view.files_dropped.emit([child, str(tmp_path)])
    qtbot.waitUntil(lambda: window.simulate.isEnabled())
    assert window.view.paths() == [first, child, third]

    clipboard.setText.assert_not_called()
    qtbot.keySequence(window.view, QKeySequence(QKeySequence.StandardKey.SelectAll))
    qtbot.keySequence(window.view, window.copy.shortcut())
    qtbot.waitUntil(lambda: clipboard.setText.called)
    clipboard.setText.assert_called_once_with("\n".join([first, child, third]))


def test_import_error_releases_controls(window, qtbot, monkeypatch):
    monkeypatch.setattr(qt_demo, "_scan", Mock(side_effect=PermissionError()))
    window.import_paths(["unreadable"])
    qtbot.waitUntil(lambda: window.files.isEnabled())
    assert "Could not read" in window.statusBar().currentMessage()
    assert not window.view.batches


def test_worker_order_and_delivery_thread(window, qtbot, monkeypatch):
    view = window.view
    view.add_group("Test", ["one"], {})
    view.start()
    bridge = window.bridge
    observed = []
    apply = view.apply_events

    def record(events):
        assert QThread.currentThread() == view.thread()
        apply(events)
        index = view.model().index(0, 2, view.model().index(0, 0))
        observed.append(index.data())

    def worker():
        bridge.post(bridge.generation, [("status", "one", "Uploaded")])
        bridge.post(
            bridge.generation, [("result", "one", ("viewer", "")), ("status", "one", "Done")]
        )

    monkeypatch.setattr(view, "apply_events", record)
    sender = Thread(target=worker)
    sender.start()
    sender.join(timeout=2)
    assert not sender.is_alive() and not observed
    qtbot.waitUntil(lambda: len(observed) == 2)
    assert observed == ["Processing", "Uploaded"]
    assert view.batches[0].progress.ready


def test_stop_retry_and_clear_reusing_the_same_path(window, qtbot):
    window.view.add_group("Test", ["one"], {})
    window.start()
    generation = window.bridge.generation
    window.bridge.post(generation, [("status", "one", "Failed")])
    window.cancel.click()
    assert window.view.batches[0]["one"].state == "cancelled"
    window.again.click()
    qtbot.waitUntil(lambda: window.view.batches[0].progress.ready)
    assert window.view.batches[0]["one"].state == "success"

    window.view.add_group("Second", ["two"], {})
    window.start()
    generation = window.bridge.generation
    window.reset.click()
    assert not window.view.batches
    window.view.add_group("New", ["two"], {})
    window.start()
    window.bridge.post(generation, [("status", "two", "Failed")])
    qtbot.waitUntil(lambda: window.view.batches[0].progress.ready)
    assert window.view.batches[0]["two"].state == "success"


def test_clear_during_import_discards_previous_scan(window, qtbot, monkeypatch):
    began = Event()
    stopped = Event()

    def scan(inputs, known, cancelled):
        began.set()
        cancelled.wait(timeout=2)
        stopped.set()
        return {}

    monkeypatch.setattr(qt_demo, "_scan", scan)
    generation = window.bridge.generation
    window.import_paths(["one"])
    qtbot.waitUntil(began.is_set)
    window.reset.click()
    qtbot.waitUntil(stopped.is_set)
    window._receive(generation, {qt_demo.Path("old"): {"old": b""}})
    assert not window.view.batches and window.files.isEnabled()


def test_tray_is_opt_in_and_falls_back_to_close(qtbot, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda *args: True)
    set_visible = Mock()
    monkeypatch.setattr(QSystemTrayIcon, "setVisible", set_visible)
    window = qt_demo.DemoWindow()
    qtbot.addWidget(window)
    window.show()
    set_visible.assert_not_called()
    window.to_tray.click()
    set_visible.assert_called_with(True)
    assert not window.close() and not window.isVisible()
    window.tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    assert window.isVisible()
    assert not window.close()
    window.tray.contextMenu().actions()[0].trigger()
    assert window.isVisible()
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda *args: False)
    assert window.close() and not window.isVisible()


def test_quit_with_hidden_window(window, monkeypatch):
    quit_app = Mock()
    monkeypatch.setattr(QApplication, "quit", quit_app)
    window.hide()
    window.tray.contextMenu().actions()[-1].trigger()
    quit_app.assert_called_once_with()
