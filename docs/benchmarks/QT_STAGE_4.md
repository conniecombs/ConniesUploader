# Stage 4 Qt compatibility checks

> This is a historical 3.x report. Use the [4.0.0 desktop guide](../guides/DESKTOP.md) for current launch, build and test instructions.

**Decision — retain Tk as the default.** This local checkpoint on top of
`ab42bcc` exercises the [Qt preview](../guides/QT_PREVIEW.md). No change to
the release workflow or default package is required.

## Checks completed on December 21, 2026

Windows 11 build 26300 used CPython 3.11.9. Ubuntu 22.04 under WSL2 used
CPython 3.11.18. Both used PySide6 Essentials 6.12.1, PyInstaller 6.22.3
and Go 1.27.5. Tests ran with isolated settings and local services.

| Area | Evidence | Remaining checks |
| --- | --- | --- |
| Import and queue | Real Qt widgets, input validation, duplicates, cover checkboxes, F2 rename, drag events, reordering and selection. The full Windows importer created all 1,000 thumbnails for 20 folders of generated 320 × 240 JPEGs in 283–297 ms across three runs on a RAM disk. | Native drag sources, dialogs, high DPI and screen readers on each desktop |
| Upload | Pixhost, Vipr, ImageBam, TurboImageHost, IMX and Imgur each passed an upload through Go to a loopback host. Each also passed Stop → Retry and engine termination → restart → Retry. | Representative authorized account and anonymous workflows |
| Output | Verified failure details, partial save recovery, copying in queue order, failure notifications and retry. Tested the Qt offscreen clipboard and simulated a locked clipboard. | Native clipboard sharing with other applications |
| Galleries, templates and posting | Local fixtures covered assignments, previews, recovery, confirmation, history and schedules. A Windows gallery cancellation crash reproduced before the fix. Forty consecutive host-switch and close cases passed afterward. | Live account checks, including forum confirmation and delivery |
| Settings and desktop | Verified per-host anonymous choices, preservation through Tk saves, tray restore, cancelled Quit and Explorer rollback. The tests simulated the tray and registry. | Actual Explorer menu and desktop tray on a test profile, Linux desktop sessions and macOS |
| Test suites | Windows passed all 1,600 standard tests and 31 comparison and maintenance tests. All 168 Qt tests passed on Windows and Ubuntu. | Native macOS build, tests and user workflow review |

The Qt background scheduler remains opt-in for each session. Keep the
[parity checklist](../plans/PYSIDE6_UI_MIGRATION_PLAN.md#7-parity-checklist)
open until the native checks are complete.

## Packaged application

The Windows application built with `package_app.py --with-qt` was 55.87 MiB.
On a hidden desktop, normal startup opened Tk and `--ui qt -- "Album test"`
opened one Qt window and scanned the supplied folder. Qt closed cleanly.
Closing Tk left the process running for its tray, so the test harness stopped
the isolated instance. No Explorer command was installed.

The private one-file probes start the production windows and embedded engine
in fresh profiles. The Qt probe imports a folder, checks the upload, clicks
Start, and verifies both output and history. The Tk probe drives the manager
directly. Each run checks that exactly one generated image reaches the
loopback Pixhost server. The real application has no probe entry point.

| Windows probe | Size | Time to ready, three launches | Median |
| --- | ---: | --- | ---: |
| Tk | 27.43 MiB | 1,203 / 1,063 / 1,062 ms | 1,063 ms |
| Qt with Tk retained | 55.88 MiB | 1,109 / 1,110 / 1,156 ms | 1,110 ms |

Windows stayed within the [provisional startup and size limits](UI_COMPARISON.md#decision-criteria).
The test did not flush OS caches. The Linux Qt probe (85.64 MiB) also passed
offscreen and via WSLg X11 with `libxcb-cursor0` available. It took 28.5–28.6
seconds to start from a Windows-mounted directory. Repeat on a native Linux
filesystem before drawing conclusions about Linux startup. Review distribution
terms and the actual shipped modules before releasing packages.

## Windows queue benchmark

Medians of three fresh processes per case. The benchmark pre-generates PNGs
and measures widget loading and progress replay. The production folder scan
above streams scaled images from a worker. The two timings measure different
operations.

| Files / batches | UI | Rows loaded | Load ms | Import p95 ms | Replay p95 ms | Peak MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 25 / 1 | Tk | 25 | 951.87 | 906.84 | 33.63 | 76.23 |
| 25 / 1 | Qt | 25 | 23.22 | 16.49 | 7.26 | 80.46 |
| 250 / 1 | Tk | 250 | 10,307.65 | 973.47 | 39.34 | 175.11 |
| 250 / 1 | Qt | 250 | 33.99 | 27.00 | 0.55 | 82.68 |
| 1,000 / 1 | Tk | 325 | 12,963.45 | 956.75 | — | 208.21 |
| 1,000 / 1 | Qt | 1,000 | 55.63 | 49.97 | 0.55 | 87.65 |
| 1,000 / 20 | Tk | 300 | 12,595.09 | 1,062.22 | — | 201.89 |
| 1,000 / 20 | Qt | 1,000 | 57.83 | 51.77 | 0.72 | 88.06 |

Tk reached the benchmark's 80% Windows USER object guard on both 1,000-file
cases. Partial timings cover only the rows loaded before the guard stopped
the run. Qt preserved every link and batch order. The 20-batch Qt import
exceeded the 50 ms p95 input-delay target by 1.77 ms.

## Stabilization pass

On December 21, 2026, the follow-up to `15a9b59` kept Tk as the default.
The Windows benchmark below compares the original checkout and the revised
queue in the same session. Each entry is the median of three fresh processes.
Qt now reuses the row flags needed for layout. The importer adds up to
256 batch headings per update so separate-file imports refresh the window
less often.

| Files / batches | Previous import p95 | Revised import p95 | Revised replay p95 |
| --- | ---: | ---: | ---: |
| 1,000 / 1 | 61.35 ms | 43.97 ms | 0.65 ms |
| 1,000 / 20 | 62.73 ms | 46.09 ms | 0.59 ms |

All six revised runs loaded every row, preserved link order and met the
50 ms input-delay target. The slowest import p95 was 46.37 ms.
In a separate production-window check, 1,000 generated JPEGs each formed
their own batch. With previews off, the longest delay observed by a 5 ms
event-loop probe fell from 201–206 ms to 6–8 ms over two runs per version.
With previews on, all 1,000 thumbnails appeared in both the single-file
batch and 20-folder cases.

### Desktop and settings

- Windows passed 1,600 standard tests, 194 Qt tests and 31 comparison and
  maintenance tests. Ubuntu under WSL2 passed 191 Qt tests and skipped the
  three Windows API checks. The layout tests also passed at 150% scale
  on Windows. They cover keyboard focus after resizing, wrapped controls
  and switching between stacked and side-by-side panes.
- Shared settings tests exercised the Qt controls, Tk settings logic and
  disk persistence. They covered legacy fields, per-host aliases,
  ImageBam link files and manual Vipr IDs. Qt requires an explicit choice
  when a batch would use a Vipr name without a matching gallery ID.
- A private Windows registry hive exercised Explorer registration, removal
  and rollback. Windows parsed quoted Unicode and network paths for both
  launchers. The tray guard checks for the Windows taskbar before hiding
  the window. No command was installed in the user's Explorer menu.
- On a private X11 display, a separate Tk process read the exact multiline
  Unicode output copied from Qt. A second application dragged a folder
  and a duplicate image into the queue. Qt requested a copy, kept both
  originals and imported each image once. The source had to stay open
  during the X11 transfer. Exiting immediately after the drag left the
  queue empty.

### Packaged checks

The rebuilt Windows executable (55.88 MiB) opened Tk by default on an
isolated desktop. The Qt command opened a single window, scanned a folder
containing one image and exited cleanly. The harness stopped the isolated
Tk instance after it closed to the tray.

The earlier Linux startup delay depended on storage. Using the same
Stage 4 one-file Qt probe under WSLg, startup took 28.72 s with the
executable and temporary profile on the Windows mount. Moving the profile,
including the extraction directory, to a Linux tmpfs reduced that to
3.77 s. Moving both there gave a median of 1.09 s across three runs.
The rebuilt probe on tmpfs started in 1.13, 1.08 and 1.06 s and passed
all three loopback uploads, output and history checks. These timings
measure memory-backed storage under WSL2. Native Linux disk startup
still needs a separate measurement.

Remaining checks include the Explorer menu, tray interaction, clipboard
and file dragging on an interactive Windows desktop, native Linux and
macOS sessions, screen readers and authorized account workflows. The
automated tests used local services and sent no live posts.

## Repeat the checks

Use the [development environment](../guides/QT_PREVIEW.md#implementation-and-verification),
a clean profile and Go on the path. Run these commands from the repository
root on a desktop or virtual display. Use a fresh output directory for probes.

```console
python -m pytest -q benchmarks/ui_compare/tests scripts/maintenance/tests
python -m benchmarks.ui_compare.compare --repeat 3
python -m benchmarks.ui_compare.packages --layout onefile --out build/stage4-probes --repeat 3
cd frontend
python -m pytest -q --no-cov -o addopts="" -W error tests_qt
python -m pytest -q --no-cov -o addopts="" -W error tests
```

On a WSL Windows-mounted temporary directory use `--capture=sys` if pytest
cannot truncate its temporary capture file.
