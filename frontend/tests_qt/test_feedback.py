# SPDX-License-Identifier: MIT
"""Exercise the check and results panes without uploading real files."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox

from modules.ui_qt import explorer
from tests_qt.test_window import image


@pytest.mark.parametrize("locked", [False, True])
def test_failed_auto_copy_keeps_results_and_supports_retry(
    window, qtbot, tmp_path, monkeypatch, locked
):
    clipboard = MagicMock()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    clipboard.text.return_value = "unrelated clipboard contents"
    if locked:
        clipboard.setText.side_effect = OSError("locked")
    path = image(tmp_path, "photo.png")
    window.view.add_group("Group", [path], {})
    window.auto_copy.setChecked(True)
    window.start()
    manager = window.uploads.manager
    manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    results = window.feedback.results
    assert "Try Copy output again" in results.toPlainText()
    assert "unrelated" not in window.activity.toPlainText()
    assert "unrelated" not in results.toPlainText()
    assert window.copy_button.isEnabled() and len(window.uploads.files) == 1
    clipboard.setText.side_effect = None
    clipboard.text.return_value = window.uploads.texts[0]
    window.copy_button.click()
    clipboard.setText.assert_called_with(window.uploads.texts[0])
    assert "Copied to clipboard" in results.toPlainText()
    assert "Try Copy" not in results.toPlainText()
    assert len(manager.runs) == 1


def test_report_copy_uses_selected_lines_and_handles_locked_clipboard(window, monkeypatch):
    clipboard = MagicMock()
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    report = window.feedback.results
    window.feedback.reveal(report)
    report.setPlainText("one\ntwo\nthree")
    cursor = report.textCursor()
    cursor.setPosition(7, QTextCursor.KeepAnchor)
    report.setTextCursor(cursor)
    clipboard.text.return_value = "one\r\ntwo"
    window.feedback._copy()
    clipboard.setText.assert_called_once_with("one\ntwo")
    assert "Clipboard unavailable" not in window.activity.toPlainText()
    clipboard.setText.side_effect = RuntimeError("locked")
    window.feedback._copy()
    assert "Try Copy report again" in window.activity.toPlainText()


def test_clear_during_upload_requires_confirmation(window, tmp_path, monkeypatch):
    path = image(tmp_path, "active.png")
    window.view.add_group("Group", [path], {})
    window.start()
    manager = window.uploads.manager
    confirm = MagicMock(side_effect=[QMessageBox.No, QMessageBox.Yes])
    monkeypatch.setattr(QMessageBox, "question", confirm)
    window.clear_button.click()
    assert confirm.call_args.args[-1] == QMessageBox.No
    assert window.view.paths() == [path] and window.uploads.busy
    manager.cancel_batch.assert_not_called()
    window.clear_button.click()
    manager.cancel_batch.assert_called_once()
    assert not window.view.paths() and not window.uploads.busy


def test_checks_select_invalid_rows_without_dispatch(window, tmp_path):
    paths = [image(tmp_path, f"{i}.png") for i in range(7)]
    window.view.add_group("Set", paths, {})
    for path in paths[1:]:
        Path(path).unlink()
    window.check_button.click()
    assert window.uploads.manager is None
    assert "6.png" in window.feedback.checks.toPlainText()
    window.feedback.select_invalid()
    assert window.view.selected_paths() == paths[1:]
    window.remove.click()
    window.check_button.click()
    assert window.view.paths() == paths[:1]
    assert not window.uploads.manager.runs


def test_fix_invalid_gallery_title_skips_removed_batches(window, tmp_path, qtbot):
    window.host.service.setCurrentIndex(window.host.service.findData("imx.to"))
    window.credentials = {"imx_api": "key", "imx_user": "user", "imx_pass": "password"}
    window.host.auto_gallery.setChecked(True)
    tree = window.view
    tree.add_group("First!", [image(tmp_path, "one.png")], {})
    remaining = tree.add_group("Second!", [image(tmp_path, "two.png")], {})
    window.check_button.click()
    tree.setCurrentIndex(tree.model().index(0, 0))
    tree.remove_selected()
    (action,) = window.feedback.fixes.actions()
    action.trigger()
    editor = tree.findChild(QLineEdit)
    assert editor.text() == "Second!"
    editor.setText("Updated")
    with qtbot.waitSignal(tree.queue_changed, timeout=1000):
        qtbot.keyClick(editor, Qt.Key_Return)
    assert remaining.title == "Updated"
    action.trigger()
    assert "Run Check upload again" in window.activity.toPlainText()
    window.check_button.click()
    assert "Checks passed" in window.feedback.checks.toPlainText()
    assert not window.uploads.manager.runs


def test_results_and_selected_retry_are_run_scoped(window, tmp_path, qtbot):
    paths = [image(tmp_path, f"{i}.png") for i in range(3)]
    group = window.view.add_group("Set", paths, {})
    window.start()
    manager = window.uploads.manager
    window.uploads.run.started -= 5
    manager.finish(paths[0])
    qtbot.waitUntil(lambda: bool(window.eta.text()))
    manager.event("status", paths[1], "Failed")
    manager.event("status", paths[2], "Cancelled")
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert "1 failed" in window.feedback.results.toPlainText()
    assert "1 cancelled" in window.feedback.results.toPlainText()
    window.view.retry_requested.emit(paths[1:2])
    assert manager.runs[-1][0] == {group: paths[1:2]}
    manager.finish(paths[1])
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert "0 failed" in window.feedback.results.toPlainText()
    assert group.batch[paths[2]].unsuccessful
    assert not window.eta.text()


def test_import_reports_duplicates(window, tmp_path, qtbot):
    path = image(tmp_path, "one.png")
    window.import_paths([path, path])
    qtbot.waitUntil(lambda: not window.imports.busy)
    assert window.view.paths() == [path]
    assert "Duplicates skipped: 1" in window.feedback.imports.toPlainText()


def test_explorer_shortcut_is_user_scoped_and_explicitly_selects_qt(monkeypatch):
    registry = MagicMock()
    registry.OpenKey.side_effect = FileNotFoundError
    monkeypatch.setattr(explorer.sys, "frozen", True, raising=False)
    explorer.install(registry)
    assert registry.CreateKey.call_args_list[0].args[0] is registry.HKEY_CURRENT_USER
    assert (
        registry.SetValueEx.call_args.args[-1]
        == f'"{Path(explorer.sys.executable).absolute()}" --ui qt -- "%1"'
    )
