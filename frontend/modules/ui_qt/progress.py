# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Per-dispatch counts and estimates, independent of earlier queue results."""

import os
import time
from dataclasses import dataclass, field

from modules.sidecar import PROCESS_RESTARTED_MSG
from modules.upload_queue import UploadItem, normalize_progress_value


def duration(seconds):
    seconds = max(0, round(seconds))
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02}m"
    if minutes:
        return f"{minutes}m {seconds:02}s"
    return f"{seconds}s"


@dataclass
class RunProgress:
    host: str
    total: int
    started: float = field(default_factory=time.monotonic)
    finished: dict[str, UploadItem] = field(default_factory=dict)
    partial: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    elapsed: float | None = None
    copied: bool | None = None

    def observe(self, rows, owners):
        for kind, path, value in rows:
            item = owners[path].batch[path]
            if item.finished:
                self.finished[path] = item
                self.partial.pop(path, None)
            elif kind == "prog" and (fraction := normalize_progress_value(value)) is not None:
                self.partial[path] = fraction

    @property
    def fraction(self):
        # A host can finish receiving bytes before it has returned usable links.
        work = len(self.finished) + sum(self.partial.values())
        if len(self.finished) == self.total:
            return 1.0
        return min(0.99, work / self.total)

    def estimate(self):
        if not self.finished or len(self.finished) >= self.total:
            return ""
        elapsed = time.monotonic() - self.started
        if elapsed < 1:
            return ""
        remaining = (self.total - len(self.finished)) * elapsed / len(self.finished)
        return f"About {duration(max(1, remaining))} left"

    def summary(self, files, unsaved):
        failed = [p for p, item in self.finished.items() if item.state == "failed"]
        cancelled = sum(item.state == "cancelled" for item in self.finished.values())
        successes = len(self.finished) - len(failed) - cancelled
        lines = [
            f"{self.host}  ·  {successes:,} uploaded  ·  {len(failed):,} failed  ·  "
            f"{cancelled:,} cancelled  ·  {duration(self.elapsed or 0)}",
            f"{len(files)} output or report file(s)  ·  {len(self.links)} links file(s)"
            + ("  ·  Copied to clipboard" if self.copied else ""),
        ]
        if self.copied is False:
            lines.append("Could not copy to the clipboard. Try Copy output again.")
        lines.extend(self.notes)
        for save in unsaved:
            if save.run_files is files:
                lines.append(
                    f"Incomplete {save.part} for {save.group.title}. Use Save output again."
                )
        if any(PROCESS_RESTARTED_MSG in self.finished[p].error for p in failed):
            lines.append("The upload engine restarted. Retry failed images to resume.")
        lines.extend(f"{os.path.basename(p)} · {self.finished[p].error}" for p in failed)
        lines.extend(files)
        lines.extend(self.links)
        return "\n".join(lines)
