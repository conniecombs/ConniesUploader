Connie's Uploader | Local Qt beta

Extract the entire archive to a writable folder before launching. This is
a private test build. Keep your usual installation until testing is done.

Choose an interface

  Windows    Start Qt.cmd                 Start Tk.cmd
  Linux      ./start-qt.sh                ./start-tk.sh
  macOS      ./start-qt.sh                ./start-tk.sh

The main executable defaults to Tk unless CONNIESUPLOADER_UI is set.
The launchers override that setting for one run. You can also pass --ui qt
or --ui tk to the executable. On Linux, use a Linux filesystem for the
program and temporary files. The X11 plugin may need libxcb-cursor0.

Before testing

Both interfaces share the system keyring and the .conniesuploader folder
in your home directory. Close any running instance, including tray icons.
Back up the folder before changing settings, templates or saved targets.
Use a separate OS profile if you want a clean test.

Uploads, gallery edits and posts use real services. Tk starts the scheduler
automatically and can send overdue posts. In Qt, Run scheduled posts is off
at launch. Leave it off unless you intend to publish pending posts.

First check without uploading

1. Open Qt and add two small images. Drop one of them again and check
   the duplicate count. Reorder the images and select a cover.
2. Choose a host and template. Use Check upload to review any problems.
   This does not send files. Leave Start upload alone for this check.
3. Use F6 to move between the queue, reports and settings. Resize the
   window, then use File > Exit before switching interfaces.

If something goes wrong

Record the actions, expected result, actual result and operating system.
Use Tools > Diagnostics in Qt to review and export a report. BUILD.txt
identifies the executable, build tools and bundled Qt components. Remove private data
from any screenshots. Never send credentials, cookies or your settings file.
If an upload or post was interrupted, check its history before retrying.

Use the Tk launcher to return to Tk. Changes saved by either interface
persist. If you installed the optional Qt Explorer shortcut, remove it
through Tools > Windows Explorer shortcut before moving this folder.
