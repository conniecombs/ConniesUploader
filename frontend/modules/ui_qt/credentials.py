# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Edit only changed image-host credentials via the existing OS keyring."""

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from modules.credentials_manager import CredentialsManager


class CredentialsDialog(QDialog):
    def __init__(self, credentials, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Host credentials")
        self.setMinimumWidth(440)
        self.credentials = credentials
        self.fields = {}
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Changes are stored in the system keyring."))
        tabs = QTabWidget()
        layout.addWidget(tabs)
        for name, service in CredentialsManager.SERVICE_CONFIGS.items():
            if name == "ViperGirls":
                continue
            panel = QWidget()
            form = QFormLayout(panel)
            for field in service["fields"]:
                key = field["key"]
                edit = self.fields[key] = QLineEdit(credentials.get(key, ""))
                if field.get("show") or any(part in key for part in ("pass", "api", "token")):
                    edit.setEchoMode(QLineEdit.Password)
                form.addRow(field["label"], edit)
            tabs.addTab(panel, service["label"])
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _save(self):
        try:
            for key, edit in self.fields.items():
                value = edit.text().strip()
                if value != self.credentials.get(key, ""):
                    CredentialsManager.save_all_credentials({key: value})
                    self.credentials[key] = value
        except Exception:
            QMessageBox.warning(
                self, "Keyring unavailable", "Could not save all edits to the system keyring."
            )
            return
        self.accept()
