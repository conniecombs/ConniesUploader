# Desktop guide

Connie’s Uploader uses PySide6 on Windows, Linux and macOS. Start by
reviewing the [upgrade notes](../releases/RELEASE_NOTES_v4.0.0.md) if you
have an existing 3.x profile. The same profile stores your settings,
templates, pinned galleries, forum targets, scheduled posts and history.

## TurboImageHost retirement

1. **Protect the originals.** Before upgrading, stop scheduled posting, save
   unsaved output and close every copy of the app. Make a private copy of
   your home folder’s `.conniesuploader` directory, including
   `user_settings.json`, `templates.json`, `gallery_cache.json`,
   `saved_threads.json`, `scheduled_posts.json`, `posting_history.json` and
   `history/`. Also copy your output folder, any `_links.txt` files, source
   images and older working-directory `user_settings.json` or
   `user_templates.json` files. The app cannot recover a missing original
   from a link alone.
2. **Review your old work.** A profile last set to TurboImageHost opens
   with the host selector empty. You can still use the template editor,
   posting history and scheduled posts. Search copies of output, templates
   and gallery records for `turboimagehost`, `turboimg.net` and old album
   IDs. Keep the originals. Edit a copy of any template with fixed links
   or a condition such as `[if service=turboimagehost]`. Conditional blocks
   for Turbo will no longer match new uploads.
3. **Choose a destination.** Select a host, confirm the account, content
   type, thumbnail size and covers, and choose a gallery on that host.
   Use **Save preferences** to remember the choice. Existing Turbo IDs
   cannot identify galleries on a different service. No files are uploaded
   or moved automatically.
4. **Test with one new batch.** Use original files, a separate output folder
   and **Do Not Post**. Run **Check upload**, then start the upload when
   ready. Compare the image count, order, covers, viewer links, thumbnails
   and gallery. Keep a private list matching each original and old link to
   the verified new link. Repeat for the remaining batches. Previously
   published posts require manual edits.
5. **Review the queue.** In **Tools → Scheduled posts**, pending posts
   containing `turboimagehost.com` or `turboimg.net` in their text or cover
   are marked **ON HOLD**. The scheduler skips them and processes other due
   posts. Old text, times, IDs and status remain on disk. Copy the old text
   before cancelling a post. Cancellation removes the queue entry.
   Verify new output and the target before scheduling a replacement.
   Automatic posting also skips fresh output containing these domains.
   Shortened links and other domains require manual review.

**Rollback.** Before the first settings rewrite on an affected profile,
the app creates a `user_settings.json.before-turbo-*.bak` file alongside
the settings. It contains the previous JSON values excluding recognized
credential fields. If backup fails, the settings file stays in place.
This backup covers settings only. Keep it private. Old Turbo keyring entries
are left untouched. If you later choose to remove them, use your operating
system’s credential manager for `ImageUploader:turbo_user` and
`ImageUploader:turbo_pass` after the rollback period.

To revert, stop posting, close the app and back up the current profile and
new output separately. Restore the saved settings to `user_settings.json`
with the app closed. Restore other files selectively to avoid overwriting
new work. Older versions can send held posts because they still appear
pending. Keep their scheduler off and review the queue and forum before
any further posting. Avoid using the retired host in older builds.

## Launch

Extract your package, then open `ConniesUploader.exe` on Windows or
`ConniesUploader` on Linux. On macOS, open the application bundle.
You can also supply folders and files on the command line. Put `--`
before the paths if any could be mistaken for options.

To run from source, follow the [build instructions](../../README.md#build-from-source)
to prepare Python and the Go sidecar. From the repository root, run

```console
python -m pip install -r frontend/requirements.txt
python main.py
python main.py -- "First album" "Second album"
```

The old Qt shortcut syntax `--ui qt --` remains valid. Remove `--ui tk`
from saved commands. The app ignores `CONNIESUPLOADER_UI`.

## Upload workflow

1. Select a host and check its content type, thumbnail size, account and
   gallery settings. **Host credentials** uses your existing system
   keyring. Anonymous Imgur uploads still require a client ID.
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
6. **Save preferences** writes settings and folder choices.
   The app remembers **Upload without signing in** separately for each
   supported host. ImageBam still supports **Save Links.txt**.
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

If a 3.x profile contains a Vipr gallery name without an ID, the app keeps it and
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
only changes the local Pixhost cache. Imgur keeps its album field in the main window.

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
3. The app sends approved posts in queue order after uploads and gallery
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

**Run scheduled posts** starts off each time you open the app. Check
**Tools → Scheduled posts** first. Enabling the scheduler can immediately
publish eligible overdue posts. It checks once a minute, including while the
app is in the tray. Stop it to change or test the forum account.
Exiting leaves pending posts on disk. Run only one scheduler at a time.

## Recovery and diagnostics

After a settings or template read problem, open **File recovery details**
in the status bar for the affected file, any backup and the error. Preserve
the original before saving if no backup was made. The app asks before replacing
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
goes back. On desktops with label shortcuts, **Alt+D** focuses folder grouping, **Alt+M** the default
template and **Alt+O** the output folder. In narrow windows the settings
move above the queue and the buttons wrap. The window scrolls to keep the
focused control visible.

Right-click rows for sorting, reordering and retry actions. Use **C** to
toggle covers and **Ctrl+Up/Down** to move a pending selection. Choose
**View → Appearance** for system, light or dark mode. **Save preferences**
also saves window placement, sidebar width and the close-to-tray choice.

On Windows, **Tools → Windows Explorer shortcut** installs or removes
a separate folder command for your account after confirmation. It opens
the selected folder in the queue. Uploading still requires **Start upload**.
If the Windows taskbar is unavailable when you close the window, Qt
uses normal close handling so the uploader stays accessible.

## Build and test

The [build guide](BUILD_TROUBLESHOOTING.md) covers the toolchain,
platform libraries and source sidecar. To produce a local package in a
new folder and run the frontend tests, use

```console
python scripts/maintenance/package_app.py --bundle-dir build/local-4
cd frontend
python -m pytest tests tests_qt
```

See the [migration record](../plans/PYSIDE6_UI_MIGRATION_PLAN.md) for
compatibility checks and the [tutorial](USER_TUTORIAL.md) for examples.
