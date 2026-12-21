# SPDX-License-Identifier: MIT
"""Launching Tk must never require a Qt runtime."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest

from ui_choice import select_ui


def test_default_and_file_paths(monkeypatch):
    monkeypatch.delenv("CONNIESUPLOADER_UI", raising=False)
    assert select_ui(["a b.jpg"]) == ("tk", ["a b.jpg"])
    assert select_ui(["--ui", "qt", "1.png", "test"]) == ("qt", ["1.png", "test"])
    assert select_ui(["--ui=tk", "--", "--ui"]) == ("tk", ["--ui"])


def test_environment_with_explicit_override(monkeypatch):
    monkeypatch.setenv("CONNIESUPLOADER_UI", "Qt")
    assert select_ui([]) == ("qt", [])
    assert select_ui(["--ui=tk", "send.jpg"]) == ("tk", ["send.jpg"])
    monkeypatch.setenv("CONNIESUPLOADER_UI", "unknown")
    with pytest.raises(SystemExit):
        select_ui([])
    with pytest.raises(SystemExit):
        select_ui(["--ui=unknown"])


def test_tk_default_does_not_import_qt(monkeypatch):
    module = Path(__file__).resolve().parents[1] / "main.py"
    spec = importlib.util.spec_from_file_location("frontend_launcher", module)
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    monkeypatch.setitem(sys.modules, "PySide6", None)
    monkeypatch.setenv("CONNIESUPLOADER_UI", "qt")
    monkeypatch.setattr(sys, "argv", ["main.py", "--ui", "tk", "pic.png"])
    monkeypatch.setattr(launcher, "run_tk", lambda: list(sys.argv))
    assert launcher.main() == ["main.py", "pic.png"]


def test_missing_qt_reports_optional_requirements(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=str(root))
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import sys; sys.modules['PySide6'] = None; import main; main.main()",
            "--ui=qt",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=25,
    )
    assert result.returncode != 0
    assert "requirements-qt.txt" in result.stderr
    assert "Traceback" not in result.stderr
