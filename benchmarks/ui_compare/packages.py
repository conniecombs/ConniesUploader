# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Compare local PyInstaller probes. This never builds a release artifact."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import median

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SUFFIX = ".exe" if os.name == "nt" else ""


def build(out, name, ui, layout, sidecar):
    """Use the shipping app's data, plugin discovery and binary layout in both builds."""
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--clean",
        "--noupx",
        "--noconsole",
        "--log-level",
        "WARN",
        "--name",
        name,
        f"--{layout}",
        "--specpath",
        out,
        "--distpath",
        out / "dist",
        "--workpath",
        out / "build",
        "--paths",
        ROOT,
        "--paths",
        ROOT / "frontend",
        "--additional-hooks-dir",
        ROOT / "packaging/pyinstaller_hooks",
        "--add-binary",
        f"{sidecar}{os.pathsep}.",
        "--add-data",
        f"{ROOT / 'packaging/logo.ico'}{os.pathsep}.",
        "--collect-all",
        "tkinterdnd2",
        "--collect-all",
        "customtkinter",
        "--collect-submodules",
        "modules.plugins",
    ]
    if os.name == "nt":
        args.extend(["--icon", ROOT / "packaging/logo.ico"])
    if ui == "tk":
        for module in ("modules.ui_qt", "PySide6", "shiboken6"):
            args.extend(["--exclude-module", module])
    # Like the release script, run in frontend so collect_submodules can see
    # modules.plugins before PyInstaller applies the analysis search paths.
    subprocess.run(
        args + [Path(__file__).with_name("package_probe.py")], cwd=ROOT / "frontend", check=True
    )


def launch(binary, ui, out):
    # Use the same local Pixhost endpoint fixture as the source integration suite.
    from tests.test_python_upload_path_e2e import FakePixhost

    host = FakePixhost()
    # End the fake host's connection after its only answer. Keeping it alive
    # until the sidecar exits can log a spurious Windows connection reset.
    host.server.RequestHandlerClass.protocol_version = "HTTP/1.0"
    try:
        with tempfile.TemporaryDirectory(dir=out) as directory:
            profile = Path(directory)
            Image.new("RGB", (32, 32), "navy").save(profile / "sample.png")
            env = os.environ.copy()
            for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TMPDIR", "TEMP", "TMP"):
                env[key] = directory
            env.update(
                PROBE_PORT=str(host.server.server_port),
                PROBE_UI=ui,
                CONNIESUPLOADER_CRASH_LOG_FILE=str(profile / "crash.log"),
                PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
            )
            env.pop("PYTHONPATH", None)
            start = time.monotonic_ns()
            run = subprocess.run([binary], cwd=profile, env=env, timeout=60)
            if run.returncode:
                error = profile / "error.txt"
                if error.exists():
                    raise RuntimeError(error.read_text(encoding="utf-8"))
                run.check_returncode()
            elapsed = (int((profile / "ready").read_text(encoding="ascii")) - start) / 1e6
            saved = (profile / "viewer.txt").read_text(encoding="utf-8")
            if saved != "https://pixhost.example/show/1/sample.png" or len(host.uploads) != 1:
                raise RuntimeError(f"Unexpected upload result: {saved}, {host.uploads}")
            return round(elapsed, 2)
    finally:
        host.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Dedicated build directory")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--layout", choices=("onefile", "onedir"))
    parser.add_argument("--ui", choices=("tk", "qt"))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--build-only", action="store_true")
    modes.add_argument("--run-only", action="store_true")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["CONNIESUPLOADER_CRASH_LOG_FILE"] = str(out / "runner.log")
    sidecar = out / ("uploader" + SUFFIX)
    if not args.run_only:
        subprocess.run(
            ["go", "build", "-trimpath", "-ldflags=-s -w", "-o", sidecar, "."],
            cwd=ROOT / "backend",
            check=True,
        )
    for layout in [args.layout] if args.layout else ("onefile", "onedir"):
        for ui in [args.ui] if args.ui else ("tk", "qt"):
            name = f"Probe-{ui}-{layout}"
            if not args.run_only:
                build(out, name, ui, layout, sidecar)
            if args.build_only:
                continue
            root = out / "dist"
            if layout == "onedir":
                root /= name
            binary = root / (name + SUFFIX)
            paths = root.rglob("*") if layout == "onedir" else [binary]
            size = sum(p.stat().st_size for p in paths if p.is_file() and not p.is_symlink())
            runs = [launch(binary, ui, out) for _ in range(args.repeat)]
            data = {"name": name, "bytes": size, "ready_ms": runs, "median_ms": median(runs)}
            (out / f"{name}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
            print(json.dumps(data), flush=True)


if __name__ == "__main__":
    main()
