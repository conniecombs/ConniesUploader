# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Common read-only preview for saved ViperGirls posts and scheduled jobs."""

from datetime import datetime, timezone

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from modules import viper_storage


def button(row, label, callback):
    control = QPushButton(label)
    control.setAutoDefault(False)
    control.clicked.connect(callback)
    row.addWidget(control)
    return control


def table(title, columns):
    rows = QTreeWidget()
    rows.setHeaderLabels(columns)
    rows.setRootIsDecorated(False)
    rows.setUniformRowHeights(True)
    rows.setAccessibleName(title)
    rows.setStyleSheet("QTreeWidget::item { padding: 3px 2px; }")
    return rows


def open_target(parent, url, thread_id):
    # Imported URLs and legacy history are untrusted. Use the same allow-list as Tk.
    try:
        safe = viper_storage.safe_target_url(url, thread_id)
    except ValueError:
        safe = ""
    if not safe or not QDesktopServices.openUrl(QUrl(safe)):
        QMessageBox.warning(parent, "Open thread", "Could not open a valid ViperGirls thread.")


def local_time(value):
    if not value:
        return ""
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OverflowError, OSError):
        return str(value)


class PostListDialog(QDialog):
    """List stored post snapshots and show selected text without rendering markup."""

    def __init__(self, parent, title, columns):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 540)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.summary = QLabel()
        top.addWidget(self.summary, 1)
        button(top, "Refresh", self.refresh)
        self.rows = table(title, columns)
        self.rows.itemSelectionChanged.connect(self.selection_changed)
        layout.addWidget(self.rows, 2)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.PlainText)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.details)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName("Post text")
        layout.addWidget(self.preview, 1)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.actions = QHBoxLayout()
        bottom.addLayout(self.actions)
        self.open_button = button(self.actions, "Open thread", self.open_thread)
        bottom.addStretch()
        button(bottom, "Close", self.reject)

    def populate(self, entries, empty):
        self.rows.clear()
        for entry, cells in entries:
            item = QTreeWidgetItem(self.rows, cells)
            item.setData(0, Qt.UserRole, entry)
        count = self.rows.topLevelItemCount()
        self.summary.setText(f"{count} saved" if count else empty)
        if count:
            self.rows.setCurrentItem(self.rows.topLevelItem(0))
            for col in range(self.rows.columnCount() - 1):
                self.rows.resizeColumnToContents(col)
                self.rows.setColumnWidth(col, min(260, self.rows.columnWidth(col) + 18))
        self.selection_changed()

    def selected(self):
        items = self.rows.selectedItems()
        return items[0].data(0, Qt.UserRole) if items else {}

    def selection_changed(self):
        entry = self.selected()
        self.preview.setPlainText(entry.get("post_text") or entry.get("message") or "")
        detail = entry.get("error", "")
        if entry.get("status") == "unconfirmed":
            detail = (
                "Check the thread before rescheduling. This post won't be retried automatically. "
                + detail
            )
        self.details.setText(detail)
        self.details.setVisible(bool(detail))
        self.open_button.setEnabled(bool(entry.get("thread_id") or entry.get("target_url")))

    def open_thread(self):
        entry = self.selected()
        open_target(self, entry.get("target_url", ""), entry.get("thread_id", ""))
