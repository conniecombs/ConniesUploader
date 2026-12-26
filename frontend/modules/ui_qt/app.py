# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Desktop entry point for the PySide6 frontend."""

import signal
import sys
from pathlib import Path

from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from modules.config import APP_VERSION
from modules.sidecar import SidecarBridge

from .window import MainWindow


def run(paths):
    app = QApplication([sys.argv[0]])
    app.setApplicationVersion(APP_VERSION)
    app.setApplicationName("ConniesUploader")
    assets = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3] / "packaging"))
    app.setWindowIcon(QIcon(str(assets / "logo.png")))
    window = MainWindow()
    app.aboutToQuit.connect(window.shutdown)
    window.show()
    if paths:
        QTimer.singleShot(0, lambda: window.import_paths(paths))
    # Let Python handle console signals while the native loop is idle.
    timer = QTimer(window)
    timer.timeout.connect(lambda: None)
    timer.start(250)
    previous = {
        sig: signal.signal(sig, lambda *_: app.quit()) for sig in (signal.SIGINT, signal.SIGTERM)
    }
    try:
        return app.exec()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        window.shutdown()
        # Gallery management and login tests can use the bridge before the first upload.
        QThreadPool.globalInstance().waitForDone()
        SidecarBridge.shutdown_if_started()
