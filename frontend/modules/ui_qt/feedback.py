# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Main-window activity, check reports and results. All text is displayed as plain text."""

from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMenu,
    QPlainTextEdit,
    QTabWidget,
    QToolButton,
    QWidget,
)


def copy_text(text: str) -> bool:
    """Some native backends silently ignore writes to a locked clipboard."""
    try:
        clipboard = QApplication.clipboard()
        clipboard.setText(text)
        return clipboard.text().replace("\r\n", "\n") == text.replace("\r\n", "\n")
    except (OSError, RuntimeError):
        return False


class Feedback(QTabWidget):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setMaximumHeight(164)
        self.setMinimumHeight(120)
        self.setDocumentMode(True)
        self.tabBar().setAccessibleName("Upload reports")
        self.setUsesScrollButtons(True)
        self.activity = self._page("Activity")
        self.activity.setMaximumBlockCount(200)
        self.imports = self._page("Import checks")
        self.checks = self._page("Upload checks")
        self.results = self._page("Results")
        self.invalid = []
        corner = QWidget()
        row = QHBoxLayout(corner)
        row.setContentsMargins(0, 0, 0, 0)
        self.fix_button = QToolButton()
        self.fix_button.setText("Fix…")
        self.fix_button.setAccessibleName("Fix upload issues")
        self.fix_button.setPopupMode(QToolButton.InstantPopup)
        self.fixes = QMenu(self.fix_button)
        self.fix_button.setMenu(self.fixes)
        row.addWidget(self.fix_button)
        copy = QToolButton()
        copy.setText("Copy")
        copy.setAccessibleName("Copy report")
        copy.setToolTip("Copy selected text or the entire visible report")
        copy.clicked.connect(self._copy)
        row.addWidget(copy)
        hide = QToolButton()
        hide.setText("Hide")
        hide.setAccessibleName("Hide reports")
        hide.clicked.connect(self.hide)
        row.addWidget(hide)
        self.setCornerWidget(corner)
        self.currentChanged.connect(self._show_fixes)
        self.reset()
        self.setCurrentWidget(self.activity)

    def _page(self, name):
        page = QPlainTextEdit()
        page.setReadOnly(True)
        page.setAccessibleName(name)
        page.setTabChangesFocus(True)
        self.addTab(page, name)
        return page

    def _copy(self):
        page = self.currentWidget()
        cursor = page.textCursor()
        text = cursor.selection().toPlainText() if cursor.hasSelection() else page.toPlainText()
        if text and not copy_text(text):
            self.window.note("Clipboard unavailable. Try Copy report again.")

    def reveal(self, page):
        self.setCurrentWidget(page)
        self.show()

    def reset(self):
        self.invalid = []
        self.invalid_titles = []
        self.fixes.clear()
        self._show_fixes()
        self.imports.setPlainText("Add files or folders to review import checks.")
        self.checks.setPlainText("Choose Check upload to review the queue before sending files.")
        self.results.setPlainText("Completed upload details will appear here.")

    def import_report(self, text, attention):
        self.imports.setPlainText(text)
        if attention:
            self.reveal(self.imports)

    def upload_report(self, checks, *, show=False):
        w = self.window
        self.invalid = list(checks.invalid)
        self.invalid_titles = list(checks.invalid_titles)
        self.fixes.clear()
        for key, name, action in (
            ("files", "Select invalid files", self.select_invalid),
            ("rename", "Rename invalid batch…", self.rename_invalid),
            ("credentials", "Host credentials…", w._credentials),
            ("folder", "Choose output folder…", w._choose_output),
            ("history", "Open history location", w._open_history),
            ("galleries", "Gallery manager…", w.tools.galleries),
            ("forum", "ViperGirls tools…", w.tools.viper),
        ):
            if key in checks.fixes:
                self.fixes.addAction(name, action)
        self._show_fixes()
        title = f"{len(checks.issues)} issue(s) to resolve" if checks.issues else "Checks passed"
        self.checks.setPlainText("\n".join([title, *checks.issues, *checks.details]))
        if show or checks.issues:
            self.reveal(self.checks)

    def _show_fixes(self):
        self.fix_button.setVisible(self.currentWidget() == self.checks and not self.fixes.isEmpty())

    def rename_invalid(self):
        view = self.window.view
        if view.queue.busy:
            return
        for group, title in self.invalid_titles:
            row = view.queue.positions.get(id(group))
            if row is not None and group.pending and group.title == title:
                index = view.queue.index(row, 0)
                view.selectionModel().setCurrentIndex(
                    index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
                )
                view.setFocus(Qt.OtherFocusReason)
                view.commands.rename()
                return
        self.window.note("The affected batches have changed. Run Check upload again.")

    def select_invalid(self):
        # Re-resolve rows after queue edits. Only select, never delete on a stale check.
        view = self.window.view
        if view.queue.busy:
            return
        selection = QItemSelection()
        for path in self.invalid:
            if row := view.queue.rows.get(path):
                parent = view.queue.index(row.group, 0)
                child = view.queue.index(row.position, 0, parent)
                view.expand(parent)
                selection.select(child, child)
        if selection.isEmpty():
            self.window.note("The affected files are no longer queued. Run Check upload again.")
            return
        view.selectionModel().select(
            selection, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
        )
        view.scrollTo(selection.first().topLeft())
        view.setFocus(Qt.OtherFocusReason)
