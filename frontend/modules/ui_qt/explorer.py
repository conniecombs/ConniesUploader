# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Opt-in, per-user Explorer folder shortcut for the Qt entry point."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

_KEY = r"Software\Classes\Directory\shell\ConniesUploaderQt"
_LABEL = "Add folder to Connie's Uploader (Qt)"


def command():
    executable = Path(sys.executable).absolute()
    if getattr(sys, "frozen", False):
        launcher = f'"{executable}"'
    else:
        pythonw = executable.with_name("pythonw.exe")
        script = Path(__file__).resolve().parents[2] / "main.py"
        launcher = f'"{pythonw if pythonw.is_file() else executable}" "{script}"'
    return f'{launcher} --ui qt -- "%1"'


def installed_command(registry):
    """Return None when absent, or an empty string for an interrupted removal."""
    try:
        handle = registry.OpenKey(registry.HKEY_CURRENT_USER, _KEY)
    except FileNotFoundError:
        return None
    with handle as key:
        # DeleteKey also discards every value under a key. Check both keys
        # before removing either, including after the confirmation dialog.
        children, values, _ = registry.QueryInfoKey(key)
        if (
            children > 1
            or values != 2
            or registry.QueryValueEx(key, "") != (_LABEL, registry.REG_SZ)
            or registry.QueryValueEx(key, "MultiSelectModel") != ("Single", registry.REG_SZ)
        ):
            raise OSError("An unrelated Explorer action uses this key.")
        if not children:
            return ""
        with registry.OpenKey(key, "command") as subkey:
            if registry.QueryInfoKey(subkey)[:2] != (0, 1):
                raise OSError("The Explorer command has additional data.")
            value, kind = registry.QueryValueEx(subkey, "")
            if (
                kind != registry.REG_SZ
                or not isinstance(value, str)
                or not value.endswith(' --ui qt -- "%1"')
            ):
                raise OSError("The Explorer command is not a Qt folder shortcut.")
            return value


def install(registry):
    if installed_command(registry) is not None:
        raise FileExistsError("The Qt action already exists.")
    with registry.CreateKey(registry.HKEY_CURRENT_USER, _KEY) as key:
        try:
            registry.SetValueEx(key, "", 0, registry.REG_SZ, _LABEL)
            registry.SetValueEx(key, "MultiSelectModel", 0, registry.REG_SZ, "Single")
            with registry.CreateKey(key, "command") as subkey:
                registry.SetValueEx(subkey, "", 0, registry.REG_SZ, command())
        except OSError:
            try:
                registry.DeleteKey(key, "command")
            except FileNotFoundError:
                pass
            registry.DeleteKey(registry.HKEY_CURRENT_USER, _KEY)
            raise


def remove(registry, expected):
    if expected is None or installed_command(registry) != expected:
        raise OSError("The Explorer action changed.")
    if expected:
        registry.DeleteKey(registry.HKEY_CURRENT_USER, _KEY + r"\command")
    registry.DeleteKey(registry.HKEY_CURRENT_USER, _KEY)


def configure(window):
    if sys.platform != "win32":
        return
    import winreg

    try:
        current = installed_command(winreg)
        prompt = QMessageBox(window)
        prompt.setTextFormat(Qt.PlainText)
        prompt.setWindowTitle("Windows Explorer")
        if current == "":
            prompt.setText("Finish removing the incomplete Qt folder shortcut for your account?")
        elif current is not None:
            prompt.setText(f"Remove the Qt folder shortcut for your Windows account?\n\n{current}")
        else:
            prompt.setText(
                f"Add “{_LABEL}” to the right-click menu for folders in your Windows account?\n\n"
                "This opens one folder in a new Qt window. Uploads still require Start upload.\n\n"
                + command()
            )
        prompt.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        prompt.setDefaultButton(QMessageBox.No)
        choice = prompt.exec()
        prompt.deleteLater()
        if choice != QMessageBox.Yes:
            return
        if current is None:
            install(winreg)
            window.note("Installed the Qt folder shortcut for Windows Explorer.")
        else:
            remove(winreg, current)
            window.note("Removed the Qt folder shortcut from Windows Explorer.")
    except OSError as exc:
        QMessageBox.warning(window, "Windows Explorer", f"Could not change the shortcut.\n{exc}")
