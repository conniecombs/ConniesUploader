"""Build the standard desktop package or a separate, local dual-UI beta."""

import argparse
import hashlib
from importlib.metadata import version
from importlib.util import find_spec
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def build(with_qt, output):
    """Keep all generated binaries, specs and work files under the selected root."""
    sidecar = "uploader.exe" if os.name == "nt" else "uploader"
    subprocess.run(
        ["go", "build", "-trimpath", "-ldflags=-s -w", "-o", str(output / sidecar), "."],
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
        str(output / "dist"),
        "--workpath",
        str(output / "build"),
        "--specpath",
        str(output / "packaging"),
        "--add-binary",
        f"{output / sidecar}{os.pathsep}.",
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
    if not with_qt:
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

    binary = output / "dist" / ("ConniesUploader.exe" if os.name == "nt" else "ConniesUploader")
    archive = CArchiveReader(str(binary))
    if sidecar not in archive.toc:
        raise RuntimeError(f"Package is missing {sidecar}")
    contains_qt = any("Qt6Widgets" in key or "QtWidgets" in key for key in archive.toc)
    if contains_qt != with_qt:
        raise RuntimeError("Unexpected Qt runtime contents in package")
    print(f"Verified package and embedded sidecar: {binary}")
    return binary, archive


def verify_beta(archive):
    """Check both launch paths, plugin discovery and the native Qt display driver."""
    required = {
        "ui_choice",
        "modules.ui.main_window",
        "modules.ui_qt.app",
        "modules.ui_qt.window",
        "modules.sidecar",
        "customtkinter",
        "tkinterdnd2",
    }
    for plugin in ("imagebam", "imgur", "imx", "pixhost", "turbo", "vipr"):
        required.add(f"modules.plugins.{plugin}")
    missing = required.difference(archive.open_embedded_archive("PYZ.pyz").toc)
    files = {name.replace("\\", "/") for name in archive.toc}
    if not any(Path(name).name.startswith("_tkinter.") for name in files):
        missing.add("_tkinter")
    driver = {"win32": "qwindows.dll", "darwin": "libqcocoa.dylib"}.get(sys.platform, "libqxcb.so")
    if not any(name.endswith("/platforms/" + driver) for name in files):
        missing.add(driver)
    if missing:
        raise RuntimeError("Incomplete beta package. Missing " + ", ".join(sorted(missing)))
    return sorted(name for name in files if name.startswith(("PySide6/", "shiboken6/")))


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def bundle_beta(destination, binary, components):
    """Package only the verified executable, launchers and static tester information."""
    name = f"ConniesUploader-beta-{platform.system().lower()}-{platform.machine().lower()}"
    folder = destination / name
    folder.mkdir()
    executable = folder / binary.name
    shutil.copy2(binary, executable)
    fingerprint = checksum(executable)
    if fingerprint != checksum(binary):
        raise RuntimeError("The beta executable changed while copying.")
    shutil.copyfile(ROOT / "LICENSE", folder / "LICENSE")
    shutil.copyfile(ROOT / "packaging/BETA_README.txt", folder / "README.txt")
    for ui in ("tk", "qt"):
        if os.name == "nt":
            launcher = folder / f"Start {ui.title()}.cmd"
            launcher.write_text(
                "@echo off\nsetlocal DisableDelayedExpansion\n"
                f'start "" /D "%~dp0" "%~dp0{binary.name}" --ui {ui}\n',
                encoding="ascii",
            )
        else:
            launcher = folder / f"start-{ui}.sh"
            launcher.write_text(
                '#!/bin/sh\ncd "$(dirname "$0")" || exit 1\n' f'exec "./{binary.name}" --ui {ui}\n',
                encoding="ascii",
            )
            launcher.chmod(0o755)
    report = [
        name,
        f"Executable SHA-256 {fingerprint}",
        f"Python {platform.python_version()}",
        *(f"{pkg} {version(pkg)}" for pkg in ("PyInstaller", "PySide6-Essentials", "shiboken6")),
        "",
        "Bundled PySide6 and Shiboken files",
        *components,
    ]
    (folder / "BUILD.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    hashes = "".join(
        f"{fingerprint if p == executable else checksum(p)}  {p.name}\n"
        for p in sorted(folder.iterdir())
    )
    (folder / "SHA256SUMS.txt").write_text(hashes, encoding="ascii", newline="\n")
    archive = Path(
        shutil.make_archive(str(folder), "zip" if os.name == "nt" else "gztar", destination, name)
    )
    archive.with_suffix(archive.suffix + ".sha256").write_text(
        f"{checksum(archive)}  {archive.name}\n", encoding="ascii", newline="\n"
    )
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-qt",
        action="store_true",
        help="Include the optional Qt interface and retain Tk as default.",
    )
    parser.add_argument(
        "--beta-dir",
        type=Path,
        help="Build both interfaces and a local test archive in a new directory.",
    )
    args = parser.parse_args()
    if (args.with_qt or args.beta_dir) and find_spec("PySide6") is None:
        parser.error("Install frontend/requirements-qt.txt to include Qt.")
    if not args.beta_dir:
        build(args.with_qt, ROOT)
        return

    destination = args.beta_dir.absolute()
    if destination.exists():
        parser.error("Choose a new --beta-dir. Existing builds are left untouched.")
    with tempfile.TemporaryDirectory(prefix="connies-beta-") as work:
        binary, contents = build(True, Path(work))
        components = verify_beta(contents)
        destination.mkdir(parents=True)
        print("Local beta package:", bundle_beta(destination, binary, components))


if __name__ == "__main__":
    main()
