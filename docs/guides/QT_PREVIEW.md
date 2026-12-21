# Using the optional Qt upload window

Tk is the default. The second migration stage adds the secondary windows
to the optional Qt uploader. Both interfaces share settings, templates,
credentials, saved galleries, forum targets, history and scheduled posts.
**Uploads, gallery changes and forum posts affect real services.**
For an offline simulation, use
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

## Templates and batch options

Choose **Edit** beside the default template or open **Tools → Template
editor**. Search, edit, duplicate, rename, reset, import or export templates.
The preview displays common formatting and uses cached thumbnails or
example images. Check **Generated text** for the markup. Live previews
use simulated links, up to 12 images and at most two nested loops.
The actual upload renders all images in each batch.

Select a batch heading or any of its files, then choose **Batch options**
(`Ctrl+B`). Choose a template or use the default. If you select several
batches, you can keep their individual choices or apply a common value.
The status column shows overrides. Hover over a heading for full details.

## Gallery Manager

Open **Galleries** or **Tools → Gallery manager** to search and pin saved
galleries. Select pending batches before opening the manager to assign a
gallery to those batches. **Use as default** fills the host field.
Manual choices turn off automatic galleries. Clear assignments before
switching hosts or turning automatic galleries back on.

| Host | Available operations |
| --- | --- |
| IMX | Refresh, page through results, sync all, set a session, create with a first image, delete on host |
| Vipr | Refresh, create and delete on host |
| ImageBam | Refresh and select existing galleries |
| Pixhost | Load saved galleries, import a URL or hash, create, remove from the local cache |

**Delete on host** can remove the gallery and its images. **Remove saved**
only changes the local Pixhost cache. Imgur and TurboImageHost keep their
destination fields in the main window.

## ViperGirls publishing

1. Open **Tools → ViperGirls tools** to save or test credentials and manage
   target threads. Saving a target can contact the forum to look up its
   title. You can also search, edit, import and export targets.
2. New batches default to **Do not post**. To publish automatically, select
   a thread in **Batch options** and check the sample text. **Start upload**
   and **Retry failed** ask for confirmation before sending any files
   for a run with targets. Check the thread IDs, then choose **Upload and
   post** or **Cancel**.
3. Qt sends approved posts in queue order after uploads and gallery
   finalization. Failed batches, incomplete saves and fallback raw links
   are skipped. A gallery finalization error holds back posting for the
   run. **Save output again** never sends a reply. **Stop** and **Clear
   list** cancel queued posts. An in-flight reply can still finish.
   Check **Tools → Posting history** and the forum before posting again.
4. To publish later, leave automatic posting off. **Schedule output** uses
   the latest successful output, combined into one message. Select a thread,
   review the text and choose a future local time. **Tools → Scheduled
   posts** displays the saved queue and lets you cancel pending posts.
   Check the forum manually for any unconfirmed result.

**Run scheduled posts is off each time Qt opens.** When enabled from
**Tools**, the scheduler can immediately publish all overdue posts in the
shared queue. It checks every minute while Qt is running, including in the
tray. Stop it to change or test the forum account. Closing Qt leaves pending
posts on disk. Tk still starts its scheduler automatically. Run only one
scheduler at a time to avoid duplicate posts.

## Recovery and diagnostics

After a settings or template read problem, open **File recovery details**
in the status bar for the affected file, any backup and the error. Preserve
the original before saving if no backup was made. **Tools → Diagnostics**
shows the exact report available for copying or exporting. It includes
runtime versions and queue counts and excludes activity text, paths,
credentials, gallery identifiers and post bodies.

## Desktop and queue controls

The Stage 3 checkpoint adds **Check upload** to validate the queue and
local engine without sending files. Review **Import checks**, **Upload
checks** and **Results** below the queue. **Fix** can select invalid rows
for review. Use **View** to reopen hidden reports or reset the layout.
Progress estimates and results refer to the current run, including retries.

Right-click rows for sorting, reordering and retry actions. Use **C** to
toggle covers and **Ctrl+Up/Down** to move a pending selection. Choose
**View → Appearance** for system, light or dark mode. **Save preferences**
also saves window placement, sidebar width and the close-to-tray choice.

On Windows, **Tools → Windows Explorer shortcut** installs or removes
a separate folder command for your account after confirmation. It opens
the selected folder in Qt. Uploading still requires **Start upload**.
Cross-platform desktop and packaged checks remain in progress.

## Implementation and verification

- `modules/ui_qt` owns Qt widgets, import workers and the event bridge.
  The offline demo now imports the same queue view. Production never
  imports the benchmarks.
- Both interfaces share file scanning and input checks, plugin aliases,
  upload state, the Go transport, gallery resolution, template rendering,
  failure reports, retryable output writes, ordered forum posting and
  the scheduled-post worker. The Qt window applies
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
