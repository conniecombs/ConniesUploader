# SPDX-License-Identifier: MIT
"""Explicit saves, appearance and monitor-safe layout on real Qt widgets."""

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QCheckBox, QMainWindow, QSplitter, QWidget

from modules.ui_qt.desktop import DEFAULT_PANES, DEFAULT_SIZE, DesktopPreferences, _set_appearance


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
