# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Preview, file and forum text should agree when given the same image links."""

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from modules.template_manager import TemplateManager
from tests.app_factory import make_app


@pytest.mark.unit
@pytest.mark.parametrize(
    "service, options, expected",
    [
        ("imx.to", {}, "imx.to|180"),
        ("pixhost.cc", {}, "pixhost.cc|200"),
        ("turboimagehost", {}, "turboimagehost|200"),
        ("vipr.im", {}, "vipr.im|170"),
        ("imagebam.com", {}, "imagebam.com|180"),
        ("imgur.com", {}, "imgur.com|m"),
        ("imx.to", {"imx_thumb": 240}, "imx.to|240"),
        ("pixhost.cc", {"pix_thumb": "250"}, "pixhost.cc|250"),
        ("pixhost.to", {"pix_thumb": "300"}, "pixhost.cc|300"),
        ("turboimagehost", {"turbo_thumb": "600"}, "turboimagehost|600"),
        ("vipr.im", {"vipr_thumb": "300x300"}, "vipr.im|300"),
        ("imagebam.com", {"imagebam_thumb": "350"}, "imagebam.com|350"),
        ("imgur.com", {"imgur_thumb": "h", "thumbnail_size": "l"}, "imgur.com|h"),
        ("imgur.com", {"thumbnail_size": "s"}, "imgur.com|s"),
    ],
)
def test_preview_matches_saved_and_posted_text(tmp_path, monkeypatch, service, options, expected):
    clock = Mock()
    clock.now.return_value = datetime(2026, 6, 30, 15, 0)
    monkeypatch.setattr("modules.ui.Main_Window.posting.datetime", clock)
    monkeypatch.setattr("modules.ui.Main_Window.runtime.datetime", clock)

    first, cover = (str(tmp_path / name) for name in ("first.jpg", "cover.jpg"))
    for file_path in (first, cover):
        Path(file_path).write_bytes(b"abc")
    group = SimpleNamespace(
        title="Seaside",
        files=[first, cover],
        cover_files=[cover],
        selected_template="Forum",
        selected_thread="Photos",
        batch_index=0,
        gallery_id="G123",
        gallery_name="Beaches",
        gallery_url="https://gallery.invalid/G123",
    )
    app = make_app()
    app.template_mgr = TemplateManager(str(tmp_path / "templates.json"))
    app.template_mgr.set_template(
        "Forum",
        "#service#|#thumb_size#|#batch_name#|#folder_size#|#image_count#|#upload_date#\n"
        "#thread_name#|#thread_id#|#gallery_name#|#gallery_id#|#gallery_link#\n"
        "[for cover]Cover #image_url# #thumb_url#[/for]\n"
        "[for image]Image #image_url# #direct_url#[/for]",
    )
    app.saved_threads_data = {"Photos": {"url": "https://vipergirls.to/threads/45678"}}
    app.settings = {"service": "stale"}
    settings = {"service": service, **options}
    app._preview_group_results = lambda _: [
        ("https://view.invalid/cover", "https://img.invalid/cover", "https://img.invalid/cover"),
        ("https://view.invalid/first", "https://img.invalid/first", "https://img.invalid/first"),
    ]
    preview = app._vipergirls_post_preview_data(group, settings_override=settings)
    assert not preview["issues"]
    assert preview["content"] == (
        f"{expected}|Seaside|6 B|2|2026-06-30\n"
        "Photos|45678|Beaches|G123|https://gallery.invalid/G123\n"
        "Cover https://view.invalid/cover https://img.invalid/cover\n"
        "Image https://view.invalid/first https://img.invalid/first"
    )

    app.settings = settings
    app.results = [
        (first, "https://view.invalid/first", "https://img.invalid/first"),
        (cover, "https://view.invalid/cover", "https://img.invalid/cover"),
    ]
    app.is_uploading = True
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = ""
    app.btn_open = Mock()
    app.lbl_eta = Mock()
    app.log = Mock()
    app.add_activity = Mock()
    app.auto_poster = Mock()
    app.auto_poster.queue_post.return_value = None
    for name in ("auto_copy", "imx_links", "pix_links", "turbo_links", "vipr_links"):
        setattr(app, f"var_{name}", SimpleNamespace(get=lambda: False))
    app.generate_group_output(group)

    (output_path,) = app.current_output_files
    assert Path(output_path).read_text(encoding="utf-8") == preview["content"]
    app.auto_poster.queue_post.assert_called_once_with(
        0, preview["content"], "Photos", batch_name="Seaside"
    )


@pytest.mark.unit
def test_empty_preview_reports_target_and_files_without_rendering():
    app = make_app()
    app.settings = {"service": "imgur.com"}
    app.template_mgr = Mock()
    preview = app._vipergirls_post_preview_data(
        SimpleNamespace(title="Empty", files=[], selected_thread="Removed")
    )
    assert preview["content"] == ""
    assert preview["issues"] == [
        'Target "Removed" is not saved.',
        "This batch does not contain any files to preview.",
    ]
    app.template_mgr.apply.assert_not_called()
