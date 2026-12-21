# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Private frozen entry point for packages.py. No user files, settings or services."""

import os
import queue
import sys
import threading
import time
import traceback
from pathlib import Path


def tk_window():
    import customtkinter as ctk
    from modules.ui import UploaderApp
    from modules.ui.system_tray import SystemTrayManager
    from modules.viper_client import ViperGirlsPostScheduler

    class ProbeWindow(UploaderApp):
        def _init_window(self):
            self.withdraw()
            super()._init_window()

        def _load_credentials(self):
            self.creds = {}

    # Only in this disposable process. Never show a tray icon or start a scheduler.
    SystemTrayManager.start = lambda self: None
    ViperGirlsPostScheduler.start = lambda self: None
    os.environ["TKDND_LIBRARY"] = str(Path(sys._MEIPASS, "tkinterdnd2", "tkdnd"))
    ctk.set_appearance_mode("System")
    ctk.set_default_color_theme("blue")
    window = ProbeWindow()
    window.update()
    return window.upload_manager, window.destroy


def qt_window():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from benchmarks.ui_compare.qt_demo import DemoWindow
    from modules.upload_manager import UploadManager

    app = QApplication([])
    window = DemoWindow()
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    manager = UploadManager(queue.Queue(), queue.Queue(), threading.Event())
    app.processEvents()

    def close():
        window.close()
        app.quit()

    return manager, close


def smoke(manager):
    from modules import config
    from modules.ui.Main_Window.runtime import write_new_text_file

    class Group:
        title = "Smoke"
        files = [str(Path.cwd() / "sample.png")]
        cover_files = []

    group = Group()
    child = manager.bridge.proc
    if not child or Path(child.args[0]).resolve().parent != Path(sys._MEIPASS).resolve():
        raise RuntimeError("Expected the bundled sidecar")
    manager.start_batch({group: group.files}, {"service": config.PIXHOST_SERVICE_ID}, {})
    deadline = time.monotonic() + 20
    statuses = []
    while True:
        kind, path, value = manager.progress_queue.get(timeout=max(0, deadline - time.monotonic()))
        if kind == "status" and path == group.files[0]:
            statuses.append(value)
            if value == "Done":
                break
            if value in ("Failed", "Cancelled") or value.lower().startswith("error"):
                raise RuntimeError(statuses)
    path, link, _ = manager.result_queue.get_nowait()
    if path != group.files[0] or "Uploaded" not in statuses or not link:
        raise RuntimeError(f"Unexpected result for {path}: {link}, {statuses}")
    write_new_text_file(".", "viewer", ".txt", link)


def run():
    from modules import config

    port = int(os.environ["PROBE_PORT"])
    config.PIXHOST_API_BASE_URL = f"http://127.0.0.1:{port}"
    manager, close = {"tk": tk_window, "qt": qt_window}[os.environ["PROBE_UI"]]()
    try:
        Path("ready").write_text(str(time.monotonic_ns()), encoding="ascii")
        smoke(manager)
    finally:
        manager.shutdown()
        manager.bridge.shutdown()
        close()


if __name__ == "__main__":
    # The launcher supplies a fresh, isolated profile for every invocation.
    if (
        not getattr(sys, "frozen", False)
        or Path.home() != Path.cwd()
        or "PROBE_UI" not in os.environ
    ):
        sys.exit(2)
    try:
        run()
    except Exception:
        Path("error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        sys.exit(1)
