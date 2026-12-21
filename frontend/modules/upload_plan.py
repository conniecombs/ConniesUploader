# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Plain upload inputs and per-group gallery settings, independent of Tk and the sidecar."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from . import config

# These fields form the mutable part of the prepare_group plugin contract.
# Widget state such as labels, row controls and posting targets stays in Tk.
_GALLERY_FIELDS = (
    "gallery_id",
    "gallery_service",
    "gallery_name",
    "gallery_url",
    "gallery_upload_hash",
    "pix_data",
    "turbo_gallery_create",
    "turbo_gallery_name",
    "turbo_upload_id",
    "imagebam_gallery_title",
)


def _gallery_fields(group: Any) -> dict[str, Any]:
    return {key: getattr(group, key) for key in _GALLERY_FIELDS if hasattr(group, key)}


@dataclass(frozen=True)
class GalleryUpdate:
    """Plugin changes for the UI thread. Unrelated edits made during upload survive."""

    changes: dict[str, Any]

    def apply_to(self, group: Any) -> None:
        for key in _GALLERY_FIELDS:
            if key in self.changes:
                setattr(group, key, self.changes[key])


def _chosen_covers(group: Any) -> list[str] | None:
    read = getattr(group, "cover_filepaths", None)
    chosen = read() if callable(read) else getattr(group, "cover_files", None)
    return list(chosen) if chosen is not None else None


class UploadGroup:
    """A private, mutable copy for prepare_group. Construct on the UI thread."""

    def __init__(self, group: Any):
        self.group_id = id(group)
        self.title = group.title
        self.files = list(group.files)
        self.cover_files = _chosen_covers(group)
        self._original = deepcopy(_gallery_fields(group))
        # Pixhost metadata may be edited in place by the plugin.
        GalleryUpdate(deepcopy(self._original)).apply_to(self)

    def gallery_update(self) -> GalleryUpdate | None:
        changed = {
            key: value
            for key, value in _gallery_fields(self).items()
            if key not in self._original or self._original[key] != value
        }
        return GalleryUpdate(deepcopy(changed)) if changed else None


def cover_files(group: Any, pending: list[str], count: int) -> list[str]:
    """An explicit empty selection overrides the positional cover count."""
    chosen = _chosen_covers(group)
    if chosen is None:
        return group.files[:count]
    selected = set(chosen)
    return [path for path in pending if path in selected]


def gallery_config(group: Any, settings: dict[str, Any]) -> dict[str, Any]:
    """Apply the prepared gallery only to its own host, preserving manual selections."""
    cfg = settings.copy()
    service = config.normalize_service_id(cfg.get("service", ""))
    owner = config.normalize_service_id(str(getattr(group, "gallery_service", "") or ""))
    same_host = not owner or owner == service
    gallery_id = getattr(group, "gallery_id", "")
    if same_host and service == config.PIXHOST_SERVICE_ID:
        # A batch can override a default gallery with a public-only import.
        # Never submit the default's private upload hash for a different ID.
        default = cfg.get("gallery_hash") or cfg.get("pix_gallery_hash")
        if gallery_id and gallery_id != default:
            cfg.pop("gallery_upload_hash", None)
            cfg.pop("selected_gallery_upload_hash", None)
            cfg.pop("selected_gallery_by_service", None)
            cfg.pop("selected_gallery_id", None)
            cfg.pop("selected_gallery_url", None)
            cfg.pop("selected_gallery_name", None)
        pix_data = getattr(group, "pix_data", None)
        upload_hash = getattr(group, "gallery_upload_hash", "")
        if (
            not upload_hash
            and isinstance(pix_data, dict)
            and pix_data.get("gallery_hash", gallery_id) == gallery_id
        ):
            upload_hash = pix_data.get("gallery_upload_hash")
        if upload_hash:
            cfg["gallery_upload_hash"] = upload_hash

    if same_host and gallery_id:
        cfg["gallery_id"] = cfg["gallery_hash"] = cfg["pix_gallery_hash"] = gallery_id
        for field, setting in (
            ("gallery_name", "selected_gallery_name"),
            ("gallery_url", "selected_gallery_url"),
        ):
            value = getattr(group, field, "")
            if value:
                cfg[setting] = value
    elif not cfg.get("gallery_hash"):
        manual = str(cfg.get("gallery_id") or cfg.get("pix_gallery_hash") or "").strip()
        if manual:
            cfg["gallery_hash"] = manual

    if service == "turboimagehost":
        for key in ("turbo_gallery_create", "turbo_gallery_name", "turbo_upload_id"):
            value = getattr(group, key, None)
            if value not in (None, ""):
                cfg[key] = value
    elif service == "imagebam.com" and getattr(group, "imagebam_gallery_title", None):
        cfg["imagebam_gallery_title"] = group.imagebam_gallery_title
    return cfg
