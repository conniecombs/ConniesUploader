# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Exercise the shared output path without constructing a desktop client."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from modules.group_output import render_output, write_new_text_file
from modules.template_manager import TemplateManager
from modules.upload_galleries import finalize_pixhost_galleries
from modules.upload_queue import UploadBatch


def test_render_dependencies_do_not_import_a_toolkit(tmp_path):
    # Run in a fresh process. Other tests import the Tk editor during collection.
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            """
import sys
from modules.template_manager import TemplateManager
from modules.group_output import render_output
for name in ("tkinter", "customtkinter", "PySide6", "modules.template_editor"):
    assert name not in sys.modules, name
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "CONNIESUPLOADER_CRASH_LOG_FILE": str(tmp_path / "crash.log")},
        check=True,
    )


def _group(tmp_path):
    batch = UploadBatch()
    paths = []
    for name in ("first", "second", "third"):
        path = tmp_path / f"{name}.jpg"
        path.write_bytes(b"abc")
        paths.append(str(path))
        batch.add(str(path))
        batch.queue(str(path))
    return SimpleNamespace(
        title="Shore",
        batch=batch,
        files=paths,
        cover_filepaths=lambda: [paths[2], paths[0]],
    )


def _finish(group):
    for path in reversed(group.files):
        name = Path(path).stem
        group.batch.record_result(
            path, f"https://pixhost.cc/show/{name}", f"https://t2.pixhost.cc/thumbs/{name}.jpg"
        )
        group.batch.finish(path, "Done")


def test_completed_batch_uses_queue_order_with_covers_first_and_custom_template(tmp_path):
    group = _group(tmp_path)
    _finish(group)
    group.gallery_service = "pixhost.to"
    group.gallery_url = "https://pixhost.to/gallery/A12"
    group.gallery_name = "Island"
    group.selected_template = "Album"
    manager = TemplateManager(str(tmp_path / "templates.json"))
    manager.set_template(
        "Album",
        "#batch_name# #image_count# #folder_size# #service# #thumb_size#\n"
        "#gallery_name# #gallery_id# #gallery_link#\n"
        "#cover_count# [for cover separator=space]#image_url#[/for]\n"
        "[for image]#direct_url#[/for]",
    )

    result = render_output(
        group, {"service": "pixhost.cc", "pix_thumb": 220, "output_format": "HTML"}, manager
    )
    assert result.template_name == "Album"
    assert result.content == (
        "Shore 3 9 B pixhost.cc 220\n"
        "Island A12 https://pixhost.cc/gallery/A12\n"
        "2 https://pixhost.cc/show/first https://pixhost.cc/show/third\n"
        "https://img2.pixhost.cc/images/second.jpg"
    )
    assert result.links.splitlines() == [
        "https://pixhost.cc/show/first",
        "https://pixhost.cc/show/third",
        "https://pixhost.cc/show/second",
    ]
    assert [Path(path).stem for path in group.files] == ["first", "second", "third"]


def test_removed_template_falls_back_and_ignores_other_hosts_gallery(tmp_path):
    group = _group(tmp_path)
    _finish(group)
    group.gallery_service = "imx.to"
    group.gallery_id = "Other"
    group.selected_template = "Removed"
    manager = TemplateManager(str(tmp_path / "templates.json"))
    manager.set_template("Album", "#gallery_id# #gallery_link#\n#all_images#")
    settings = {"service": "pixhost.to", "output_format": "Album", "pix_gallery_hash": "ABC"}
    result = render_output(group, settings, manager)
    assert result.template_name == "Album"
    assert result.content.startswith("ABC https://pixhost.cc/gallery/ABC\n")
    assert "Other" not in result.content
    settings["output_format"] = "Removed"
    assert render_output(group, settings, manager).template_name == "BBCode"


@pytest.mark.parametrize("status", ["Uploaded", "Cancelled", "Failed", "Done"])
def test_incomplete_group_cannot_render_even_with_early_links(tmp_path, status):
    group = _group(tmp_path)
    for path in group.files:
        if status != "Done":  # Done without a link is also a failure.
            group.batch.record_result(path, "https://example.invalid", "")
        group.batch.finish(path, status)
    with pytest.raises(ValueError, match="successful upload"):
        render_output(group, {}, None)


def test_file_collision_and_write_failure_preserve_first_output(tmp_path):
    first = write_new_text_file(tmp_path, "Batch", ".txt", "first")
    with pytest.raises(UnicodeEncodeError):
        write_new_text_file(tmp_path, "Batch", ".txt", "\ud800")
    second = write_new_text_file(tmp_path, "Batch", ".txt", "second")
    assert Path(second).name == "Batch_2.txt"
    assert Path(first).read_text(encoding="utf8") == "first"
    assert Path(second).read_text(encoding="utf8") == "second"


def test_finalization_continues_with_remaining_galleries_on_error(monkeypatch):
    calls = []

    def finalize(upload_hash, gallery_hash):
        calls.append((upload_hash, gallery_hash))
        if gallery_hash == "A":
            raise OSError("unavailable")
        return gallery_hash == "C"

    monkeypatch.setattr("modules.api.finalize_pixhost_gallery", finalize)
    events = finalize_pixhost_galleries(
        [{"gallery_hash": key, "gallery_upload_hash": f"upload-{key}"} for key in "ABC"]
    )
    assert calls == [(f"upload-{key}", key) for key in "ABC"]
    assert [level for _, level in events] == ["error", "error", "success"]
