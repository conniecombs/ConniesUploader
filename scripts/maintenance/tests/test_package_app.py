# SPDX-License-Identifier: MIT
"""Exercise the local packaging path without Qt, PyInstaller or a compiler."""

import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import plistlib
import runpy
import shutil
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "package_app.py"
spec = importlib.util.spec_from_file_location("package_app", SCRIPT)
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class PackageTests(unittest.TestCase):
    def test_macos_recipe_sets_native_versions_before_signing(self):
        recipe = package.ROOT / "packaging/desktop.spec"
        hooks = SimpleNamespace(collect_submodules=Mock(return_value=[]))
        bundle = Mock()
        native = {
            "Analysis": Mock(),
            "PYZ": Mock(),
            "EXE": Mock(),
            "BUNDLE": bundle,
            "SPECPATH": str(recipe.parent),
        }
        version = package.app_version()
        argv = [str(recipe), "uploader", version, *package.EXCLUDED]
        with (
            patch.object(sys, "path", sys.path.copy()),
            patch.object(sys, "argv", argv),
            patch.object(sys, "platform", "darwin"),
            patch.dict(sys.modules, {"PyInstaller.utils.hooks": hooks}),
        ):
            runpy.run_path(str(recipe), init_globals=native)
        options = bundle.call_args.kwargs
        self.assertEqual(options["version"], version)
        self.assertEqual(options["info_plist"]["CFBundleVersion"], version)
        self.assertEqual(Path(options["icon"]), recipe.parent / "logo.icns")
        self.assertEqual(native["Analysis"].call_args.kwargs["excludes"], list(package.EXCLUDED))

    def test_macos_verifier_rejects_stale_version(self):
        with tempfile.TemporaryDirectory() as folder:
            _, app = self.make_macos_app(Path(folder))
            plist = app / "Contents/Info.plist"
            info = plistlib.loads(plist.read_bytes())
            info["CFBundleShortVersionString"] = "0.0.0"
            plist.write_bytes(plistlib.dumps(info))
            with self.assertRaisesRegex(RuntimeError, "version"):
                package.verify_macos_app(app)

    def test_standard_build_keeps_existing_destination(self):
        with (
            patch.object(sys, "argv", ["package_app.py"]),
            patch.object(package, "find_spec", return_value=True),
            patch.object(package, "build") as build,
        ):
            package.main()
            build.assert_called_once_with(package.ROOT)

    def test_missing_gui_dependency_blocks_build(self):
        with (
            patch.object(sys, "argv", ["package_app.py"]),
            patch.object(package, "find_spec", return_value=None),
            patch.object(package, "build") as build,
            contextlib.redirect_stderr(io.StringIO()) as errors,
        ):
            with self.assertRaises(SystemExit):
                package.main()
            self.assertIn("PySide6 is required", errors.getvalue())
            build.assert_not_called()

    def test_never_overwrite_a_previous_bundle(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(sys, "argv", ["package_app.py", "--bundle-dir", folder]),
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

    def test_verify_requires_qt_sidecar_all_hosts_and_platform_plugin(self):
        modules = {"modules.sidecar", "modules.ui_qt.app", "modules.ui_qt.window"}
        modules.update(
            f"modules.plugins.{p}" for p in "pixhost imx imgur vipr imagebam".split()
        )
        archive = Mock()
        archive.open_embedded_archive.return_value = SimpleNamespace(toc=modules)
        for system, plugin, library in (
            ("win32", r"PySide6\plugins\platforms\qwindows.dll", r"PySide6\Qt6Widgets.dll"),
            (
                "linux",
                "PySide6/Qt/plugins/platforms/libqxcb.so",
                "PySide6/Qt/lib/libQt6Widgets.so.6",
            ),
            (
                "darwin",
                "PySide6/Qt/plugins/platforms/libqcocoa.dylib",
                "PySide6/Qt/lib/QtWidgets.framework/Versions/A/QtWidgets",
            ),
        ):
            with patch.object(sys, "platform", system):
                sidecar = "uploader.exe" if system == "win32" else "uploader"
                archive.toc = {sidecar, plugin, library, "PySide6/QtWidgets.abi3.so", "logo.png"}
                expected = sorted(
                    name.replace("\\", "/") for name in archive.toc - {sidecar, "logo.png"}
                )
                self.assertEqual(package.verify_package(archive), expected)
                for name in tuple(modules):
                    modules.remove(name)
                    with self.assertRaisesRegex(RuntimeError, name):
                        package.verify_package(archive)
                    modules.add(name)
                for name in tuple(archive.toc):
                    archive.toc.remove(name)
                    with self.assertRaisesRegex(RuntimeError, "Missing"):
                        package.verify_package(archive)
                    archive.toc.add(name)
                for name in (
                    "tkinter.ttk",
                    "modules.ui.main_window",
                    "modules.plugins.turbo",
                    "pystray",
                    "customtkinter",
                    "PIL",
                    "PIL.Image",
                ):
                    modules.add(name)
                    with self.assertRaisesRegex(RuntimeError, "legacy UI"):
                        package.verify_package(archive)
                    modules.remove(name)
                for name in (
                    "_tkinter.pyd",
                    "lib/_tkinter.cpython-311.so",
                    r"_tk_data\tk.tcl",
                    "_tcl_data/init.tcl",
                    "Tk.framework/Versions/8.6/Tk",
                    "tcl86t.dll",
                    "libtk9.0.so",
                    "PIL/_imaging.cp311-win_amd64.pyd",
                    "pillow.libs/libjpeg.so",
                    "pillow-13.0.0.dist-info/METADATA",
                ):
                    archive.toc.add(name)
                    with self.assertRaisesRegex(RuntimeError, "legacy UI"):
                        package.verify_package(archive)
                    archive.toc.remove(name)

    def test_archive_contains_only_selected_files_and_verified_checksums(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(sys, "platform", "win32" if os.name == "nt" else "linux"),
            patch.object(package, "version", return_value="1.0.0"),
        ):
            root = Path(folder)
            binary = root / ("ConniesUploader.exe" if os.name == "nt" else "ConniesUploader")
            binary.write_bytes(b"executable")
            (root / "user_settings.json").write_text("private")
            output = root / "new bundle"
            with (
                patch.object(sys, "argv", ["package_app.py", "--bundle-dir", str(output)]),
                patch.object(package, "find_spec", return_value=True),
                patch.object(
                    package, "build", return_value=(binary, ["PySide6/QtWidgets.pyd"])
                ) as build,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                package.main()
                self.assertNotEqual(build.call_args.args[0], package.ROOT)
            (archive,) = output.glob("*.zip" if os.name == "nt" else "*.tar.gz")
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
            self.assertEqual(contents, expected)
            lines = (bundle / "SHA256SUMS.txt").read_text().splitlines()
            verified = set()
            for line in lines:
                digest, name = line.split("  ", 1)
                self.assertEqual(digest, hashlib.sha256((bundle / name).read_bytes()).hexdigest())
                verified.add(name)
            self.assertEqual(verified, expected - {"SHA256SUMS.txt"})

    def make_macos_app(self, root):
        binary = root / "ConniesUploader"
        binary.write_bytes(b"raw executable")
        app = binary.with_suffix(".app")
        contents = app / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "Resources").mkdir()
        launcher = contents / "MacOS/ConniesUploader"
        launcher.write_bytes(b"signed executable")
        launcher.chmod(0o755)
        shutil.copyfile(package.ROOT / "packaging/logo.icns", contents / "Resources/logo.icns")
        info = {
            "CFBundleExecutable": launcher.name,
            "CFBundleIconFile": "logo.icns",
            "CFBundleVersion": package.app_version(),
            "CFBundleShortVersionString": package.app_version(),
        }
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        return binary, app

    def test_macos_app_requires_native_icon_and_launcher(self):
        with tempfile.TemporaryDirectory() as folder:
            _, app = self.make_macos_app(Path(folder))
            package.verify_macos_app(app)
            icon = app / "Contents/Resources/logo.icns"
            icon.write_bytes(b"wrong icon")
            with self.assertRaisesRegex(RuntimeError, "icon"):
                package.verify_macos_app(app)
            (app / "Contents/MacOS/ConniesUploader").unlink()
            with self.assertRaisesRegex(RuntimeError, "launcher"):
                package.verify_macos_app(app)

    def test_macos_bundle_includes_signed_app_raw_executable_and_nested_checksums(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(sys, "platform", "darwin"),
            patch.object(package.platform, "system", return_value="Darwin"),
            patch.object(package, "version", return_value="1.0.0"),
        ):
            root = Path(folder)
            binary, app = self.make_macos_app(root)
            output = root / "output"
            output.mkdir()
            archive = package.bundle(output, binary, [])
            digest = Path(str(archive) + ".sha256").read_text().split()[0]
            self.assertEqual(digest, hashlib.sha256(archive.read_bytes()).hexdigest())
            with tarfile.open(archive) as tar:
                prefix = archive.name.removesuffix(".tar.gz") + "/"
                entries = {
                    member.name.removeprefix(prefix): tar.extractfile(member).read()
                    for member in tar
                    if member.isfile()
                }
            self.assertEqual(entries[binary.name], b"raw executable")
            for path in app.rglob("*"):
                if path.is_file():
                    self.assertEqual(entries[path.relative_to(root).as_posix()], path.read_bytes())
            hashes = entries.pop("SHA256SUMS.txt").decode().splitlines()
            expected = [
                f"{hashlib.sha256(data).hexdigest()}  {name}" for name, data in entries.items()
            ]
            self.assertCountEqual(hashes, expected)

    @unittest.skipIf(os.name == "nt", "Creating symlinks on Windows may require privileges")
    def test_macos_archive_preserves_relative_links_but_materializes_raw_binary(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(sys, "platform", "darwin"),
            patch.object(package, "version", return_value="1.0.0"),
        ):
            root = Path(folder)
            binary, app = self.make_macos_app(root)
            launcher = app / "Contents/MacOS/ConniesUploader"
            binary.unlink()
            binary.symlink_to(launcher.relative_to(root))
            alias = app / "Contents/Resources/alias"
            alias.symlink_to("../MacOS/ConniesUploader")
            output = root / "output"
            output.mkdir()
            archive = package.bundle(output, binary, [])
            with tarfile.open(archive) as tar:
                prefix = archive.name.removesuffix(".tar.gz") + "/"
                self.assertTrue(tar.getmember(prefix + binary.name).isfile())
                link = tar.getmember(prefix + alias.relative_to(root).as_posix())
                self.assertTrue(link.issym())
                self.assertEqual(link.linkname, "../MacOS/ConniesUploader")
            launcher.unlink()
            with self.assertRaisesRegex(RuntimeError, "launcher"):
                package.verify_macos_app(app)
