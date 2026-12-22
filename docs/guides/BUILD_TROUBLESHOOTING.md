# Build Troubleshooting Guide

Connie's Uploader 4.0.0 uses PySide6 for every desktop build. Start in
the repository root. For source runs and direct packaging, activate the
virtual environment from [Development Setup](../CONTRIBUTING.md#development-setup).

| Symptom | First check |
| --- | --- |
| An import fails or no window appears | [Python and Qt](#python-and-qt) |
| The app opens but cannot start the engine | [Source sidecar](#source-sidecar) |
| The build reports missing or unexpected files | [Package verification](#package-verification) |
| A host is missing | [Plugin discovery](#plugin-discovery) |
| A local archive build refuses to start | [Local test archives](#local-test-archives) |

## Preferred Build Commands

Use Python 3.11 through 3.13 and Go 1.26.10 or newer with the platform
scripts. The Go module declares Go 1.26.0. CI and release workflows use
Python 3.11 and Go 1.26.x.

Close the app first. The Windows build script can forcibly close running
copies of `ConniesUploader.exe`. Choose one command for your platform.

| Environment | Command |
| --- | --- |
| Windows PowerShell | `.\build_uploader.bat --ci` |
| Linux or macOS | `./build.sh` |
| Prepared Python environment with Go on PATH | `python scripts/maintenance/package_app.py` |
| Make | `make build` |

The Windows `--ci` flag skips the final pause and opening the output
folder. Both platform scripts set up the root `venv` and can install
missing tools. The Windows script can install Python 3.11.9 for the
current user on 64-bit Windows and portable Go under `.build-tools/`.
For manual installation, see [Python](https://www.python.org/downloads/)
and [Go](https://go.dev/dl/).

All of these builds call the [shared packager](../../scripts/maintenance/package_app.py).
It compiles the Go engine, runs the [PyInstaller recipe](../../packaging/desktop.spec)
and verifies the executable. The recipe obtains the application version
from the packager for Windows file properties and macOS Finder.
Look for `dist/ConniesUploader.exe` on Windows or `dist/ConniesUploader`
on Linux and macOS.

## Python and Qt

For a missing `PySide6` or `shiboken6` import, check the active interpreter,
install the pinned packages and verify Qt Widgets loads.

```bash
python -c "import sys; print(sys.executable, sys.version)"
python -m pip install -r frontend/requirements.txt
python -m pip check
python -c "from PySide6 import QtWidgets, __version__; print(__version__)"
```

If the environment contains conflicting packages, create a fresh virtual
environment with a supported interpreter and repeat the install. Keep the
original environment until the replacement works.

If imports succeed but Qt cannot initialize a platform plugin, check for
overrides such as `QT_PLUGIN_PATH` and `QT_QPA_PLATFORM` in the launching
shell. The Qt tests use `offscreen` by default. A desktop launch needs a
visible platform and a graphical session. For a detailed plugin loading
trace, run `python main.py` with `QT_DEBUG_PLUGINS=1` in a temporary shell.

On Ubuntu, the CI jobs install these libraries for Qt.

```bash
sudo apt-get update
sudo apt-get install -y libegl1 libxkbcommon-x11-0 libxcb-cursor0
```

## Source Sidecar

The source window can open before the engine is built. If the engine
cannot be found, check `go version` and build the sidecar in the
repository root. Repeat after changes to the Go code or after cleanup.

On Windows, use PowerShell.

```powershell
cd backend
go build -trimpath -ldflags="-s -w" -o ../uploader.exe .
cd ..
```

On Linux or macOS, use the executable name without the extension.

```bash
cd backend
go build -trimpath -ldflags="-s -w" -o ../uploader .
cd ..
```

Verify the path and launch the source app.

```bash
python scripts/diagnostics/check_sidecar_location.py
python main.py
```

Packaged builds contain their own engine. The source path check cannot
inspect a packaged executable.

## Package Verification

Run `python scripts/maintenance/package_app.py` from the prepared environment
to see the full build output. Wait for `Verified PySide6 package and embedded
sidecar`. An executable left behind after a verification failure can be
incomplete.

| Verification error | What to check |
| --- | --- |
| Missing `uploader.exe` or `uploader` | Check the Go build log. The packager adds the compiled binary at the archive root. |
| Missing `PySide6.QtWidgets` or Qt Widgets library | Run the [Qt import check](#python-and-qt) in the same environment used to build. |
| Missing platform driver | Check for `qwindows.dll` on Windows, `libqcocoa.dylib` on macOS or `libqxcb.so` on Linux. Rebuild on the target OS with its native Qt installation. |
| Missing `logo.png` or incorrect app icon | Check the [packaging assets](REPOSITORY_LAYOUT.md#packaging-assets). After editing `logo.svg`, run `python scripts/maintenance/render_icons.py` and rebuild. |
| Missing a host module | Check [plugin discovery](#plugin-discovery). |
| Unexpected legacy UI or image libraries | Check the named modules for old imports. The verifier rejects Tk and Pillow modules and bundled libraries. Rebuild from current sources with the shared packager. |

## Plugin Discovery

Run `python scripts/diagnostics/check_plugins.py` and check the list loaded
by `PluginManager`. A 4.0.0 build ships six services.

- `imagebam.com`
- `imgur.com`
- `imx.to`
- `pixhost.cc`
- `turboimagehost`
- `vipr.im`

Resolve source import errors first. The packager collects `modules.plugins`
and checks the six host modules inside the executable. When adding a host,
update the verifier and its tests as described in the
[contributor guide](../CONTRIBUTING.md#adding-or-updating-image-hosts).

## Local Test Archives

Choose a new directory. The helper refuses to overwrite an existing
destination, even an empty one.

```bash
python scripts/maintenance/package_app.py --bundle-dir build/local-v4
```

This mode builds in a temporary directory. The destination receives a
runnable folder, a ZIP on Windows or a `.tar.gz` elsewhere, and an adjacent
`.sha256` file. The folder contains `BUILD.txt` with package versions and
bundled Qt files, plus `SHA256SUMS.txt` for the individual files. Save any
archives you need outside `build/` before cleanup.

## Build Cleanup

Save your work and close the app before cleaning. Preview the affected
files first.

```bash
python scripts/maintenance/clean_generated.py --dry-run
```

Run the same command without `--dry-run` only when ready to remove those
artifacts. This includes `build/`, `dist/`, the source engine, generated
specs, coverage output, caches and crash logs. On Windows, cleanup can
forcibly close all running copies of `ConniesUploader.exe`. The Windows
build script's `--clean` option also deletes the root `venv`. See the
[repository layout](REPOSITORY_LAYOUT.md#local-user-data) for user data
locations.

## Verification Checklist

- [ ] Confirm the packager verified the executable. For a bundle, launch a freshly extracted copy.
- [ ] Open **Tools → Diagnostics** and check the version, platform and six loaded plugins.
- [ ] Drop a folder into the queue and run **Check upload** without sending files.
- [ ] Open **Tools → Gallery manager** and **Tools → Template editor**.
- [ ] Use a local fixture or approved test account to check a small upload, Activity and saved output. Keep scheduled posting off.

## What To Include In A Bug Report

Include the failing command, source or packaged mode, operating system,
Python and Go versions, and the first relevant error. If the app opens,
review the report under **Tools → Diagnostics**. Attach the sidecar path
check for source lookup failures or the verification error for package
failures. Remove private paths, credentials, cookies, image links and post
text from any logs or screenshots before sharing them.
