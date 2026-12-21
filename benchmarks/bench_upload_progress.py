# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Measure offline upload progress with the frontend's headless test widgets.

Run `python -m benchmarks.bench_upload_progress` with the frontend test dependencies.
Each run drains a burst of successful results and terminal status events. Timing
excludes setup, real Tk rendering, network requests and writing the final output.
Visits count paths yielded by iterating group.files during event handling.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frontend"))

from tests.test_upload_session import FakeGroup, _row, _ui_app  # noqa: E402

CASES = ((25, 1), (500, 1), (1000, 1), (1000, 20))


class CountedFiles(list):
    visits = 0

    def __iter__(self):
        for path in super().__iter__():
            self.visits += 1
            yield path


class ProgressResult(NamedTuple):
    visits: int
    callbacks: int
    seconds: float


def measure_progress(files: int, groups: int) -> ProgressResult:
    """Process evenly sized groups and verify exactly one output each."""
    if files <= 0 or groups <= 0 or files % groups:
        raise ValueError("Use a positive file count divisible by the number of groups.")
    app = _ui_app()
    app.upload_total = files
    callbacks = []
    failures = []
    app.generate_group_output = callbacks.append
    app.generate_failed_group_output = lambda group, failed: failures.append(group)
    per_group = files // groups
    for index in range(groups):
        group = FakeGroup(f"Batch {index}")
        paths = [f"{index}-{n}.jpg" for n in range(per_group)]
        group.files = CountedFiles(paths)
        app.groups.append(group)
        for path in paths:
            app.file_widgets[path] = _row(group, "queued")
            app.result_queue.put_nowait((path, f"https://example.invalid/{path}", ""))
            app.progress_queue.put_nowait(("status", path, "Done"))

    start = perf_counter()
    app._process_result_queue()
    while not app.progress_queue.empty():
        app._process_progress_queue()
    elapsed = perf_counter() - start

    if (
        failures
        or app.upload_count != files
        or len(callbacks) != groups
        or Counter(callbacks) != Counter(app.groups)
    ):
        raise AssertionError(
            f"Expected {files} completions and one output per group, "
            f"got {app.upload_count} completions, {len(callbacks)} outputs "
            f"and {len(failures)} failure reports."
        )
    return ProgressResult(sum(group.files.visits for group in app.groups), len(callbacks), elapsed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=3, help="Runs per case (default 3)")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    print(f"Offline upload progress, median of {args.repeat} run(s)")
    print("Files | Groups | Group file visits | Output callbacks | Processing (ms)")
    for files, groups in CASES:
        runs = [measure_progress(files, groups) for _ in range(args.repeat)]
        if len({run.visits for run in runs}) != 1:
            raise AssertionError(f"Inconsistent visit counts for {files} files, {groups} groups")
        elapsed_ms = median(run.seconds for run in runs) * 1000
        print(
            f"{files:5} | {groups:6} | {runs[0].visits:17,} | "
            f"{runs[0].callbacks:16} | {elapsed_ms:15.3f}"
        )


if __name__ == "__main__":
    main()
