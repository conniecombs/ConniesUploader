# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Batch template and forum overrides, with a separate confirmation before dispatch."""

from copy import copy
from dataclasses import dataclass, field
from threading import Event

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from modules import viper_storage
from modules.auto_poster import AutoPoster
from modules.group_output import ordered_group_files, preview_images, render_output

from .templates import PREVIEW_LIMIT, preview_errors


def _preview(group, settings, templates, name, thread_id, template):
    template = template or settings["output_format"]
    issues = preview_errors(templates, templates.get_template(template))
    if issues:
        raise ValueError(issues[0])
    sample = copy(group)
    sample.files = ordered_group_files(group)[:PREVIEW_LIMIT]
    return render_output(
        sample,
        settings,
        templates,
        images=preview_images(sample.files),
        preview_image_count=len(group.files),
        template_name=template,
        thread_name=name,
        thread_id=thread_id,
    ).content


class BatchOptions(QDialog):
    def __init__(self, groups, settings, templates, threads, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Batch options")
        self.resize(680, 490)
        self.groups = groups
        self.settings = settings
        self.templates = templates
        self.threads = threads
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.batch = QComboBox()
        self.batch.addItems([g.title for g in groups])
        if len(groups) > 1:
            layout.insertWidget(0, QLabel(f"Changes apply to all {len(groups)} selected batches."))
            form.addRow("Preview batch", self.batch)
        else:
            form.addRow("Batch", self.batch)
            self.batch.setEnabled(False)
        self.template = self._choices(
            {g.selected_template for g in groups},
            f"Use default ({settings['output_format']})",
            templates.get_all_keys(),
        )
        self.thread = self._choices(
            {g.selected_thread for g in groups}, "Do not post", sorted(threads, key=str.casefold)
        )
        form.addRow("Template", self.template)
        form.addRow("ViperGirls thread", self.thread)
        self.detail = QLabel()
        layout.addWidget(self.detail)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName("Batch preview using sample links")
        layout.addWidget(self.preview)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._apply)
        buttons.rejected.connect(self.reject)
        buttons.addButton("Copy preview", QDialogButtonBox.ActionRole).clicked.connect(
            lambda: QApplication.clipboard().setText(self.preview.toPlainText())
        )
        self.open_target = buttons.addButton("Open thread", QDialogButtonBox.ActionRole)
        self.open_target.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.url)))
        layout.addWidget(buttons)
        for box in (self.batch, self.template, self.thread):
            box.currentIndexChanged.connect(self._refresh)
        self._refresh()

    @staticmethod
    def _choices(values, default, names):
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(18)
        if len(values) > 1:
            combo.addItem("Keep individual choices", None)
        combo.addItem(default, "")
        for name in names:
            if name:
                combo.addItem(name, name)
        if len(values) == 1:
            current = next(iter(values))
            index = combo.findData(current)
            if index < 0:
                combo.addItem(f"Missing — {current}", current)
                index = combo.count() - 1
            combo.setCurrentIndex(index)
        return combo

    def _refresh(self):
        group = self.groups[self.batch.currentIndex()]
        name = self.thread.currentData()
        template = self.template.currentData()
        if name is None:
            name = group.selected_thread
        if template is None:
            template = group.selected_template
        thread_id = viper_storage.thread_id_from_record(self.threads.get(name))
        self.url = viper_storage.safe_target_url("", thread_id)
        self.open_target.setEnabled(bool(self.url))
        description = f"Thread {thread_id}" if thread_id else "No forum post"
        if name and not thread_id:
            description = "Missing target. Select a valid thread before posting."
        count = len(group.files)
        self.detail.setText(
            f"{description}  ·  Sample links for {min(count, PREVIEW_LIMIT)} of {count} images"
        )
        try:
            text = _preview(group, self.settings, self.templates, name, thread_id, template)
        except Exception:
            text = "Preview unavailable. Check the selected template."
        self.preview.setPlainText(text)

    def _apply(self):
        for group in self.groups:
            if self.template.currentData() is not None:
                group.selected_template = self.template.currentData()
            if self.thread.currentData() is not None:
                group.selected_thread = self.thread.currentData()
        self.accept()


@dataclass
class PostingPlan:
    """Only approved batches with complete, saved output reach the worker."""

    poster: AutoPoster
    targets: dict
    ready: dict = field(default_factory=dict)
    cancel: Event = field(default_factory=Event)

    def send(self):
        # Completion order can differ from the queue order in targets.
        posts = [(g, name) for g, (name, _) in self.targets.items() if g in self.ready]
        self.poster.begin_session(range(len(posts)))
        for index, (group, name) in enumerate(posts):
            self.poster.queue_post(index, self.ready[group], name, group.title)
        self.poster.process_ready(self.cancel)
        result = f"ViperGirls confirmed {self.poster.sent_count} of {len(posts)} post(s)."
        if self.poster.history_errors:
            return result + " Posting history could not be saved. Check the forum before retrying."
        return result + " See Posting history for details."


def confirm_posts(parent, groups, settings, templates, credentials):
    """Freeze the exact destinations shown to the user, including on Retry."""
    if not all(str(credentials.get(key) or "").strip() for key in ("vg_user", "vg_pass")):
        raise ValueError("Enter your ViperGirls username and password in ViperGirls tools.")
    threads = viper_storage.load_saved_threads(strict=True)
    targets = {}
    previews = []
    for group in groups:
        name = group.selected_thread
        thread_id = viper_storage.thread_id_from_record(threads.get(name))
        if not thread_id or name == "Do Not Post":
            raise ValueError(
                f'Choose a valid ViperGirls target for "{group.title}" in Batch options.'
            )
        text = _preview(group, settings, templates, name, thread_id, group.selected_template)
        if not text.strip():
            raise ValueError(f'The template for "{group.title}" produces empty output.')
        targets[group] = name, thread_id
        count = len(group.files)
        previews.append(
            f"{group.title} → {name} (thread {thread_id})\n"
            f"Preview of {min(count, PREVIEW_LIMIT)} of {count} images\n\n{text}"
        )

    dialog = QDialog(parent)
    dialog.setWindowTitle("Confirm ViperGirls posting")
    dialog.resize(750, 560)
    layout = QVBoxLayout(dialog)
    message = QLabel(
        f"Post {len(previews)} batch(es) to ViperGirls after successful uploads and saves? "
        "The preview uses sample links. Actual posts include the full batches."
    )
    message.setWordWrap(True)
    layout.addWidget(message)
    preview = QPlainTextEdit()
    preview.setReadOnly(True)
    preview.setPlainText("\n\n".join(previews))
    layout.addWidget(preview)
    buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
    submit = QPushButton("Upload and post")
    submit.setAutoDefault(False)
    buttons.addButton(submit, QDialogButtonBox.AcceptRole)
    buttons.button(QDialogButtonBox.Cancel).setDefault(True)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    try:
        if not dialog.exec():
            return None
    finally:
        dialog.deleteLater()
    account = {key: credentials[key] for key in ("vg_user", "vg_pass")}
    return PostingPlan(AutoPoster(account, threads), targets)
