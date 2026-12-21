# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""The UI must remain retryable when starting an upload fails."""

from unittest.mock import Mock, patch

import pytest

from modules.ui.Main_Window import upload_checks
from tests.test_upload_session import FakeGroup, _row, _start_ready_app
from tests.test_upload_session import no_worker_restart  # noqa: F401


@pytest.mark.unit
@pytest.mark.usefixtures("no_worker_restart")
@pytest.mark.parametrize("failure", ["poster", "dispatch"])
def test_failed_start_can_retry_only_the_pending_rows(tmp_path, failure):
    app = _start_ready_app(tmp_path, [])
    group = FakeGroup("Batch", ["done.jpg", "one.jpg", "two.jpg"])
    app.groups = [group]
    app.file_widgets = {fp: _row(group) for fp in group.files}
    previous = _row(group, "success", upload_result=("https://h/done", ""))
    app.file_widgets["done.jpg"] = previous
    app.current_output_files = ["previous.txt"]
    app.clipboard_buffer = ["previous text"]
    app.upload_manager.cancel_batch = Mock()
    app._prepare_poster_session = Mock(return_value=[0])
    app.auto_poster.start_processing = Mock()
    start = app.upload_manager.start_batch
    failing = app.auto_poster.start_processing if failure == "poster" else start
    failing.side_effect = RuntimeError("could not start with SECRET-IMX-KEY")
    with patch.object(upload_checks.messagebox, "showerror") as error:
        app.start_upload()
    error.assert_called_once_with("Error starting upload", "could not start with [redacted]")
    assert not app.is_uploading and app.cancel_event.is_set()
    assert app.upload_total == app.upload_count == 0
    assert app.upload_manager.cancel_batch.call_count == int(failure == "dispatch")
    app._configure_stop_button.assert_called_with(False)
    assert app.current_output_files == ["previous.txt"]
    assert app.clipboard_buffer == ["previous text"]
    assert previous["state"] == "success" and previous["upload_result"] == ("https://h/done", "")
    for fp in ("one.jpg", "two.jpg"):
        row = app.file_widgets[fp]
        assert row["state"] == "pending"
        assert row["remove"].options["state"] == "normal"

    failing.side_effect = None
    app.start_upload()
    assert app.is_uploading and not app.cancel_event.is_set()
    assert app.upload_total == 2
    assert start.call_args.args[0] == {group: ["one.jpg", "two.jpg"]}
    assert start.call_args.kwargs["result_queue"] is app.result_queue


@pytest.mark.unit
@pytest.mark.usefixtures("no_worker_restart")
def test_delayed_stop_status_does_not_end_a_requeued_file(tmp_path):
    app = _start_ready_app(tmp_path, [])
    group = FakeGroup("Set", ["again.jpg"])
    app.groups = [group]
    app.file_widgets = {"again.jpg": _row(group)}
    old_generation = app._upload_generation
    app.start_upload()
    app.progress_queue.put(("status", "again.jpg", "Cancelled", old_generation))
    app._process_progress_queue()
    assert app.file_widgets["again.jpg"]["state"] == "queued"
    assert app.upload_count == 0

    current = app.upload_manager.start_batch.call_args.kwargs["ui_generation"]
    app.progress_queue.put(("status", "again.jpg", "Cancelled", current))
    app._process_progress_queue()
    assert app.file_widgets["again.jpg"]["state"] == "cancelled"
    assert app.upload_count == 1
