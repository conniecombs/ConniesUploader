# Queue prototype evaluation

> This is a historical 3.x report. Use the [4.0.0 desktop guide](../guides/DESKTOP.md) for current launch, build and test instructions.

**Historical baseline.** The prototype has since become the starting point
for the [optional Qt upload window](../guides/QT_PREVIEW.md). The offline demo
and benchmark now import its queue view. The numbers below describe the
original experiment, before adding production controls.
For the production Qt window, see the [Stage 4 measurements](QT_STAGE_4.md).

The comparison uses the queue on `WorkingBranch` at `cd9df16`, including
incremental counters. The proposed migration plan calls this experiment
[Phase 0](../plans/PYSIDE6_UI_MIGRATION_PLAN.md#5-phases). It is Phase 3
of the broader technical debt review. The current app stays on Tk.

**Decision — continue evaluating a Qt queue, defer the full migration.**
The tree view handles a large queue with much less work and memory on this
Windows machine. The Qt folder build exceeds the size target, Linux import
latency needs investigation, and native desktop and macOS evidence is still
missing. Keep the queue model shared.
The next useful comparison is a Qt pane with cover controls, error details
and retry actions equivalent to Tk, alongside a Tk view that creates widgets
only for visible rows.

## Decision criteria

These are provisional engineering targets chosen for this experiment before
timing the queues. They are open to revision with user feedback.

- Load all three workloads with previews, preserve file order and every
  final link, and keep the GUI responsive. Aim for a first usable queue
  within 250 ms, all 1,000 rows within two seconds and a 95th percentile
  input delay below 50 ms during both import and replay.
- Keep the queue process below 256 MiB peak resident memory and avoid
  exhausting native GUI resources.
- Allow up to 500 ms additional startup time and 50 MiB additional
  on-disk package footprint for a comparable layout.
- Before replacing Tk, verify drops, selection, tray, clipboard, dialogs,
  scaling, keyboard navigation and packaged startup with the embedded
  uploader on Windows, macOS and Linux. Check redistribution terms for the
  exact shipped modules and layout. A fast queue alone cannot justify a
  change of default UI.

## Windows results

Measured 2026-12-20 on Windows 11 Pro build 26300.9457, Ryzen 9 9950X,
93.6 GiB usable RAM, CPython 3.11.9, Tk 8.6, CustomTkinter 6.0.0,
Pillow 13.0.0, PySide6 Essentials and Qt 6.12.1. Local `main` was
`f2f5ca3`; both queues ran against `WorkingBranch` at `cd9df16`. Medians
of three fresh processes per case, using the Windows Qt platform.

| Files / groups | Queue | First usable (ms) | Full load (ms) | Import p95 (ms) | Replay p95 (ms) | Peak MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 25 / 1 | Tk | 1,080 | 1,080 | 1,030 | 35.3 | 76.2 |
| 25 / 1 | Qt | 19 | 19 | 14.8 | 5.9 | 69.9 |
| 250 / 1 | Tk | 1,175 | 12,678 | 1,230 | 60.5 | 175.2 |
| 250 / 1 | Qt | 29 | 29 | 23.8 | 6.0 | 71.6 |
| 1,000 / 1 | Tk | 1,256 | Stopped at 325 | 1,283 | — | 212.9 |
| 1,000 / 1 | Qt | 53 | 53 | 47.7 | 2.6 | 77.0 |
| 1,000 / 20 | Tk | 1,872 | Stopped at 300 | 1,467 | — | 207.3 |
| 1,000 / 20 | Qt | 54 | 54 | 49.3 | 0.6 | 76.8 |

Tk reached 8,496 and 8,264 USER objects respectively, out of 10,000.
All six large Tk trials stopped at the same row counts for their layouts.
Memory and import p95 for these trials cover the loaded portion. We added
250 files as a common workload. Qt finished all trials and preserved every
link. At 1,000 files across 20 groups the individual Qt import p95 values
were 47.2, 49.3 and 49.7 ms, leaving little margin for additional controls.

### Packaged probes

PyInstaller 6.22.3 and Go 1.27.5, with the Windows Qt platform. Sizes use
bytes on disk divided by 1,048,576. Each launch used a new process and
empty profile with OS file caches intact. Startup runs from process launch
through the first hidden window event pump with the upload manager ready.
These are process starts. A cold disk cache was not simulated.

| Layout | Tk MiB | Qt MiB | Extra MiB | Tk median startup | Qt median startup |
| --- | ---: | ---: | ---: | ---: | ---: |
| One file | 27.44 | 55.38 | 27.94 | 1,437 ms | 1,437 ms |
| Folder | 57.46 | 131.68 | 74.22 | 829 ms | 453 ms |

The probes share the existing plugins, Tk dependencies and bundled uploader.
The Tk probe creates the current window with empty credentials and no tray
or scheduler. At this checkpoint the Qt probe created the smaller demo window. Its faster
folder startup cannot predict a feature-complete Qt app. The one-file layout
meets the provisional size and startup targets. Keep the folder result in
mind when evaluating parallel distribution.

All 12 launches used the packaged Go process and the real Pixhost plugin to
send one generated PNG to a loopback server after the timer stopped. The
probe called the upload manager directly, verified Uploaded before Done,
wrote the viewer link with the application writer and checked the saved
text, single request and clean exit. No real account was used.

These are private test artifacts. The Windows Qt folder contains Qt Core,
Gui, Network, Svg and Widgets. Before distributing anything, review the
chosen licensing terms, notices and library replacement options for the
actual modules, plugins and packaging layout.

## Linux compatibility check

One exploratory run used Ubuntu 22.04 x86-64 under WSL2 on the same PC.
This was WSLg with X11 for Tk and the offscreen plugin for Qt, CPython
3.11.18, Tk 9.0 and Qt 6.12.1. The environment and extraction directory were
on a Windows-mounted drive. Packaging ran concurrently for part of this check.
Use these figures as compatibility evidence. The timing conditions differ
from the Windows runs.

| Files / groups | Queue | Full load (ms) | Import p95 (ms) | Replay p95 (ms) | Peak MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| 25 / 1 | Tk | 270 | 260 | 11.8 | 71.6 |
| 25 / 1 | Qt | 77 | 72 | 6.4 | 65.6 |
| 250 / 1 | Tk | 2,803 | 264 | 26.8 | 176.1 |
| 250 / 1 | Qt | 70 | 66 | 0.2 | 66.6 |
| 1,000 / 1 | Tk | 14,971 | 408 | 52.5 | 518.3 |
| 1,000 / 1 | Qt | 89 | 85 | 0.2 | 73.1 |
| 1,000 / 20 | Tk | 10,082 | 296 | 48.4 | 522.7 |
| 1,000 / 20 | Qt | 98 | 94 | 0.2 | 72.8 |

Both implementations finished every case. The Qt import delay exceeded
50 ms. A separate WSLg Wayland run with 20 groups also measured 92 ms
at p95. Investigate first-paint overhead and split large imports into
shorter updates if this persists on a native Linux desktop. The Qt X11
plugin was missing `libxcb-cursor.so.0` in this environment. The optional
Ubuntu job installs `libxcb-cursor0`.

Both frozen layouts launched and passed the loopback upload and saved-link
check. The Linux probes used a cross-compiled Go binary from the same
checkout (`GOOS=linux GOARCH=amd64 CGO_ENABLED=0`). We called the build
helper with that binary, then used `--run-only --repeat 1`. One preliminary
Qt folder launch started while packaging was still copying files and
correctly failed the bundled-uploader check. The finished build passed
both offscreen and with Wayland.

| WSL layout | Tk MiB | Qt MiB | Tk startup | Qt startup |
| --- | ---: | ---: | ---: | ---: |
| One file | 35.67 | 85.45 | 14.60 s | 29.15 s |
| Folder | 86.77 | 219.83 | 2.10 s | 1.81 s |

Qt folder startup with Wayland was 1.91 s. One-file startup includes
extraction on the mounted drive and exceeded the startup budget by a wide
margin. Repeat on a native Linux filesystem before choosing a layout.

## Parity checks

The 14 tests under `benchmarks/ui_compare/tests` passed on Windows and WSL.
They cover batch replay, the delay calculation, real Qt widgets, model
consistency, keyboard selection, internal moves, synthetic file and folder
drops, ordered worker delivery, missing links, Stop, Retry and stale events
after Clear. On the WSL mount use `--capture=sys` to avoid errors truncating
pytest's temporary capture file.

The [PySide6 Essentials 6.12.1 wheel index](https://pypi.org/project/PySide6-Essentials/6.12.1/#files)
lists Python 3.10 stable-ABI
builds for Windows x64 and ARM64, macOS 14+ universal2, manylinux 2.34
x86-64 and manylinux 2.39 ARM64. Confirm the supported OS versions and
minimum Linux runtime before considering a switch. Only the Windows x64
and Linux x86-64 wheels were run in this experiment.

A hidden Windows window was inspected at 150% scaling in dark mode.
The automated checks use substitutes for file dialogs, clipboard and
tray interactions. Still verify actual Explorer, Finder and Linux file
manager drops, native dialogs, clipboard, tray restore and quit, appearance,
keyboard and accessibility on physical desktops. macOS tests and packages
remain unverified. No release or migration is scheduled by this experiment.

## Reproduce the comparison

Run from the repository root with a separate Python 3.11 environment.
The production entry point, dependencies and release build stay unchanged.

```console
python -m pip install -r frontend/requirements.txt -r benchmarks/ui_compare/requirements.txt
python -m benchmarks.ui_compare.qt_demo
python -m pytest -q -W error benchmarks/ui_compare/tests
python -m benchmarks.ui_compare.compare --repeat 3
python -m benchmarks.ui_compare.packages --out PATH_TO_NEW_BUILD_DIRECTORY --build-only
python -m benchmarks.ui_compare.packages --out PATH_TO_NEW_BUILD_DIRECTORY --run-only --repeat 3
```

Close the demo before timing. It reads local previews for up to 1,000 new
images per import. Try dragging a selection between albums, then use
**Simulate upload**, **Stop**, **Retry** and **Clear list**. The demo has no
host, credential or posting integration. **Copy paths** changes the clipboard
only when requested. Closing to the tray is opt-in.

The widget tests default to the offscreen Qt platform. The comparison needs
a display for Tk. On a headless Linux machine use `xvfb-run -a` for the
comparison and the package launches. Go is required to build the packages.
Use a fresh directory for each build and keep both commands pointed to it.
The [optional workflow](../../.github/workflows/ui-comparison.yml) runs
only when dispatched. Its single trial per OS is for compatibility checks.

## What the timings measure

- Fresh child processes alternate Tk-first and Qt-first trials. Each starts
  with a 1,000 × 650 queue pane. The same deterministic 40 × 40 PNG bytes
  and synthetic paths are ready in memory before timing. Reading originals,
  generating previews, opening settings, uploading and saving are excluded.
- Tk uses the application's scrollable frame, group and row widgets,
  25-row import ticks, 10 ms interval, thumbnail handler and progress queues.
  Qt uses a tree model, a painted progress delegate and queued signals.
  Both use the same `UploadBatch` state machine. The prototype has fewer
  controls than the shipping rows. These timings compare the two
  implementations, including those design differences.
- First usable means the first import tick has finished, the first row
  is laid out and a synthetic input probe has been handled. Tk maps its
  window outside the desktop. Qt draws to its backing store and the harness
  checks that a paint event occurred. Full load includes all previews.
- A virtual input is due every 5 ms. A queued probe measures dispatch delay,
  counting missed deadlines until the GUI responds. This estimates event
  loop stalls. It excludes physical input devices and display latency.
  Short imports have few samples, so p95 can approach total import time.
- Replay targets ten files every 10 ms, with two progress values, Uploaded,
  a link and Done for each. The script checks ordered links, group membership
  and successful completion. Tk output callbacks are counted in memory.
  Peak resident memory includes the interpreter, imports and toolkit.
- On Windows the harness checks process USER and GDI object counts after
  each import tick and stops at 80% of the configured quota. This is a
  benchmark precaution. A stopped trial provides a partial measurement only.
