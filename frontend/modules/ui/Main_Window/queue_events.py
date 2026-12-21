# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Bind upload queue events to rows on the Tk thread."""

import os
import queue
from typing import Any, Dict

from loguru import logger

from modules import config
from modules.upload_queue import GENERIC_FAILURE, IN_FLIGHT, UploadBatch, UploadItem, terminal_state


class QueueEventsMixin:
    _terminal_state_for_status = staticmethod(terminal_state)

    def _queue_batch(self, group) -> UploadBatch:
        """Bind the model once. Existing groups may already have rows and links."""
        batch = vars(group).get("upload_batch")
        if batch is None:
            batch = group.upload_batch = UploadBatch()
            links = {path: (url, thumb) for path, url, thumb in self.results if url}
            for path in group.files:
                row = self.file_widgets.get(path, {})
                batch.add(path, self._item_from_row(row, links.get(path)))
        return batch

    @staticmethod
    def _item_from_row(row, result=None) -> UploadItem:
        link = row.get("upload_result") or result
        if isinstance(link, (list, tuple)) and len(link) >= 2 and str(link[0] or "").strip():
            result = (str(link[0]).strip(), str(link[1] or "").strip())
        return UploadItem(row.get("state", "pending"), row.get("error", ""), result)

    def _batch_for_row(self, path, row) -> UploadBatch:
        group = row.get("group")
        batch = self._queue_batch(group) if group is not None else UploadBatch()
        if path not in batch:
            batch.add(path, self._item_from_row(row))
        return batch

    def _process_result_queue(self):
        """Store links as they arrive. A link alone does not finish a file."""
        while True:
            try:
                fp, viewer, thumb = self.result_queue.get_nowait()
            except queue.Empty:
                break
            row = self.file_widgets.get(fp)
            if row is None:
                continue
            batch = self._batch_for_row(fp, row)
            previous = batch[fp]
            item = batch.record_result(fp, viewer, thumb)
            if item is previous:
                continue
            if item.result:
                row["upload_result"] = item.result
            else:
                row.pop("upload_result", None)
            if item.finished and batch.progress.ready:
                self._schedule_group_progress(fp, row)

    def _process_progress_queue(self):
        """Apply every event, then refresh each affected group once per tick."""
        self._dirty_groups = {}
        try:
            for _ in range(config.PROGRESS_UPDATE_BATCH_SIZE):
                try:
                    item = self.progress_queue.get_nowait()
                except queue.Empty:
                    break
                if len(item) > 3 and item[3] != self._upload_generation:
                    # Stop may have blocked on a full queue until after Clear.
                    continue
                self._apply_progress_event(*item[:3])
        finally:
            dirty, self._dirty_groups = self._dirty_groups, None
            for path in dirty.values():
                self._update_group_progress(path)
            if dirty and self.upload_total:
                self.overall_progress.set(self.upload_count / self.upload_total)

    def _apply_progress_event(self, kind, target, value):
        if kind == "activity":
            self.add_activity(*value)
            return
        if kind == "group_prepared":
            # Worker snapshots only carry the identity of the original group.
            group = next((g for g in self.groups if id(g) == target), None)
            if group is not None:
                value.apply_to(group)
            return
        if kind == "register_pix_gal":
            if self._register_pixhost_gallery_for_finalization(value):
                gallery_hash = str(value.get("gallery_hash") or "")
                self.add_activity(f"Pixhost gallery {gallery_hash} registered for finalization.")
            return

        row = self.file_widgets.get(target)
        if row is None:
            return
        if kind == "gallery_url":
            self._apply_result_gallery_url(target, value)
        elif kind == "status":
            status = str(value or "")
            if terminal_state(status):
                # Each file's link is enqueued before its terminal event,
                # sometimes immediately after this tick's first result drain.
                if not self.result_queue.empty():
                    self._process_result_queue()
                self._apply_terminal_status(target, row, status)
            elif row.get("state") in IN_FLIGHT:
                row["status"].configure(text=self._friendly_row_status(status))
        elif kind == "prog":
            progress = self._normalize_progress_value(value)
            if progress is not None:
                row["prog"].set(progress)

    def _schedule_group_progress(self, path, row):
        # Multiple files can finish within one UI tick. Draw the final
        # counts once, while still processing every terminal transition.
        if self._dirty_groups is None:
            self._update_group_progress(path)
        else:
            self._dirty_groups[id(row.get("group"))] = path

    def _apply_terminal_status(self, fp: str, row: Dict[str, Any], status_text: str) -> bool:
        if terminal_state(status_text) is None:
            return False
        batch = self._batch_for_row(fp, row)
        previous = batch[fp]
        item = batch.finish(fp, status_text)
        if item is previous:
            return True

        name = os.path.basename(fp)
        if previous.finished:
            # A generic Failed event can be followed by a detailed error.
            self._set_row_error(row, item.error)
            if previous.error == GENERIC_FAILURE:
                self.add_activity(f"Failed {name}: {item.error}.", "error")
            return True

        self.upload_count += 1
        row["state"] = item.state
        row["prog"].set(1.0)
        if row.get("remove"):
            row["remove"].configure(state="normal")

        if item.state == "success":
            row["status"].configure(text="Uploaded")
            self._set_row_progress_color(row, "#34C759")
            self._set_row_error(row, "")
            self._set_row_retry_visible(row, False)
            self.add_activity(f"Uploaded {name}.", "success")
        elif item.state == "cancelled":
            row["status"].configure(text="Cancelled")
            self._set_row_progress_color(row, "#8E8E93")
            self._set_row_error(row, item.error)
            self._set_row_retry_visible(row, True)
            self.add_activity(f"Cancelled {name}.", "warning")
        else:
            reason = item.error
            row["status"].configure(text="Failed")
            self._set_row_progress_color(row, "#FF3B30")
            self._set_row_error(row, reason)
            self._set_row_retry_visible(row, True)
            self.add_activity(f"Failed {name}: {reason}.", "error")

        self._schedule_group_progress(fp, row)
        if self._dirty_groups is None and self.upload_total:
            self.overall_progress.set(self.upload_count / self.upload_total)
        return True

    def _update_group_progress(self, fp):
        row = self.file_widgets.get(fp)
        if not row or row.get("group") is None:
            return
        try:
            group = row["group"]
            if not group.winfo_exists():
                return
            progress = self._queue_batch(group).progress
            done, total = progress.finished, progress.total
            failed = progress.unsuccessful
            if not total:
                return
            group.prog.set(done / total)
            group.lbl_counts.configure(text=f"({done}/{total})")
            if progress.ready and not group.is_completed:
                if failed:
                    group.mark_complete()
                    group.completed_with_failures = True
                    self.log(
                        f"Warning: Output skipped for '{group.title}' because "
                        f"{failed} upload(s) failed."
                    )
                    self.add_activity(
                        f"Skipped output for {group.title}: {failed} upload(s) failed.",
                        "warning",
                    )
                    self.generate_failed_group_output(group, failed)
                else:
                    group.mark_complete()
                    group.completed_with_failures = False
                    self.generate_group_output(group)
        except Exception as e:
            logger.error(f"Group Update Error: {e}", exc_info=True)
