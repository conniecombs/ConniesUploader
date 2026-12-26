# SPDX-License-Identifier: MIT
"""Exercise the Qt startup path in a fresh interpreter without retired dependencies."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("blocked_log", [False, True])
def test_qt_can_open_without_tk(tmp_path, blocked_log):
    log = tmp_path / "test.log"
    if blocked_log:
        log.mkdir()
    env = os.environ.copy()
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        env[key] = str(tmp_path)
    env.update(
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
        QT_QPA_PLATFORM="offscreen",
        CONNIESUPLOADER_UI="tk",
        PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
        CONNIESUPLOADER_CRASH_LOG_FILE=str(log),
    )
    subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve()), "first image.png"],
        cwd=tmp_path,
        env=env,
        check=True,
        timeout=45,
    )
    expected = tmp_path / ".conniesuploader" / "crash_log.log" if blocked_log else log
    assert expected.is_file()


if __name__ == "__main__":
    for module in (
        "PIL",
        "tkinter",
        "_tkinter",
        "customtkinter",
        "tkinterdnd2",
        "pystray",
        "pyperclip",
        "modules.ui",
        "modules.plugins.schema_renderer",
    ):
        sys.modules[module] = None

    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    import main
    from modules.ui_qt import app

    image = QImage(40, 40, QImage.Format_RGB32)
    image.fill(QColor("green"))
    assert image.save("first image.png")
    opened = []
    create_window = app.MainWindow

    def capture():
        window = create_window(credentials={})
        opened.append(window)
        window.imports.report.connect(lambda *_: QTimer.singleShot(0, window.quit))
        QTimer.singleShot(20000, lambda: QApplication.exit(1))
        return window

    app.MainWindow = capture
    assert main.main() == 0
    (window,) = opened
    assert QApplication.applicationVersion() == "4.0.0"
    assert not window.windowIcon().pixmap(32).isNull()
    assert window.tray.icon().cacheKey() == window.windowIcon().cacheKey()
    assert window.windowTitle() == "Connie’s Uploader 4.0.0"
    assert window.host.service.count() == 6
    assert [Path(p).name for p in window.view.paths()] == ["first image.png"]
    assert not window.uploads.manager
