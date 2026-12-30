# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Shared mapping between host schemas and the desktop settings file."""

from . import config

SERVICE_ALIASES = {
    "imx.to": {
        "thumbnail_size": "imx_thumb",
        "thumbnail_format": "imx_format",
        "cover_count": "imx_cover_count",
        "save_links": "imx_links",
        "gallery_id": "imx_gallery_id",
    },
    config.PIXHOST_SERVICE_ID: {
        "content_type": "pix_content",
        "thumbnail_size": "pix_thumb",
        "cover_count": "pix_cover_count",
        "save_links": "pix_links",
        "gallery_hash": "pix_gallery_hash",
    },
    # Keep decoding pre-retirement profiles even after the upload plugin is gone.
    config.TURBO_SERVICE_ID: {
        "content_type": "turbo_content",
        "thumbnail_size": "turbo_thumb",
        "cover_count": "turbo_cover_count",
        "save_links": "turbo_links",
        "gallery_id": "turbo_gallery_id",
    },
    "vipr.im": {
        "thumbnail_size": "vipr_thumb",
        "cover_count": "vipr_cover_count",
        "save_links": "vipr_links",
        "vipr_gallery_name": "vipr_gallery_name",
        "vipr_gal_id": "vipr_gal_id",
    },
    "imagebam.com": {
        "content_type": "imagebam_content",
        "thumbnail_size": "imagebam_thumb",
        "gallery_id": "imagebam_gallery_id",
        "save_links": "imagebam_links",
    },
    "imgur.com": {
        "thumbnail_size": "imgur_thumb",
        "content_type": "imgur_content",
        "save_links": "imgur_links",
        "album_id": "imgur_album_id",
        "title": "imgur_title",
    },
}


def restore_host_aliases(data):
    """Scope legacy plain fields to their original owner before applying defaults."""
    service = config.normalize_service_id(data.get("service", ""))
    for key, alias in SERVICE_ALIASES.get(service, {}).items():
        if key in data:
            data.setdefault(alias, data[key])
    # Some old profiles store the last pick only in unscoped fields. Retain
    # it before switching hosts clears those fields for the next upload.
    if service == config.TURBO_SERVICE_ID:
        picks = data.get("selected_gallery_by_service", {})
        fields = {
            key: data["selected_gallery_" + key]
            for key in ("id", "name", "url", "upload_hash")
            if "selected_gallery_" + key in data
        }
        if (
            fields
            and isinstance(picks, dict)
            and not any(config.normalize_service_id(host) == service for host in picks)
        ):
            fields.setdefault("id", data.get("turbo_gallery_id", ""))
            data["selected_gallery_by_service"] = {**picks, service: {"service": service, **fields}}


def upload_settings(settings):
    """Exclude retired profile data even when a caller passes saved preferences directly."""
    cfg = {key: value for key, value in settings.items() if not key.startswith("turbo_")}
    cfg.pop("qt_anonymous_hosts", None)
    selections = cfg.get("selected_gallery_by_service")
    if isinstance(selections, dict):
        cfg["selected_gallery_by_service"] = {
            host: record
            for host, record in selections.items()
            if config.normalize_service_id(host) != config.TURBO_SERVICE_ID
            and isinstance(record, dict)
            and config.normalize_service_id(record.get("service")) != config.TURBO_SERVICE_ID
        }
    return cfg


def settings_for_service(settings, service_id):
    """A plain schema key belongs only to the host selected when it was saved."""
    service_id = config.normalize_service_id(service_id)
    values = dict(settings or {})
    saved_service = config.normalize_service_id(values.get("service", ""))
    for schema_key, legacy_key in SERVICE_ALIASES.get(service_id, {}).items():
        if legacy_key in values:
            values[schema_key] = values[legacy_key]
        elif saved_service != service_id:
            values.pop(schema_key, None)
    return values
