# Connie’s Uploader 4.0.0

Version 4 uses PySide6 for the entire desktop application. The new purple
**Connie’s C** icon marks the window and system tray. The six image hosts
still use the Go upload engine and Python response handling.

## Upgrading from 3.x

1. If you installed the old system-wide Explorer command, remove it
   using the old uploader before moving the executable. Version 4 manages
   the per-user command separately. Exit the old app and its tray instance.
   Back up
   `~/.conniesuploader` if you plan to compare versions.
2. Extract the package into a writable folder and start `ConniesUploader`.
   On Windows the executable ends in `.exe`. For a source installation
   install `frontend/requirements.txt` and run `python main.py`.
3. Review your host, destination gallery, template and output folder.
   Choose **Save preferences** to keep edits. The app reuses the existing
   profile and keyring entries. An unmatched Vipr gallery name needs its
   ID or an explicit replacement before upload.
4. Check **Tools → Scheduled posts**. Saved entries remain on disk.
   **Run scheduled posts** starts off each session. Enabling it can
   immediately publish overdue posts. Run only one scheduler.

## Working with the new desktop

- Drop files on a pending batch to append them. Use **Batch options** for
  per-batch templates and forum targets. Confirm posts before upload.
- **Check upload** validates the local queue. **Retry failed** retries
  failed images. **Save output again** retries incomplete writes without
  sending the images again.
- Use **F6** and **Shift+F6** to move between panes. Open
  **Tools → Diagnostics** to review and export a support report.
- Closing to the tray is optional. Use **File → Exit** to quit.

## Compatibility

The Tk interface, its packages and the UI environment selector have been
retired. Remove `--ui tk` from old launch commands. Existing Qt beta
shortcuts using `--ui qt --` still work. If you move the executable,
remove the old shortcut and register the new location through
**Tools → Windows Explorer shortcut**.

See the [desktop guide](../guides/DESKTOP.md) for full instructions and
[build troubleshooting](../guides/BUILD_TROUBLESHOOTING.md) for runtime
dependencies.
