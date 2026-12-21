# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""The UI hands dispatch plain upload data and applies only the matching gallery changes."""

from queue import Queue
from threading import Event, current_thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modules.upload_manager import SidecarBridge, UploadManager
from modules.upload_plan import gallery_config
from tests.test_python_upload_path import FakeSidecar
from tests.test_python_upload_path_lifecycle import Group


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setattr(SidecarBridge, "get", staticmethod(FakeSidecar))
    um = UploadManager(Queue(), Queue(), Event())
    yield um
    um.shutdown()


def test_ui_groups_are_read_once_on_the_ui_thread_and_return_changes(manager, monkeypatch):
    um = manager
    progress, results = um.progress_queue, um.result_queue
    ui_thread = current_thread()
    reads = []
    entered, resume = Event(), Event()

    class Widget(Group):
        def cover_filepaths(self):
            reads.append(current_thread())
            return ["cover.jpg"]

    group = Widget("Original", ["seed.jpg", "standard.jpg", "cover.jpg"])
    group.pix_data = {"gallery_upload_hash": "original"}
    group.gallery_name = "Original name"
    group.label = object()
    cfg = {"service": "pixhost.cc", "thumbnail_size": "150"}
    creds = {"token": "original"}
    sent = []

    def prepare(copy, settings, context, credentials):
        entered.set()
        assert resume.wait(3)
        assert current_thread() is not ui_thread and not hasattr(copy, "label")
        assert copy.title == "Original" and copy.files == context["pending_files"]
        assert credentials["token"] == "original"
        assert context["cover_files"] == ["cover.jpg"]
        copy.gallery_id = "created"
        copy.pix_data["gallery_upload_hash"] = "new-hash"
        copy.selected_thread = "Must not affect posting"
        context["completed_uploads"] = [("seed.jpg", "https://view", "https://thumb")]
        context["created_galleries"] = [{"gallery_hash": "created"}]

    plugin = SimpleNamespace(prepare_group=prepare)
    monkeypatch.setattr(um.plugin_manager, "get_plugin", lambda service: plugin)
    monkeypatch.setattr(um, "_send_job", lambda files, config, creds: sent.append((files, config)))

    um.start_batch({group: group.files}, cfg, creds, ui_generation=7)
    try:
        assert entered.wait(3)
        group.title = "Retitled"
        group.gallery_name = "New name"
        group.files.clear()
        cfg["thumbnail_size"] = "999"
        creds.clear()
    finally:
        resume.set()
        um.dispatch_thread.join(3)

    assert reads == [ui_thread]
    assert [files for files, _ in sent] == [["cover.jpg"], ["standard.jpg"]]
    assert [job["thumbnail_size"] for _, job in sent] == ["500", "150"]
    assert all(job["gallery_upload_hash"] == "new-hash" for _, job in sent)
    assert results.get_nowait() == ("seed.jpg", "https://view", "https://thumb")
    assert not hasattr(group, "gallery_id")
    assert group.pix_data["gallery_upload_hash"] == "original"
    kind, target, update, generation = progress.get_nowait()
    assert (kind, target, generation) == ("group_prepared", id(group), 7)
    assert progress.get_nowait() == ("register_pix_gal", None, {"gallery_hash": "created"}, 7)
    assert progress.get_nowait() == ("status", "seed.jpg", "Done", 7)
    update.apply_to(group)
    assert group.gallery_id == "created" and group.pix_data["gallery_upload_hash"] == "new-hash"
    assert group.title == "Retitled" and group.gallery_name == "New name"
    assert not hasattr(group, "selected_thread")


def test_stop_while_dispatching_covers_cancels_the_remaining_job(manager, monkeypatch):
    um = manager
    group = Group("Set", ["cover.jpg", "regular.jpg"])
    group.cover_files = ["cover.jpg"]
    send = Mock(side_effect=lambda *args: um.cancel_event.set())
    monkeypatch.setattr(um, "_send_job", send)

    um._dispatch_jobs({group: group.files}, {"service": "pixhost.cc"}, {})

    send.assert_called_once()
    assert send.call_args.args[0] == ["cover.jpg"]
    assert um.result_queue.get_nowait() == ("regular.jpg", "", "")
    assert um.progress_queue.get_nowait() == ("status", "regular.jpg", "Cancelled")


def test_preparation_failure_leaves_other_groups_eligible(manager, monkeypatch):
    um = manager
    first = Group("First", ["failed.jpg"])
    second = Group("Second", ["ready.jpg"])
    calls = []

    def prepare(group, cfg, context, creds):
        calls.append(group.title)
        if group is first:
            raise ValueError("rejected sample-secret")

    plugin = SimpleNamespace(prepare_group=prepare)
    monkeypatch.setattr(um.plugin_manager, "get_plugin", lambda service: plugin)
    monkeypatch.setattr(um, "_send_job", lambda files, *_: calls.extend(files))

    um._dispatch_jobs(
        {first: first.files, second: second.files},
        {"service": "pixhost.cc"},
        {"key": "sample-secret"},
    )

    assert calls == ["First", "Second", "ready.jpg"]
    assert um.result_queue.get_nowait() == ("failed.jpg", "", "")
    assert um.progress_queue.get_nowait() == (
        "status",
        "failed.jpg",
        "error: preparation failed - rejected [redacted]",
    )


def test_pixhost_upload_hash_stays_with_its_gallery():
    group = Group("Set", ["a.jpg"])
    group.pix_data = {"gallery_upload_hash": "upload-key"}
    group.gallery_id = "pix-gallery"
    group.gallery_service = "pixhost.cc"

    cfg = gallery_config(group, {"service": "turboimagehost", "gallery_id": "manual"})
    assert cfg["gallery_hash"] == "manual"
    assert "gallery_upload_hash" not in cfg


def test_pixhost_assignment_cannot_borrow_another_gallerys_upload_hash():
    default = {
        "service": "pixhost.cc",
        "gallery_hash": "default",
        "gallery_upload_hash": "private",
        "selected_gallery_upload_hash": "private",
        "selected_gallery_by_service": {"pixhost.cc": {"id": "default", "upload_hash": "private"}},
    }
    group = SimpleNamespace(
        gallery_id="public",
        gallery_service="pixhost.cc",
        pix_data={"gallery_hash": "stale", "gallery_upload_hash": "old"},
    )
    public = gallery_config(group, default)
    assert public["gallery_hash"] == "public"
    assert "gallery_upload_hash" not in public
    assert "private" not in str(public)
    group.gallery_upload_hash = "own"
    assert gallery_config(group, default)["gallery_upload_hash"] == "own"
    assert gallery_config(object(), default)["gallery_upload_hash"] == "private"
