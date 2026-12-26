# SPDX-License-Identifier: MIT
"""Regression coverage carried forward from the 3.x desktop contracts."""

from pathlib import Path
from threading import Event

import pytest
from PySide6.QtWidgets import QMessageBox

from modules import queue_inputs
from tests_qt.test_settings import choose
from tests_qt.test_window import image


def test_pending_scan_prevents_dispatch_and_releases_controls(window, qtbot, tmp_path, monkeypatch):
    original = queue_inputs.scan_import_inputs
    started, resume = Event(), Event()

    def slow_scan(*args, **kwargs):
        started.set()
        if not resume.wait(10):
            raise TimeoutError("test scan did not resume")
        return original(*args, **kwargs)

    monkeypatch.setattr(queue_inputs, "scan_import_inputs", slow_scan)
    first, second = [image(tmp_path, name) for name in ("a.png", "b.png")]
    window.view.add_group("First", [first], {})
    window.import_paths([second])
    try:
        qtbot.waitUntil(started.is_set)
        assert not window.upload.isEnabled()
        assert not window.retry.isEnabled()
        window.start()
        window.start(retry=True)
        assert window.uploads.manager is None
    finally:
        resume.set()
    qtbot.waitUntil(lambda: not window.imports.busy)
    assert window.view.paths() == [first, second]
    assert window.upload.isEnabled()


def test_failed_import_reports_problem_and_allows_retry(window, qtbot, monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise OSError("temporary disk failure")

    path = image(tmp_path, "sample.png")
    with monkeypatch.context() as patch:
        patch.setattr(queue_inputs, "scan_import_inputs", fail)
        window.import_paths([path])
        qtbot.waitUntil(lambda: not window.imports.busy)
    assert "temporary disk failure" in window.feedback.imports.toPlainText()
    assert window.add_files.isEnabled() and not window.upload.isEnabled()
    window.import_paths([path])
    qtbot.waitUntil(lambda: not window.imports.busy)
    assert window.view.paths() == [path]


@pytest.mark.parametrize("separate", [True, False])
def test_repeated_drop_skips_invalid_and_duplicate_files(window, qtbot, tmp_path, separate):
    folder = tmp_path / "batch"
    first, second = image(folder, "one.png"), image(tmp_path, "two.png")
    missing = tmp_path / "missing.png"
    window.separate.setChecked(separate)
    for _ in range(2):
        window.import_paths([str(folder), second, str(missing)])
        qtbot.waitUntil(lambda: not window.imports.busy)
        report = window.feedback.imports.toPlainText()
        assert "missing.png" in report
        assert [group.files for group in window.view.groups] == [[first], [second]]
    assert "Duplicates skipped: 2" in report


@pytest.mark.parametrize("missing", ["imx_api", "imx_user", "imx_pass"])
@pytest.mark.parametrize("automatic", [True, False])
def test_imx_missing_credentials_block_dispatch(window, tmp_path, missing, automatic):
    choose(window.host, "imx.to")
    window.host.auto_gallery.setChecked(automatic)
    window.credentials = dict(imx_user="user", imx_pass="password", imx_api="secret")
    window.credentials[missing] = "   "
    group = window.view.add_group("Album", [image(tmp_path, "first.jpg")], {})
    window.start()
    assert window.uploads.manager is None
    assert group.pending
    assert "requires" in window.feedback.checks.toPlainText()


def test_dead_engine_does_not_change_queue_or_dispatch(window, tmp_path):
    group = window.view.add_group("Album", [image(tmp_path, "test.png")], {})
    window.check_upload()
    manager = window.uploads.manager
    manager.bridge.is_process_alive.return_value = False
    manager.bridge._start_process.return_value = False
    window.start()
    assert "engine is unavailable" in window.feedback.checks.toPlainText()
    assert not manager.runs and group.pending and window.upload.isEnabled()
    manager.bridge._start_process.assert_called_once_with()


def test_uploaded_means_processing_until_the_result_is_parsed(window, qtbot, tmp_path):
    path = image(tmp_path, "photo.png")
    group = window.view.add_group("Album", [path], {})
    window.start()
    model = window.view.model()
    status = model.index(0, 2, model.index(0, 0))
    manager = window.uploads.manager
    manager.event("status", path, "Uploaded")
    qtbot.waitUntil(lambda: status.data() == "Processing")
    assert not group.batch.progress.finished and not window.uploads.files
    manager.finish(path)
    manager.event("status", path, "Uploaded")
    manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert group.batch.progress.finished == 1
    assert group.batch[path].state == "success" and status.data() != "Processing"
    assert len(window.uploads.files) == 1


@pytest.mark.parametrize("result", [None, ("", "")])
def test_done_without_a_link_is_never_a_success(window, qtbot, tmp_path, result):
    path = image(tmp_path, "no-link.png")
    group = window.view.add_group("Album", [path], {})
    window.start()
    manager = window.uploads.manager
    if result:
        manager.runs[-1][2].put((path, *result))
    manager.event("status", path, "Done")
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert group.batch[path].state == "failed"
    assert not window.uploads.texts and window.retry.isEnabled()


def test_previous_run_cannot_finish_readded_file(window, qtbot, tmp_path, monkeypatch):
    path = image(tmp_path, "again.png")
    window.view.add_group("Old", [path], {})
    window.start()
    manager = window.uploads.manager
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    window.clear()
    current = window.view.add_group("New", [path], {})
    window.start()
    manager.runs[0][2].put((path, "https://example.invalid/obsolete", ""))
    manager.event("status", path, "Done", run=0)
    manager.event("status", path, "Uploading")
    qtbot.waitUntil(lambda: window.view.queue.rows[path].status == "Uploading")
    assert not current.batch.progress.finished and not window.uploads.files
    manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    (saved,) = window.uploads.files
    text = Path(saved).read_text(encoding="utf-8")
    assert "again.png" in text and "obsolete" not in text
