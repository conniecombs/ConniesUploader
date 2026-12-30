# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Reviewable support report and local-only settings/template recovery details."""

import platform
from pathlib import Path

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import QUrl, qVersion
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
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
            f"Host: {window.host.plugin.id if window.host.plugin else 'TurboImageHost retired'} "
            f"({window.host.service.count()} plugins)",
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
        self.details.setAccessibleName(self.windowTitle())
        layout.addWidget(self.details)
        if recovery:
            for name, manager in (("Settings", window.store), ("Templates", window.templates)):
                if issue := manager.get_recovery_issue():
                    self._recovery_actions(layout, name, issue)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        if not recovery:
            buttons.addButton("Copy report", QDialogButtonBox.ActionRole).clicked.connect(
                lambda: QApplication.clipboard().setText(self.text)
            )
            buttons.addButton("Export…", QDialogButtonBox.ActionRole).clicked.connect(self.export)
        layout.addWidget(buttons)

    def _recovery_actions(self, layout, name, issue):
        backup = issue.get("backup_path")
        path = backup or issue.get("filepath")
        if not path:
            return
        row = QHBoxLayout()
        row.addWidget(QLabel(name))
        row.addStretch()
        if backup:
            button = QPushButton("Open backup")
            button.setAccessibleName(f"Open {name.lower()} backup")
            button.clicked.connect(lambda: self._open(Path(backup)))
            row.addWidget(button)
        folder = QPushButton("Open folder")
        folder.setAccessibleName(f"Open {name.lower()} folder")
        folder.clicked.connect(lambda: self._open(Path(path).parent))
        row.addWidget(folder)
        layout.addLayout(row)

    def _open(self, path):
        url = QUrl.fromLocalFile(str(path.absolute()))
        if not path.exists() or not QDesktopServices.openUrl(url):
            QMessageBox.warning(self, "File recovery", "Could not open this location.")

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
