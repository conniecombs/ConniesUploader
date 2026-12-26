# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""ViperGirls widget operations using temporary stores and a fake login/title service."""

import json
from threading import Event, get_ident
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QMessageBox

from modules import viper_client, viper_storage
from modules.credentials_manager import CredentialsManager
from modules.ui_qt.viper import PostingHistoryDialog, ViperToolsDialog


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(viper_storage, "_USER_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(viper_storage, "THREADS_FILE", str(tmp_path / "targets.json"))
    monkeypatch.setattr(viper_storage, "POSTING_HISTORY_FILE", str(tmp_path / "history.json"))
    monkeypatch.setattr(viper_storage, "SCHEDULED_POSTS_FILE", str(tmp_path / "scheduled.json"))
    monkeypatch.setattr(viper_client, "fetch_thread_title", lambda url: "")
    monkeypatch.setattr(viper_client, "ViperGirlsAPI", Mock(side_effect=AssertionError))
    monkeypatch.setattr(
        CredentialsManager, "save_all_credentials", Mock(side_effect=AssertionError)
    )


@pytest.fixture
def tools(qtbot):
    dialog = ViperToolsDialog({})
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def save(qtbot, tools):
    tools.save_button.click()
    qtbot.waitUntil(lambda: tools.task is None)


def test_target_reload_preserves_choices_on_read_error(qtbot, monkeypatch):
    load = Mock(side_effect=viper_storage.ThreadTargetError("Could not read targets"))
    monkeypatch.setattr(viper_storage, "load_saved_threads", load)
    dialog = ViperToolsDialog({})
    qtbot.addWidget(dialog)
    assert not dialog.open_button.isEnabled()
    assert "Could not read targets" in dialog.status.text()
    removed = []
    dialog.destinations_removed.connect(removed.append)
    record = viper_storage.normalize_thread_record("Birds", "789")
    load.side_effect = [
        {"Birds": record},
        viper_storage.ThreadTargetError("Could not read targets"),
        {},
    ]
    dialog.reload()
    dialog.reload()
    assert "Birds" in dialog.targets and not removed
    dialog.reload()
    assert removed == [{"Birds"}]


def test_credentials_and_login_use_the_shared_dict_and_off_thread_client(tools, qtbot, monkeypatch):
    writes = {}
    monkeypatch.setattr(CredentialsManager, "save_all_credentials", writes.update)
    assert not tools.test_button.isEnabled()

    def enter_credentials():
        dialog = QApplication.activeModalWidget()
        assert set(dialog.fields) == {"vg_user", "vg_pass"}
        assert dialog.fields["vg_pass"].echoMode() == QLineEdit.Password
        dialog.fields["vg_user"].setText("  sample ")
        dialog.fields["vg_pass"].setText("example")
        dialog._save()

    QTimer.singleShot(0, enter_credentials)
    tools.edit_credentials()
    assert writes == tools.credentials == {"vg_user": "sample", "vg_pass": "example"}
    assert tools.test_button.isEnabled()
    calls = []
    api = Mock()
    api.login.side_effect = lambda *args: calls.append((get_ident(), args)) or True
    monkeypatch.setattr(viper_client, "ViperGirlsAPI", lambda: api)
    tools.test_button.click()
    qtbot.waitUntil(lambda: tools.task is None)
    assert calls[0][0] != get_ident()
    assert calls[0][1] == ("sample", "example")
    assert "succeeded" in tools.status.text()
    api.login.side_effect = OSError("example")
    tools.test_button.click()
    qtbot.waitUntil(lambda: tools.task is None)
    assert "Could not" in tools.status.text()
    assert "example" not in tools.status.text()


def test_target_add_edit_search_refresh_and_delete(tools, qtbot, monkeypatch):
    tools.url.setText("threads/134")
    tools.name.setText("Unlisted")
    tools.tags.setText("photos, promo, photos")
    tools.notes.setText("Reminder")
    save(qtbot, tools)
    stored = viper_storage.load_saved_threads()
    assert stored["Unlisted"]["tags"] == ["photos", "promo"]
    tools.rows.setCurrentItem(tools.rows.topLevelItem(0))
    tools.check_button.click()
    assert "134" in tools.status.text()
    tools.edit_button.click()
    assert tools.notes.text() == "Reminder"
    tools.notes.setText("Updated")
    viper_storage.mark_thread_target_used("Unlisted", "2026-12-01T10:00:00+00:00")
    save(qtbot, tools)
    updated = viper_storage.load_saved_threads()["Unlisted"]
    assert updated["notes"] == "Updated"
    assert updated["last_used_at"] == "2026-12-01T10:00:00+00:00"

    tools.url.setText("151")
    tools.name.setText("Second")
    save(qtbot, tools)
    tools.rows.selectAll()
    tools.search.setText("Promo")
    assert tools.selected() == ["Unlisted"]
    fetch = Mock(return_value="New title")
    monkeypatch.setattr(viper_client, "fetch_thread_title", fetch)
    tools.refresh_button.click()
    qtbot.waitUntil(lambda: tools.task is None)
    fetch.assert_called_once_with("https://vipergirls.to/threads/134")
    assert set(viper_storage.load_saved_threads()) == {"New title", "Second"}
    tools.rows.selectAll()
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    tools.delete_button.click()
    assert list(viper_storage.load_saved_threads()) == ["Second"]


def test_reject_invalid_and_duplicate_target(tools, qtbot, monkeypatch):
    tools.url.setText("https://other.invalid/threads/123")
    save(qtbot, tools)
    assert not viper_storage.load_saved_threads()
    assert "Only ViperGirls" in tools.status.text()
    tools.url.setText("123")
    save(qtbot, tools)
    question = Mock(return_value=QMessageBox.No)
    monkeypatch.setattr(QMessageBox, "question", question)
    tools.url.setText("123")
    save(qtbot, tools)
    question.assert_called_once()
    assert len(viper_storage.load_saved_threads()) == 1


def test_conflicting_target_updates_are_rejected_even_after_search(tools, qtbot):
    tools.url.setText("101")
    tools.name.setText("One")
    save(qtbot, tools)
    tools.rows.setCurrentItem(tools.rows.topLevelItem(0))
    tools.edit_button.click()
    tools.search.setText("different")
    tools.notes.setText("My edit")
    other = viper_storage.load_saved_threads()
    other["One"]["notes"] = "Other edit"
    viper_storage.save_saved_threads(other)
    save(qtbot, tools)
    assert "changed" in tools.status.text()
    assert tools.notes.text() == "My edit"
    assert viper_storage.load_saved_threads()["One"]["notes"] == "Other edit"


@pytest.mark.parametrize("cancel", ["stop", "close"])
def test_late_title_result_does_not_write_after_cancellation(tools, qtbot, monkeypatch, cancel):
    started, release = Event(), Event()

    def fetch(url):
        started.set()
        release.wait(5)
        return "Late title"

    monkeypatch.setattr(viper_client, "fetch_thread_title", fetch)
    tools.url.setText("77")
    tools.save_button.click()
    try:
        qtbot.waitUntil(started.is_set)
        assert not tools.save_button.isEnabled()
        if cancel == "stop":
            tools.stop_button.click()
        else:
            tools.close()
        assert tools.task is None
    finally:
        release.set()
    assert QThreadPool.globalInstance().waitForDone(3000)
    QApplication.processEvents()
    assert not viper_storage.load_saved_threads()


def test_import_skip_duplicate_and_export_only_selected(tools, qtbot, tmp_path, monkeypatch):
    tools.url.setText("122")
    tools.name.setText("A")
    save(qtbot, tools)
    source = tmp_path / "incoming.json"
    source.write_text(json.dumps({"A": "999", "B": "888"}), encoding="utf-8")
    destination = tmp_path / "out.json"
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.No)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(destination), ""))
    tools.import_button.click()
    assert viper_storage.load_saved_threads()["A"]["thread_id"] == "122"
    tools.search.setText("888")
    tools.rows.selectAll()
    tools.export_button.click()
    exported = json.loads(destination.read_text(encoding="utf-8"))
    assert list(exported["targets"]) == ["B"]
    assert exported["targets"]["B"]["thread_id"] == "888"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *args: (viper_storage.THREADS_FILE, "")
    )
    tools.export_button.click()
    assert set(viper_storage.load_saved_threads()) == {"A", "B"}


def test_history_preview_copy_open_safe_url_and_clear(qtbot, monkeypatch):
    viper_storage.append_posting_history({"status": "success", "target_name": "Earlier"})
    viper_storage.append_posting_history(
        {
            "status": "failed",
            "error": "Try later",
            "post_text": "<b>ordinary text</b>",
            "target_name": "Latest",
            "thread_id": "456",
            "target_url": "file:///wrong",
        }
    )
    history = PostingHistoryDialog()
    qtbot.addWidget(history)
    history.show()
    assert history.preview.isReadOnly()
    assert history.preview.toPlainText() == "<b>ordinary text</b>"
    assert history.selected()["target_name"] == "Latest"
    clipboard, opened = Mock(), Mock(return_value=True)
    monkeypatch.setattr(QApplication, "clipboard", lambda: clipboard)
    monkeypatch.setattr(QDesktopServices, "openUrl", opened)
    history.copy_post.click()
    clipboard.setText.assert_called_with("<b>ordinary text</b>")
    history.copy_error.click()
    clipboard.setText.assert_called_with("Try later")
    history.open_button.click()
    assert opened.call_args.args[0].toString() == "https://vipergirls.to/threads/456"
    history.rows.setCurrentItem(history.rows.topLevelItem(1))
    assert not history.copy_error.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.No)
    history.clear_button.click()
    assert len(viper_storage.load_posting_history()) == 2
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    history.clear_button.click()
    assert not viper_storage.load_posting_history()
    assert not history.preview.toPlainText()
    assert not history.copy_post.isEnabled()
