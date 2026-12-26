# SPDX-License-Identifier: MIT
"""File work retained across save retries, independent of UI and upload jobs."""

import os
from dataclasses import dataclass
from typing import Any, List


@dataclass(eq=False)
class OutputSave:
    """Keep the rendered content and unfinished writes, never a posting request."""

    group: Any
    run_files: List[str]
    directory: str
    history_directory: str
    stem: str
    text: str
    links: str = ""
    report: bool = False
    path: str = ""
    part: str = ""

    def write_remaining(self, writer, on_saved):
        """Advance only after each successful write. Never repeat the main output callback."""
        tail = "_FAILED.txt" if self.report else ".txt"
        if not self.path:
            self.part = "batch report" if self.report else "output"
            self.path = writer(self.directory, self.stem, tail, self.text)
            self.stem = os.path.basename(self.path)[: -len(tail)]
            on_saved(self)
        if self.history_directory:
            self.part = "history"
            writer(self.history_directory, self.stem, tail, self.text)
            self.history_directory = ""
        if self.links:
            self.part = "links"
            path = writer(self.directory, self.stem, "_links.txt", self.links)
            self.links = ""
            return path
        return None


def failure_report(batch_name, svc, now, failed_count, group_files, batch):
    lines = [
        f"Batch: {batch_name}",
        "Status: FAILED",
        f"Service: {svc or 'Unknown'}",
        f"Generated: {now.strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    if failed_count is not None:
        lines.append(f"Failed uploads: {failed_count}")
    lines.extend(["", "Files:"])

    for fp in group_files:
        item = batch[fp]
        state, error = item.state, item.error
        name = os.path.basename(fp)
        if state == "success":
            lines.append(f"- {name}: Uploaded")
            viewer_url, thumb_url = item.result or ("", "")
            if viewer_url:
                lines.append(f"  URL: {viewer_url}")
            if thumb_url:
                lines.append(f"  Thumb: {thumb_url}")
        elif state == "failed":
            lines.append(f"- {name}: FAILED")
            lines.append(f"  Reason: {error or 'Upload failed without more detail.'}")
        elif state == "cancelled":
            lines.append(f"- {name}: CANCELLED")
        else:
            lines.append(f"- {name}: {state.title() or 'Pending'}")
        lines.append(f"  Path: {fp}")

    return "\n".join(lines) + "\n"
