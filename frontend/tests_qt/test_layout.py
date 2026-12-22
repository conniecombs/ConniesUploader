# SPDX-License-Identifier: MIT
"""Exercise the production layout with reduced logical space and keyboard input."""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QFont, QKeySequence
from PySide6.QtWidgets import QApplication, QPushButton

from modules.ui_qt import explorer, window as window_module


def _inside(widget, parent):
    bounds = QRect(widget.mapTo(parent, QPoint()), widget.size())
    return parent.rect().contains(bounds)


@pytest.mark.parametrize("width,height,points", [(620, 480, 10), (800, 600, 14), (1240, 740, 9)])
def test_actions_remain_accessible_with_narrow_windows_and_large_fonts(
    window, qtbot, width, height, points
):
    font = QFont(window.font())
    font.setPointSize(points)
    window.setFont(font)
    window.resize(width, height)
    window.uploads.unsaved.append(object())
    window.refresh()
    window.feedback.setCurrentWidget(window.feedback.checks)
    window.feedback.fix_button.show()

    def fits():
        for button in window.findChildren(QPushButton):
            if button.isVisible() and (
                not _inside(button, button.parentWidget())
                or button.width() < button.minimumSizeHint().width()
            ):
                return False
        return (
            window.feedback.tabBar().width() >= window.feedback.tabBar().minimumSizeHint().width()
            and _inside(window.feedback.cornerWidget(), window.feedback)
        )

    qtbot.waitUntil(fits)
    # At very large font scales Qt may need scrolling. Focusing the action
    # must bring it into view without mouse input.
    window.save_button.setFocus(Qt.TabFocusReason)
    qtbot.waitUntil(lambda: _inside(window.save_button, window.centralWidget().viewport()))
    window.uploads.unsaved.clear()


def test_compact_layout_does_not_replace_sidebar_width_with_pane_height(window, qtbot):
    window.resize(1500, 750)
    qtbot.waitUntil(lambda: window.splitter.orientation() == Qt.Horizontal)
    window.splitter.moveSplitter(380, 1)
    width = window.splitter.sizes()[0]
    window.resize(560, 500)
    qtbot.waitUntil(lambda: window.splitter.orientation() == Qt.Vertical)
    assert window.desktop.preferences()["qt_sidebar_width"] == width
    assert _inside(window.sidebar, window.splitter)
    assert not window.sidebar.geometry().intersects(window.view.parentWidget().geometry())
    window.resize(1500, 750)
    qtbot.waitUntil(lambda: window.splitter.sizes()[0] == width)


def test_cycle_panes_skips_hidden_reports_and_disabled_settings(window, qtbot):
    window.view.setFocus()
    qtbot.keyClick(window.view, Qt.Key_F6)
    assert window.feedback.currentWidget().hasFocus()
    qtbot.keyClick(window.feedback.currentWidget(), Qt.Key_F6)
    assert window.host.service.hasFocus()
    qtbot.keyClick(window.host.service, Qt.Key_F6, Qt.ShiftModifier)
    assert window.feedback.currentWidget().hasFocus()
    window.feedback.hide()
    window.view.setFocus()
    qtbot.keyClick(window.view, Qt.Key_F6, Qt.ShiftModifier)
    assert window.host.service.hasFocus()
    window.sidebar.setEnabled(False)
    window.view.setFocus()
    qtbot.keyClick(window.view, Qt.Key_F6)
    assert window.view.hasFocus()


def test_mnemonics_reveal_scrolled_settings_and_output(window, qtbot):
    window.resize(560, 500)
    qtbot.waitUntil(lambda: window.splitter.orientation() == Qt.Vertical)
    for key, control in (
        (Qt.Key_M, window.template),
        (Qt.Key_D, window.mode),
        (Qt.Key_O, window.output_dir),
    ):
        window.view.setFocus()
        if QKeySequence.mnemonic("Te&mplate").isEmpty():
            # Some native platforms disable label shortcuts. Check the same
            # scrolling behavior for keyboard focus on those platforms.
            control.setFocus(Qt.TabFocusReason)
        else:
            qtbot.keyClick(window.view, key, Qt.AltModifier)
        assert control.hasFocus()
        # Wrapping the toolbars can change the scroll ranges on a later
        # layout pass, even after the splitter has switched orientation.
        qtbot.waitUntil(
            lambda: _inside(control, window.centralWidget().viewport())
            and (
                not window.sidebar.isAncestorOf(control)
                or _inside(control, window.sidebar.viewport())
            )
        )


def test_focused_template_stays_visible_when_settings_collapse(window, qtbot):
    window.resize(1280, 800)
    window.template.setFocus()
    qtbot.waitUntil(lambda: _inside(window.template, window.sidebar.viewport()))
    window.resize(560, 460)
    qtbot.waitUntil(
        lambda: window.splitter.orientation() == Qt.Vertical
        and _inside(window.template, window.sidebar.viewport())
        and _inside(window.template, window.centralWidget().viewport())
    )
    assert window.template.hasFocus()


def test_close_checks_native_shell_even_if_qt_reports_a_tray(window, monkeypatch):
    monkeypatch.setattr(window_module, "sys", Mock(platform="win32"))
    monkeypatch.setattr(QApplication, "platformName", lambda: "windows")
    monkeypatch.setattr(explorer, "shell_tray_available", lambda: False)
    window.to_tray.toggled.disconnect(window.tray.setVisible)
    window.tray = Mock()
    window.tray.isSystemTrayAvailable.return_value = True
    window.tray.isVisible.return_value = True
    window.to_tray.setEnabled(True)
    window.to_tray.setChecked(True)
    assert window.close()
    window.tray.hide.assert_called_once()
