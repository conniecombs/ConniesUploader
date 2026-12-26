# SPDX-License-Identifier: MIT
"""File arguments and compatibility with previous Explorer registrations."""

import importlib.util
from pathlib import Path
import sys

import pytest

from launch_args import input_paths


@pytest.mark.parametrize("prefix", [[], ["--ui", "qt"], ["--ui=qt"]])
def test_preserve_paths_after_launcher_options(prefix, monkeypatch):
    monkeypatch.setenv("CONNIESUPLOADER_UI", "tk")
    paths = ["Album with spaces", "日本語.png", "--ui", "tk", "--"]
    assert input_paths([*prefix, "--", *paths]) == paths
    assert input_paths([*prefix, *paths[:2]]) == paths[:2]
    assert input_paths(prefix) == []


def test_removed_interface_is_not_a_file_argument():
    with pytest.raises(SystemExit):
        input_paths(["--ui", "tk"])


def test_root_launcher_resolves_paths_before_changing_directory(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("root_launcher", root / "main.py")
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys, "argv", ["main.py", "--ui", "qt", "--", "test file.png"])
    monkeypatch.setattr(launcher.runpy, "run_path", lambda *args, **kwargs: None)
    launcher.main()
    assert input_paths(sys.argv[1:]) == [str(tmp_path / "test file.png")]


def test_missing_runtime_points_to_the_standard_install(monkeypatch):
    file = Path(__file__).resolve().parents[1] / "main.py"
    spec = importlib.util.spec_from_file_location("frontend_launcher", file)
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    monkeypatch.setitem(sys.modules, "modules.ui_qt.app", None)
    original = __import__

    def missing(name, *args, **kwargs):
        if name == "modules.ui_qt.app":
            raise ModuleNotFoundError(name="PySide6")
        return original(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", missing)
    with pytest.raises(SystemExit, match="frontend/requirements.txt"):
        launcher.main()
