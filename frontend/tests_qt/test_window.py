# SPDX-License-Identifier: MIT
"""The Qt window uses real widgets with an isolated upload manager."""

from pathlib import Path
from unittest.mock import Mock

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QMessageBox

from modules import file_handler
from modules.ui_qt import uploads


def image(tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas = QImage(70, 40, QImage.Format_RGB32)
    canvas.fill(QColor("teal"))
    assert canvas.save(str(path))
    return str(path)


def test_preview_worker_returns_a_scaled_image_for_the_gui(tmp_path):
    from modules import config
    from modules.ui_qt.imports import preview

    thumb = preview(image(tmp_path, "test.png"))
    assert isinstance(thumb, QImage) and not thumb.isNull()
    assert thumb.width() <= config.UI_THUMB_SIZE[0]
    assert thumb.height() <= config.UI_THUMB_SIZE[1]
    assert thumb.pixelColor(0, 0).name() == "#008080"
    assert preview(str(tmp_path / "missing.png")) is None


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


def test_separate_file_import_coalesces_changes_and_preserves_previews(window, tmp_path, qtbot):
    paths = [image(tmp_path, f"item{i}.png") for i in range(300)]
    window.separate.setChecked(True)
    updates = []
    window.view.queue_changed.connect(lambda: updates.append(len(window.view.groups)))
    window.import_paths([*reversed(paths), *paths[:2]])
    qtbot.waitUntil(lambda: not window.imports.busy, timeout=10000)
    assert len(updates) < 10 and updates[-1] == 300
    assert window.view.paths() == paths
    assert all(row.preview is not None for row in window.view.queue.rows.values())
    assert "Duplicates skipped: 2" in window.feedback.imports.toPlainText()
    assert window.upload.isEnabled() and window.uploads.manager is None


def test_loose_imports_extend_only_the_pending_loose_batch(window, tmp_path, qtbot):
    a, b, c = [image(tmp_path, f"{name}.png") for name in "abc"]
    folder = image(tmp_path, "Miscellaneous/folder.png")
    window.separate.setChecked(False)
    window.import_paths([str(Path(folder).parent), a])
    qtbot.waitUntil(lambda: not window.imports.busy)
    album, loose = window.view.groups
    window.import_paths([a, b])
    qtbot.waitUntil(lambda: not window.imports.busy)
    assert window.view.groups == [album, loose]
    assert album.files == [folder] and loose.files == loose.batch.pending() == [a, b]
    assert window.view.queue.rows[b].preview is not None
    assert "Images added: 1" in window.feedback.imports.toPlainText()
    assert "Duplicates skipped: 1" in window.feedback.imports.toPlainText()
    window.start()
    for path in (folder, a, b):
        window.uploads.manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    window.import_paths([c])
    qtbot.waitUntil(lambda: not window.imports.busy)
    assert loose.files == [a, b] and window.view.groups[-1].files == [c]


def test_external_drop_extends_pending_batch_and_keeps_choices(window, tmp_path, qtbot):
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    from PySide6.QtWidgets import QApplication

    a = image(tmp_path, "a.png")
    b = image(tmp_path, "folder/b.png")
    c = image(tmp_path, "c.png")
    view = window.view
    group = view.add_group("Album", [a], {})
    group.selected_template = "Custom"
    view.queue.set_covers([a], True)
    window.separate.setChecked(True)
    model = view.model()
    index = model.index(0, 0, model.index(0, 0))
    view.setCurrentIndex(index)
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(p) for p in (str(Path(b).parent), c, a)])
    point = QPointF(view.visualRect(index).center())
    for kind in (QDragEnterEvent, QDropEvent):
        event = kind(point, Qt.CopyAction | Qt.MoveAction, data, Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(view.viewport(), event)
        assert event.isAccepted() and event.dropAction() == Qt.CopyAction
    qtbot.waitUntil(lambda: not window.imports.busy)
    assert view.groups == [group] and group.files == group.batch.pending() == [a, b, c]
    assert view.selected_paths() == [a] and group.cover_filepaths() == [a]
    assert group.selected_template == "Custom"
    assert "Images added: 2" in window.feedback.imports.toPlainText()
    assert "Duplicates skipped: 1" in window.feedback.imports.toPlainText()
    assert all(view.queue.rows[p].preview is not None for p in (b, c))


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
