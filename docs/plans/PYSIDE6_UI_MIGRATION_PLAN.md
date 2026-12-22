# PySide6 UI migration plan

**Status — staged migration in progress.** The [opt-in Qt upload window](../guides/QT_PREVIEW.md)
uses the shared upload queue, input checks, host configuration, templates,
gallery resolution and output recovery. Stage 3 added desktop controls,
validation and reports. [Stage 4](../benchmarks/QT_STAGE_4.md) exercises
the production Qt window and its packaged uploader in local beta testing.
**Tk stays the default for this local beta.** The [parity audit](../benchmarks/QT_BETA.md)
records the results and remaining checks. The next and final migration
stage is [version 4.0.0](#phase-5--retire-tk-and-move-to-400). It retires
Tk completely. Publishing a release is a separate decision.

See the [queue prototype results and decision](../benchmarks/UI_COMPARISON.md)
for the local comparison with the revised Tk queue on `WorkingBranch`.

The proposal was first drafted on December 1, 2026. Use `main` as the
reference for behavior and measure its current Tk implementation alongside
the prototype. This revision reviewed `main` at `a70f977`, after v3.2.0
and the Pixhost event-order fix.

## 1. Why

The current UI uses CustomTkinter. The strongest reasons to evaluate Qt are
large queue performance and testing the actual widgets.

- **Scaling.** Each queued file has several live widgets. Large batches need
  incremental row creation (`_process_ui_queue`) to keep the window responsive.
  A Qt item view with painted delegates can avoid per-row widgets.
- **Threading.** Workers talk to the UI through polled queues
  (`update_ui_loop` every `UI_UPDATE_INTERVAL_MS`). Qt queued connections can
  deliver updates to the GUI thread. Event producers and the state model
  must still preserve ordering. For example, the Pixhost sidecar must
  emit `Uploaded` before handing the response to Python, which can emit
  `Done` immediately after parsing.
- **Testing.** Many Tk contract tests use `make_app()` and widget fakes to
  run without a display. An offscreen Qt test can exercise real widgets.
  Native desktop checks are still needed for file drops, clipboard, dialogs,
  and tray behavior.
- **Toolkit integrations.** Qt has APIs for drag and drop, the system tray,
  and the clipboard. It can replace `ImageTk` and `CTkImage` in the UI.
  `file_handler.py` also uses Pillow to decode thumbnails.
- **Platform polish.** Test HiDPI, keyboard navigation, accessibility, file
  dialogs and appearance on each supported desktop during the prototype.

## 2. What exists today

The initial inventory was measured on the v3.2.0 release candidate. Refresh
these counts if the prototype supports moving to Phase 1.

| Area | Size |
| --- | --- |
| Frontend Python | about 26,900 lines |
| Files importing Tk or CustomTkinter | 21 |
| Widget constructions | about 520 (133 labels, 100 frames, 99 buttons, 17 entries, 10 top-level windows) |
| Layout calls | 310 `pack`, 76 `grid` |
| Tk variables (`StringVar` and friends) | about 60 |
| `messagebox` calls | 90; file dialogs 7; input dialogs 4 |
| `after` timers | 28 |
| Test files touching the UI | 18 of 50 (`test_main_window_contract.py` alone is 3,300 lines) |

UI code by module:

- **Main window:** `modules/ui/Main_Window/` (ten mixins on `UploaderApp`;
  `layout.py` 1,274 lines, `runtime.py` 1,448).
- **Queue rows and drag and drop:** `modules/widgets.py`, `modules/dnd.py`.
- **Secondary windows:** Template Editor (in `template_manager.py`), Gallery
  Manager, Viper Tools and Posting History (`viper_ui.py`), Scheduled Posts,
  Credentials dialog, Diagnostics.
- **Settings panels:** `plugins/schema_renderer.py` builds host panels from
  plugin schemas.

Coupling to address before porting existing windows:

1. **Logic lives in window mixins.** Upload start, preflight, completion,
   output generation and gallery resolution are methods on the Tk window and
   read Tk variables directly.
2. **The plugin API names the toolkit.** `plugins/base.py` has
   `render_settings(parent: ctk.CTkFrame, ...)`, and `plugins/vipr.py` builds
   CustomTkinter widgets and calls `parent_widget.after`.
3. **Non-UI modules open dialogs.** `utils.py`, `credentials_manager.py` and
   the editor half of `template_manager.py` import `messagebox`.

Reuse the toolkit-free Go sidecar, `sidecar.py`, `transport.py`,
`upload_manager.py`, `upload_sessions.py`, the upload result and matcher
modules, `gallery_service.py`, `viper_client.py`, `viper_storage.py`,
`settings_manager.py`, `auto_poster.py`, and the `TemplateManager` class.

## 3. Proposed design

| Decision | Choice | Reason |
| --- | --- | --- |
| Qt binding | PySide6 with `PySide6-Essentials` | Evaluate the smaller wheel and review licensing for the packaged modules |
| UI technology | Qt Widgets | Fits a desktop tool with forms, lists and dialogs |
| Strategy | Staged, both UIs in the tree until parity | Keeps the existing UI available while comparing behavior and packaging |
| Migration scope | Like for like | Preserve the windows, menus and settings file through the migration |
| Queue | Model/view (`QAbstractItemModel` + tree view + delegates) | Avoids a widget tree for every row |
| Worker to UI | Signals from one `QObject` bridge, queued connections | Apply updates on the GUI thread and preserve per-file state transitions |
| Threads | Keep Python threads and the existing managers | They are tested; only their hand-off to the UI changes |
| Tests | `pytest-qt` offscreen plus native desktop smoke checks | Exercise widget logic in CI and verify desktop integrations on each platform |

Open decisions are listed in section 9.

## 4. Current structure

The early phases below describe the original design. The implementation
keeps shared logic directly under `frontend/modules/`. Examples include
`upload_queue.py`, `group_output.py`, `upload_galleries.py` and
`host_settings.py`. The toolkit-specific windows live in `ui/` and
`ui_qt/`. Some Tk dialogs and plugin hooks remain outside `ui/`.
The [startup test](../../frontend/tests_qt/test_without_tk.py) blocks
the Tk imports in a fresh interpreter and exercises the Qt launcher,
host discovery and image import.

## 5. Phases

### Phase 0 — Prototype and compare with Tk

Time-box the prototype on a temporary branch. Record the `main` commit,
hardware, OS, Python and Qt versions, and the commands used for each run.
Agree on acceptable latency, memory, startup, and package-size trade-offs
before comparing results.

1. Compare both queues using the same 1,000 files in 20 groups, plus a
   smaller everyday batch. Use identical thumbnails and a replay of upload
   events. Measure time to the first usable view, p95 input latency during
   import and progress updates, and peak memory. Check multi-select, drag
   to reorder, and moving files between groups.
2. Replay `Uploaded` followed by `Done`, bursts of progress, Stop, Retry,
   and late events after Clear List. Coalesce progress updates when needed
   and verify that terminal events still reach the correct row.
3. Check native file and folder drops, clipboard, dialogs, tray and
   close-to-tray on Windows, macOS and a supported Linux desktop. Record the
   Linux desktop and session type. Check keyboard navigation, scaling and
   system appearance.
4. Build and launch the frozen app on all three systems, and run one fake-host
   upload through its bundled sidecar. Compare package size and cold start
   with the current PyInstaller build. Try one-file and folder or app-bundle
   layouts as appropriate, and review the licensing for the chosen artifact.
5. Run a real-widget `pytest-qt` smoke test offscreen on each CI OS. Check
   that the chosen wheel supports Python 3.11 on the platforms being tested.

**Decision to proceed.** Publish the measurements, package results, and any
parity gaps. Proceed to the full migration only if the queue meets the
agreed performance goals, the native checks are viable, and all three
packages launch and exercise the sidecar. If the prototype falls short,
record the outcome and evaluate toolkit-independent improvements on their
own merits.

### Phase 1 — Separate logic from Tk

Start with logic that has independent value, such as queue state and upload
completion. Keep the existing user-visible behavior and land each change
with tests before expanding the scope.

1. **Ports.** Add `core/ports.py` and Tk implementations. Replace the 90
   `messagebox`, 7 file-dialog and 4 input-dialog calls, `pyperclip`, and
   `after`-based hand-offs in logic code with the ports.
2. **Settings store.** Replace the Tk variables with `SettingsStore`; the Tk
   widgets bind to it. `_gather_settings` reads the store.
3. **Queue model.** Move groups, files, row states, cover selection and
   ordering out of `widgets.py`, `dnd.py` and `file_queue.py` into
   `core/queue_model.py`. Tk rows become a view of it.
4. **Upload session.** Move `start_upload`, the preflight checks, terminal
   status handling, completion and output generation out of
   `upload_checks.py` and `runtime.py` into `core/upload_session.py`.
5. **Gallery and posting logic** out of `gallery_actions.py` and `posting.py`.
6. **Plugin API.** Remove `ctk` from `plugins/base.py`. Express Vipr's custom
   panel as schema fields plus a new `action` field type (the "refresh
   galleries" button), so plugins never build widgets.
7. **File splits.** Template Editor out of `template_manager.py`; credentials
   dialog apart from credential storage; dialogs out of `utils.py`.
8. **Move the Tk UI** to `modules/ui_tk/` and add the import-boundary test.

Tests move with the code: logic tests run against `core/` with fake ports and
no toolkit. What remains of `test_main_window_contract.py` covers only Tk
wiring.

**Exit.** The boundary tests pass, core logic tests run with fake ports, and
the Tk application passes its existing behavioral tests and smoke checks.

### Phase 2 — Qt main window

Started with `--ui qt` (or `CONNIESUPLOADER_UI=qt`); Tk stays the default.

1. Application shell: `QApplication`, single main window, menus, shortcuts,
   theme, saved geometry.
2. `bridge.py`: one `QObject` whose signals carry sidecar and manager events
   to the UI thread; implements the run-on-UI-thread port.
3. Queue view on `core/queue_model.py`: groups, rows, thumbnails, progress
   delegate, status and error text, selection, context menus.
4. Drag and drop: OS file and folder drops, reorder within and between
   groups, cover marking.
5. Host settings panel from plugin schemas (`schema_panel.py`), including the
   `action` field type.
6. Start, Stop, Retry, Clear List, progress and ETA, Upload Checks and Import
   Checks panels, Activity panel, completion summary with Copy and Open.
7. Tray icon and close-to-tray; Windows Explorer "send to" entry point.

**Exit:** a full upload on every host's fake server through the Qt window in
`pytest-qt` tests; the main-window part of the parity checklist (section 7)
passes by hand on all three systems.

### Phase 3 — Secondary windows

The optional Qt window now includes credentials, a Template Editor with
preview, Gallery Manager, ViperGirls tools, Posting History, Scheduled
Posts, Diagnostics and file recovery details. Batch options connect the
queue to template overrides and forum targets. The Qt scheduler requires
explicit activation for each session while Tk starts it automatically.

Before beta, check native file dialogs, clipboard, tray and desktop
integration across the three platforms. Compare appearance and geometry
settings, import and upload checks, progress estimates and completion
feedback against Tk. Verify packaged uploads and representative account
workflows before changing the default.

**Exit:** the whole parity checklist passes; no feature reachable only from
the Tk UI.

### Phase 4 — Local beta readiness

1. Keep Tk as the default. Exercise Qt with `--ui qt` and use
   `package_app.py --beta-dir <new-directory>` for a private test bundle.
   Leave release builds unchanged.
2. Exercise checks, uploads, cancellation and engine restart against all six
   loopback hosts. Verify the embedded uploader and saved output in frozen probes.
3. Record desktop and package results against section 7, including platform
   gaps and any regressions. See the [Stage 4 results](../benchmarks/QT_STAGE_4.md).
4. Use `--ui tk` to compare behavior during this beta. Record differences
   and move unresolved platform checks into the final stage.

**Exit.** The beta packages and parity report are ready for local testing.
The remaining native and account checks still apply before shipping 4.0.0.

### Phase 5 — Retire Tk and move to 4.0.0

This is the **final migration stage**. The version change and toolkit
removal belong in the same change set. Until then the beta remains on the
current 3.x version.

1. **Preserve existing installations.** Run an upgrade test with a copy
   of a 3.x profile. Check settings, templates, galleries, saved threads,
   history, scheduled posts and keyring service names. Keep the scheduler
   opt-in. Verify existing Explorer commands and file arguments, including
   quoted paths and `--ui qt --` from the beta.
2. **Make Qt the sole runtime.** Replace the chooser in `frontend/main.py`
   and retire the Tk environment choice, Tk launcher and Tk drag path setup.
   Remove `frontend/modules/ui/`, Tk widgets, drag handlers, editor and
   dialog classes after transferring any remaining shared behavior.
   Remove Tk-specific hooks from `credentials_manager.py`, `utils.py`,
   `plugins/base.py`, `plugins/vipr.py` and `plugins/schema_renderer.py`.
   Preserve the host schemas, Go transport and toolkit-independent code.
3. **Remove the build dependency.** Promote PySide6 Essentials to the
   standard install. Remove CustomTkinter, tkinterdnd2, pystray, pyperclip,
   Tcl/Tk collection hooks and dual-interface packaging. Update the
   Makefile, Windows and Unix builders, repair scripts, CI, benchmarks and
   release packaging. Port behavioral tests before removing Tk fixtures.
4. **Set 4.0.0 consistently.** Update `config.APP_VERSION`, all six active
   plugin versions, `Makefile`, `build.sh`, `build_uploader.bat`, the build
   contract tests, README, changelog and release notes. Preserve historical
   version references and existing export formats.
5. **Verify the final builds.** Exercise the checklist below on Windows,
   Linux and macOS, including startup with Tk unavailable, packaged
   loopback uploads and recovery. Inspect the frozen archives for Qt's
   platform plugins and the absence of Tk libraries and assets. Check
   startup and size against the Phase 0 limits, review the bundled
   components and notices, and resolve any remaining parity issues.

**Exit.** Version 4.0.0 runs only PySide6. A prior 3.x build is the rollback
option. There is no additional transition release or in-app Tk fallback.

## 6. Mapping

| Today | PySide6 |
| --- | --- |
| `CTk`, `CTkToplevel` | `QMainWindow`, `QDialog` or `QWidget` windows |
| `CTkFrame` + `pack`/`grid` | layouts (`QVBoxLayout`, `QGridLayout`, `QSplitter`) |
| `CTkScrollableFrame` of row widgets | `QTreeView` on a model, custom delegates |
| `CTkLabel`, `CTkButton`, `CTkEntry`, `CTkCheckBox` | `QLabel`, `QPushButton`, `QLineEdit`, `QCheckBox` |
| `CTkOptionMenu`, `CTkComboBox`, `ttk.Combobox` | `QComboBox` |
| `CTkTextbox` | `QPlainTextEdit` |
| `CTkTabview` | `QTabWidget` |
| `CTkProgressBar` | `QProgressBar`; in rows, a painted delegate |
| `tk.Menu` | `QMenuBar`, `QMenu`, `QAction` |
| `StringVar`, `BooleanVar`, `IntVar` | `SettingsStore` values bound to widgets |
| `messagebox`, `filedialog`, `CTkInputDialog` | `QMessageBox`, `QFileDialog`, `QInputDialog` behind the dialogs port |
| `after` polling of queues | signals with queued connections; `QTimer` for real timers |
| `tkinterdnd2` | Qt drag and drop |
| `pystray` | `QSystemTrayIcon` |
| `pyperclip` | `QClipboard` |
| `ImageTk`, `CTkImage` | `QPixmap` from the sidecar's thumbnail bytes |
| CustomTkinter appearance modes | Qt style, palette and one stylesheet |

## 7. Parity checklist

Use [the tutorial](../guides/USER_TUTORIAL.md) and the
[beta audit](../benchmarks/QT_BETA.md) to verify each item on Windows,
macOS and Linux before shipping 4.0.0.

- **Import:** add files, add folder, drop files and folders, separate batches,
  duplicate handling, Import Checks.
- **Queue:** select, multi-select, reorder, move between batches, remove
  image, remove batch, covers, thumbnails on and off, per-batch template and
  forum thread.
- **Upload:** every host with and without login, Thread Limit, Stop, Retry
  Failed, Clear List during upload, progress, ETA, row errors, "Processing".
- **Output:** files written, auto-copy, Copy again, Open folder, links files,
  completion summary.
- **Galleries:** per-host fields, auto-gallery, Gallery Manager list, create,
  assign.
- **Posting:** credentials test, auto-post, Schedule Post, Posting History.
- **Templates:** edit, duplicate, rename, delete, import, export, preview,
  recovery notice.
- **Settings:** every setting round-trips through the same
  `user_settings.json`; appearance mode; window geometry; recovery notice.
- **System:** tray, close-to-tray, single start from Explorer context menu,
  sidecar crash recovery messages, Diagnostics export.

## 8. Risks

| Risk | Mitigation |
| --- | --- |
| Behaviour drift while moving logic in Phase 1 | Small pull requests with existing coverage and new tests for the extracted behavior |
| Package size and start-up time grow | Measured in phase 0 with limits agreed; Essentials wheel; excluded modules; one-folder mode as fallback |
| LGPL obligations | Review the modules and exact distribution format during Phase 0, then document the obligations for the chosen package |
| Linux desktop differences (tray, Wayland drops) | Tested in phase 0; tray degrades to normal close where unsupported, as today |
| Two UIs to maintain during phases 2 to 4 | Logic is shared in `core/`; Tk UI gets fixes only, no features |
| Custom drag-and-drop and cover behaviour is subtle | Encoded in `core/queue_model.py` tests in phase 1, before any Qt code |
| Third-party plugins using `render_settings` | Check for external consumers and document the schema transition before changing the API |

## 9. Open decisions

1. **One-file or one-folder packages?** Decide from phase 0 measurements.
   Measure startup and size for each viable layout and review the licensing
   and update experience for the package users would receive.
2. **Visual redesign?** Start with the existing workflows and evaluate a
   separate redesign after parity.
3. **Minimum Python.** Keep 3.11 as the prototype baseline and confirm wheel
   availability for each supported platform. Review any proposed increase
   separately.

## 10. Remaining checks

See the [beta audit](../benchmarks/QT_BETA.md) and
[stabilization results](../benchmarks/QT_STAGE_4.md#stabilization-pass).
Keep live account actions and publishing separate from local testing.
