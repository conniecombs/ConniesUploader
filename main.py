# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Compatibility launcher for running Connie's Uploader from the repo root."""

from __future__ import annotations

import os
import runpy
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path


def _repo_venv_python(repo_root: Path) -> Path:
    if os.name == "nt":
        return repo_root / "venv" / "Scripts" / "python.exe"
    return repo_root / "venv" / "bin" / "python"


def _same_path(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(os.path.abspath(os.fspath(left))) == os.path.normcase(
        os.path.abspath(os.fspath(right))
    )


def _frontend_runtime_problem() -> str | None:
    if find_spec("PySide6") is None:
        return "PySide6 is missing"
    return None


def _relaunch_with_repo_venv_if_needed(repo_root: Path, launcher_path: Path) -> None:
    runtime_problem = _frontend_runtime_problem()
    if runtime_problem is None:
        return

    venv_python = _repo_venv_python(repo_root)
    if venv_python.exists() and not _same_path(sys.executable, venv_python):
        args = [str(venv_python), str(launcher_path), *sys.argv[1:]]
        if os.name == "nt":
            # The Windows CRT joins execv arguments with spaces without quoting them.
            args = [subprocess.list2cmdline([arg]) for arg in args]
        os.execv(str(venv_python), args)

    requirements = repo_root / "frontend" / "requirements.txt"
    raise RuntimeError(
        f"Frontend runtime unavailable: {runtime_problem}. Install frontend dependencies with "
        f'"{sys.executable}" -m pip install -r "{requirements}", or run '
        f'"{venv_python}" "{launcher_path}".'
    )


def main() -> None:
    launcher_path = Path(__file__).resolve()
    repo_root = launcher_path.parent
    frontend_root = repo_root / "frontend"
    frontend_main = frontend_root / "main.py"

    if not frontend_main.exists():
        raise FileNotFoundError(f"Frontend entry point not found: {frontend_main}")

    sys.path.insert(0, str(frontend_root))
    _relaunch_with_repo_venv_if_needed(repo_root, launcher_path)
    from launch_args import input_paths

    # Resolve files in the caller's directory before changing the working directory.
    paths = input_paths(sys.argv[1:])
    sys.argv[1:] = ["--", *(os.path.abspath(path) for path in paths)]
    os.chdir(frontend_root)
    sys.argv[0] = str(frontend_main)
    runpy.run_path(str(frontend_main), run_name="__main__")


if __name__ == "__main__":
    main()
