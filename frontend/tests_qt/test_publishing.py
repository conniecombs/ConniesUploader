# SPDX-License-Identifier: MIT
"""Exercise Qt confirmation, the production poster and persistent storage with a fake forum."""

from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QDialog, QMessageBox, QPlainTextEdit

from modules import config, viper_client, viper_storage
from modules.ui_qt import uploads
from modules.ui_qt.batches import BatchOptions
from modules.ui_qt.scheduled import SchedulePostDialog
from modules.ui_qt.viper import ViperToolsDialog
from tests_qt.test_window import image


@pytest.fixture
def forum(window, monkeypatch, tmp_path):
    for key, filename in (
        ("THREADS_FILE", "threads"),
        ("POSTING_HISTORY_FILE", "history"),
        ("SCHEDULED_POSTS_FILE", "scheduled"),
    ):
        monkeypatch.setattr(viper_storage, key, str(tmp_path / f"{filename}.json"))
    monkeypatch.setattr(viper_storage, "_USER_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "POST_COOLDOWN_SECONDS", 0)
    api = Mock()
    api.login.return_value = api.post_reply.return_value = True
    monkeypatch.setattr(viper_client, "ViperGirlsAPI", lambda: api)
    window.credentials.update(vg_user="test-user", vg_pass="test-pass")
    viper_storage.save_saved_threads(
        {"Nature": viper_storage.normalize_thread_record("Nature", "12345")}
    )

    def approve(dialog):
        assert dialog.windowTitle() == "Confirm ViperGirls posting"
        preview = dialog.findChild(QPlainTextEdit).toPlainText()
        assert "Nature (thread 12345)" in preview and "https://preview.invalid" in preview
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec", approve)
    return api


def target(window, tmp_path, name):
    path = image(tmp_path, f"{name}.png")
    group = window.view.add_group(name, [path], {})
    group.selected_thread = "Nature"
    group.selected_template = "ViperGirls Gallery Post"
    return group


def test_mixed_selection_does_not_spread_target_or_template(window, tmp_path, forum, qtbot):
    a = target(window, tmp_path, "A")
    b = window.view.add_group("B", [image(tmp_path, "b.png")], {})
    dialog = BatchOptions(
        [a, b], window._configuration(), window.templates, viper_storage.load_saved_threads()
    )
    qtbot.addWidget(dialog)
    assert dialog.thread.currentData() is None
    assert dialog.template.currentData() is None
    assert "12345" in dialog.preview.toPlainText()
    dialog.batch.setCurrentIndex(1)
    assert "12345" not in dialog.preview.toPlainText()
    dialog._apply()
    assert a.selected_thread == "Nature" and not b.selected_thread
    assert a.selected_template and not b.selected_template
    assert not forum.login.called


def test_forum_checks_block_upload_before_dispatch(window, tmp_path, forum, monkeypatch):
    group = target(window, tmp_path, "A")
    window.credentials["vg_pass"] = ""
    window.start()
    assert "username and password" in window.activity.toPlainText()
    assert window.uploads.manager is None
    window.credentials["vg_pass"] = "test-pass"
    group.selected_thread = "Removed"
    window.start()
    assert "valid ViperGirls target" in window.activity.toPlainText()
    group.selected_thread = "Nature"
    monkeypatch.setattr(QDialog, "exec", lambda self: QDialog.Rejected)
    window.start()
    assert window.uploads.manager is None and not forum.login.called
    assert group.batch.pending_count == 1


def test_editing_targets_resets_only_changed_destinations(window, tmp_path, forum, monkeypatch):
    first = target(window, tmp_path, "A")
    second = target(window, tmp_path, "B")
    third = target(window, tmp_path, "C")
    second.selected_thread = "Sky"
    third.selected_thread = "Sea"
    saved = viper_storage.load_saved_threads()
    saved["Sky"] = viper_storage.normalize_thread_record("Sky", "34567")
    saved["Sea"] = viper_storage.normalize_thread_record("Sea", "56789")
    viper_storage.save_saved_threads(saved)

    def edit(dialog):
        updated = dict(dialog.targets)
        del updated["Nature"]
        updated["Sky"] = viper_storage.normalize_thread_record("Sky", "78901")
        updated["Sea"] = {**updated["Sea"], "notes": "Same destination"}
        assert dialog._commit(updated)
        return QDialog.Rejected  # Saved changes persist when Close is clicked.

    monkeypatch.setattr(ViperToolsDialog, "exec", edit)
    window.tools.viper()
    assert first.selected_thread == second.selected_thread == ""
    assert third.selected_thread == "Sea"
    assert "Do not post" in window.activity.toPlainText()
    assert not forum.login.called


def test_failed_target_edit_keeps_batch_choice(window, tmp_path, forum, monkeypatch):
    group = target(window, tmp_path, "A")

    def edit(dialog):
        monkeypatch.setattr(viper_storage, "merge_saved_threads", Mock(side_effect=OSError()))
        assert not dialog._commit({})
        return QDialog.Rejected

    monkeypatch.setattr(ViperToolsDialog, "exec", edit)
    window.tools.viper()
    assert group.selected_thread == "Nature"


def test_confirmed_upload_posts_in_queue_order_to_snapshot(window, tmp_path, forum, qtbot):
    a, b = [target(window, tmp_path, n) for n in ("First", "Second")]
    window.start()
    assert window.uploads.busy, window.activity.toPlainText()
    assert not window.tools.templates_action.isEnabled()
    # Editing the saved destination cannot redirect either post after confirmation.
    viper_storage.save_saved_threads(
        {"Nature": viper_storage.normalize_thread_record("Nature", "98765")}
    )
    manager = window.uploads.manager
    manager.finish(b.files[0])
    manager.finish(a.files[0])
    qtbot.waitUntil(lambda: not window.uploads.busy)
    calls = [c.args for c in forum.post_reply.call_args_list]
    assert "confirmed 2 of 2" in window.activity.toPlainText()
    assert [thread_id for thread_id, _ in calls] == ["12345", "12345"]
    for (_, text), group in zip(calls, [a, b]):
        assert "Nature" in text and "12345" in text and group.title + ".png" in text
        assert "preview.invalid" not in text
    assert not viper_storage.load_saved_threads()["Nature"]["last_used_at"]
    assert [p["batch_name"] for p in viper_storage.load_posting_history()] == ["First", "Second"]
    assert window.tools.templates_action.isEnabled()


@pytest.mark.parametrize("action", ["failed", "stop", "clear", "unsaved", "fallback"])
def test_only_confirmed_successes_are_posted(window, tmp_path, forum, qtbot, monkeypatch, action):
    group = target(window, tmp_path, "A")
    window.start()
    manager = window.uploads.manager
    path = group.files[0]
    if action == "failed":
        manager.event("status", path, "Failed")
    else:
        if action == "unsaved":
            writer = uploads.write_new_text_file
            monkeypatch.setattr(uploads, "write_new_text_file", Mock(side_effect=OSError("full")))
        if action == "fallback":
            monkeypatch.setattr(uploads, "render_output", Mock(side_effect=ValueError()))
        manager.finish(path)
        if action == "stop":
            window.stop()
        elif action == "clear":
            window.clear()
    qtbot.waitUntil(lambda: not window.uploads.busy)
    if action == "unsaved":
        assert window.uploads.unsaved
        monkeypatch.setattr(uploads, "write_new_text_file", writer)
        window.save_button.click()
        assert not window.uploads.unsaved
    assert not forum.login.called
    if action == "failed":
        window.retry.click()
        manager.finish(path)
        qtbot.waitUntil(lambda: not window.uploads.busy)
        forum.post_reply.assert_called_once()


def test_clear_during_post_stops_remaining_replies_and_ignores_late_finish(
    window, tmp_path, forum, qtbot
):
    first, second = [target(window, tmp_path, n) for n in ("First", "Second")]
    started, release = Event(), Event()

    def slow_reply(*args):
        started.set()
        return release.wait(timeout=5)

    forum.post_reply.side_effect = slow_reply
    window.start()
    try:
        for group in (first, second):
            window.uploads.manager.finish(group.files[0])
        qtbot.waitUntil(started.is_set)
        window.stop()
        window.uploads._apply([("status", first.files[0], "Done")])
        assert window.uploads.phase == "Stopping posts"
        window.clear()
        window.view.add_group("New", [image(tmp_path, "new.png")], {})
        window.start()
    finally:
        release.set()
    assert window.uploads.finalizers.waitForDone(3000)
    qtbot.waitUntil(lambda: len(viper_storage.load_posting_history()) == 2)
    assert window.uploads.phase == "Uploading"
    forum.post_reply.assert_called_once()
    window.clear()


def test_rejected_forum_login_records_failure_without_repeating_upload(
    window, tmp_path, forum, qtbot
):
    group = target(window, tmp_path, "A")
    forum.login.return_value = False
    window.start()
    window.uploads.manager.finish(group.files[0])
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert not forum.post_reply.called and not window.retry.isEnabled()
    assert viper_storage.load_posting_history()[0]["status"] == "failure"
    assert "confirmed 0 of 1" in window.activity.toPlainText()
    assert Path(window.uploads.files[0]).exists()


def test_schedule_requires_opt_in_and_stops_on_shutdown(
    window, tmp_path, forum, monkeypatch, qtbot
):
    assert not window.tools.scheduler and not window.schedule_button.isEnabled()
    group = window.view.add_group("One", [image(tmp_path, "one.png")], {})
    window.start()
    window.uploads.manager.finish(group.files[0])
    qtbot.waitUntil(lambda: not window.uploads.busy)

    def schedule(dialog):
        dialog.thread.setCurrentIndex(0)
        dialog._schedule()
        return dialog.result()

    monkeypatch.setattr(SchedulePostDialog, "exec", schedule)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.No)
    window.schedule_button.click()
    (post,) = viper_storage.load_scheduled_posts()
    assert post["message"] == window.uploads.texts[0] and post["status"] == "pending"
    assert not window.tools.scheduler and not forum.login.called
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    window.tools.run_action.trigger()
    worker = window.tools.scheduler
    assert worker is not None
    window.credentials["vg_user"] = "changed"
    from datetime import datetime, timedelta, timezone

    worker.process_due_posts(datetime.now(timezone.utc) + timedelta(days=1))
    qtbot.waitUntil(lambda: "Nature · posted" in window.activity.toPlainText())
    forum.login.assert_called_once_with("test-user", "test-pass")
    forum.post_reply.assert_called_once_with("12345", post["message"])
    window.shutdown()
    assert not worker._thread.is_alive()


def test_failed_gallery_finalization_keeps_output_and_blocks_post(
    window, tmp_path, forum, qtbot, monkeypatch
):
    group = target(window, tmp_path, "Gallery")
    group.gallery_service = config.PIXHOST_SERVICE_ID
    group.gallery_id = "selected"
    group.gallery_upload_hash = "private"
    group.gallery_name = "Selected gallery"
    window.host.auto_gallery.setChecked(False)
    finalize = Mock(return_value=[("Could not finalize.", "error")])
    monkeypatch.setattr(uploads, "finalize_pixhost_galleries", finalize)
    window.start()
    window.uploads.manager.finish(group.files[0])
    qtbot.waitUntil(lambda: not window.uploads.busy)
    finalize.assert_called_once_with(
        [
            {
                "gallery_hash": "selected",
                "gallery_name": "Selected gallery",
                "gallery_upload_hash": "private",
            }
        ]
    )
    assert not forum.login.called and window.copy_button.isEnabled()
    assert "No ViperGirls posts were sent" in window.activity.toPlainText()


def test_scheduled_account_locked_while_scheduler_enabled(window, forum, monkeypatch):
    from modules.ui_qt.viper import ViperToolsDialog
    from PySide6.QtWidgets import QPushButton

    seen = []

    def inspect(dialog):
        assert not dialog.test_button.isEnabled()
        credentials = next(b for b in dialog.findChildren(QPushButton) if "Credentials" in b.text())
        assert not credentials.isEnabled()
        assert dialog.search.isEnabled()
        seen.append(True)
        return QDialog.Rejected

    monkeypatch.setattr(ViperToolsDialog, "exec", inspect)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    window.tools.run_action.trigger()
    window.tools.viper()
    window.tools.run_action.trigger()
    assert not window.tools.scheduler and seen == [True]


def test_rendered_turbo_link_is_saved_without_automatic_post(window, tmp_path, forum, qtbot):
    group = target(window, tmp_path, "Older")
    link = "[img]https://s1.turboimg.net/thumbnail.png[/img]"
    window.templates.templates[group.selected_template] += "\n" + link
    window.start()
    window.uploads.manager.finish(group.files[0])
    qtbot.waitUntil(lambda: not window.uploads.busy)
    forum.post_reply.assert_not_called()
    assert "Review TurboImageHost" in window.activity.toPlainText()
    assert link in window.uploads.texts[0]
    assert window.uploads.files
