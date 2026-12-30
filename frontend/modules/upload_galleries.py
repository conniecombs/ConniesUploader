# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Resolve host-specific gallery data and finalize uploads without GUI dependencies."""

from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

from . import api, config
from .gallery_service import gallery_url_for_service

# Each host's own gallery field: (per-host settings key, plain schema key).
# Vipr's gallery comes from its dropdown and is handled separately.
_GALLERY_FIELD_KEYS = {
    "imx.to": ("imx_gallery_id", "gallery_id"),
    config.PIXHOST_SERVICE_ID: ("pix_gallery_hash", "gallery_hash"),
    config.TURBO_SERVICE_ID: ("turbo_gallery_id", "gallery_id"),
    "imagebam.com": ("imagebam_gallery_id", "gallery_id"),
    "imgur.com": ("imgur_album_id", "album_id"),
}


def selected_gallery_for_service(
    service_id: str, cfg: Optional[Dict[str, Any]] = None, *, selections=None
) -> Optional[Dict[str, str]]:
    """Return the Gallery Manager pick for a host while its field still shows it."""
    service_id = config.normalize_service_id(service_id)
    cfg = cfg or {}
    selected = selections if isinstance(selections, dict) else {}
    record = selected.get(service_id)
    if not isinstance(record, dict) and service_id == config.PIXHOST_SERVICE_ID:
        record = selected.get(config.PIXHOST_LEGACY_SERVICE_ID)
    if not isinstance(record, dict):
        selected_by_service = cfg.get("selected_gallery_by_service", {})
        if isinstance(selected_by_service, dict):
            record = selected_by_service.get(service_id)
            if not isinstance(record, dict) and service_id == config.PIXHOST_SERVICE_ID:
                record = selected_by_service.get(config.PIXHOST_LEGACY_SERVICE_ID)
    if not isinstance(record, dict):
        return None

    gallery_id = str(record.get("id") or "").strip()
    if not gallery_id:
        return None
    if not gallery_selection_matches_field(service_id, record, cfg):
        return None
    record_service = config.normalize_service_id(record.get("service") or service_id)
    url = str(record.get("url") or gallery_url_for_service(record_service, gallery_id))
    if record_service == config.PIXHOST_SERVICE_ID:
        url = config.normalize_pixhost_url(url)
    return {
        "service": record_service,
        "id": gallery_id,
        "name": str(record.get("name") or gallery_id),
        "url": url,
        "upload_hash": str(record.get("upload_hash") or ""),
    }


def gallery_selection_matches_field(
    service_id: str, record: Dict[str, Any], cfg: Dict[str, Any]
) -> bool:
    """Whether a Gallery Manager pick still agrees with the host's own field.

    The field (or Vipr's dropdown) is the one source of truth: picking a
    gallery fills it in, and editing, clearing or re-choosing it replaces
    the pick. When cfg does not carry the field the pick is kept.
    """
    service_id = config.normalize_service_id(service_id)
    gallery_id = str(record.get("id") or "").strip()
    if service_id == "vipr.im":
        if "vipr_gallery_name" not in cfg:
            return True
        name = str(cfg.get("vipr_gallery_name") or "").strip()
        if name != str(record.get("name") or gallery_id).strip():
            return False
        # Until the galleries are refreshed the name maps to no id ("0").
        mapped_id = str(cfg.get("vipr_gal_id") or "").strip()
        return mapped_id in {"", "0"} or mapped_id == gallery_id
    field_value = _gallery_field_value(service_id, cfg)
    return field_value is None or field_value == gallery_id


def _gallery_field_value(service_id: str, cfg: Dict[str, Any]) -> Optional[str]:
    """Return the host's own gallery field, or None when cfg does not carry it.

    Only the host's per-host key counts, plus the plain schema key when the
    host is cfg["service"]: a gallery ID typed for one host never applies
    to another.
    """
    service_id = config.normalize_service_id(service_id)
    keys = _GALLERY_FIELD_KEYS.get(service_id)
    if not keys:
        return None
    host_key, plain_key = keys
    owner = config.normalize_service_id(cfg.get("service") or service_id)
    candidates = (plain_key, host_key) if owner == service_id else (host_key,)
    present = [key for key in candidates if key in cfg]
    if not present:
        return None
    values = (str(cfg.get(key) or "").strip() for key in present)
    return next((value for value in values if value), "")


def _gallery_id_from_settings(service_id: str, cfg: Dict[str, Any], vipr_galleries) -> str:
    service_id = config.normalize_service_id(service_id)
    if service_id == "vipr.im":
        gallery_name = str(cfg.get("vipr_gallery_name") or "").strip()
        if not gallery_name or gallery_name == "None":
            return ""
        mapped_id = str(
            cfg.get("vipr_gal_id") or (vipr_galleries or {}).get(gallery_name) or ""
        ).strip()
        return "" if mapped_id == "0" else mapped_id
    return _gallery_field_value(service_id, cfg) or ""


def gallery_for_group(
    group: Any, service_id: str, cfg: Dict[str, Any], *, selections=None, vipr_galleries=None
) -> Optional[Dict[str, str]]:
    service_id = config.normalize_service_id(service_id)
    group_gallery_id = str(getattr(group, "gallery_id", "") or "").strip()
    group_gallery_url = str(getattr(group, "gallery_url", "") or "").strip()
    group_service = ""
    if group_gallery_id or group_gallery_url:
        group_service = config.normalize_service_id(
            getattr(group, "gallery_service", "") or service_id
        )
    # A gallery assigned for another host is not this upload's gallery.
    if group_service and group_service == service_id:
        if not group_gallery_id:
            group_gallery_id = gallery_id_from_url(group_service, group_gallery_url)
        group_gallery_url = str(
            group_gallery_url or gallery_url_for_service(group_service, group_gallery_id)
        )
        if group_service == config.PIXHOST_SERVICE_ID:
            group_gallery_url = config.normalize_pixhost_url(group_gallery_url)
        return {
            "service": group_service,
            "id": group_gallery_id,
            "name": str(getattr(group, "gallery_name", "") or ""),
            "url": group_gallery_url,
            "upload_hash": str(getattr(group, "gallery_upload_hash", "") or ""),
        }

    selected = selected_gallery_for_service(service_id, cfg, selections=selections)
    if selected:
        return selected

    gallery_id = _gallery_id_from_settings(service_id, cfg, vipr_galleries)
    if not gallery_id:
        return None

    # selected_gallery_* describe a Gallery Manager pick; ignore them when
    # they belong to another gallery than the one the field resolves to.
    selected_id = str(cfg.get("selected_gallery_id") or "").strip()
    details = cfg if not selected_id or selected_id == gallery_id else {}
    gallery_name = str(details.get("selected_gallery_name") or "").strip()
    if service_id == "vipr.im":
        gallery_name = str(cfg.get("vipr_gallery_name") or gallery_name).strip()
    selected_gallery_url = str(
        details.get("selected_gallery_url") or gallery_url_for_service(service_id, gallery_id)
    )
    if service_id == config.PIXHOST_SERVICE_ID:
        selected_gallery_url = config.normalize_pixhost_url(selected_gallery_url)
    return {
        "service": service_id,
        "id": gallery_id,
        "name": gallery_name,
        "url": selected_gallery_url,
        "upload_hash": str(details.get("selected_gallery_upload_hash") or ""),
    }


def gallery_id_from_url(service_id: str, gallery_url: str) -> str:
    service_id = config.normalize_service_id(service_id)
    if service_id == config.TURBO_SERVICE_ID and "/album/" in gallery_url:
        return gallery_url.split("/album/", 1)[1].split("/", 1)[0].strip()
    if service_id == "imagebam.com" and "/view/" in gallery_url:
        return gallery_url.split("/view/", 1)[1].split("/", 1)[0].strip()
    if service_id == config.PIXHOST_SERVICE_ID:
        for marker in ("/gallery/", "/galleries/"):
            if marker in gallery_url:
                return gallery_url.split(marker, 1)[1].split("/", 1)[0].strip()
    return ""


def finalize_pixhost_galleries(galleries: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """Finalize registered Pixhost galleries (worker thread); returns activity lines."""
    finalization_events = []
    for gal in galleries:
        gallery_hash = str(gal.get("gallery_hash", "") or "")
        gallery_name = str(gal.get("gallery_name", "") or gallery_hash)
        try:
            ok = api.finalize_pixhost_gallery(
                gal.get("gallery_upload_hash", ""),
                gal.get("gallery_hash", ""),
            )
            if ok:
                finalization_events.append(
                    (
                        f"Pixhost gallery finalized: {gallery_name} ({gallery_hash}).",
                        "success",
                    )
                )
            else:
                finalization_events.append(
                    (
                        f"Pixhost gallery finalization failed: {gallery_name} ({gallery_hash}).",
                        "error",
                    )
                )
        except Exception as e:
            logger.error(f"Pixhost finalize error: {e}")
            finalization_events.append(
                (
                    f"Pixhost gallery finalization error for {gallery_name} ({gallery_hash}): {e}",
                    "error",
                )
            )
    return finalization_events
