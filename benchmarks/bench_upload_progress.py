# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Measure completion of local UploadBatch objects without GUI or transport overhead."""

import argparse
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frontend"))

from modules.upload_queue import UploadBatch  # noqa: E402

CASES = ((25, 1), (500, 1), (1000, 1), (1000, 20))


def measure_progress(files: int, groups: int) -> float:
    """Return seconds for one burst, checking all results after timing."""
    if files <= 0 or groups <= 0 or files % groups:
        raise ValueError("Use a positive file count divisible by the number of groups.")
    batches = [UploadBatch() for _ in range(groups)]
    events = []
    for i in range(files):
        batch = batches[i % groups]
        path = f"{i}.jpg"
        batch.add(path)
        batch.queue(path)
        events.append((batch, path, f"https://example.invalid/{path}"))
    start = perf_counter()
    for batch, path, viewer in events:
        batch.record_result(path, viewer, "")
        batch.finish(path, "Done")
    elapsed = perf_counter() - start
    for batch in batches:
        if not batch.progress.ready or len(batch.results()) != files // groups:
            raise AssertionError("Incomplete upload batch")
    return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=3, help="Runs per case (default 3)")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    print(f"Offline upload progress, median of {args.repeat} run(s)")
    print("Files | Groups | Processing (ms)")
    for files, groups in CASES:
        elapsed = median(measure_progress(files, groups) for _ in range(args.repeat))
        print(f"{files:5} | {groups:6} | {elapsed * 1000:15.3f}")


if __name__ == "__main__":
    main()
