# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""The UI renders queue changes at most once per group per event drain."""

from unittest.mock import Mock

import pytest

from modules import config
from modules.upload_plan import GalleryUpdate
from tests.test_upload_session import FakeGroup, _row, _ui_app


class CountedPaths(list):
    visits = 0

    def __iter__(self):
        for path in super().__iter__():
            self.visits += 1
            yield path


@pytest.mark.parametrize("size,group_count", [(500, 1), (1000, 1), (1000, 20)])
def test_progress_visits_are_linear_and_outputs_fire_once(size, group_count):
    app = _ui_app()
    app.upload_total = size
    completed = []
    app.generate_group_output = completed.append
    for index in range(group_count):
        group = FakeGroup(str(index))
        paths = [f"{index}-{i}.jpg" for i in range(size // group_count)]
        group.files = CountedPaths(paths)
        group.prog.set = Mock()
        app.groups.append(group)
        for path in paths:
            app.file_widgets[path] = _row(group, "queued")
            app.result_queue.put_nowait((path, "https://host/" + path, ""))
            app.progress_queue.put_nowait(("status", path, "Done"))

    app._process_result_queue()
    assert not completed
    while not app.progress_queue.empty():
        app._process_progress_queue()

    assert completed == app.groups
    assert app.upload_count == size
    assert sum(group.files.visits for group in app.groups) <= 2 * size
    limit = config.PROGRESS_UPDATE_BATCH_SIZE
    assert sum(group.prog.set.call_count for group in app.groups) <= size // limit + group_count
    for group in app.groups:
        group.prog.set.assert_called_with(1.0)


def test_gallery_updates_are_scoped_and_applied_before_output():
    app = _ui_app()
    group = FakeGroup("G", ["a"])
    app.groups = [group]
    app.upload_total = 1
    app.file_widgets["a"] = _row(group, "queued")
    app._upload_generation = 3
    received = []
    app.generate_group_output = lambda g: received.append(g.gallery_id)
    for key, generation, value in [
        (id(group), 3, "current"),
        (id(group), 2, "stale"),
        (id(group) + 1, 3, "other"),
    ]:
        update = GalleryUpdate({"gallery_id": value, "title": "should not change"})
        app.progress_queue.put(("group_prepared", key, update, generation))
    app.result_queue.put(("a", "http://v/a", ""))
    app.progress_queue.put(("status", "a", "Done", 3))
    app._process_progress_queue()
    assert received == ["current"]
    assert group.title == "G"


def test_import_is_in_model_before_rows_and_clear_discards_pending_work():
    app = _ui_app()
    group = FakeGroup("G")
    app.groups = [group]
    app._enqueue_rows_for_group(["b", "a"], group, False, app.import_epoch)
    assert app._queue_batch(group).pending() == ["b", "a"]
    assert not app.file_widgets and app._import_in_progress()
    app.clear_list()
    assert not app.groups
    assert app._pending_upload_count() == 0
    assert not app._import_in_progress()


def test_rows_reordered_during_import_keep_waiting_files_in_dispatch_order():
    app = _ui_app()
    group = FakeGroup("G", ["a", "b"])
    app.groups = [group]
    app.file_widgets = {p: _row(group) for p in group.files}
    app._enqueue_rows_for_group(["c"], group, False, app.import_epoch)
    group.files.reverse()
    app._refresh_after_reorder(group)
    assert app._queue_batch(group).pending() == ["b", "a", "c"]


def test_cleared_result_cannot_be_used_by_a_new_upload_of_the_same_path():
    app = _ui_app()
    group = FakeGroup("G", ["same"])
    app.groups = [group]
    app.file_widgets["same"] = _row(group)
    app.result_queue.put(("same", "http://v/old", ""))
    app._process_result_queue()
    assert not app._upload_result_map(group)
    assert "upload_result" not in app.file_widgets["same"]
