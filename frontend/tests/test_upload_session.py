# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

import pytest

from modules.queue_inputs import assert_folder_writable


def test_concurrent_preflight_checks_preserve_existing_files(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    existing = tmp_path / ".conniesuploader_write_test"
    existing.write_bytes(b"keep")
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(assert_folder_writable, [str(tmp_path)] * 4))
    assert list(tmp_path.iterdir()) == [existing]
    assert existing.read_bytes() == b"keep"


@pytest.mark.unit
@pytest.mark.parametrize(
    "service, viewer, thumb, direct",
    [
        (
            "pixhost.cc",
            "https://pixhost.to/show/42/a1.jpg",
            "https://t1.pixhost.to/thumbs/42/a1.jpg",
            "https://img1.pixhost.to/images/42/a1.jpg",
        ),
        (
            "pixhost.cc",
            "https://pixhost.cc/show/42/a1.jpg",
            "https://t17.pixhost.cc/thumbs/42/a1.jpg",
            "https://img17.pixhost.cc/images/42/a1.jpg",
        ),
        (
            "pixhost.cc",
            "https://pixhost.cc/show/42/image.html",
            "https://img.pixhost.cc/thumbs/42/image.jpg",
            "https://img.pixhost.cc/images/42/image.jpg",
        ),
        (
            "imx.to",
            "https://imx.to/i/abc",
            "https://image.imx.to/u/t/2026/11/20/abc.jpg",
            "https://image.imx.to/u/i/2026/11/20/abc.jpg",
        ),
        (
            "imgur.com",
            "https://i.imgur.com/abc.jpg",
            "https://i.imgur.com/abcm.jpg",
            "https://i.imgur.com/abc.jpg",
        ),
        (
            "turboimagehost",
            "https://www.turboimagehost.com/p/1/a.jpg.html",
            "https://s1d1.turboimg.net/t1/1_a.jpg",
            "https://s1d1.turboimg.net/t1/1_a.jpg",
        ),
        ("vipr.im", "https://vipr.im/abc.html", "", ""),
    ],
)
def test_direct_url_is_an_image_never_a_viewer_page(service, viewer, thumb, direct):
    from modules.group_output import direct_image_url

    assert direct_image_url(service, viewer, thumb) == direct


def _imgur_thumb_for(link: str, size: str = "m") -> str:
    """The thumbnail the sidecar builds from the Imgur plugin's thumb_template."""
    from modules.plugins.imgur import ImgurPlugin

    spec = ImgurPlugin().build_http_request(
        "/x/a.jpg", {"thumbnail_size": size}, {"imgur_client_id": "cid"}
    )
    template = spec["response_parser"]["thumb_template"]
    stem, dot, ext = link.rpartition(".")
    return template.replace("{url_no_ext}", stem).replace("{url_dot_ext}", dot + ext)


@pytest.mark.unit
def test_imgur_direct_url_is_the_full_image_not_the_thumbnail():
    from modules.group_output import direct_image_url

    link = "https://i.imgur.com/AbCd123.jpg"
    thumb = _imgur_thumb_for(link)
    assert thumb == "https://i.imgur.com/AbCd123m.jpg"

    assert direct_image_url("imgur.com", link, thumb) == link


@pytest.mark.unit
def test_imgur_full_image_post_embeds_full_images(tmp_path):
    from modules.template_manager import TemplateManager
    from modules.group_output import direct_image_url

    mgr = TemplateManager(str(tmp_path / "templates.json"))
    link = "https://i.imgur.com/AbCd123.jpg"
    thumb = _imgur_thumb_for(link)

    out = mgr.apply(
        "ViperGirls Full Image Post",
        {"batch_name": "Set"},
        [(link, thumb, direct_image_url("imgur.com", link, thumb))],
    )

    assert f"[img]{link}[/img]" in out, out
    assert f"[img]{thumb}[/img]" not in out
