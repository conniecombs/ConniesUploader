# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Desktop entry point for the opt-in PySide6 frontend."""

import signal
import sys

from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtWidgets import QApplication

from modules.sidecar import SidecarBridge

from .window import MainWindow


def run(paths):
    app = QApplication([sys.argv[0]])
    app.setApplicationName("ConniesUploader")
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
