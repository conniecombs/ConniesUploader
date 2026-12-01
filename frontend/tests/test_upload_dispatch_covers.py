# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""How a group's cover files and other files are split into sidecar jobs."""

import os
import queue
import threading

import pytest

from modules import upload_manager


class FakeBridge:
    def __init__(self):
        self.sent = []

    def send_cmd(self, payload):
        self.sent.append(payload)
        return True


class Group:
    def __init__(self, title, files, covers):
        self.title = title
        self.files = list(files)
        self.cover_files = list(covers)


@pytest.fixture
def manager(monkeypatch):
    bridge = FakeBridge()
    monkeypatch.setattr(upload_manager.SidecarBridge, "get", staticmethod(lambda: bridge))
    um = upload_manager.UploadManager(queue.Queue(), queue.Queue(), threading.Event())
    um.current_batch_id = "b1"
    return um, bridge


def _job_files(bridge):
    return [[os.path.basename(path) for path in job["files"]] for job in bridge.sent]


# The ImageBam cases run on its legacy spec, which this fake bridge can take;
# the split is the same on the Python path (tests/test_imagebam_python_path.py).
IMAGEBAM_LEGACY = {"service": "imagebam.com", "legacy_upload_parsing": True}


def test_session_created_gallery_gets_covers_and_files_in_one_job(manager):
    um, bridge = manager
    files = ["/set/p1.jpg", "/set/cover.jpg", "/set/p2.jpg"]
    group = Group("Beach", files, covers=["/set/cover.jpg"])

    um._dispatch_jobs(
        {group: list(files)},
        dict(IMAGEBAM_LEGACY, auto_gallery=True, thumbnail_size="180"),
        {"imagebam_user": "user@example.com", "imagebam_pass": "secret"},
    )

    # One job opens one upload session, so ImageBam creates one gallery.
    assert _job_files(bridge) == [["cover.jpg", "p1.jpg", "p2.jpg"]]
    session_fields = bridge.sent[0]["http_spec"]["pre_request"]["follow_up_request"][
        "follow_up_request"
    ]["follow_up_request"]["form_fields"]
    assert session_fields["gallery_title"] == "Beach"


def test_session_gallery_host_without_a_new_gallery_keeps_separate_cover_job(manager):
    um, bridge = manager
    files = ["/set/cover.jpg", "/set/p1.jpg"]
    group = Group("Beach", files, covers=["/set/cover.jpg"])

    um._dispatch_jobs({group: list(files)}, dict(IMAGEBAM_LEGACY), {})

    assert _job_files(bridge) == [["cover.jpg"], ["p1.jpg"]]
    assert bridge.sent[0]["config"]["thumbnail_size"] == "300"


def test_other_hosts_keep_a_separate_cover_job(manager):
    um, bridge = manager
    files = ["/set/cover.jpg", "/set/p1.jpg"]
    group = Group("Beach", files, covers=["/set/cover.jpg"])

    # The legacy path: this fake bridge opens no transport sessions.
    cfg = {"service": "turboimagehost", "auto_gallery": True, "legacy_upload_parsing": True}
    um._dispatch_jobs({group: list(files)}, cfg, {})

    assert _job_files(bridge) == [["cover.jpg"], ["p1.jpg"]]
    assert bridge.sent[0]["config"]["thumbnail_size"] == "600"


class GroupWithoutChosenCovers:
    """A group whose covers come from the host's cover count, by position."""

    def __init__(self, title, files):
        self.title = title
        self.files = list(files)


def test_cover_count_picks_covers_by_their_position_in_the_group(manager):
    um, bridge = manager
    group = GroupWithoutChosenCovers(
        "Set", ["/s/c1.jpg", "/s/c2.jpg", "/s/p1.jpg", "/s/c1.jpg", "/s/p2.jpg"]
    )

    um._dispatch_jobs(
        # Upload order differs from group order; one file is not in the group.
        {group: ["/s/p2.jpg", "/s/c2.jpg", "/s/extra.jpg", "/s/c1.jpg", "/s/p1.jpg"]},
        {"service": "pixhost.cc", "pix_cover_count": 2, "legacy_upload_parsing": True},
        {},
    )

    # Covers are the group's first two files (a repeated path keeps its first
    # position); everything else, including a file outside the group, is standard.
    assert _job_files(bridge) == [
        ["c2.jpg", "c1.jpg"],
        ["p2.jpg", "extra.jpg", "p1.jpg"],
    ]
