# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Edit only changed image-host or forum credentials in the existing OS keyring."""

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
    def __init__(self, credentials, parent=None, *, forum=False, focus_key=None):
        super().__init__(parent)
        self.setWindowTitle("ViperGirls credentials" if forum else "Host credentials")
        self.setMinimumWidth(440)
        self.credentials = credentials
        self.fields = {}
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Changes are stored in the system keyring."))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        for name, service in CredentialsManager.SERVICE_CONFIGS.items():
            if (name == "ViperGirls") != forum:
                continue
            panel = QWidget()
            form = QFormLayout(panel)
            for field in service["fields"]:
                key = field["key"]
                edit = self.fields[key] = QLineEdit(credentials.get(key, ""))
                if field.get("show") or any(part in key for part in ("pass", "api", "token")):
                    edit.setEchoMode(QLineEdit.Password)
                form.addRow(field["label"], edit)
            self.tabs.addTab(panel, service["label"])
        if focus_key in self.fields:
            self._focus_field(self.fields[focus_key])
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _focus_field(self, edit):
        self.tabs.setCurrentWidget(edit.parentWidget())
        edit.setFocus()

    def _save(self):
        saved = False
        for key, edit in self.fields.items():
            previous = self.credentials.get(key, "")
            raw = edit.text()
            value = raw.strip()
            if previous in (raw, value):
                continue
            try:
                CredentialsManager.save_all_credentials({key: value})
            except Exception:
                self._focus_field(edit)
                message = "Could not save the selected field. Unlock the keyring and try again."
                if saved:
                    message += "\nEarlier edits have already been saved."
                QMessageBox.warning(self, "Keyring unavailable", message)
                return
            self.credentials[key] = value
            saved = True
        self.accept()
