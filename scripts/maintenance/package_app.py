"""Build a verified PySide6 application with the Go uploader embedded."""

import argparse
import hashlib
from importlib.metadata import version
from importlib.util import find_spec
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED = (
    "tkinter",
    "_tkinter",
    "customtkinter",
    "tkinterdnd2",
    "pystray",
    "pyperclip",
    "modules.plugins.turbo",
    "PIL",
)


def app_version():
    config = (ROOT / "frontend/modules/config.py").read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION = "(\d+\.\d+\.\d+)"$', config, re.MULTILINE)
    if not match:
        raise RuntimeError("Missing application version in frontend/modules/config.py")
    return match[1]


def build(output):
    """Keep generated binaries and work files under the selected root."""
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
        "--distpath",
        str(output / "dist"),
        "--workpath",
        str(output / "build"),
        str(ROOT / "packaging/desktop.spec"),
        "--",
        str(output / sidecar),
        app_version(),
        *EXCLUDED,
    ]
    subprocess.run(command, cwd=ROOT / "frontend", check=True)
    from PyInstaller.archive.readers import CArchiveReader

    binary = output / "dist" / ("ConniesUploader.exe" if os.name == "nt" else "ConniesUploader")
    components = verify_package(CArchiveReader(str(binary)))
    if sys.platform == "darwin":
        verify_macos_app(binary.with_suffix(".app"))
    print(f"Verified PySide6 package and embedded sidecar: {binary}")
    return binary, components


def verify_package(archive):
    """Validate both the Python module table and the extracted files."""
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    required = {"modules.ui_qt.app", "modules.ui_qt.window", "modules.sidecar"}
    for plugin in ("imagebam", "imgur", "imx", "pixhost", "vipr"):
        required.add(f"modules.plugins.{plugin}")
    missing = required.difference(modules)
    files = {name.replace("\\", "/") for name in archive.toc}
    sidecar = "uploader.exe" if sys.platform == "win32" else "uploader"
    if sidecar not in files:
        missing.add(sidecar)
    if "logo.png" not in files:
        missing.add("logo.png")
    if not any(name.startswith("PySide6/QtWidgets.") for name in files):
        missing.add("PySide6.QtWidgets")
    if not any(re.search(r"/(?:lib)?Qt6Widgets\.|/QtWidgets\.framework/", name) for name in files):
        missing.add("Qt Widgets library")
    driver = {"win32": "qwindows.dll", "darwin": "libqcocoa.dylib"}.get(sys.platform, "libqxcb.so")
    if not any(name.endswith("/platforms/" + driver) for name in files):
        missing.add(driver)
    if missing:
        raise RuntimeError("Incomplete package. Missing " + ", ".join(sorted(missing)))
    retired = (*EXCLUDED, "modules.ui", "modules.plugins.schema_renderer")
    prefixes = tuple(name + "." for name in retired)
    forbidden = {m for m in modules if m in retired or m.startswith(prefixes)}
    forbidden.update(
        name
        for name in files
        if re.search(
            r"(?i)(?:^|/)(?:_tkinter\.|_t(?:cl|k)_data/|customtkinter/|tkinter|tkdnd|"
            r"PIL/|pillow[.-]|"
            r"(?:lib)?(?:tcl|tk)(?:\d|\.framework/))",
            name,
        )
    )
    if forbidden:
        raise RuntimeError(
            "Unexpected legacy UI, plugin or image libraries: " + ", ".join(sorted(forbidden))
        )
    return sorted(name for name in files if name.startswith(("PySide6/", "shiboken6/")))


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_macos_app(app):
    """Finder uses the bundle's plist and icon, independently of the Qt window icon."""
    contents = app / "Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    launcher = contents / "MacOS/ConniesUploader"
    icon = contents / "Resources/logo.icns"
    if (
        info.get("CFBundleExecutable") != launcher.name
        or not launcher.is_file()
        or not os.access(launcher, os.X_OK)
    ):
        raise RuntimeError(f"Missing or misconfigured application launcher: {launcher}")
    if (
        info.get("CFBundleIconFile") != icon.name
        or not icon.is_file()
        or checksum(icon) != checksum(ROOT / "packaging/logo.icns")
    ):
        raise RuntimeError(f"Missing or incorrect application icon: {icon}")
    for key in ("CFBundleShortVersionString", "CFBundleVersion"):
        if info.get(key) != app_version():
            raise RuntimeError(f"Incorrect application version in {key}")
    for link in app.rglob("*"):
        if link.is_symlink() and (
            link.readlink().is_absolute()
            or not link.exists()
            or not link.resolve().is_relative_to(app.resolve())
        ):
            raise RuntimeError(f"Non-portable application symlink: {link}")


def bundle(destination, binary, components):
    """Package the verified executable, native app if present and static support files."""
    name = (
        f"ConniesUploader-v{app_version()}-{platform.system().lower()}-{platform.machine().lower()}"
    )
    folder = destination / name
    folder.mkdir()
    executable = folder / binary.name
    shutil.copy2(binary, executable)
    fingerprint = checksum(executable)
    if fingerprint != checksum(binary):
        raise RuntimeError("The executable changed while copying.")
    if sys.platform == "darwin":
        # Keep the signed app intact. Its executable can differ from the raw binary.
        source = binary.with_suffix(".app")
        app = folder / source.name
        shutil.copytree(source, app, symlinks=True)
        verify_macos_app(app)
    shutil.copyfile(ROOT / "LICENSE", folder / "LICENSE")
    shutil.copyfile(ROOT / "packaging/README.txt", folder / "README.txt")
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
        f"{fingerprint if p == executable else checksum(p)}  {p.relative_to(folder).as_posix()}\n"
        for p in sorted(folder.rglob("*"))
        if p.is_file() and not p.is_symlink()
    )
    (folder / "SHA256SUMS.txt").write_text(hashes, encoding="ascii", newline="\n")
    archive = Path(
        shutil.make_archive(
            str(folder), "zip" if sys.platform == "win32" else "gztar", destination, name
        )
    )
    archive.with_suffix(archive.suffix + ".sha256").write_text(
        f"{checksum(archive)}  {archive.name}\n", encoding="ascii", newline="\n"
    )
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bundle-dir",
        type=Path,
        help="Build a standalone archive and checksums in a new directory instead of dist.",
    )
    args = parser.parse_args()
    if find_spec("PySide6") is None:
        parser.error("PySide6 is required. Install frontend/requirements.txt before building.")
    if not args.bundle_dir:
        build(ROOT)
        return

    destination = args.bundle_dir.absolute()
    if destination.exists():
        parser.error("Choose a new --bundle-dir. Existing builds are left untouched.")
    with tempfile.TemporaryDirectory(prefix="connies-bundle-") as work:
        binary, components = build(Path(work))
        destination.mkdir(parents=True)
        print("Local package:", bundle(destination, binary, components))


if __name__ == "__main__":
    main()
