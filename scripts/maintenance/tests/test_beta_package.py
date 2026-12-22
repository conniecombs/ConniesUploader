# SPDX-License-Identifier: MIT
"""Exercise the local packaging path without Qt, PyInstaller or a compiler."""

import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "package_app.py"
spec = importlib.util.spec_from_file_location("package_app", SCRIPT)
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class BetaPackageTests(unittest.TestCase):
    def test_standard_and_explicit_qt_builds_keep_existing_destinations(self):
        for args, expected in (([], False), (["--with-qt"], True)):
            with (
                patch.object(sys, "argv", ["package_app.py", *args]),
                patch.object(package, "find_spec", return_value=True),
                patch.object(package, "build") as build,
            ):
                package.main()
                build.assert_called_once_with(expected, package.ROOT)

    def test_never_overwrite_a_previous_beta(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(sys, "argv", ["package_app.py", "--beta-dir", folder]),
            patch.object(package, "find_spec", return_value=True),
            patch.object(package, "build") as build,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            original = Path(folder) / "previous.txt"
            original.write_text("keep")
            with self.assertRaises(SystemExit):
                package.main()
            build.assert_not_called()
            self.assertEqual(original.read_text(), "keep")

    def test_verify_requires_both_uis_all_hosts_and_platform_plugin(self):
        modules = {
            "ui_choice",
            "customtkinter",
            "tkinterdnd2",
            "modules.sidecar",
            "modules.ui.main_window",
            "modules.ui_qt.app",
            "modules.ui_qt.window",
        }
        modules.update(
            f"modules.plugins.{p}" for p in "pixhost turbo imx imgur vipr imagebam".split()
        )
        archive = Mock()
        archive.open_embedded_archive.return_value = SimpleNamespace(toc=modules)
        for system, plugin in (
            ("win32", r"PySide6\plugins\platforms\qwindows.dll"),
            ("linux", "PySide6/Qt/plugins/platforms/libqxcb.so"),
            ("darwin", "PySide6/Qt/plugins/platforms/libqcocoa.dylib"),
        ):
            with patch.object(sys, "platform", system):
                archive.toc = {"lib/_tkinter.so", plugin}
                self.assertEqual(package.verify_beta(archive), [plugin.replace("\\", "/")])
                for name in ("modules.ui.main_window", "modules.ui_qt.app", "modules.plugins.imx"):
                    modules.remove(name)
                    with self.assertRaisesRegex(RuntimeError, name):
                        package.verify_beta(archive)
                    modules.add(name)
                archive.toc.remove(plugin)
                with self.assertRaisesRegex(RuntimeError, "Missing"):
                    package.verify_beta(archive)

    def test_archive_contains_only_selected_files_and_verified_checksums(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(package, "version", return_value="1.0.0"),
        ):
            root = Path(folder)
            binary = root / ("ConniesUploader.exe" if os.name == "nt" else "ConniesUploader")
            binary.write_bytes(b"executable")
            (root / "user_settings.json").write_text("private")
            output = root / "new beta"
            output.mkdir()
            archive = package.bundle_beta(output, binary, ["PySide6/QtWidgets.pyd"])
            digest = Path(str(archive) + ".sha256").read_text().split()[0]
            self.assertEqual(digest, hashlib.sha256(archive.read_bytes()).hexdigest())
            shutil.unpack_archive(archive, root / "extracted")
            (bundle,) = (root / "extracted").iterdir()
            self.assertIn(
                hashlib.sha256(binary.read_bytes()).hexdigest(),
                (bundle / "BUILD.txt").read_text(),
            )
            contents = {f.name for f in bundle.iterdir()}
            expected = {binary.name, "README.txt", "LICENSE", "BUILD.txt", "SHA256SUMS.txt"}
            for ui in ("tk", "qt"):
                filename = f"Start {ui.title()}.cmd" if os.name == "nt" else f"start-{ui}.sh"
                expected.add(filename)
                self.assertIn(f"--ui {ui}", (bundle / filename).read_text())
            self.assertEqual(contents, expected)
            lines = (bundle / "SHA256SUMS.txt").read_text().splitlines()
            verified = set()
            for line in lines:
                digest, name = line.split("  ", 1)
                self.assertEqual(digest, hashlib.sha256((bundle / name).read_bytes()).hexdigest())
                verified.add(name)
            self.assertEqual(verified, expected - {"SHA256SUMS.txt"})
