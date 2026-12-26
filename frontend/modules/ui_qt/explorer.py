# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Windows shell availability and the opt-in, per-user Qt folder shortcut."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

_KEY = r"Software\Classes\Directory\shell\ConniesUploaderQt"
_LABEL = "Add folder to Connie's Uploader (Qt)"
_VALUES = (("", _LABEL), ("MultiSelectModel", "Single"))


def shell_tray_available() -> bool:
    """Qt can report a visible tray icon before Explorer is ready or after it exits."""
    if sys.platform != "win32":
        return False

    import ctypes
    from ctypes import wintypes

    try:
        find = ctypes.WinDLL("user32").FindWindowW
        find.argtypes = wintypes.LPCWSTR, wintypes.LPCWSTR
        find.restype = wintypes.HWND
        return bool(find("Shell_TrayWnd", None))
    except OSError:
        return False


def command():
    executable = Path(sys.executable).absolute()
    if getattr(sys, "frozen", False):
        launcher = f'"{executable}"'
    else:
        pythonw = executable.with_name("pythonw.exe")
        script = Path(__file__).resolve().parents[2] / "main.py"
        launcher = f'"{pythonw if pythonw.is_file() else executable}" "{script}"'
    return f'{launcher} -- "%1"'


def _matches(registry, key, count, fields):
    return count == len(fields) and all(
        registry.QueryValueEx(key, name) == (value, registry.REG_SZ) for name, value in fields
    )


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
        if children > 1 or not _matches(registry, key, values, _VALUES):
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
                or not value.endswith(('" -- "%1"', '" --ui qt -- "%1"'))
            ):
                raise OSError("The Explorer command is not a Qt folder shortcut.")
            return value


def _rollback(registry, written, created_command):
    """Delete only the incomplete keys and values created by this installation."""
    with registry.OpenKey(registry.HKEY_CURRENT_USER, _KEY) as key:
        if created_command:
            with registry.OpenKey(key, "command") as child:
                if registry.QueryInfoKey(child)[:2] != (0, 0):
                    return
            registry.DeleteKey(registry.HKEY_CURRENT_USER, _KEY + r"\command")
        children, values, _ = registry.QueryInfoKey(key)
        if children or not _matches(registry, key, values, written):
            return
    registry.DeleteKey(registry.HKEY_CURRENT_USER, _KEY)


def install(registry, *, expected=None):
    launcher = command()
    if expected is not None and launcher != expected:
        raise OSError("The launcher changed. Reopen the shortcut dialog to review it.")
    if installed_command(registry) is not None:
        raise FileExistsError("The Qt action already exists.")
    with registry.CreateKey(registry.HKEY_CURRENT_USER, _KEY) as key:
        # CreateKey can open a key another process added after our initial check.
        if any(registry.QueryInfoKey(key)[:2]):
            raise FileExistsError("The Qt action already exists.")
        written = []
        created_command = False
        try:
            for name, value in _VALUES:
                registry.SetValueEx(key, name, 0, registry.REG_SZ, value)
                written.append((name, value))
            with registry.CreateKey(key, "command") as subkey:
                if any(registry.QueryInfoKey(subkey)[:2]):
                    raise FileExistsError("The Explorer command already exists.")
                created_command = True
                registry.SetValueEx(subkey, "", 0, registry.REG_SZ, launcher)
        except OSError:
            try:
                _rollback(registry, written, created_command)
            except OSError:
                pass  # Preserve the original failure if the keys have changed or disappeared.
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
            launcher = command()
            prompt.setText(
                f"Add “{_LABEL}” to the right-click menu for folders in your Windows account?\n\n"
                "This opens one folder in a new Qt window. Uploads still require Start upload.\n\n"
                + launcher
            )
        prompt.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        prompt.setDefaultButton(QMessageBox.No)
        choice = prompt.exec()
        prompt.deleteLater()
        if choice != QMessageBox.Yes:
            return
        if current is None:
            install(winreg, expected=launcher)
            window.note("Installed the Qt folder shortcut for Windows Explorer.")
        else:
            remove(winreg, current)
            window.note("Removed the Qt folder shortcut from Windows Explorer.")
    except OSError as exc:
        QMessageBox.warning(window, "Windows Explorer", f"Could not change the shortcut.\n{exc}")
