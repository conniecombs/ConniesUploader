# PySide6 UI Migration Plan

Status: **Proposed. Nothing here is implemented.**

Created: 2026-12-01
Baseline: branch `fix/v3.2.0` (v3.2.0 release candidate)
Target: v4.0.0, with preparatory work shipping in v3.3.x

## 1. Why

The UI is CustomTkinter on Tk. That choice now costs more than it gives:

- **Scaling.** Every queued file is five or more live widgets. Large batches
  need hand-written batching (`_process_ui_queue`, row budgets per tick) to keep
  the window responsive. Qt's model/view draws only visible rows.
- **Threading.** Workers talk to the UI through polled queues
  (`update_ui_loop` every `UI_UPDATE_INTERVAL_MS`). Several v3.1.2 to v3.2.0
  bugs were ordering races between those queues. Qt signals deliver in order
  on the UI thread without polling.
- **Testing.** Tk needs a display, so tests build the window with `__new__` and
  a stub. That stub hid real failures twice during v3.2.0 (the `getattr`
  recursion, and the import tests that failed only on macOS). Qt has an
  offscreen platform that runs the real widgets in CI on every OS.
- **Four extra libraries cover Tk gaps.** `tkinterdnd2` (drag and drop, with a
  frozen-build path fix in `main.py`), `pystray` (tray), `pyperclip`
  (clipboard) and Pillow's `ImageTk`. Qt has all four built in.
- **Platform polish.** HiDPI, native file dialogs, accessibility, keyboard
  navigation and dark mode are native in Qt and partial or manual in Tk.

## 2. What exists today

Measured on the baseline:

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

Coupling that must be cut before any Qt code is written:

1. **Logic lives in window mixins.** Upload start, preflight, completion,
   output generation and gallery resolution are methods on the Tk window and
   read Tk variables directly.
2. **The plugin API names the toolkit.** `plugins/base.py` has
   `render_settings(parent: ctk.CTkFrame, ...)`, and `plugins/vipr.py` builds
   CustomTkinter widgets and calls `parent_widget.after`.
3. **Non-UI modules open dialogs.** `utils.py`, `credentials_manager.py` and
   the editor half of `template_manager.py` import `messagebox`.

Already toolkit-free and unaffected: the Go sidecar, `sidecar.py`,
`transport.py`, `upload_manager.py`, the upload result and matcher modules,
`gallery_service.py`, `viper_client.py`, `viper_storage.py`,
`settings_manager.py`, `auto_poster.py`, and the `TemplateManager` class.

## 3. Decisions

| Decision | Choice | Reason |
| --- | --- | --- |
| Qt binding | PySide6 (LGPL), `PySide6-Essentials` wheel | Official binding; Essentials leaves out WebEngine, 3D and other modules the app does not need |
| UI technology | Qt Widgets | Dense desktop tool with forms, lists and dialogs; closest to the current design; simplest to test |
| Strategy | Staged, both UIs in the tree until parity | A rewrite in one step would freeze fixes for months and could not be compared against the old UI |
| Scope of v4.0.0 | Like for like | Same windows, menus and settings file. Redesign comes after, once the app is on Qt |
| Queue | Model/view (`QAbstractItemModel` + tree view + delegates) | Removes per-row widgets and the manual batching |
| Worker to UI | Signals from one `QObject` bridge, queued connections | Replaces the polled queues |
| Threads | Keep Python threads and the existing managers | They are tested; only their hand-off to the UI changes |
| Tests | `pytest-qt` on the offscreen platform | Real widgets on all three CI systems, no stub |

Open decisions are listed in section 9.

## 4. Target structure

```
frontend/modules/
  core/            toolkit-free application logic (new)
    queue_model.py       groups, files, row states, covers, ordering
    upload_session.py    start, preflight, progress, completion, output
    gallery_selection.py per-host gallery resolution
    posting.py           auto-post registration and results
    settings_store.py    typed settings with change notification
    ports.py             interfaces the UI implements: dialogs, clipboard,
                         run-on-UI-thread, open-path
  ui_qt/           PySide6 UI (new)
    app.py, main_window.py, queue_view.py, delegates.py, bridge.py,
    schema_panel.py, theme.py, tray.py, dialogs.py
    windows/ template_editor.py, gallery_manager.py, viper_tools.py,
             posting_history.py, scheduled_posts.py, credentials.py,
             diagnostics.py
  ui_tk/           the current UI, moved here unchanged, deleted in phase 5
```

Rule enforced by a test from phase 1 onward: nothing outside `ui_tk/` imports
`tkinter` or `customtkinter`, and nothing outside `ui_qt/` imports `PySide6`.

## 5. Phases

### Phase 0: Spike (about 1 week)

Answer the questions that could change the plan, in a throwaway branch:

1. A queue view with 1,000 files in 20 groups: thumbnails, per-row progress,
   multi-select, drag to reorder, drop files and folders from the OS.
2. Signal delivery from a worker thread at the sidecar's progress rate.
3. Tray icon and close-to-tray on Windows, macOS and one Linux desktop.
4. PyInstaller package on all three systems: size, cold-start time, and
   whether one-file mode is still acceptable.
5. `pytest-qt` offscreen in CI on Windows, macOS and Linux.
6. Light, dark and follow-system themes.

**Exit:** a short results note added to this document, the PySide6 version
pinned, and the open decisions in section 9 settled.

### Phase 1: Separate logic from Tk (about 3 to 4 weeks, ships as v3.3.x)

No visible change. Each step is its own pull request with the existing suite
green.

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

**Exit:** the boundary test passes; `core/` has no toolkit import; logic tests
no longer use `make_app()`; a v3.3.x release behaves exactly as v3.2.0.

### Phase 2: Qt main window (about 4 to 5 weeks)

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

### Phase 3: Secondary windows (about 3 to 4 weeks)

One pull request each, in order of use: Credentials, Template Editor (with
preview), Gallery Manager, Viper Tools and Posting History, Scheduled Posts,
Diagnostics, template-recovery and settings-recovery notices.

**Exit:** the whole parity checklist passes; no feature reachable only from
the Tk UI.

### Phase 4: Beta (about 2 to 3 weeks)

1. Qt becomes the default; `--ui tk` remains as a fallback.
2. Packaging: PySide6 in `package_app.py` and the release workflow, unused Qt
   modules excluded, Linux runtime libraries documented, checksums as today.
3. `v4.0.0-beta` pre-releases. Collect reports; fix parity gaps.
4. Screenshots and user docs regenerated.

**Exit:** two weeks of beta without a parity or data-loss report; package
size and start-up time within the limits set in phase 0.

### Phase 5: Remove Tk (about 1 week, v4.0.0)

Delete `modules/ui_tk/`, the tkinter test stub and Tk-only tests, the
`tkinterdnd2` path fix in `main.py`, the PyInstaller hook and `--collect-all`
flags, and the `customtkinter`, `tkinterdnd2`, `pystray` and `pyperclip`
requirements. Keep Pillow only if a non-UI module still needs it.

Total: roughly 14 to 18 weeks of focused work, of which phase 1 is useful on
its own even if the migration stopped there.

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

Built from `docs/guides/USER_TUTORIAL.md`; each item is checked on Windows,
macOS and Linux before phase 4 ends.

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
| Behaviour drift while moving logic in phase 1 | Small pull requests; existing tests moved before code; a v3.3.x release proves it in use |
| Package size and start-up time grow | Measured in phase 0 with limits agreed; Essentials wheel; excluded modules; one-folder mode as fallback |
| LGPL obligations | Ship Qt's licence texts and a notice; confirm one-file packaging is acceptable before phase 4 (see section 9) |
| Linux desktop differences (tray, Wayland drops) | Tested in phase 0; tray degrades to normal close where unsupported, as today |
| Two UIs to maintain during phases 2 to 4 | Logic is shared in `core/`; Tk UI gets fixes only, no features |
| Custom drag-and-drop and cover behaviour is subtle | Encoded in `core/queue_model.py` tests in phase 1, before any Qt code |
| Third-party plugins using `render_settings` | None are known; the API change is announced in v3.3.x release notes |

## 9. Open decisions

1. **Keep a Tk fallback for one release after Qt becomes default?**
   Recommended: yes, during the beta only, removed in v4.0.0.
2. **One-file or one-folder packages?** Decide from phase 0 measurements.
   One-folder starts faster and is the simpler LGPL case; one-file is what
   users download today.
3. **Visual redesign?** Recommended: not in v4.0.0. Like for like first.
4. **Minimum Python.** PySide6 wheels may require raising the minimum from
   3.11; decide when the version is pinned in phase 0.

## 10. First steps

1. Approve this plan and the decisions in section 3.
2. Ship v3.2.0.
3. Run phase 0 and record its results here.
4. Write the phase 1 implementation plan (task-level, test-first) once
   phase 0 confirms the approach.
