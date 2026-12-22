# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Shared template data and collision-safe output files for the desktop clients."""

import os
import re
import urllib.parse
from dataclasses import dataclass
from datetime import datetime

from loguru import logger

from . import config, file_handler
from .upload_galleries import gallery_for_group
from .upload_plan import cover_files

_PIXHOST_HOST = re.compile(r"^(?:t(?P<shard>\d+)|img\d*)\.pixhost\.(?:to|cc)$")


def direct_image_url(service_id: str, viewer_url: str, thumb_url: str) -> str:
    """Return a URL that is an image, for ``#direct_url#`` and ``#all_full_images#``.

    The full-size image is derived where the host's URL scheme is known:
    IMX ``.../u/t/...`` becomes ``.../u/i/...`` and Pixhost
    ``tN.pixhost.to/thumbs/...`` becomes ``imgN.pixhost.to/images/...``.
    Imgur's link (``i.imgur.com/<id>.<ext>``) is already the full image; its
    thumbnail is ``<id><size letter>.<ext>``. Otherwise the thumbnail image is
    used: the viewer URL is a web page, which an ``[img]`` tag cannot show.
    """
    thumb_url = str(thumb_url or "").strip()
    parts = urllib.parse.urlsplit(thumb_url)
    host = (parts.hostname or "").lower()
    service = config.normalize_service_id(service_id)

    if service == "imgur.com":
        viewer_url = str(viewer_url or "").strip()
        if (urllib.parse.urlsplit(viewer_url).hostname or "").lower() == "i.imgur.com":
            return viewer_url

    if service == "imx.to" and "/t/" in parts.path:
        path = parts.path.replace("/t/", "/i/", 1)
        return urllib.parse.urlunsplit(parts._replace(path=path))

    pixhost = _PIXHOST_HOST.match(host)
    if pixhost and parts.path.startswith("/thumbs/"):
        shard = pixhost.group("shard")
        image_host = f"img{shard}.{host.split('.', 1)[1]}" if shard is not None else host
        netloc = parts.netloc.lower().replace(host, image_host, 1)
        path = "/images/" + parts.path[len("/thumbs/") :]
        return urllib.parse.urlunsplit(parts._replace(netloc=netloc, path=path))

    return thumb_url


def thumbnail_size_for_service(service_id: str, settings: dict) -> str:
    service_id = config.normalize_service_id(service_id)
    if service_id == "imx.to":
        return str(settings.get("imx_thumb", "180"))
    if service_id == config.PIXHOST_SERVICE_ID:
        return str(settings.get("pix_thumb", "200"))
    if service_id == "turboimagehost":
        return str(settings.get("turbo_thumb", "200"))
    if service_id == "vipr.im":
        thumb_size = str(settings.get("vipr_thumb", "170x170"))
        return thumb_size.split("x")[0] if "x" in thumb_size else thumb_size
    if service_id == "imagebam.com":
        return str(settings.get("imagebam_thumb", "180"))
    if service_id == "imgur.com":
        return str(settings.get("imgur_thumb", settings.get("thumbnail_size", "m")))
    return "250"


def cover_files_for_group(group) -> list[str]:
    paths = getattr(group, "files", [])
    return cover_files(group, paths, 0) if paths else []


def ordered_group_files(group) -> list[str]:
    """Stable partition. Selecting a cover does not change the queue order."""
    files = list(getattr(group, "files", []))
    covers = set(cover_files_for_group(group))
    if not covers:
        return files
    return [path for path in files if path in covers] + [
        path for path in files if path not in covers
    ]


def preview_images(files) -> list[tuple[str, str, str]]:
    """Build local-only placeholder URLs for forum previews in output order."""
    results = []
    for index, path in enumerate(files, start=1):
        name = os.path.basename(str(path or "").replace("\\", "/").rstrip("/"))
        safe_name = file_handler.sanitize_filename(os.path.splitext(name)[0]) or f"image-{index}"
        base = f"https://preview.invalid/{safe_name}"
        results.append((f"{base}/viewer", f"{base}/thumb", f"{base}/direct"))
    return results


def linked_images(
    files: list[str], results: dict[str, tuple[str, str]], service_id: str
) -> list[tuple[str, str, str]]:
    images = []
    for path in files:
        if path in results:
            viewer, thumb = results[path]
            images.append((viewer, thumb, direct_image_url(service_id, viewer, thumb)))
    return images


@dataclass(frozen=True)
class RenderedGroup:
    template_name: str
    batch_name: str
    content: str
    links: str


def render_output(
    group,
    settings: dict,
    template_manager,
    *,
    gallery: dict | None = None,
    images: list[tuple[str, str, str]] | None = None,
    template_name: str | None = None,
    batch_name: str | None = None,
    thread_name: str = "",
    thread_id: str = "",
    upload_date: str | None = None,
    preview_image_count: int | None = None,
) -> RenderedGroup:
    """Render a completed batch, or use prepared image triples for previews and Tk rows."""
    service_id = config.normalize_service_id(settings.get("service", ""))
    if images is None:
        batch = group.batch
        progress = batch.progress
        if not progress.ready or progress.unsuccessful or progress.total != len(group.files):
            raise ValueError("Output requires a successful upload for each file.")
        images = linked_images(ordered_group_files(group), batch.results(), service_id)
    if not images or len(images) != len(group.files):
        raise ValueError("Output requires a usable link for each file.")

    if gallery is None:
        gallery = gallery_for_group(group, service_id, settings) or {}
    if template_name is None:
        names = list(template_manager.get_all_keys())
        candidates = (
            getattr(group, "selected_template", ""),
            settings.get("output_format"),
            "BBCode",
        )
        template_name = next(
            (name for name in candidates if name in names), names[0] if names else "BBCode"
        )

    batch_name = batch_name or str(getattr(group, "title", "") or "").strip() or "Batch"
    context = {
        "gallery_link": str(gallery.get("url") or ""),
        "gallery_name": str(gallery.get("name") or batch_name),
        "gallery_id": str(gallery.get("id") or ""),
        "cover_url": images[0][1],
        "cover_count": len(cover_files_for_group(group)),
        "thumb_size": thumbnail_size_for_service(service_id, settings),
        "batch_name": batch_name,
        "folder_size": file_handler.format_file_collection_size(group.files),
        # A capped preview must use the same image_count conditions as the full batch.
        "image_count": len(images) if preview_image_count is None else preview_image_count,
        "service": service_id,
        "thread_name": thread_name,
        "thread_id": thread_id,
        "upload_date": upload_date or datetime.now().strftime("%Y-%m-%d"),
    }
    return RenderedGroup(
        template_name=template_name,
        batch_name=batch_name,
        content=template_manager.apply(template_name, context, images),
        links="\n".join(viewer for viewer, _, _ in images),
    )


def write_new_text_file(directory: str, stem: str, tail: str, text: str) -> str:
    """Write ``text`` to a new file ``directory/stem + tail`` and return its path.

    An existing file is never replaced: on a name collision the stem gets a
    numeric suffix (``_2``, ``_3``, ...). The file is created exclusively, so
    two batches finishing in the same minute cannot race for one name.
    """
    os.makedirs(directory, exist_ok=True)
    for attempt in range(1, 10000):
        suffix = "" if attempt == 1 else f"_{attempt}"
        path = os.path.join(directory, f"{stem}{suffix}{tail}")
        try:
            handle = open(path, "x", encoding="utf-8")
        except FileExistsError:
            continue
        try:
            with handle:
                handle.write(text)
        except (OSError, UnicodeError):
            # This attempt owns the newly created path. Do not leave a
            # truncated output that looks like a successful save.
            try:
                os.remove(path)
            except OSError as exc:
                logger.warning(f"Could not remove incomplete output {path}: {exc}")
            raise
        return path
    raise FileExistsError(f"No free file name for {stem}{tail} in {directory}")
