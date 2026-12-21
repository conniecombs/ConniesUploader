# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Connie's Uploader Ultimate - Main Entry Point

Refactored lightweight entry point that delegates to modular UI components.
Previously a monolithic 1,078-line file, now properly organized.
"""

import signal
import sys
import os
from loguru import logger
from ui_choice import select_ui


def run_tk():
    import customtkinter as ctk
    from modules.ui import UploaderApp

    # Fix tkinterdnd2 library path for PyInstaller frozen builds
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        # Point to the bundled tkdnd folder inside _MEIPASS
        tkdnd_path = os.path.join(sys._MEIPASS, "tkinterdnd2", "tkdnd")
        if os.path.exists(tkdnd_path):
            os.environ["TKDND_LIBRARY"] = tkdnd_path

    # Set appearance and theme before creating app
    ctk.set_appearance_mode("System")
    ctk.set_default_color_theme("blue")

    # Create and run the application
    app = UploaderApp()

    # Set up signal handlers for graceful shutdown
    def signal_handler(sig, frame):
        """Handle SIGINT (Ctrl+C) and SIGTERM signals."""
        logger.info("Received shutdown signal, cleaning up...")
        app.graceful_shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    app.mainloop()


def main():
    ui, paths = select_ui(sys.argv[1:])
    sys.argv[1:] = paths
    if ui == "tk":
        return run_tk()

    try:
        from modules.ui_qt.app import run
    except ModuleNotFoundError as exc:
        if exc.name not in {"modules.ui_qt", "modules.ui_qt.app"} and (exc.name or "").split(".")[
            0
        ] not in {"PySide6", "shiboken6"}:
            raise
        if getattr(sys, "frozen", False):
            raise SystemExit(
                "This build includes Tk only. Use --ui tk or install a Qt-enabled build."
            )
        raise SystemExit(
            "The optional Qt interface requires python -m pip install -r frontend/requirements-qt.txt"
        )
    return run(paths)


if __name__ == "__main__":
    sys.exit(main())
