# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Ordered, single-owner upload batches. No widgets, threads or network calls."""

from dataclasses import dataclass, replace
from math import isfinite
from typing import Iterable

IN_FLIGHT = frozenset({"queued", "uploading"})
TERMINAL = frozenset({"success", "failed", "cancelled"})
GENERIC_FAILURE = "Upload failed without more detail."
NO_LINK = "Host returned no link"


def normalize_progress_value(value: object) -> float | None:
    """Return a fraction for sidecar percentage, byte or legacy numeric progress."""
    try:
        if isinstance(value, dict) and value.get("percentage") is not None:
            # This field always uses 0..100, even during the first percent.
            progress = float(value["percentage"]) / 100
        elif isinstance(value, dict) and value.get("progress") is None:
            total = float(value.get("total_bytes"))
            if not isfinite(total) or total <= 0:
                return None
            progress = float(value.get("bytes_transferred")) / total
        else:
            progress = float(value["progress"] if isinstance(value, dict) else value)
            if progress > 1:
                progress /= 100
    except (TypeError, ValueError, OverflowError):
        return None
    return max(0.0, min(1.0, progress)) if isfinite(progress) else None


def terminal_state(status: str) -> str | None:
    if status == "Done":
        return "success"
    if status == "Cancelled":
        return "cancelled"
    if status == "Failed" or status.lower().startswith("error"):
        return "failed"
    return None


def failure_reason(status: str) -> str:
    if status.lower().startswith("error:"):
        status = status.split(":", 1)[1].strip()
    return status if status and status != "Failed" else GENERIC_FAILURE


@dataclass(frozen=True, slots=True)
class UploadItem:
    state: str = "pending"
    error: str = ""
    result: tuple[str, str] | None = None

    @property
    def finished(self) -> bool:
        return self.state in TERMINAL

    @property
    def unsuccessful(self) -> bool:
        return self.state in ("failed", "cancelled")


@dataclass(frozen=True, slots=True)
class BatchProgress:
    total: int
    finished: int
    unsuccessful: int
    linked: int

    @property
    def ready(self) -> bool:
        """A failed batch gets a report. Normal output requires every link."""
        return (
            self.total > 0
            and self.finished == self.total
            and (self.unsuccessful > 0 or self.linked == self.total)
        )


class UploadBatch:
    """The queue for one group. Only the owning thread applies incoming events.

    File order is insertion order until the user reorders a batch. All changes
    replace an immutable item, updating the counts by its contribution alone.
    """

    def __init__(self) -> None:
        self._items: dict[str, UploadItem] = {}
        self._pending = 0
        self._finished = self._unsuccessful = self._linked = 0

    def __contains__(self, path: str) -> bool:
        return path in self._items

    def __getitem__(self, path: str) -> UploadItem:
        return self._items[path]

    @property
    def progress(self) -> BatchProgress:
        return BatchProgress(len(self._items), self._finished, self._unsuccessful, self._linked)

    def _count(self, item: UploadItem, delta: int) -> None:
        if item.state == "pending":
            self._pending += delta
        if item.finished:
            self._finished += delta
        if item.unsuccessful:
            self._unsuccessful += delta
        if item.result:
            self._linked += delta

    def _replace(self, path: str, item: UploadItem) -> UploadItem:
        self._count(self._items[path], -1)
        self._items[path] = item
        self._count(item, 1)
        return item

    def add(self, path: str, item: UploadItem = UploadItem()) -> None:
        if path not in self._items:
            self._items[path] = item
            self._count(item, 1)

    def remove(self, path: str) -> None:
        item = self._items.pop(path, None)
        if item is not None:
            self._count(item, -1)

    def reorder(self, paths: Iterable[str]) -> None:
        """Put visible rows in display order, retaining any still being imported."""
        ordered = {path: self._items[path] for path in paths}
        ordered.update(self._items)
        self._items = ordered

    @property
    def pending_count(self) -> int:
        return self._pending

    def pending(self) -> list[str]:
        return [path for path, item in self._items.items() if item.state == "pending"]

    def results(self) -> dict[str, tuple[str, str]]:
        return {p: item.result for p, item in self._items.items() if item.result}

    def queue(self, path: str) -> None:
        if self._items[path].state != "pending":
            raise ValueError("Only pending files can be queued")
        self._replace(path, UploadItem("queued"))

    def reset(self, path: str) -> None:
        """Retry an unsuccessful file or roll back an interrupted Start."""
        item = self._items[path]
        if item.unsuccessful or item.state in IN_FLIGHT:
            self._replace(path, UploadItem())

    def rollback(self, path: str, previous: UploadItem) -> None:
        """Restore the pre-dispatch state without undoing a terminal event."""
        if self._items[path].state in IN_FLIGHT and (
            previous.state == "pending" or previous.unsuccessful
        ):
            self._replace(path, previous)

    def record_result(self, path: str, viewer: str, thumb: str) -> UploadItem:
        item = self._items[path]
        # A late reply must not clear a previously accepted link, or populate
        # a pending row which happens to reuse a cleared file's path.
        if item.state not in IN_FLIGHT and not (item.state == "success" and not item.result):
            return item
        viewer = str(viewer or "").strip()
        result = (viewer, str(thumb or "").strip()) if viewer else None
        if item.result == result:
            return item
        return self._replace(path, replace(item, result=result))

    def finish(self, path: str, status: str) -> UploadItem:
        """Consume one terminal event, accepting a later detailed failure reason."""
        item = self._items[path]
        state = terminal_state(status)
        if state is None:
            return item
        if item.state == state == "failed":
            reason = failure_reason(status)
            if reason != GENERIC_FAILURE and reason != item.error:
                return self._replace(path, replace(item, error=reason))
        if item.state not in IN_FLIGHT:
            return item
        error = ""
        if state == "success" and not item.result:
            state, error = "failed", NO_LINK
        elif state == "failed":
            error = failure_reason(status)
        elif state == "cancelled":
            error = "Upload cancelled."
        return self._replace(path, replace(item, state=state, error=error))
