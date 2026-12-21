# Using the optional Qt upload window

Tk is the default. This first migration stage adds an alternative upload
window and moves shared behavior out of Tk. **Start upload sends images to
the selected host.** For an offline simulation, use
`python -m benchmarks.ui_compare.qt_demo` from the repository root.

## Launch

Use Python 3.11 and a built Go sidecar as described in the
[development setup](../../README.md#build-from-source). From the repository
root, with the development environment active, run

```console
python -m pip install -r frontend/requirements-qt.txt
python main.py --ui qt
python main.py --ui tk
```

Both the root launcher and `frontend/main.py` accept `--ui qt` or
`--ui=qt` plus file and folder paths. The `CONNIESUPLOADER_UI` environment
variable accepts `tk` or `qt`. A command-line selection takes precedence.
No preference is recorded by launching either window.

The standard build stays Tk-only. To create a local package with both
interfaces, install the Qt requirements and run the following from the
repository root.

```console
python scripts/maintenance/package_app.py --with-qt
```

On Windows, launch `dist\ConniesUploader.exe` normally for Tk or run
`dist\ConniesUploader.exe --ui qt` for the new window. The opt-in package
includes both toolkits and is larger. Check Qt runtime dependencies and
distribution terms before shipping it. On Linux the Qt X11 plugin may
require `libxcb-cursor0`. The supported desktop matrix remains under review.

## Upload workflow

1. Select a host and check its content type, thumbnail size, account and
   gallery settings. **Host credentials** edits the same system keyring as
   Tk. Anonymous Imgur uploads still require a client ID.
2. Choose the folder grouping mode, then add or drop files and folders.
   Scanning runs in the background. Start and Retry stay disabled through
   import. **Stop** keeps rows already added. **Clear list** also removes
   them and rejects any late results from that run.
3. Shift-select or Ctrl-select rows. Drag pending files within a batch
   or between pending batches. Use **Mark cover** and **Unmark** to edit
   automatic selections. The output lists covers first.
4. Select a template, check the output directory and choose **Start upload**.
   A failed batch produces a report. To retry unsuccessful files, select
   their original host and use **Retry failed**. Files already uploaded
   successfully keep their links.
5. **Copy output** copies the latest run's successful text. **Open** shows
   the output directory. If saving fails, **Save output again** resumes
   incomplete writes without repeating the upload. Choose another folder
   if the original output could not be written. Keep the window open until
   outstanding saves finish.
6. **Save preferences** explicitly writes shared settings and Qt folder
   choices. Avoid saving conflicting settings from two running instances.
   Close to tray is opt-in and appears disabled when unavailable.

The Qt window supports the six built-in host plugins and reads existing
templates. Use Tk for the full Gallery Manager, per-batch template and forum
target selection, template editing, ViperGirls tools, posting history, the
scheduled-post worker, diagnostics and Explorer integration. The Qt window
does not submit or schedule forum posts. Use the Tk window when relying on
scheduled publishing.

## Implementation and verification

- `modules/ui_qt` owns Qt widgets, import workers and the event bridge.
  The offline demo now imports the same queue view. Production never
  imports the benchmarks.
- Both interfaces share file scanning and input checks, plugin aliases,
  upload state, the Go transport, gallery resolution, template rendering,
  failure reports and retryable output writes. The Qt window applies
  ordered result and status events on the UI thread. It identifies each
  Start separately, even when a file is removed and re-added.
- The standard suite stays independent of Qt. The additional real-widget
  suite uses pytest-qt and the same Go-backed loopback fixtures as the
  existing host tests. Run each suite separately in a clean test profile.

```console
python -m pip install -r benchmarks/ui_compare/requirements.txt
python -m pytest -q benchmarks/ui_compare/tests
cd frontend
python -m pytest -q -W error --no-cov -o addopts="" tests_qt
python -m pytest tests
```

The [manual comparison workflow](../../.github/workflows/ui-comparison.yml)
includes the optional suite. The [migration plan](../plans/PYSIDE6_UI_MIGRATION_PLAN.md)
tracks remaining parity work. Keep Tk as the default until native desktop,
packaged upload and user workflow checks pass across all supported systems.
