# Repository Layout

Connie's Uploader 4.0.0 has one PySide6 desktop interface and a local Go
upload engine. For installation and test commands, see the
[contributor guide](../CONTRIBUTING.md). For the upload sequence and
service boundaries, see [Architecture](../ARCHITECTURE.md).

## Source Directories

| Path | Responsibility |
| --- | --- |
| [main.py](../../main.py) | Repository launcher. Resolves paths before switching to the frontend. |
| [frontend/main.py](../../frontend/main.py) and [launch_args.py](../../frontend/launch_args.py) | Source and packaged entry point, file and folder arguments. |
| [frontend/modules/ui_qt/](../../frontend/modules/ui_qt/) | Qt application, main window, dialogs, desktop integration and worker signals. |
| [frontend/modules/plugins/](../../frontend/modules/plugins/) | Automatically discovered host plugins and their settings schemas. |
| [frontend/modules/](../../frontend/modules/) | Queue state, uploads, host responses, settings, templates, galleries, posting and sidecar communication. |
| [frontend/tests/](../../frontend/tests/) and [frontend/tests_qt/](../../frontend/tests_qt/) | Core, integration, build contract and Qt widget tests. |
| [backend/](../../backend/) | Go sidecar entry point, job handlers, generic transport in `core/` and Go tests. |
| [benchmarks/](../../benchmarks/) | Performance measurements. |
| [docs/](../README.md) | Guides, architecture, release notes, plans and history. Screenshots live under `docs/assets/screenshots/`. |
| [.github/workflows/](../../.github/workflows/) | CI, release and maintenance workflows. |

Inside `frontend/modules/ui_qt/`, `app.py` owns the application lifecycle
and `window.py` connects the window controls. `imports.py` scans dropped
paths and prepares previews. `queue_view.py` and `queue_actions.py` handle
selection, reordering and queue actions. `uploads.py` coordinates a run
and `bridge.py` delivers worker events to the GUI thread.

The `uploader*_test.go` files in `backend/` exercise `package main`
internals, including the HTTP client and job handlers. Keep them beside
`main.go` and `handlers.go`.

## Packaging Assets

The [packaging directory](../../packaging/) contains the build recipe,
app artwork and readme for local archives.

| File | Purpose |
| --- | --- |
| `desktop.spec` | PyInstaller build recipe, including the Windows and macOS version fields. |
| `logo.svg` | Editable source for all icon sizes. |
| `logo.png` | 512-pixel icon loaded by Qt and embedded in every executable. |
| `logo.ico` | Windows executable icon. |
| `logo.icns` | macOS application icon. |
| `README.txt` | Instructions copied into local bundles. |

Qt renders the PNG images for all three formats. After editing the SVG,
run `python scripts/maintenance/render_icons.py`
from the repository root with the project environment active. Include
the regenerated PNG, ICO and ICNS files with artwork changes.

## Developer Helpers

The root build scripts and Makefile use
[package_app.py](../../scripts/maintenance/package_app.py) to compile the
Go engine, create the Qt executable and verify the archive. The
[build troubleshooting guide](BUILD_TROUBLESHOOTING.md) covers setup,
platform drivers, missing plugins and local test archives.

Run these checks from the repository root.

```bash
python scripts/diagnostics/check_plugins.py
python scripts/diagnostics/check_sidecar_location.py
python -m unittest discover -s scripts/maintenance/tests -v
python scripts/maintenance/clean_generated.py --dry-run
```

The sidecar location check expects a source build of `uploader.exe`
on Windows or `uploader` on Linux and macOS. The packager checks the
embedded engine independently.

For host changes, start with the [plugin creation guide](PLUGIN_CREATION_GUIDE.md)
and [schema guide](SCHEMA_PLUGIN_GUIDE.md). For manual workflow checks,
see the [user tutorial](USER_TUTORIAL.md) and
[template editor tutorial](TEMPLATE_EDITOR_TUTORIAL.md).

## Generated Artifacts

Keep these local files out of commits.

- `build/`, `dist/` and `packaging/ConniesUploader.spec`
- `uploader`, `uploader.exe`, `ConniesUploader` and `ConniesUploader.exe`
- `htmlcov/`, `.coverage`, `.coverage.*`, `coverage.out`, `.pytest_cache/` and `__pycache__/`
- `venv/` and the portable toolchain in `.build-tools/`
- `logs/` and `crash_log*.log`

Review the dry run before using `python scripts/maintenance/clean_generated.py`.
It removes generated builds, coverage files, caches and crash logs, including
any local archives under `build/`. It skips `venv/` and `.build-tools/`.
Save work and close the application first. On Windows the helper can forcibly
close running copies of `ConniesUploader.exe`.

## Local User Data

Version 4.0.0 continues using the 3.x profile in `~/.conniesuploader/`.
Source and packaged runs share these files under the same user account.

| File or directory | Contents |
| --- | --- |
| `user_settings.json` | Application and service preferences |
| `templates.json` | Custom templates |
| `gallery_cache.json` | Cached galleries, pins and last-used times |
| `saved_threads.json` | Saved ViperGirls destinations |
| `posting_history.json` | Posting results |
| `scheduled_posts.json` | Scheduled replies |
| `history/` | Saved output history |

Credentials use the system keyring. Activity stays in memory for the
current session. Keep exported output and legacy repo-local settings
and templates out of commits.

By default the cleanup helper preserves the repository's `Output/`,
`user_settings.json` and `user_templates.json`. The optional `--include-output`
and `--include-user-data` flags delete those local files. Neither flag
clears the home-directory profile.
