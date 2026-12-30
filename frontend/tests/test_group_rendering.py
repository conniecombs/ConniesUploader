# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Render the shared preview and posting metadata for each host."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from modules.template_manager import TemplateManager
from modules.group_output import render_output
from modules.upload_galleries import gallery_for_group


def test_historical_turbo_album_stays_on_its_own_service():
    url = "https://www.turboimagehost.com/album/0007/archive"
    group = SimpleNamespace(gallery_service="turboimagehost", gallery_url=url)
    original = gallery_for_group(group, "turboimagehost", {})
    assert original["id"] == "0007" and original["url"] == url
    assert gallery_for_group(group, "imagebam.com", {}) is None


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
def test_forum_output_includes_host_and_batch_metadata(tmp_path, service, options, expected):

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
    manager = TemplateManager(str(tmp_path / "templates.json"))
    manager.set_template(
        "Forum",
        "#service#|#thumb_size#|#batch_name#|#folder_size#|#image_count#|#upload_date#\n"
        "#thread_name#|#thread_id#|#gallery_name#|#gallery_id#|#gallery_link#\n"
        "[for cover]Cover #image_url# #thumb_url#[/for]\n"
        "[for image]Image #image_url# #direct_url#[/for]",
    )
    settings = {"service": service, **options}
    images = [
        ("https://view.invalid/cover", "https://img.invalid/cover", "https://img.invalid/cover"),
        ("https://view.invalid/first", "https://img.invalid/first", "https://img.invalid/first"),
    ]
    preview = render_output(
        group,
        settings,
        manager,
        images=images,
        thread_name="Photos",
        thread_id="45678",
        upload_date="2026-06-30",
    )
    assert preview.content == (
        f"{expected}|Seaside|6 B|2|2026-06-30\n"
        "Photos|45678|Beaches|G123|https://gallery.invalid/G123\n"
        "Cover https://view.invalid/cover https://img.invalid/cover\n"
        "Image https://view.invalid/first https://img.invalid/first"
    )
