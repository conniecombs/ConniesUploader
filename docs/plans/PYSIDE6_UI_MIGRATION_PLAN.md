# PySide6 migration record

**Completed in 4.0.0.** PySide6 is the only desktop interface. See the
[desktop guide](../guides/DESKTOP.md) for launch instructions and
[release notes](../releases/RELEASE_NOTES_v4.0.0.md) for the 3.x upgrade.

## 5. Phases

The original section numbers remain here for links from the benchmark reports.

| Stage | Outcome |
| --- | --- |
| 0 | The [queue prototype](../benchmarks/UI_COMPARISON.md) measured import, update and startup costs. |
| 1 | Queue state, upload orchestration, output, settings and host services moved out of the old widgets. |
| 2 | The Qt window added file and folder imports, the model-backed queue, uploads and result handling. |
| 3 | The secondary windows added galleries, templates, credentials and ViperGirls tools. |
| 4 | [Stabilization](../benchmarks/QT_STAGE_4.md) and the [beta audit](../benchmarks/QT_BETA.md) covered layout, recovery, compatibility and packaging. |
| 5 | The 4.0.0 launcher, builds, tests and documentation use the same PySide6 interface. |

### Phase 5 — Retire Tk and move to 4.0.0

- Both Python launchers and packaged executables open the same Qt window.
  Existing beta Explorer commands still work. The interface environment
  variable has no effect.
- All six hosts use schema-based settings. The Go sidecar still handles
  transport. Python still parses responses and renders output.
- The standard requirements include PySide6 Essentials and pytest-qt.
  The packager checks for Qt Widgets, the native platform plugin, the logo,
  all six host modules and the sidecar. It rejects the retired UI and Tcl/Tk.
- The [icon source](../../packaging/logo.svg) is shared by the application
  and platform icons. Use the [icon renderer](../../scripts/maintenance/render_icons.py)
  after editing the source.

## 7. Parity checklist

| Area | Verification |
| --- | --- |
| Startup and upgrade | Fresh-interpreter tests block retired imports, open an image, check the window and tray icons and exercise an unwritable log. A synthetic 3.x profile is saved and reopened with its old settings, galleries, templates, history and pending posts. |
| Queue and uploads | Tests exercise grouping, duplicates, covers, selection, reordering, cancellation, progress, retries, output recovery and the transport bridge. The packaged probe uses a loopback Pixhost substitute. |
| Desktop | Widget tests exercise keyboard navigation, narrow layouts, saved preferences, tray fallback, diagnostics and the Windows folder command. |
| Host tools | Tests use isolated credentials and simulated responses for gallery, template and publishing workflows. Scheduled posting requires explicit activation on every start. |
| Packages | Local archive checks on Windows and Ubuntu under WSL verified hashes, normal launch, folder import, versioned window titles and clean exits. |

The checks above do not establish live host or forum behavior. Native macOS
launch, desktop-specific tray and drag-and-drop behavior, and distribution
review of the final platform packages remain release checks. See
[build troubleshooting](../guides/BUILD_TROUBLESHOOTING.md) for the local
verification commands.
