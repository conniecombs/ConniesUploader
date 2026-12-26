# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Desktop settings for the Qt window. Saving remains an explicit action."""

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt
from PySide6.QtGui import QActionGroup, QColor, QPalette
from PySide6.QtWidgets import QApplication, QBoxLayout, QHBoxLayout, QStyle, QWidget

DEFAULT_SIZE = (1190, 800)
DEFAULT_PANES = (330, 810)
STACKED_PANES = (120, 420)
_SCHEMES = {
    "System": Qt.ColorScheme.Unknown,
    "Light": Qt.ColorScheme.Light,
    "Dark": Qt.ColorScheme.Dark,
}


def _set_appearance(mode):
    # Use native window decoration and controls when the platform supports
    # the requested scheme. A zero override mask restores the system palette.
    scheme = _SCHEMES[mode]
    hints = QApplication.styleHints()
    hints.setColorScheme(scheme)
    QApplication.setPalette(QPalette())
    if scheme == Qt.ColorScheme.Unknown:
        return

    # Some platform plugins ignore explicit schemes. Give them readable
    # widget colours while keeping their own focus, icon and layout metrics.
    dark = mode == "Dark"
    palette = QPalette()
    if (palette.window().color().lightness() < 128) == dark:
        return
    for role, light_color, dark_color in (
        (QPalette.Window, "#f2f2f2", "#242424"),
        (QPalette.Button, "#ededed", "#353535"),
        (QPalette.Base, "#ffffff", "#191919"),
        (QPalette.AlternateBase, "#f5f5f5", "#303030"),
        (QPalette.Highlight, "#185eb5", "#245e9f"),
        (QPalette.HighlightedText, "#ffffff", "#ffffff"),
        (QPalette.PlaceholderText, "#686868", "#b4b4b4"),
        (QPalette.Link, "#185eb5", "#88bcff"),
    ):
        palette.setColor(role, QColor(dark_color if dark else light_color))
    for role in (QPalette.WindowText, QPalette.ButtonText, QPalette.Text):
        palette.setColor(role, QColor("#f4f4f4" if dark else "#202020"))
        palette.setColor(QPalette.Disabled, role, QColor("#9c9c9c" if dark else "#797979"))
    QApplication.setPalette(palette)


class ControlRow(QWidget):
    """Keep related controls together and wrap at their native minimum widths."""

    def __init__(self, parent):
        super().__init__()
        self.row = QBoxLayout(QBoxLayout.LeftToRight, self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.left, self.right = QHBoxLayout(), QHBoxLayout()
        self.row.addLayout(self.left)
        self.row.addLayout(self.right)
        parent.addWidget(self)

    def minimumSizeHint(self):
        # Let the splitter shrink the row before deciding whether to wrap.
        return QSize(
            max(self.left.minimumSize().width(), self.right.minimumSize().width()),
            self.row.minimumSize().height(),
        )

    def event(self, event):
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest):
            needed = self.left.minimumSize().width() + self.right.minimumSize().width()
            wrapped = self.width() < needed + self.row.spacing()
            direction = QBoxLayout.TopToBottom if wrapped else QBoxLayout.LeftToRight
            if self.row.direction() != direction:
                self.row.setDirection(direction)
                self.updateGeometry()
        return super().event(event)


class DesktopPreferences(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        settings = window.settings
        mode = settings.get("appearance_mode")
        mode = mode.strip().capitalize() if isinstance(mode, str) else ""
        self.mode = mode if mode in _SCHEMES else "System"
        _set_appearance(self.mode)
        self.tray_requested = settings.get("qt_close_to_tray") is True
        window.to_tray.setChecked(self.tray_requested and window.to_tray.isEnabled())
        window.splitter.setChildrenCollapsible(False)
        self._restore_layout(settings)
        window.splitter.splitterMoved.connect(self._remember_width)

    def add_view_menu(self, menu):
        appearance = menu.addMenu("&Appearance")
        self.modes = QActionGroup(self)
        for mode in _SCHEMES:
            action = appearance.addAction(mode)
            action.setCheckable(True)
            action.setData(mode)
            self.modes.addAction(action)
            action.setChecked(mode == self.mode)
        self.modes.triggered.connect(self._change_mode)
        self.reset_action = menu.addAction("Reset &layout", self.reset_layout)
        self.reset_action.setShortcut("Ctrl+Shift+0")

    def _change_mode(self, action):
        self.mode = action.data()
        _set_appearance(self.mode)

    def _workspace(self, screen=None):
        window = self.window
        area = (screen or window.screen()).availableGeometry()
        # Reserve the title bar even before the first show, when frame sizes
        # are unknown. Small screens can be narrower than the normal minimum.
        title = window.style().pixelMetric(QStyle.PM_TitleBarHeight)
        bounds = area.adjusted(4, title + 4, -4, -4)
        window.setMinimumSize(window.minimumSize().boundedTo(bounds.size()))
        return bounds

    def _restore_layout(self, settings):
        window = self.window
        encoded = settings.get("qt_window")
        restored = False
        if isinstance(encoded, str) and 0 < len(encoded) <= 512:
            try:
                # Qt checks screen availability, scaling and the saved bounds.
                restored = window.restoreGeometry(bytes.fromhex(encoded))
            except ValueError:
                pass
        if restored:
            # Never restart minimised, hidden in the tray or in full screen.
            window.setWindowState(window.windowState() & Qt.WindowMaximized)
        # restoreGeometry can fit the client area to the whole monitor,
        # leaving the window frame outside it. Keep the saved monitor.
        screen = QApplication.screenAt(window.geometry().center()) if restored else None
        bounds = self._workspace(screen)
        if not window.isMaximized():
            rect = window.geometry()
            rect.setSize(rect.size().boundedTo(bounds.size()))
            if restored:
                rect.moveLeft(
                    max(bounds.left(), min(rect.left(), bounds.right() - rect.width() + 1))
                )
                rect.moveTop(
                    max(bounds.top(), min(rect.top(), bounds.bottom() - rect.height() + 1))
                )
                window.setGeometry(rect)
            else:
                window.resize(rect.size())

        self.sidebar_width = DEFAULT_PANES[0]
        width = settings.get("qt_sidebar_width")
        if type(width) is int and 0 < width < bounds.width():
            self.sidebar_width = width
            window.splitter.setSizes([width, DEFAULT_PANES[1]])

    def _remember_width(self):
        split = self.window.splitter
        if split.orientation() == Qt.Horizontal:
            self.sidebar_width = split.sizes()[0]

    def fit_panes(self, size):
        window = self.window
        split = window.splitter
        layout = split.parentWidget().layout()
        short = size.height() < 600
        margin = 8 if short else 16
        layout.setContentsMargins(margin, 6 if short else 12, margin, 6 if short else 12)
        layout.setSpacing(5 if short else 10)
        window.feedback.setMinimumHeight(72 if short else 120)
        window.feedback.setMaximumHeight(100 if short else 164)
        minimum = window.sidebar.minimumWidth() + split.widget(1).minimumSizeHint().width()
        vertical = size.width() < minimum + split.handleWidth() + 2 * margin
        if vertical and split.orientation() == Qt.Horizontal:
            split.setOrientation(Qt.Vertical)
            split.setSizes(STACKED_PANES)
        elif not vertical and split.orientation() == Qt.Vertical:
            split.setOrientation(Qt.Horizontal)
            split.setSizes([self.sidebar_width, DEFAULT_PANES[1]])

    def reset_layout(self):
        self.window.showNormal()
        bounds = self._workspace()
        rect = QRect()
        rect.setSize(QSize(*DEFAULT_SIZE).boundedTo(bounds.size()))
        rect.moveCenter(bounds.center())
        self.window.setGeometry(rect)
        self.sidebar_width = DEFAULT_PANES[0]
        self.window.splitter.setSizes(
            DEFAULT_PANES if self.window.splitter.orientation() == Qt.Horizontal else STACKED_PANES
        )

    def preferences(self):
        tray = self.window.to_tray
        return {
            "appearance_mode": self.mode,
            "qt_window": bytes(self.window.saveGeometry()).hex(),
            "qt_sidebar_width": (
                self.window.splitter.sizes()[0]
                if self.window.splitter.orientation() == Qt.Horizontal
                else self.sidebar_width
            ),
            # Keep the user's choice when saving on a desktop without a tray.
            "qt_close_to_tray": tray.isChecked() if tray.isEnabled() else self.tray_requested,
        }
