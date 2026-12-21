# SPDX-License-Identifier: MIT
"""Compare real queue widgets in fresh processes, without network or accounts."""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path
from time import perf_counter, sleep

from PIL import Image

CASES = ("25x1", "250x1", "1000x1", "1000x20")
PROBE_INTERVAL = 0.005


def workload(count, group_count):
    if count < 1 or group_count < 1 or count % group_count:
        raise ValueError("Use a positive file count divisible by the number of groups")
    groups, previews = {}, {}
    for i in range(count):
        title = f"Album {i // (count // group_count) + 1}"
        path = f"{title}/image-{i:04}.png"
        groups.setdefault(title, []).append(path)
        with BytesIO() as buf:
            Image.new("RGB", (40, 40), (i % 256, (i * 97) % 256, i // 256)).save(buf, "PNG")
            previews[path] = buf.getvalue()
    return groups, previews


def link(path):
    return (f"https://example.invalid/{path}", "")


def events(paths):
    # Four progress-queue entries per file, below Tk's 50 per-tick budget.
    for offset in range(0, len(paths), 10):
        chunk = paths[offset : offset + 10]
        burst = [("prog", path, tick) for tick in (0.25, 0.75) for path in chunk]
        for path in chunk:
            burst.extend(
                [
                    ("status", path, "Uploaded"),
                    ("result", path, link(path)),
                    ("status", path, "Done"),
                ]
            )
        yield burst


def peak_mib():
    if sys.platform == "win32":
        import psutil

        size = psutil.Process().memory_info().peak_wset
    else:
        import resource

        size = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform != "darwin":
            size *= 1024
    return round(size / (1024**2), 2)


class Probes:
    """Measure dispatch delay for virtual inputs due every 5 ms.

    During a stall, all missed deadlines accrue delay until the next probe
    event is handled. Sampling only on responsive frames would hide stalls.
    """

    def __init__(self, ui):
        self.ui = ui
        self.delays = []
        self.start = self.due = perf_counter()

    def receive(self):
        now = perf_counter()
        while self.due <= now:
            self.delays.append(now - self.due)
            self.due += PROBE_INTERVAL

    def flush(self):
        self.ui.pump()
        if self.due <= perf_counter():
            previous = self.due
            self.ui.send_probe(self.receive)
            self.ui.pump()
            if self.due == previous:
                raise AssertionError("Input probe did not reach the queue")
        return round(1000 * (perf_counter() - self.start), 2)

    def wait(self, until):
        while (now := perf_counter()) < until:
            sleep(max(0, min(self.due, until) - now))
            self.flush()

    def p95(self):
        return round(1000 * sorted(self.delays)[math.ceil(len(self.delays) * 0.95) - 1], 2)


def measure(toolkit, count, group_count):
    groups, previews = workload(count, group_count)
    if toolkit == "tk":
        from .tk_bench import TkBench, gui_limits

        ui = TkBench()
    else:
        from .qt_bench import QtBench

        ui = QtBench()
    result = {"toolkit": toolkit, "files": count, "groups": group_count}
    try:
        probes = Probes(ui)
        ui.begin_import(groups, previews)
        while True:
            complete = ui.import_tick()
            elapsed = probes.flush()
            if "first_ms" not in result and not ui.first_visible():
                raise AssertionError("The first row was not laid out")
            result.setdefault("first_ms", elapsed)
            result["loaded"] = ui.loaded()
            if toolkit == "tk":
                for kind, (used, quota) in gui_limits().items():
                    result[kind] = used
                    if used >= 0.8 * quota:
                        result["stop"] = f"{used}/{quota} {kind} objects, 80% guard"
                        break
            if complete or "stop" in result:
                break
            # Same pause between import ticks as UploaderApp.update_ui_loop.
            probes.wait(perf_counter() + 0.010)
        result.update(import_ms=elapsed, import_p95_ms=probes.p95(), peak_mib=peak_mib())
        if "stop" in result:
            return result
        if ui.loaded() != count:
            raise AssertionError(f"Only loaded {ui.loaded()} of {count}")
        replay = list(events(list(previews)))
        probes = Probes(ui)
        ui.start()
        for i, burst in enumerate(replay):
            probes.wait(probes.start + i * 0.010)
            ui.replay(burst)
            elapsed = probes.flush()
        result.update(replay_ms=elapsed, replay_p95_ms=probes.p95(), peak_mib=peak_mib())
        for batch, paths in zip(ui.batches(), groups.values(), strict=True):
            if not batch.progress.ready or batch.progress.unsuccessful:
                raise AssertionError(f"Unexpected completion: {batch.progress}")
            if list(batch.results().items()) != [(p, link(p)) for p in paths]:
                raise AssertionError("Link, group or ordering mismatch")
        return result
    finally:
        ui.close()


def run_one(toolkit, case):
    with tempfile.TemporaryDirectory() as directory:
        env = os.environ.copy()
        env.update(dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"), directory))
        env["CONNIESUPLOADER_CRASH_LOG_FILE"] = str(Path(directory) / "crash.log")
        cmd = [
            sys.executable,
            "-B",
            "-m",
            "benchmarks.ui_compare.compare",
            "--worker",
            toolkit,
            case,
        ]
        output = subprocess.check_output(cmd, env=env, timeout=300, text=True)
        return json.loads(output.strip().splitlines()[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        toolkit, case = args.worker
        print(json.dumps(measure(toolkit, *map(int, case.split("x")))))
        return
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    for case in args.case or CASES:
        for trial in range(args.repeat):
            for toolkit in (("tk", "qt") if trial % 2 == 0 else ("qt", "tk")):
                print(json.dumps(run_one(toolkit, case)), flush=True)


if __name__ == "__main__":
    main()
