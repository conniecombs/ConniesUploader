Connie's Uploader 4.0.0

Extract the entire archive into a writable folder. Run ConniesUploader.exe
on Windows, ./ConniesUploader on Linux or ConniesUploader.app on macOS.
The application uses
PySide6 and includes the upload engine. On Linux the Qt X11 plugin may
need libxcb-cursor0.

Upgrading from version 3

Close any other copy, including tray instances. Back up .conniesuploader
in your home directory before changing preferences or saved data. The app
uses the same profile and system keyring. If you created a Windows Explorer
shortcut for a previous copy, check its destination before opening folders.

First run

1. Choose an image host, add a folder or drop images onto the queue.
2. Choose a template and review the output directory. Use Check upload to
   review problems without uploading. Start upload sends real files.
3. Use F6 to move between the queue, reports and settings. Select Save
   preferences to keep your choices. Use File > Exit to close the app.

Gallery changes and posts can affect real accounts. Scheduled posting starts
off each time. Enabling it can publish overdue posts from the shared queue.
Check posting history and the forum before retrying an interrupted post.

Troubleshooting

Use Tools > Diagnostics to review and export a report. BUILD.txt identifies
this executable and its Qt components. SHA256SUMS.txt lists checksums for
the packaged files. Keep personal paths, account credentials, cookies and
settings files private.
