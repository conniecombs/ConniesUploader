# SPDX-License-Identifier: MIT
"""PyInstaller recipe. package_app.py passes the sidecar, version and exclusions."""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_submodules

assets = Path(SPECPATH)
frontend = assets.parent / "frontend"
sidecar, app_version, *excluded = sys.argv[1:]
sys.path.insert(0, str(frontend))

analysis = Analysis(
    [str(frontend / "main.py")],
    pathex=[str(frontend)],
    binaries=[(sidecar, ".")],
    datas=[(str(assets / "logo.png"), ".")],
    hiddenimports=collect_submodules("modules.plugins", filter=lambda name: name not in excluded),
    excludes=excluded,
)

options = {}
if sys.platform == "win32":
    from PyInstaller.utils.win32 import versioninfo as vi

    numeric_version = (*map(int, app_version.split(".")), 0)
    strings = [
        vi.StringStruct("FileDescription", "Connie's Uploader"),
        vi.StringStruct("FileVersion", app_version),
        vi.StringStruct("OriginalFilename", "ConniesUploader.exe"),
        vi.StringStruct("ProductName", "Connie's Uploader"),
        vi.StringStruct("ProductVersion", app_version),
    ]
    options["icon"] = str(assets / "logo.ico")
    options["version"] = vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=numeric_version, prodvers=numeric_version),
        kids=[
            vi.StringFileInfo([vi.StringTable("040904B0", strings)]),
            vi.VarFileInfo([vi.VarStruct("Translation", [1033, 1200])]),
        ],
    )

exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="ConniesUploader",
    console=False,
    upx=False,
    **options,
)

if sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name="ConniesUploader.app",
        icon=str(assets / "logo.icns"),
        version=app_version,
        info_plist={"CFBundleVersion": app_version},
    )
