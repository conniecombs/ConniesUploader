# SPDX-License-Identifier: MIT
"""The Qt window uses real widgets with an isolated upload manager."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image
from PySide6.QtWidgets import QMessageBox

from modules import config, file_handler
from modules.template_manager import TemplateManager
from modules.ui_qt import uploads
from modules.ui_qt.window import MainWindow


class Manager:
    def __init__(self, progress, results, cancel):
        self.bridge = Mock()
        self.bridge.is_process_alive.return_value = True
        self.progress = progress
        self.runs = []
        self.cancel_batch = Mock()
        self.shutdown = Mock()
        self.error = None

    def start_batch(self, jobs, cfg, creds, *, result_queue, ui_generation):
        self.runs.append((jobs, cfg, result_queue, ui_generation))
        if self.error:
            raise self.error

    def event(self, kind, path, value, run=-1):
        self.progress.put((kind, path, value, self.runs[run][-1]))

    def finish(self, path, run=-1):
        self.event("status", path, "Uploaded", run)
        self.runs[run][2].put((path, "https://example.invalid/" + Path(path).name, ""))
        self.event("status", path, "Done", run)


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(uploads, "UploadManager", Manager)
    monkeypatch.setattr(uploads.SidecarBridge, "set_worker_count", lambda count: None)
    store = SimpleNamespace(
        load=lambda: {"service": config.PIXHOST_SERVICE_ID, "auto_copy": False},
        save=Mock(),
        get_recovery_issue=lambda: None,
    )
    win = MainWindow(
        store,
        TemplateManager(str(tmp_path / "templates.json")),
        {},
        tmp_path / "output",
        tmp_path / "history",
    )
    qtbot.addWidget(win, before_close_func=lambda w: w.shutdown())
    win.show()
    return win


def image(tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (70, 40), "teal").save(path)
    return str(path)


def test_import_deduplication_order_previews_and_preferences(window, tmp_path, qtbot):
    paths = [
        image(tmp_path, "outer/file2.png"),
        image(tmp_path, "outer/file10.png"),
        image(tmp_path, "outer/sub/inner.png"),
    ]
    window.import_paths([str(tmp_path / "outer"), paths[0]])
    assert not window.upload.isEnabled()
    window.start()
    assert not window.uploads.manager
    qtbot.waitUntil(lambda: not window.imports.busy)
    assert window.view.paths() == paths, window.activity.toPlainText()
    assert [g.title for g in window.view.groups] == ["outer", "sub"]
    assert all(row.preview is not None for row in window.view.queue.rows.values())
    assert window.upload.isEnabled()
    window.store.save.assert_not_called()
    window._save_preferences()
    assert window.store.save.call_args.args[0]["qt_output_directory"] == str(tmp_path / "output")


def test_clear_discards_queued_results_and_late_events_for_reused_file(window, tmp_path, qtbot):
    path = image(tmp_path, "same.png")
    window.view.add_group("Original", [path], {})
    window.start()
    manager = window.uploads.manager
    manager.finish(path)
    window.clear()
    assert manager.cancel_batch.called
    group = window.view.add_group("New", [path], {})
    window.start()
    manager.event("status", path, "Failed", run=0)
    manager.runs[0][2].put((path, "wrong", ""))
    manager.event("status", path, "Done")
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert group.batch[path].unsuccessful
    assert not group.batch.results()
    assert not window.uploads.texts


def test_stop_retry_is_scoped_to_failures_and_start_can_rollback(window, tmp_path, qtbot):
    paths = [image(tmp_path, f"{i}.png") for i in range(3)]
    group = window.view.add_group("First", paths[:2], {})
    window.start()
    manager = window.uploads.manager
    manager.finish(paths[0])
    window.stop()
    assert window.uploads.busy and not window.upload.isEnabled()
    manager.event("status", paths[1], "Cancelled")
    qtbot.waitUntil(lambda: not window.uploads.busy)
    pending = window.view.add_group("Later", paths[2:], {})
    manager.error = RuntimeError("unreachable")
    window.start(retry=True)
    assert not window.uploads.busy
    assert group.batch[paths[1]].state == "cancelled"
    manager.error = None
    window.retry.click()
    assert manager.runs[-1][0] == {group: [paths[1]]}
    manager.finish(paths[1])
    manager.finish(paths[1])
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert pending.batch.pending() == paths[2:]
    assert len(window.uploads.files) == 1
    assert "0.png" in window.uploads.texts[0] and "1.png" in window.uploads.texts[0]


def test_failed_history_retry_does_not_repeat_primary_or_dispatch(
    window, tmp_path, qtbot, monkeypatch
):
    path = image(tmp_path, "file.png")
    window.view.add_group("Batch", [path], {})
    window.host.links.setChecked(True)
    window.start()
    manager = window.uploads.manager
    real = uploads.write_new_text_file

    def fail_history(folder, *args):
        if Path(folder).name == "history":
            raise OSError("disk full")
        return real(folder, *args)

    monkeypatch.setattr(uploads, "write_new_text_file", fail_history)
    manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    (original,) = window.uploads.files
    assert window.uploads.unsaved and window.save_button.isEnabled()
    monkeypatch.setattr(uploads, "write_new_text_file", real)
    window.save_button.click()
    assert not window.uploads.unsaved
    assert window.uploads.files == [original]
    assert len(manager.runs) == 1
    assert len(list((tmp_path / "output").glob("*.txt"))) == 2
    assert len(list((tmp_path / "history").glob("*.txt"))) == 1


def test_remove_failed_row_recovers_remaining_links(window, tmp_path, qtbot):
    a, b = image(tmp_path, "a.png"), image(tmp_path, "b.png")
    window.view.add_group("Group", [a, b], {})
    window.start()
    manager = window.uploads.manager
    manager.finish(a)
    manager.event("status", b, "Failed")
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert not window.uploads.texts
    model = window.view.model()
    window.view.setCurrentIndex(model.index(1, 0, model.index(0, 0)))
    window.remove.click()
    assert "a.png" in window.uploads.texts[0]
    assert len(manager.runs) == 1


def test_pixhost_cleanup_deduplicated_even_on_immediate_clear(window, tmp_path, monkeypatch):
    finalize = Mock(return_value=[])
    monkeypatch.setattr(uploads, "finalize_pixhost_galleries", finalize)
    window.view.add_group("Pixhost", [image(tmp_path, "x.png")], {})
    window.start()
    manager = window.uploads.manager
    for _ in range(2):
        manager.event(
            "register_pix_gal", None, {"gallery_hash": "one", "gallery_upload_hash": "two"}
        )
    window.clear()
    window.uploads.finalizers.waitForDone()
    finalize.assert_called_once()
    assert len(finalize.call_args.args[0]) == 1


def test_cancelled_tray_quit_restores_a_visible_window(window, tmp_path, monkeypatch):
    window.view.add_group("Batch", [image(tmp_path, "test.png")], {})
    window.start()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.No)
    window.hide()
    window.quit()
    assert window.isVisible()
    window.clear()


def test_bad_preview_cannot_truncate_an_import(window, tmp_path, qtbot, monkeypatch):
    images = [image(tmp_path, f"{name}/x.png") for name in ("one", "two")]
    monkeypatch.setattr("modules.ui_qt.imports.preview", Mock(side_effect=OSError("read failed")))
    window.import_paths([str(tmp_path)])
    qtbot.waitUntil(lambda: not window.imports.busy)
    assert window.view.paths() == images
    assert "No preview" in window.activity.toPlainText()


def test_cancel_mid_scan_returns_no_partial_batch(tmp_path):
    for n in range(3):
        image(tmp_path, f"{n}.png")
    cancelled = Mock()
    cancelled.is_set.side_effect = [False, False, True]
    assert file_handler.get_folder_batches(str(tmp_path), "single", cancelled=cancelled) == {}
