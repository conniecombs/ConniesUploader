# Local Qt beta parity audit

> This is a historical 3.x report. Use the [4.0.0 desktop guide](../guides/DESKTOP.md) for current launch, build and test instructions.

**December 21, 2026 · WorkingBranch · 3.2.0**

Tk remains the default for this beta. The [final migration stage](../plans/PYSIDE6_UI_MIGRATION_PLAN.md#phase-5--retire-tk-and-move-to-400)
retires Tk and changes the application version to 4.0.0 together.
Standard builds and the release workflow still produce the Tk application.

## Workflow review

The review used the [Tk tutorial](../guides/USER_TUTORIAL.md), the Tk
implementation and the [migration checklist](../plans/PYSIDE6_UI_MIGRATION_PLAN.md#7-parity-checklist).
The earlier preview also passed a user smoke test. The exact actions
tested were unspecified, so the native checks below remain open.

| Area | Local evidence | Differences and follow-up |
| --- | --- | --- |
| Import | Tests cover grouping, duplicates, previews, Stop and Clear. Repeated loose selections now extend the pending Miscellaneous batch. A real folder of that name stays distinct. | Drop on a pending heading or image to append. Drop on blank space for ordinary grouping. Check native file managers and dialogs on each OS. |
| Queue | Tests cover selection, reordering, moves, sorting, covers, batch options and rename. Appending keeps manual covers, selection and templates. | New imports stay separate from completed uploads to avoid mixing earlier results with a new host or post. |
| Upload | All six plugins completed local uploads through Go. Each also passed Stop and Retry, and engine termination followed by Retry. Progress, ETA, error and validation tests passed. | Verify real authenticated and anonymous cases where supported. |
| Output | The saved link and history agreed. A failed links-only save can now use a new folder without repeating the upload or rewriting completed files. Queue error, report and output copying detect clipboard failures. | Confirm Windows clipboard exchange, opening the output folder and disk recovery on a real desktop. |
| Galleries | Local fixtures covered create, sync, pin, assignment, delete confirmation, cache fallback, host changes and automatic gallery handling. An unmatched Vipr name requires resolution. | Verify the intended gallery destination with an authorized account. |
| Posting | Removing, renaming or reassigning a target clears affected batch choices. Failed edits keep the choices. Tests cover confirmation, reply order, history, scheduling and cancellation. | Qt asks for confirmation and starts with the scheduler off. Tk starts it automatically. No live posts were sent. |
| Templates | Tests cover editing, duplicate, rename, delete, reset, import, export and recovery. Preview conditions now use the full image count for batches larger than 12. | Sample links and preview folder size cover at most 12 images. Uploads render the full batch. |
| Preferences | Tests cover legacy fields and per-host settings across both interfaces. Qt warns before replacing unreadable settings if backup failed. Credentials open on the selected host. A failed edit identifies the field and preserves earlier successful saves. | Qt saves preferences explicitly. Keyring failures and recovery file actions used test doubles. Check a copied profile and a real keyring before upgrading. |
| Desktop | Windows exercised Explorer registration in a private hive and folder arguments on an isolated desktop. Tests cover tray availability, cancellation, diagnostics, keyboard focus, wrapping and high DPI. | Interactive shell, tray and screen-reader checks remain open. See the [previous X11 clipboard and drag tests](QT_STAGE_4.md#desktop-and-settings). |

## Automated results

| Check | Result |
| --- | --- |
| Windows standard suite | 1,600 passed |
| Windows Qt widgets and integration | 213 passed |
| Ubuntu 22.04 under WSL2, Qt | 210 passed, 3 Windows API tests skipped |
| Windows comparison and maintenance tests | 35 passed |

The [Qt startup test](../../frontend/tests_qt/test_without_tk.py) launches
the real entry point in a fresh Python process with Tk and its companion
packages blocked. It checks plugin discovery and imports a generated image.
The cross-interface settings tests still use Tk during this beta.

## Packages

The [local beta builder](../guides/QT_PREVIEW.md#build-a-local-beta) produced
two one-file applications. Tests verified each archive checksum and each
extracted file, then launched the executable and both scripts from a directory
containing spaces and an ampersand. The scripts selected the requested
interface even with the other UI set in the environment.

| System | Executable | Archive | Direct launch | Qt folder launch |
| --- | ---: | ---: | --- | --- |
| Windows 11 x64 | 55.89 MiB | 55.47 MiB ZIP | Tk | One window, one image, clean close |
| Ubuntu x86-64 under WSL2 | 85.66 MiB | 84.92 MiB tar.gz | Tk | One window, one image, clean close |

The Windows Tk-only control build was 27.42 MiB. The test harness stopped
isolated Tk processes that stayed alive after closing the window. Linux
used a private X11 display and memory-backed storage. Native Linux disk
performance, Wayland and macOS packages still need verification.

A separate Windows one-file test build ran three Pixhost loopback uploads
using the production Qt window and embedded engine. Each run checked
preflight, one request, saved output and history. Median time to ready
was 1.11 seconds. The beta executables contain no test entry point.

For the 4.0.0 cutover, a disposable Linux test build excluded the Tk
frontend, Tk plugin renderer, Tcl/Tk libraries, Tkinter, CustomTkinter,
tkinterdnd2, pystray and pyperclip. Inspection of the frozen archive
confirmed those exclusions. The Qt window performed the same three
loopback uploads and output checks offscreen. Median time to ready was
0.94 seconds on memory-backed storage. Both beta archives still include Tk.

## Before shipping 4.0.0

- Complete the open desktop checks above on Windows, Linux and macOS.
  Include native packaged uploads and check the [startup and size targets](UI_COMPARISON.md#decision-criteria).
- With permission, verify representative real account and forum workflows.
  Check that upgrading a copy of a 3.x profile preserves user data and
  leaves scheduled posts inactive until explicitly enabled.
- Review the Qt runtime inventory in `BUILD.txt`, distribution terms,
  third-party notices and packaging format before public release.
  These bundles are private test artifacts.
- Repeat the [regression checks](QT_STAGE_4.md#repeat-the-checks) after
  any further fixes.
