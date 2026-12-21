"""Build the same desktop package in CI and release workflows."""

import argparse
import os
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-qt",
        action="store_true",
        help="Include the optional Qt interface and retain Tk as default.",
    )
    args = parser.parse_args()
    if args.with_qt and find_spec("PySide6") is None:
        parser.error("Install frontend/requirements-qt.txt before using --with-qt.")
    sidecar = "uploader.exe" if os.name == "nt" else "uploader"
    subprocess.run(
        ["go", "build", "-trimpath", "-ldflags=-s -w", "-o", str(ROOT / sidecar), "."],
        cwd=ROOT / "backend",
        check=True,
    )
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--noupx",
        "--onefile",
        "--noconsole",
        "--name",
        "ConniesUploader",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build"),
        "--specpath",
        str(ROOT / "packaging"),
        "--add-binary",
        f"{ROOT / sidecar}{os.pathsep}.",
        "--add-data",
        f"{ROOT / 'packaging/logo.ico'}{os.pathsep}.",
        "--additional-hooks-dir",
        str(ROOT / "packaging/pyinstaller_hooks"),
        "--collect-all",
        "tkinterdnd2",
        "--collect-all",
        "customtkinter",
        "--collect-submodules",
        "modules.plugins",
    ]
    if not args.with_qt:
        command += [
            "--exclude-module",
            "modules.ui_qt",
            "--exclude-module",
            "PySide6",
            "--exclude-module",
            "shiboken6",
        ]
    if os.name == "nt":
        command += ["--icon", str(ROOT / "packaging/logo.ico")]
    subprocess.run(command + ["main.py"], cwd=ROOT / "frontend", check=True)
    from PyInstaller.archive.readers import CArchiveReader

    binary = ROOT / "dist" / ("ConniesUploader.exe" if os.name == "nt" else "ConniesUploader")
    archive = CArchiveReader(str(binary))
    if sidecar not in archive.toc:
        raise RuntimeError(f"Package is missing {sidecar}")
    contains_qt = any("Qt6Widgets" in key or "QtWidgets" in key for key in archive.toc)
    if contains_qt != args.with_qt:
        raise RuntimeError("Unexpected Qt runtime contents in package")
    print(f"Verified package and embedded sidecar: {binary}")


if __name__ == "__main__":
    main()
