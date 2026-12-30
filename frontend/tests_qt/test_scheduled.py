# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Exercise real Qt date, preview and manager controls with isolated posting data."""

from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import QDialog, QMessageBox

from modules import viper_storage
from modules.ui_qt.scheduled import SchedulePostDialog, ScheduledPostsDialog


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(viper_storage, "_USER_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(viper_storage, "SCHEDULED_POSTS_FILE", str(tmp_path / "posts.json"))
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    return warning


def test_schedule_validates_thread_and_future_time_and_returns_utc(qtbot, isolated):
    targets = {"Invalid": "broken", "Legacy": {"url": "https://vipergirls.to/threads/75"}}
    dialog = SchedulePostDialog("exact\n[URL]text[/URL]\n", targets)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.preview.isReadOnly()
    assert dialog.thread.currentIndex() == -1
    dialog.schedule.click()
    assert "Select" in isolated.call_args.args[2]
    dialog.thread.setCurrentText("Invalid")
    dialog.schedule.click()
    assert "invalid" in isolated.call_args.args[2]
    dialog.thread.setCurrentText("Legacy")
    dialog.when.setDateTime(QDateTime.currentDateTime().addDays(-1))
    dialog.schedule.click()
    assert "future" in isolated.call_args.args[2]
    assert dialog.post is None
    dialog.preset(12)
    timestamp = dialog.when.dateTime().toSecsSinceEpoch()
    dialog.schedule.click()
    assert dialog.result() == QDialog.Accepted
    assert dialog.post == {
        "thread_id": "75",
        "thread_name": "Legacy",
        "message": "exact\n[URL]text[/URL]\n",
        "scheduled_time": datetime.fromtimestamp(timestamp, timezone.utc).isoformat(),
    }
    assert not viper_storage.load_scheduled_posts()


def test_empty_message_cannot_be_scheduled(qtbot, isolated):
    dialog = SchedulePostDialog(" ", {"Legacy": "317"})
    qtbot.addWidget(dialog)
    dialog.thread.setCurrentIndex(0)
    dialog.schedule.click()
    assert "empty" in isolated.call_args.args[2]
    assert dialog.post is None


@pytest.fixture
def manager(qtbot):
    viper_storage.add_scheduled_post(
        {
            "id": "01",
            "thread_name": "Example",
            "thread_id": "31",
            "scheduled_time": "2036-06-15T14:00:00+00:00",
            "message": "Upcoming",
        }
    )
    dialog = ScheduledPostsDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def test_cancel_pending_removes_row_only_after_confirmation(manager, monkeypatch):
    assert manager.preview.toPlainText() == "Upcoming"
    assert manager.cancel_button.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.No)
    manager.cancel_button.click()
    assert len(viper_storage.load_scheduled_posts()) == 1
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.Yes)
    manager.cancel_button.click()
    assert not viper_storage.load_scheduled_posts()
    assert not manager.cancel_button.isEnabled()
    assert manager.rows.topLevelItemCount() == 0
    assert manager.preview.toPlainText() == ""


def test_cancel_race_keeps_unconfirmed_and_explains_manual_check(manager, isolated):
    viper_storage.set_scheduled_post_status("01", "unconfirmed", "Unknown reply")
    manager.cancel_button.click()
    assert isolated.call_args.args[1] == "Post already changed"
    assert not manager.cancel_button.isEnabled()
    assert manager.selected()["status"] == "unconfirmed"
    assert "Check the thread" in manager.details.text()
    assert "Unknown reply" in manager.details.text()


def test_cancel_cannot_remove_replacement_with_the_same_id(manager, isolated):
    replacement = dict(manager.selected(), message="A different post")
    viper_storage.add_scheduled_post(replacement)
    manager.cancel_button.click()
    assert isolated.call_args.args[1] == "Post already changed"
    assert viper_storage.load_scheduled_posts() == [replacement]
    assert manager.preview.toPlainText() == "A different post"
    assert manager.cancel_button.isEnabled()


def test_cancel_surfaces_persistence_error_without_dropping_the_row(manager, isolated, monkeypatch):
    monkeypatch.setattr(
        viper_storage, "save_scheduled_posts", Mock(side_effect=OSError("Read only"))
    )
    manager.cancel_button.click()
    assert "Read only" in isolated.call_args.args[2]
    assert manager.cancel_button.isEnabled()
    assert manager.rows.topLevelItemCount() == 1
    assert viper_storage.load_scheduled_posts()[0]["status"] == "pending"


def test_retired_cover_is_held_without_changing_a_scheduled_post(manager):
    (post,) = viper_storage.load_scheduled_posts()
    post["cover_thumbnail"] = "https://t1.turboimg.net/a.jpg"
    viper_storage.save_scheduled_posts([post])
    manager.refresh()
    assert manager.rows.topLevelItem(0).text(1) == "ON HOLD"
    assert manager.preview.toPlainText() == post["message"]
    assert post["cover_thumbnail"] in manager.details.text()
    assert manager.cancel_button.isEnabled()
    assert viper_storage.load_scheduled_posts() == [post]
    viper_storage.set_scheduled_post_status("01", "posted")
    manager.refresh()
    assert manager.rows.topLevelItem(0).text(1) == "POSTED"
    assert not manager.cancel_button.isEnabled()


def test_schedule_retired_links_preserves_original_preview(qtbot, isolated):
    text = "Original [URL]https://turboimagehost.com/p/old[/URL]"
    dialog = SchedulePostDialog(text, {"Legacy": "317"})
    qtbot.addWidget(dialog)
    dialog.thread.setCurrentIndex(0)
    dialog.schedule.click()
    assert "TurboImageHost" in isolated.call_args.args[2]
    assert dialog.preview.toPlainText() == text and dialog.post is None
