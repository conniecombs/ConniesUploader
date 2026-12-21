"""Opt-in real-widget tests, isolated from the main Tk test helpers."""

import os
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

if find_spec("PySide6") is None or find_spec("pytestqt") is None:
    collect_ignore_glob = ["test_*.py"]
else:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("PYTEST_QT_API", "pyside6")


class Manager:
    def __init__(self, progress, results, cancel):
        self.bridge = Mock()
        self.bridge.is_process_alive.return_value = True
        self.progress = progress
        self.runs = []
        self.cancel_batch = Mock()
        self.shutdown = Mock()
        self.error = None

    def start_batch(self, jobs, cfg, creds, *, result_queue, ui_generation):
        self.runs.append((jobs, cfg, result_queue, ui_generation))
        if self.error:
            raise self.error

    def event(self, kind, path, value, run=-1):
        self.progress.put((kind, path, value, self.runs[run][-1]))

    def finish(self, path, run=-1):
        self.event("status", path, "Uploaded", run)
        self.runs[run][2].put((path, "https://example.invalid/" + Path(path).name, ""))
        self.event("status", path, "Done", run)


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    from modules import config
    from modules.template_manager import TemplateManager
    from modules.ui_qt import uploads
    from modules.ui_qt.window import MainWindow

    monkeypatch.setattr(uploads, "UploadManager", Manager)
    monkeypatch.setattr(uploads.SidecarBridge, "set_worker_count", lambda count: None)
    store = SimpleNamespace(
        load=lambda: {"service": config.PIXHOST_SERVICE_ID, "auto_copy": False},
        save=Mock(),
        get_recovery_issue=lambda: None,
    )
    win = MainWindow(
        store,
        TemplateManager(str(tmp_path / "templates.json")),
        {},
        tmp_path / "output",
        tmp_path / "history",
    )
    qtbot.addWidget(win, before_close_func=lambda w: w.shutdown())
    win.show()
    return win
