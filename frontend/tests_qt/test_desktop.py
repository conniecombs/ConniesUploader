# SPDX-License-Identifier: MIT
"""Explicit saves, appearance and monitor-safe layout on real Qt widgets."""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QSystemTrayIcon,
    QWidget,
)

from modules.ui_qt.desktop import DEFAULT_PANES, DEFAULT_SIZE, DesktopPreferences, _set_appearance
from modules.ui_qt.settings import HostSettings


@pytest.fixture(autouse=True)
def restore_system_appearance():
    yield
    _set_appearance("System")


@pytest.fixture
def make_desktop(qtbot):
    def make(settings=None, *, tray_available=True):
        win = QMainWindow()
        qtbot.addWidget(win)
        win.settings = settings or {}
        win.setMinimumSize(300, 200)
        win.resize(*DEFAULT_SIZE)
        win.splitter = QSplitter()
        win.setCentralWidget(win.splitter)
        win.splitter.addWidget(QWidget())
        win.splitter.addWidget(QWidget())
        win.splitter.setStretchFactor(1, 1)
        win.splitter.setSizes(DEFAULT_PANES)
        win.to_tray = QCheckBox()
        win.to_tray.setEnabled(tray_available)
        win.statusBar().addPermanentWidget(win.to_tray)
        win.desktop = DesktopPreferences(win)
        win.desktop.add_view_menu(win.menuBar().addMenu("&View"))
        win.show()
        return win

    return make


def test_live_appearance_and_explicit_save(window, qtbot):
    system = QApplication.palette().window().color()
    desktop = window.desktop
    choices = {action.data(): action for action in desktop.modes.actions()}
    assert desktop.modes.checkedAction() == choices["System"]
    for name, dark in (("Dark", True), ("Light", False)):
        choices[name].trigger()
        qtbot.waitUntil(lambda: (window.palette().window().color().lightness() < 128) is dark)
        assert (window.palette().text().color().lightness() < 128) is not dark
        assert desktop.preferences()["appearance_mode"] == name
    window.store.save.assert_not_called()
    window._save_preferences()
    saved = window.store.save.call_args.args[0]
    assert saved["appearance_mode"] == "Light"
    assert saved["qt_window"] and saved["qt_sidebar_width"] > 0
    assert saved["qt_close_to_tray"] is False
    choices["System"].trigger()
    qtbot.waitUntil(lambda: window.palette().window().color() == system)
    window.feedback.hide()
    desktop.reset_action.trigger()
    assert window.feedback.isVisible()
    assert window.store.save.call_count == 1


def test_window_geometry_splitter_and_tray_round_trip(make_desktop):
    original = make_desktop({"appearance_mode": "dark"})
    original.setGeometry(90, 90, 570, 370)
    original.splitter.setSizes([238, 500])
    original.to_tray.setChecked(True)
    settings = original.desktop.preferences()
    assert settings["appearance_mode"] == "Dark"
    restored = make_desktop(settings)
    assert restored.geometry() == original.geometry()
    assert restored.splitter.sizes() == original.splitter.sizes()
    assert restored.to_tray.isChecked()
    assert restored.desktop.modes.checkedAction().data() == "Dark"
    assert not restored.isMinimized()


def test_saved_layout_on_missing_monitor_and_reset(make_desktop):
    original = make_desktop()
    original.setGeometry(QRect(-30000, -30000, 530, 375))
    restored = make_desktop(original.desktop.preferences())
    screen = restored.screen().availableGeometry()
    assert screen.contains(restored.geometry())
    restored.splitter.setSizes([150, 1000])
    restored.showMaximized()
    snapshot = restored.desktop.preferences()
    maximized = make_desktop(snapshot)
    assert maximized.isMaximized()
    assert maximized.desktop.reset_action.shortcut().toString() == "Ctrl+Shift+0"
    maximized.desktop.reset_action.trigger()
    assert not maximized.isMaximized()
    assert screen.contains(maximized.geometry())
    assert maximized.splitter.sizes()[0] == DEFAULT_PANES[0]


@pytest.mark.parametrize("value", [True, -50, 10**40, "bad", "00" * 500, [], None])
def test_malformed_preferences_use_safe_defaults(make_desktop, value):
    win = make_desktop(
        {
            "qt_window": value,
            "qt_sidebar_width": value,
            "appearance_mode": value,
            "qt_close_to_tray": "true",
        }
    )
    assert win.desktop.mode == "System"
    assert win.splitter.sizes()[0] == DEFAULT_PANES[0]
    assert not win.to_tray.isChecked()
    assert not win.isFullScreen()


def test_full_screen_snapshot_resumes_in_normal_mode(make_desktop):
    previous = make_desktop()
    previous.showFullScreen()
    restored = make_desktop(previous.desktop.preferences())
    assert restored.isVisible() and not restored.isFullScreen() and not restored.isMinimized()


def test_tray_unavailable_never_hides_or_forgets_saved_preference(make_desktop):
    window = make_desktop({"qt_close_to_tray": True}, tray_available=False)
    assert not window.to_tray.isChecked()
    assert window.desktop.preferences()["qt_close_to_tray"] is True


def test_oversized_saved_window_and_sidebar_fit_available_screen(make_desktop):
    original = make_desktop()
    screen = original.screen().availableGeometry()
    original.resize(screen.size() * 2)
    saved = original.desktop.preferences()
    saved["qt_sidebar_width"] = screen.width() * 2
    restored = make_desktop(saved)
    assert screen.contains(restored.frameGeometry())
    assert all(restored.splitter.sizes())


@pytest.fixture
def tray_window(window):
    # Exercise the real close events and context menu without showing an OS tray icon.
    window.to_tray.toggled.disconnect(window.tray.setVisible)
    icon = Mock()
    icon.contextMenu.return_value = window.tray.contextMenu()
    icon.isSystemTrayAvailable.return_value = True
    icon.isVisible.return_value = True
    window.tray = icon
    window.to_tray.setEnabled(True)
    window.to_tray.setChecked(True)
    return window


def test_restore_from_tray_keeps_maximized_window(tray_window):
    win = tray_window
    win.showMaximized()
    assert not win.close() and not win.isVisible()
    win._restore(QSystemTrayIcon.Context)
    assert not win.isVisible()
    win.tray.contextMenu().actions()[0].trigger()
    assert win.isVisible() and win.isMaximized()


def test_tray_restores_window_before_opening_scheduled_posts(tray_window, monkeypatch):
    win = tray_window
    opened = []
    monkeypatch.setattr(win.tools, "scheduled", lambda: opened.append(win.isVisible()))
    assert not win.close() and not win.isVisible()
    actions = win.tray.contextMenu().actions()
    next(a for a in actions if a.text() == "Scheduled posts…").trigger()
    assert opened == [True]
    assert win.tools.scheduler is None


def test_cancelled_quit_keeps_close_to_tray_choice(tray_window, monkeypatch):
    win = tray_window
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.No)
    win.uploads.unsaved.append(object())
    assert not win.close() and not win.isVisible()
    win.quit()
    assert win.isVisible() and win.desktop.preferences()["qt_close_to_tray"]
    win.uploads.unsaved.clear()
    assert not win.close() and not win.isVisible()


@pytest.mark.parametrize("missing", ["isVisible", "isSystemTrayAvailable"])
def test_close_without_usable_tray_does_not_strand_uploader(tray_window, missing):
    getattr(tray_window.tray, missing).return_value = False
    assert tray_window.close()
    tray_window.tray.hide.assert_called_once()


def test_queue_and_output_have_distinct_accessible_names(window):
    for control, name in (
        (window.view, "Upload queue"),
        (window.output_dir, "Output folder"),
        (window.browse, "Choose output folder"),
        (window.open_button, "Open saved output folder"),
    ):
        assert QAccessible.queryAccessibleInterface(control).text(QAccessible.Name) == name
    # Qt's Linux accessibility bridge can use the selected item's text as
    # the combo box name. Keep the label and purpose discoverable there too.
    template = window.template
    assert template.accessibleName() == "Output template"
    assert any(label.buddy() is template for label in window.findChildren(QLabel))
    interface = QAccessible.queryAccessibleInterface(template)
    assert interface.text(QAccessible.Name) in (template.accessibleName(), template.currentText())
    assert (
        interface.text(QAccessible.Description) == "Choose the default template for upload output."
    )


def test_explicit_save_preserves_host_login_choices_and_hidden_gallery_option(window, qtbot):
    host = window.host
    host.auto_gallery.setChecked(True)
    for service in ("imagebam.com", "imgur.com"):
        host.service.setCurrentIndex(host.service.findData(service))
        host.anonymous.setChecked(True)
    assert not host.configuration()["auto_gallery"]
    window.store.save.assert_not_called()
    window._save_preferences()
    saved = window.store.save.call_args.args[0]
    assert saved["qt_anonymous_hosts"] == ["imagebam.com", "imgur.com"]
    restored = HostSettings(saved)
    qtbot.addWidget(restored)
    credentials = {
        "imgur_access_token": "secret",
        "imgur_client_id": "client",
        "imagebam_user": "account",
        "imagebam_pass": "secret",
        "turbo_user": "user",
    }
    assert restored.upload_credentials(credentials) == {"imgur_client_id": "client"}
    assert "qt_anonymous_hosts" not in restored.configuration()
    restored.service.setCurrentIndex(restored.service.findData("imagebam.com"))
    assert restored.upload_credentials(credentials) == {}
    assert restored.configuration()["auto_gallery"]
    restored.anonymous.setChecked(False)
    assert restored.service.findData("turboimagehost") == -1
    assert restored.upload_credentials(credentials) == {
        "imagebam_user": "account",
        "imagebam_pass": "secret",
    }
    assert restored.preferences()["qt_anonymous_hosts"] == ["imgur.com"]


@pytest.mark.parametrize("invalid", ["imgur.com", ["imx.to", {}, 1, None], True, None])
def test_login_choices_ignore_malformed_or_unsupported_values(qtbot, invalid):
    host = HostSettings({"service": "imx.to", "qt_anonymous_hosts": invalid})
    qtbot.addWidget(host)
    assert not host.anonymous.isChecked()
    assert host.preferences()["qt_anonymous_hosts"] == []
