# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Private frozen entry point for packages.py. No user files, settings or services."""

import os
import sys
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


def check_sidecar(manager):
    child = manager.bridge.proc
    if not child or Path(child.args[0]).resolve().parent != Path(sys._MEIPASS).resolve():
        raise RuntimeError("Expected the bundled sidecar")


def qt_smoke():
    """Use the production queue, preflight, upload session and output writer."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from modules import config
    from modules.ui_qt.window import MainWindow
    from ui_choice import select_ui

    app = QApplication([])
    window = MainWindow(credentials={})
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)

    def wait_for_idle():
        deadline = time.monotonic() + 25
        while window.imports.busy or window.uploads.busy:
            if time.monotonic() >= deadline:
                raise TimeoutError(window.activity.toPlainText())
            app.processEvents()
            time.sleep(0.005)

    try:
        window.show()
        window.auto_copy.setChecked(False)
        window.host.service.setCurrentIndex(window.host.service.findData(config.PIXHOST_SERVICE_ID))
        window.host.auto_gallery.setChecked(False)
        if window.host.plugin.id != config.PIXHOST_SERVICE_ID:
            raise RuntimeError("Missing packaged Pixhost plugin")
        window.uploads.check_engine(window.host.configuration())
        check_sidecar(window.uploads.manager)
        app.processEvents()
        Path("ready").write_text(str(time.monotonic_ns()), encoding="ascii")

        # Exercise the folder argument used by Explorer, including spaces.
        folder = Path.cwd() / "Sample folder"
        folder.mkdir()
        Path("sample.png").rename(folder / "sample.png")
        ui, paths = select_ui(["--ui", "qt", "--", str(folder)])
        if ui != "qt" or paths != [str(folder)]:
            raise RuntimeError("Incorrect Qt folder arguments")
        window.import_paths(paths)
        wait_for_idle()
        if len(window.view.paths()) != 1 or not window.check_button.isEnabled():
            raise RuntimeError(window.feedback.imports.toPlainText())
        window.check_button.click()
        if window.uploads.run or window.uploads.busy or not window.upload.isEnabled():
            raise RuntimeError("Preflight must leave the image ready to upload")
        window.upload.click()
        wait_for_idle()
        session = window.uploads
        if session.unsaved or len(session.files) != 1 or not session.texts:
            raise RuntimeError(window.activity.toPlainText())
        saved = Path(session.files[0])
        history = Path(session.history_dir) / saved.name
        (path,) = window.view.paths()
        viewer = window.view.groups[0].batch[path].result[0]
        if (
            viewer not in saved.read_text(encoding="utf-8")
            or history.read_bytes() != saved.read_bytes()
        ):
            raise RuntimeError("Missing viewer link or inconsistent output history")
        Path("viewer.txt").write_text(viewer, encoding="utf-8")
    finally:
        window.shutdown()
        window.close()
        app.quit()


def tk_smoke(manager):
    from modules import config
    from modules.ui.Main_Window.runtime import write_new_text_file

    class Group:
        title = "Smoke"
        files = [str(Path.cwd() / "sample.png")]
        cover_files = []

    group = Group()
    check_sidecar(manager)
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
    if os.environ["PROBE_UI"] == "qt":
        return qt_smoke()
    manager, close = tk_window()
    try:
        Path("ready").write_text(str(time.monotonic_ns()), encoding="ascii")
        tk_smoke(manager)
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
