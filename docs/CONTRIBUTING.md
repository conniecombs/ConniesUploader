# Contributing to Connie's Uploader

Thank you for helping improve Connie's Uploader. This guide explains how to set up the project, make changes safely, test them, and keep documentation current.

## Code of Conduct

- Be respectful and constructive.
- Keep bug reports and reviews focused on reproducible behavior.
- Preserve user data and generated files when testing locally.

## Development Setup

Version 4.0.0 uses PySide6 for the entire desktop interface. Use Python
3.11, 3.12 or 3.13 and Go 1.26.10 or newer for the platform build scripts.
`backend/go.mod` declares Go 1.26.0. The pinned Python requirements include
PySide6 Essentials, PyInstaller and the Qt test tools.

Clone your fork and start in the repository root.

```bash
git clone https://github.com/YOUR_USERNAME/ConniesUploader.git
cd ConniesUploader
```

On Linux or macOS, create a virtual environment and build the engine.

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r frontend/requirements.txt
cd backend
go build -trimpath -ldflags="-s -w" -o ../uploader .
cd ..
```

On Windows, use PowerShell.

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r frontend/requirements.txt
cd backend
go build -trimpath -ldflags="-s -w" -o ../uploader.exe .
cd ..
```

Launch from the repository root on either platform. You can pass file
and folder paths after `main.py` to populate the queue.

```bash
python main.py
```

Source runs and packaged builds use the same `~/.conniesuploader/` profile
and system keyring as 3.x. Use a separate test account for destructive
changes. **Check upload** runs preflight checks without uploading. Leave
**Tools → Run scheduled posts** off when testing with real data. Enabling
it can send overdue replies immediately.

## Project Layout

```text
ConniesUploader/
├── main.py                        # Repository launcher
├── frontend/
│   ├── main.py                    # Python GUI entry point
│   ├── launch_args.py             # File and folder arguments
│   ├── requirements.txt           # Runtime, build and test dependencies
│   ├── modules/
│   │   ├── ui_qt/                 # Qt Widgets, dialogs and desktop integration
│   │   ├── plugins/               # Auto-discovered image-host plugins
│   │   ├── gallery_cache.py       # Persistent gallery cache/pin/last-used storage
│   │   ├── gallery_service.py     # Gallery normalization/list/create service layer
│   │   ├── sidecar.py             # Go sidecar process bridge
│   │   ├── template_manager.py    # Template storage, validation, parser, rendering
│   │   ├── upload_manager.py      # Upload job orchestration
│   │   ├── viper_storage.py       # ViperGirls targets, history, scheduled posts (JSON on disk)
│   │   ├── viper_client.py        # ViperGirls titles, login, replies, post scheduler
│   │   └── viper_api.py           # Compatibility facade for storage and client APIs
│   ├── tests/                     # Core Python tests and build contracts
│   └── tests_qt/                  # Qt widget and workflow tests
├── backend/
│   ├── main.go                    # Go sidecar entry point
│   ├── handlers.go                # Go sidecar request handlers
│   ├── core/                      # Go upload utilities, HTTP runner, retry, rate limits, output
│   └── go.mod                     # Go dependencies
├── scripts/
│   ├── diagnostics/               # Local troubleshooting helpers
│   └── maintenance/               # Shared packager, cleanup and tests
├── packaging/                     # App icon and bundled readme
├── logs/                          # Optional local diagnostics ignored by git
├── docs/                          # User, developer, release and historical docs
├── .github/workflows/             # CI, release and security workflows
├── build_uploader.bat             # Windows build script
├── build.sh                       # Linux/macOS build script
└── Makefile                       # Cross-platform build helpers
```

Generated/user data should stay out of commits:

- `build/`, `dist/`, `htmlcov/`, `.coverage*`, `.pytest_cache/`
- `uploader`, `uploader.exe`, `packaging/ConniesUploader.spec`
- `Output/`, legacy repo-local `user_settings.json`, legacy `user_templates.json`
- `~/.conniesuploader/*.json`, `~/.conniesuploader/history/`
- `crash_log*.log`

The in-app Activity panel is session-only and does not write an `activity.log` file.

Use the cleanup helper when local generated files get noisy:

```bash
python scripts/maintenance/clean_generated.py --dry-run
python scripts/maintenance/clean_generated.py
```

## Pull Request Workflow

1. Create a feature branch.

```bash
git checkout -b feature/short-description
```

2. Make a focused change.

- Follow existing patterns.
- Keep refactors separate unless they are needed for the fix.
- Add or update tests for behavioral changes.
- Update docs when behavior, setup, UI, workflows, or user-facing text changes.

3. Run the relevant checks from the [testing checklist](#testing-checklist).

4. Test the affected workflow manually.

- For UI changes, run `python main.py` from the repository root and test the exact window or control you changed.
- For packaging changes, run the platform build script.
- For upload changes, test one small batch before larger batches.
- For ViperGirls or gallery changes, test missing credentials and invalid target/gallery states as well as the success path.

5. Commit and open a pull request.

```bash
git add .
git commit -m "type: short description"
git push origin feature/short-description
```

PR descriptions should include:

- What changed.
- Why it changed.
- What was tested.
- Screenshots for visible UI changes.
- Any known follow-up work.

## Coding Standards

### Python

- Follow PEP 8 and the local style.
- Use `snake_case` for functions/variables and `PascalCase` for classes.
- Prefer explicit error messages over silent failure.
- Use `getattr()`/`setattr()` for dynamic attributes rather than direct `__dict__` access.
- Specify `encoding="utf-8"` when reading text files in tests or tooling.
- Keep widgets and model updates on the Qt GUI thread. Use queued signals to deliver results from workers. See `modules/ui_qt/tasks.py` and `modules/ui_qt/bridge.py`.

### Go

- Run `gofmt`.
- Handle errors explicitly.
- Close response bodies.
- Prefer `regexp.Compile()` with graceful errors for dynamic/plugin-provided patterns.
- Keep generic runner behavior in `core/` when possible.
- Add Go code only for generic transport capabilities; host-specific website behavior belongs in Python.

### UI

- Keep common actions visible and advanced actions tucked behind clear affordances.
- Use inline error states where the user can act on them.
- Keep windows resizable when content can grow.
- Update screenshots and tutorial steps after visible UI changes.

## Adding or Updating Image Hosts

New hosts should be Python plugin-first.

1. Add `frontend/modules/plugins/yourservice.py`.
2. Subclass `ImageHostPlugin`.
3. Define `id`, `name`, `metadata`, and `settings_schema`.
4. Add `validate_configuration()` for service-specific rules.
5. Implement `build_raw_upload_request()` and `parse_upload_response()`. Add `open_upload_session()` for login or token acquisition and `upload_job_options()` if uploads must be sequential.
6. Use `prepare_group()` for per-batch setup such as gallery creation and `finalize_batch()` for service-specific finalization.
7. Test request shape, parsing of recorded responses, validation, gallery behavior and the Qt settings form.
8. Update the plugin list in `scripts/maintenance/package_app.py` and its verification tests.

`frontend/modules/plugin_manager.py` discovers plugins automatically.
It skips `__init__`, `base`, `helpers` and modules ending in `_legacy`.
The older `build_http_request()` API supports legacy upload parsing.

Only add Go code when the generic HTTP runner cannot cover the behavior. The Go sidecar should remain host-agnostic.

## Testing Checklist

Run the checks that match the change from the repository root with the
virtual environment active. These commands work in Bash or PowerShell.

```bash
python -m unittest discover -s scripts/maintenance/tests -v
cd frontend
python -m pytest tests/ tests_qt/ -v
python -m flake8 main.py modules/ --max-line-length=120 --ignore=E203,E501,W503 --exclude=__pycache__
python -m black --check .
cd ../backend
go test ./...
go vet ./...
cd ..
```

The Qt suite uses `pytest-qt` and defaults to the offscreen platform.
Check native file dialogs, external drops, clipboard, tray and keyboard
navigation on an interactive desktop. Use fixtures or approved test
accounts for workflows that can upload files or post replies.

- Add files and folders.
- Reorder files, including multi-select drag/move behavior.
- Mark and clear cover images.
- Upload one small batch.
- Retry failed uploads when applicable.
- Create/select galleries when gallery code changed.
- Preview and save templates when template code changed.
- Validate ViperGirls targets and inspect posting history when posting code changed.
- Switch dark/light appearance for UI changes.

## Building for Testing

Run `build_uploader.bat` on Windows or `./build.sh` on Linux and macOS.
With Make installed, `make build` also cleans generated files and installs
dependencies. All use the same packager as CI. To run it directly in the
prepared environment, start in the repository root.

```bash
python scripts/maintenance/package_app.py
```

The packager builds the engine and produces `dist/ConniesUploader.exe`
on Windows or `dist/ConniesUploader` on Linux and macOS. It checks the
embedded sidecar, five host plugins, Qt Widgets and the platform driver,
and rejects legacy UI files. For source-run lookup problems, run
`python scripts/diagnostics/check_sidecar_location.py`.

To create a local test archive, choose a destination that does not exist.

```bash
python scripts/maintenance/package_app.py --bundle-dir build/local-v4
```

This builds in a temporary directory and leaves a runnable folder, a ZIP
on Windows or a `.tar.gz` elsewhere, and an archive SHA-256 checksum in
the destination. The folder includes `README.txt`, `LICENSE`, `BUILD.txt`
and `SHA256SUMS.txt`. Test the executable from an extracted copy.

## Documentation Rules

Update documentation when you change:

- User-visible workflows or labels.
- Build, install, or release steps.
- Plugin architecture or schema behavior.
- Template syntax/placeholders.
- Gallery Manager or ViperGirls behavior.
- Stored file locations or migration behavior.
- Workflow or dependency versions.

Useful docs:

- [README.md](../README.md)
- [CHANGELOG.md](CHANGELOG.md)
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [User Tutorial](guides/USER_TUTORIAL.md)
- [Plugin Creation Guide](guides/PLUGIN_CREATION_GUIDE.md)
- [Schema Plugin Guide](guides/SCHEMA_PLUGIN_GUIDE.md)
- [Build Troubleshooting](guides/BUILD_TROUBLESHOOTING.md)
- [Release Process](releases/RELEASE_PROCESS.md)

## Versioning

The project follows [Semantic Versioning](https://semver.org/):

- MAJOR: incompatible behavior or packaging changes
- MINOR: backward-compatible features
- PATCH: backward-compatible bug fixes

When preparing a release, update versioned files consistently and document the release in `CHANGELOG.md`.

## Questions

Open a GitHub issue for contributor questions that need project-owner input. Include the branch, operating system, Python version, Go version, command output, and relevant logs/screenshots.

By contributing, you agree that your contributions are licensed under the MIT License.
