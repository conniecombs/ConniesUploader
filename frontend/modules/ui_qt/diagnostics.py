# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Reviewable support report and local-only settings/template recovery details."""

import platform
from pathlib import Path

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import qVersion
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
)

from modules import config
from modules.sidecar import SidecarBridge


def recovery_details(store, templates):
    sections = []
    for name, manager in (("Settings", store), ("Templates", templates)):
        issue = manager.get_recovery_issue()
        if not issue:
            continue
        message = issue.get("message") or f"{name} could not be loaded. Defaults are in use."
        backup = issue.get("backup_path") or "Unavailable. Back up the original before saving."
        sections.append(
            f"{name}\n{message}\nFile: {issue.get('filepath', '')}\nBackup: {backup}\n"
            f"Details: {issue.get('error', '')}"
        )
    return "\n\n".join(sections)


def support_report(window):
    """Allowlist operational data. Never copy free-form logs, paths, settings, or post data."""
    batches = [b.progress for b in window.view.batches]
    bridge = SidecarBridge._instance
    engine = "Not started"
    if bridge:
        engine = "Running" if bridge.is_process_alive() else "Stopped"
    return "\n".join(
        (
            f"Connie’s Uploader {config.APP_VERSION} · Qt",
            f"Platform: {platform.system()} {platform.release()} ({platform.machine()})",
            f"Python: {platform.python_version()}",
            f"PySide6: {pyside_version} / Qt {qVersion()} ({QApplication.platformName()})",
            f"Upload engine: {engine}",
            f"Host: {window.host.plugin.id} ({window.host.service.count()} plugins)",
            f"Worker count: {window.host.workers.value()}",
            f"Thread limit: {window.host.threads.value()}",
            f"Batches: {len(batches)}",
            f"Images: {sum(p.total for p in batches)}",
            f"Finished: {sum(p.finished for p in batches)}",
            f"Unsuccessful: {sum(p.unsuccessful for p in batches)}",
            f"Incomplete saves: {len(window.uploads.unsaved)}",
            f"Templates: {len(window.templates.get_all_keys())}",
            f"Startup recovery: {'Yes' if window.tools.recovery else 'No'}",
            f"Scheduler: {'Running' if window.tools.scheduler else 'Off'}",
        )
    )


class DiagnosticsDialog(QDialog):
    def __init__(self, window, *, recovery=False):
        super().__init__(window)
        self.setWindowTitle("File recovery" if recovery else "Diagnostics")
        self.resize(590, 410)
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Review these files before saving changes."
                if recovery
                else "The exported report contains only the details shown below."
            )
        )
        self.text = window.tools.recovery if recovery else support_report(window)
        self.details = QPlainTextEdit(self.text)
        self.details.setReadOnly(True)
        layout.addWidget(self.details)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        if not recovery:
            buttons.addButton("Copy report", QDialogButtonBox.ActionRole).clicked.connect(
                lambda: QApplication.clipboard().setText(self.text)
            )
            buttons.addButton("Export…", QDialogButtonBox.ActionRole).clicked.connect(self.export)
        layout.addWidget(buttons)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export diagnostics", "ConniesUploader-diagnostics.txt", "Text files (*.txt)"
        )
        if path:
            try:
                Path(path).write_text(self.text + "\n", encoding="utf-8")
            except OSError:
                QMessageBox.warning(
                    self, "Diagnostics", "Could not write the report. Check the destination."
                )
