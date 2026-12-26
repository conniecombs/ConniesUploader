# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Queue transitions and counters are usable without a GUI or sidecar."""

import pytest

from modules.upload_queue import BatchProgress, UploadBatch, UploadItem


def test_snapshot_order_and_imported_rows_survive_a_partial_reorder():
    batch = UploadBatch()
    for path in ("one", "two", "three", "one"):
        batch.add(path)
    first = batch.pending()
    batch.reorder(["two", "one"])
    assert first == ["one", "two", "three"]
    assert batch.pending() == ["two", "one", "three"]
    assert batch.pending_count == 3
    batch.remove("one")
    batch.add("one")
    assert batch.pending() == ["two", "three", "one"]


def test_failure_detail_and_retry_change_counts_once():
    batch = UploadBatch()
    batch.add("old", UploadItem("success", result=("view1", "thumb")))
    batch.add("new")
    batch.queue("new")
    batch.finish("new", "Failed")
    batch.finish("new", "error: login refused")
    batch.finish("new", "Failed")
    assert batch["new"].error == "login refused"
    assert batch.progress == BatchProgress(2, 2, 1, 1)
    assert batch.progress.ready
    batch.reset("new")
    assert batch.pending() == ["new"]
    assert batch.progress == BatchProgress(2, 1, 0, 1)
    batch.queue("new")
    batch.record_result("new", " view2 ", " ")
    assert not batch.progress.ready
    batch.finish("new", "Done")
    batch.finish("new", "Done")
    assert batch.progress == BatchProgress(2, 2, 0, 2)
    assert batch.progress.ready
    assert batch.results() == {"old": ("view1", "thumb"), "new": ("view2", "")}
    assert batch.pending_count == 0


@pytest.mark.parametrize("status", ["Cancelled", "error: rejected", "Done"])
def test_remove_clears_counters_and_late_events_cannot_complete_readded_path(status):
    batch = UploadBatch()
    batch.add("file")
    batch.queue("file")
    batch.record_result("file", "old", "thumb")
    batch.finish("file", status)
    batch.remove("file")
    assert batch.progress == BatchProgress(0, 0, 0, 0)
    assert not batch.progress.ready
    batch.add("file")
    batch.record_result("file", "late", "")
    batch.finish("file", status)
    assert batch["file"] == UploadItem()
    assert batch.pending_count == 1
    assert not batch.progress.ready


def test_duplicate_result_and_empty_result_do_not_inflate_link_count():
    batch = UploadBatch()
    batch.add("file")
    batch.queue("file")
    for _ in range(2):
        batch.record_result("file", "url", "")
    assert batch.progress.linked == 1
    batch.record_result("file", "  ", "thumb")
    item = batch.finish("file", "Done")
    assert item.state == "failed" and item.error == "Host returned no link"
    assert batch.progress == BatchProgress(1, 1, 1, 0)
    batch.reset("file")
    assert batch["file"].result is None


def test_completed_rows_need_all_links_before_output():
    batch = UploadBatch()
    batch.add("file", UploadItem("success"))
    assert not batch.progress.ready
    batch.record_result("file", "http://v/1", "")
    assert batch.progress.ready
    batch.record_result("file", "", "")
    assert batch.progress.ready
    with pytest.raises(ValueError):
        batch.queue("file")


def test_counts_match_full_recount_through_mixed_batch_lifecycle():
    batch = UploadBatch()
    paths = [str(i) for i in range(100)]

    def verify():
        items = [batch[path] for path in paths if path in batch]
        assert batch.progress == BatchProgress(
            len(items),
            sum(item.finished for item in items),
            sum(item.unsuccessful for item in items),
            sum(bool(item.result) for item in items),
        )
        assert batch.pending_count == len(batch.pending())

    for index, path in enumerate(paths):
        batch.add(path)
        batch.queue(path)
        if index % 3 == 0:
            batch.record_result(path, path, "")
        batch.finish(path, ("Done", "Failed", "Cancelled")[index % 3])
        verify()
    for index, path in enumerate(paths):
        if index % 2:
            batch.remove(path)
        elif batch[path].unsuccessful:
            batch.reset(path)
            batch.queue(path)
            batch.record_result(path, path, "")
            batch.finish(path, "Done")
        verify()
    assert batch.progress == BatchProgress(50, 50, 0, 50)
