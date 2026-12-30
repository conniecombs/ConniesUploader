# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Beta checks for credential editing and settings recovery with isolated stores."""

from unittest.mock import Mock

import pytest
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QLineEdit, QMessageBox, QPushButton, QTabWidget

from modules import config
from modules.credentials_manager import CredentialsManager
from modules.settings_manager import SettingsManager
from modules.ui_qt.credentials import CredentialsDialog
from modules.ui_qt.diagnostics import DiagnosticsDialog, recovery_details
from tests_qt.test_settings import choose


@pytest.mark.parametrize(
    "service, key",
    [
        ("imx.to", "imx_api"),
        ("vipr.im", "vipr_user"),
        ("imgur.com", "imgur_client_id"),
        ("imagebam.com", "imagebam_user"),
    ],
)
def test_host_credentials_open_on_the_selected_host(window, service, key, monkeypatch):
    choose(window.host, service)

    def inspect(dialog):
        page = dialog.findChild(QTabWidget).currentWidget()
        assert page.isAncestorOf(dialog.fields[key])
        assert "vg_user" not in dialog.fields
        assert dialog.fields["imgur_access_token"].echoMode() == QLineEdit.Password
        return QDialog.Rejected

    monkeypatch.setattr(CredentialsDialog, "exec", inspect)
    window._credentials()


def test_keyring_failure_reveals_failed_edit_and_retry_skips_saved_fields(qtbot, monkeypatch):
    credentials = {"imx_pass": " untouched ", "vg_user": "forum"}
    dialog = CredentialsDialog(credentials)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.fields["vipr_user"].setText("login")
    dialog.fields["vipr_pass"].setText("example")
    save = Mock(side_effect=[None, OSError("private failure"), None])
    monkeypatch.setattr(CredentialsManager, "save_all_credentials", save)
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    dialog._save()
    assert dialog.isVisible() and dialog.fields["vipr_pass"].isVisible()
    assert "private failure" not in str(warning.call_args)
    assert "already been saved" in warning.call_args.args[2]
    assert credentials == {"imx_pass": " untouched ", "vg_user": "forum", "vipr_user": "login"}
    dialog._save()
    assert dialog.result() == QDialog.Accepted
    assert [call.args[0] for call in save.call_args_list] == [
        {"vipr_user": "login"},
        {"vipr_pass": "example"},
        {"vipr_pass": "example"},
    ]


def test_saving_after_unbacked_recovery_requires_explicit_consent(window, tmp_path, monkeypatch):
    path = tmp_path / "user_settings.json"
    path.write_bytes(b"broken")
    monkeypatch.setattr(config, "SETTINGS_FILE", str(path))
    monkeypatch.setattr(config, "LEGACY_SETTINGS_FILE", "")
    window.store = SettingsManager()
    monkeypatch.setattr(window.store, "_backup_unreadable_file", lambda: None)
    window.store.load()
    ask = Mock(side_effect=[QMessageBox.No, QMessageBox.Yes])
    monkeypatch.setattr(QMessageBox, "question", ask)
    window._save_preferences()
    assert path.read_bytes() == b"broken"
    assert ask.call_args.args[-1] == QMessageBox.No
    window._save_preferences()
    assert path.read_bytes() != b"broken"
    window._save_preferences()
    assert ask.call_count == 2


def test_failed_preference_write_keeps_recovery_warning(window, monkeypatch):
    window.store.get_recovery_issue = lambda: {"backup_path": None}
    window.store.save.side_effect = PermissionError()
    ask = Mock(side_effect=[QMessageBox.Yes, QMessageBox.No])
    monkeypatch.setattr(QMessageBox, "question", ask)
    window._save_preferences()
    window._save_preferences()
    assert ask.call_count == 2
    window.store.save.assert_called_once()


def test_recovery_actions_only_open_manager_paths(window, tmp_path, monkeypatch):
    folder = tmp_path / "Private settings 日本語"
    folder.mkdir()
    backup = tmp_path / "private templates.bak"
    backup.write_bytes(b"broken")
    window.store.get_recovery_issue = lambda: {"filepath": str(folder / "settings.json")}
    monkeypatch.setattr(
        window.templates,
        "get_recovery_issue",
        lambda: {"backup_path": str(backup), "error": "https://example.invalid"},
    )
    window.tools.recovery = recovery_details(window.store, window.templates)
    dialog = DiagnosticsDialog(window, recovery=True)
    buttons = {b.accessibleName(): b for b in dialog.findChildren(QPushButton)}
    assert "Open settings backup" not in buttons
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    for action in ("Open settings folder", "Open templates backup", "Open templates folder"):
        buttons[action].click()
    assert all(url.isLocalFile() for url in opened)
    assert [url.toLocalFile() for url in opened] == [
        p.as_posix() for p in (folder, backup, tmp_path)
    ]
    backup.unlink()
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    buttons["Open templates backup"].click()
    warning.assert_called_once()
    assert len(opened) == 3
    report = DiagnosticsDialog(window)
    assert "private" not in report.text.lower() and "example.invalid" not in report.text
    assert all("Open " not in b.accessibleName() for b in report.findChildren(QPushButton))


def test_retired_keyring_entries_are_never_accessed(qtbot, monkeypatch):
    read, write, delete = Mock(return_value=""), Mock(), Mock()
    monkeypatch.setattr("keyring.get_password", read)
    monkeypatch.setattr("keyring.set_password", write)
    monkeypatch.setattr("keyring.delete_password", delete)
    account = CredentialsManager.load_all_credentials()
    assert all("turbo" not in call.args[0] for call in read.call_args_list)
    CredentialsManager.save_all_credentials({"turbo_user": "user", "turbo_pass": "secret"})
    dialog = CredentialsDialog(account)
    qtbot.addWidget(dialog)
    assert not {"turbo_user", "turbo_pass"}.intersection(dialog.fields)
    write.assert_not_called()
    delete.assert_not_called()
