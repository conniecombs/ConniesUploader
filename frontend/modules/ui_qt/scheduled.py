# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Schedule a rendered post and inspect the shared pending/finished queue."""

from datetime import datetime, timezone

from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
)

from modules import config, viper_storage
from .viper_posts import PostListDialog, button, local_time


class SchedulePostDialog(QDialog):
    """Collect a target and a local date. The caller persists only after acceptance."""

    def __init__(self, text, saved_threads_data, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Schedule ViperGirls post")
        self.resize(540, 460)
        self.post = None
        self._text = text
        self._targets = saved_threads_data
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.thread = QComboBox()
        self.thread.setPlaceholderText("Select a thread…")
        self.thread.setMinimumContentsLength(24)
        self.thread.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.thread.addItems(sorted(saved_threads_data, key=str.casefold))
        self.thread.setCurrentIndex(-1)
        target = QHBoxLayout()
        target.addWidget(self.thread, 1)
        self.target_id = QLabel()
        target.addWidget(self.target_id)
        self.thread.currentTextChanged.connect(self._target_changed)
        form.addRow("Target thread", target)
        self.when = QDateTimeEdit()
        self.when.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.when.setCalendarPopup(True)
        form.addRow("Local time", self.when)
        presets = QHBoxLayout()
        for hours in (1, 4, 12, 24):
            label = "In 1 hour" if hours == 1 else f"In {hours} hours"
            button(presets, label, lambda checked=False, h=hours: self.preset(h))
        form.addRow(presets)
        self.preset(1)
        layout.addWidget(QLabel("Post preview"))
        self.preview = QPlainTextEdit(text)
        self.preview.setAccessibleName("Post preview")
        self.preview.setReadOnly(True)
        layout.addWidget(self.preview, 1)
        note = QLabel(
            "Keep the uploader running with scheduled posting enabled. A due post can be sent when the scheduler next starts."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.schedule = buttons.addButton("Schedule", QDialogButtonBox.AcceptRole)
        self.schedule.setAutoDefault(False)
        buttons.button(QDialogButtonBox.Cancel).setDefault(True)
        buttons.accepted.connect(self._schedule)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def preset(self, hours):
        self.when.setDateTime(QDateTime.currentDateTime().addSecs(hours * 3600))

    def _target_changed(self, name):
        thread_id = viper_storage.thread_id_from_record(self._targets.get(name))
        self.target_id.setText(f"Thread {thread_id}" if thread_id else "Invalid thread")

    def _schedule(self):
        name = self.thread.currentText()
        target = self._targets.get(name)
        if not target:
            QMessageBox.warning(self, "Schedule post", "Select a target thread.")
            return
        thread_id = viper_storage.thread_id_from_record(target)
        if not thread_id or viper_storage.validate_saved_thread_record(name, target):
            QMessageBox.warning(self, "Schedule post", "The selected thread is invalid.")
            return
        if not self._text.strip():
            QMessageBox.warning(self, "Schedule post", "The post is empty.")
            return
        if config.has_turbo_link(self._text):
            QMessageBox.warning(
                self, "Schedule post", "Replace the retired TurboImageHost links before scheduling."
            )
            return
        stamp = self.when.dateTime()
        if not stamp.isValid() or stamp.toSecsSinceEpoch() <= QDateTime.currentSecsSinceEpoch():
            QMessageBox.warning(self, "Schedule post", "Choose a time in the future.")
            return
        self.post = {
            "thread_name": name,
            "thread_id": thread_id,
            "message": self._text,
            "scheduled_time": datetime.fromtimestamp(
                stamp.toSecsSinceEpoch(), timezone.utc
            ).isoformat(),
        }
        self.accept()


class ScheduledPostsDialog(PostListDialog):
    def __init__(self, parent=None):
        super().__init__(
            parent,
            "Scheduled ViperGirls posts",
            ["Scheduled (local)", "Status", "Thread ID", "Target"],
        )
        self.cancel_button = button(self.actions, "Cancel post…", self.cancel_post)
        self.refresh()

    def refresh(self):
        posts = sorted(
            viper_storage.load_scheduled_posts(), key=lambda p: p["scheduled_time"], reverse=True
        )
        self.populate(
            (
                (
                    p,
                    [
                        local_time(p["scheduled_time"]),
                        "ON HOLD" if viper_storage.held_for_turbo_links(p) else p["status"].upper(),
                        p["thread_id"],
                        p["thread_name"],
                    ],
                )
                for p in posts
            ),
            "No scheduled posts.",
        )

    def selection_changed(self):
        super().selection_changed()
        post = self.selected()
        self.cancel_button.setEnabled(post.get("status") == "pending")
        if viper_storage.held_for_turbo_links(post):
            note = "On hold for TurboImageHost links. Copy the text and verify replacement links before scheduling a new post."
            if post.get("cover_thumbnail"):
                note += "\nCover: " + post["cover_thumbnail"]
            self.details.setText(note)
            self.details.show()

    def cancel_post(self):
        post = self.selected()
        if post.get("status") != "pending":
            return
        if not post["id"].strip():
            QMessageBox.warning(self, "Cancel post", "The scheduled post has no ID.")
            return
        if (
            QMessageBox.question(
                self, "Cancel post", "Cancel this scheduled post?", defaultButton=QMessageBox.No
            )
            != QMessageBox.Yes
        ):
            return
        try:
            cancelled = viper_storage.cancel_scheduled_post(post["id"], expected=post)
        except OSError as exc:
            QMessageBox.warning(self, "Cancel post", f"Could not save the cancellation.\n{exc}")
            return
        self.refresh()
        if not cancelled:
            QMessageBox.warning(
                self,
                "Post already changed",
                "The post changed since you opened this list. Check the thread before rescheduling.",
            )
