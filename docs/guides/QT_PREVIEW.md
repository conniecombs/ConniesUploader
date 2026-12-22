# Using the optional Qt upload window

Tk is the default for the [local beta](../benchmarks/QT_BETA.md).
Version 4.0.0 is planned as the first Qt-only version.
Both interfaces share settings, templates,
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
require `libxcb-cursor0`. Under WSL, keep the executable and temporary
directory on the Linux filesystem. Extracting a single-file package to a
Windows mount can slow startup considerably.

## Build a local beta

After installing the Qt requirements, run this from the repository root
with Go available. Choose a fresh destination for each build.

```console
python scripts/maintenance/package_app.py --beta-dir build/local-beta
```

The command builds for the current system. It checks the embedded engine,
both launch paths, all six host plugins and a native Qt display driver.
It leaves the standard executable in `dist` alone. The new directory contains
a runnable folder, a ZIP on Windows or tar.gz on Unix, and an archive
checksum. The folder includes launchers for both interfaces, a quick
start guide, file checksums and a build report identifying the executable.

Extract the archive into a writable directory. Run `Start Qt.cmd` on
Windows or `./start-qt.sh` on Unix. To return to Tk, use **File → Exit**
and run `Start Tk.cmd` or `./start-tk.sh`. The launchers select the UI
for one session. Exit any other copy, including tray instances, first.
These are private test builds. Keep distribution and release review
separate from local testing.

## Upload workflow

1. Select a host and check its content type, thumbnail size, account and
   gallery settings. **Host credentials** edits the same system keyring as
   Tk. Anonymous Imgur uploads still require a client ID.
2. Choose the folder grouping mode, then add or drop files and folders.
   Drop onto a pending heading or image to append to that batch. Drop on
   empty space for normal grouping. Unless you choose separate batches,
   loose files join the pending **Miscellaneous** batch. Renaming the
   batch or starting an upload keeps later imports separate.
   Scanning runs in the background. Start and Retry stay disabled through
   import. **Stop** keeps rows already added. During active work, **Clear
   list** asks before stopping work and removing all batches. Once cleared,
   the queue ignores late results from that run.
3. Shift-select or Ctrl-select rows. Drag pending files within a batch
   or between pending batches. Click an image's checkbox or press **Space**
   to change its cover status. Use **Mark cover** and **Unmark** for a
   selection. The output lists covers first. Removing whole batches by
   their headings requires confirmation and leaves the source files intact.
4. Select a template, check the output directory and choose **Start upload**.
   A failed batch produces a report. To retry unsuccessful files, select
   their original host and use **Retry failed**. Files already uploaded
   successfully keep their links.
5. **Copy output** copies successful batches from the latest run in queue
   order. If automatic copying fails, use **Copy output** again. **Open**
   shows the output directory. If saving fails, **Save output again** resumes
   incomplete writes without repeating the upload. Choose another folder
   if the original output or just the links file could not be written.
   Previously saved files stay in place. Keep the window open until
   outstanding saves finish.
6. **Save preferences** writes shared settings and Qt folder choices.
   Qt also remembers **Upload without signing in** separately for each
   supported host. ImageBam's **Save Links.txt** option is shared with Tk.
   Avoid saving conflicting settings from two instances.
   Close to tray is opt-in and appears disabled when unavailable. The tray's
   **Scheduled posts** command opens the queue without starting the scheduler.

## Templates and batch options

Choose **Edit** beside the default template or open **Tools → Template
editor**. Search, edit, duplicate, rename, reset, import or export templates.
The preview displays common formatting and uses cached thumbnails or
example images. Check **Generated text** for the markup. Live previews
use simulated links, up to 12 images and at most two nested loops.
For a larger batch, `#image_count#` counts the entire batch, while
`#folder_size#` reflects the sample.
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

If Tk saved a Vipr gallery name without an ID, Qt keeps the name and
blocks uploads that would use that unmatched destination. Select the
gallery again, enter its ID or choose **Clear unmatched gallery**.
An explicit batch assignment takes precedence over the default.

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
   Removing or renaming a selected target, or replacing its thread ID,
   resets affected batches to **Do not post**. Select the new destination
   explicitly in **Batch options**.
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
the original before saving if no backup was made. Qt asks before replacing
unreadable settings when no backup was created. Use **Open folder** or
**Open backup** where available. **Tools → Diagnostics**
shows the exact report available for copying or exporting. It includes
runtime versions and queue counts and excludes activity text, paths,
credentials, gallery identifiers and post bodies.

## Desktop and queue controls

Use **Check upload** to validate the queue and
local engine without sending files. Review **Import checks**, **Upload
checks** and **Results** below the queue. **Fix** can select invalid rows
for review or open the editor for an invalid automatic IMX gallery name.
Press **F2** on a pending batch or one of its images to rename it. This
changes the local title and leaves existing gallery assignments intact.
Use **View** to reopen hidden reports or reset the layout.
Progress estimates and results refer to the current run, including retries.

Use **F6** to move between the queue, reports and settings. **Shift+F6**
goes back. **Alt+D** focuses folder grouping, **Alt+M** the default
template and **Alt+O** the output folder. In narrow windows the settings
move above the queue and the buttons wrap. The window scrolls to keep the
focused control visible.

Right-click rows for sorting, reordering and retry actions. Use **C** to
toggle covers and **Ctrl+Up/Down** to move a pending selection. Choose
**View → Appearance** for system, light or dark mode. **Save preferences**
also saves window placement, sidebar width and the close-to-tray choice.

On Windows, **Tools → Windows Explorer shortcut** installs or removes
a separate folder command for your account after confirmation. It opens
the selected folder in Qt. Uploading still requires **Start upload**.
If the Windows taskbar is unavailable when you close the window, Qt
uses normal close handling so the uploader stays accessible.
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
