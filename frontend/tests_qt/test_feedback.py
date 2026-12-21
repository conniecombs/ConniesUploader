# SPDX-License-Identifier: MIT
"""Exercise the check and results panes without uploading real files."""

from pathlib import Path
from unittest.mock import MagicMock

from modules.ui_qt import explorer
from tests_qt.test_window import image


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
