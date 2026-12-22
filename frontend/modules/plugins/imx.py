# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

# modules/plugins/imx.py
"""
IMX.to plugin - Schema-based implementation.

Uploads run through the Go sidecar's transport; this plugin builds each
upload request and reads IMX's JSON answer (the Python upload path). It also
manages the UI and gallery creation.
"""

import dataclasses
import urllib.parse
from typing import Dict, Any, List
from .base import ImageHostPlugin
from . import helpers
from .. import config as app_config
from ..imx_api import (
    ImxApiError,
    can_seed_gallery,
    create_gallery_with_image,
    require_upload_credentials,
)
from ..upload_results import UploadResult, json_parser_options, parse_json_upload
from loguru import logger

# How IMX's upload API answers; shared by the legacy spec and the Python parser.
RESPONSE_PARSER = {
    "type": "json",
    "url_path": "data.image_url",
    "thumb_path": "data.thumbnail_url",
    "status_path": "status",
    "success_value": "success",
}


def canonical_thumbnail_url(thumb_url: str) -> str:
    """Return IMX thumbnail URLs in the durable image.imx.to/u/t form."""
    thumb_url = str(thumb_url or "").strip()
    if not thumb_url:
        return ""

    parsed = urllib.parse.urlsplit(thumb_url)
    if parsed.hostname == "i.imx.to" and parsed.path.startswith("/t/"):
        return urllib.parse.urlunsplit(
            ("https", "image.imx.to", "/u" + parsed.path, parsed.query, parsed.fragment)
        )
    return thumb_url


class ImxPlugin(ImageHostPlugin):
    """IMX.to image hosting plugin using schema-based UI."""

    @property
    def id(self) -> str:
        return "imx.to"

    @property
    def name(self) -> str:
        return "IMX.to"

    @property
    def metadata(self) -> Dict[str, Any]:
        """Plugin metadata for IMX.to"""
        return {
            "version": app_config.APP_VERSION,
            "author": "Connie's Uploader Team",
            "description": "Upload images to IMX.to with gallery support, multiple thumbnail formats, and API-based uploads",
            "website": "https://imx.to",
            "implementation": "python",  # Python upload path; the sidecar is its transport
            "features": {
                "galleries": True,
                "covers": True,
                "authentication": "required",
                "direct_links": True,
                "custom_thumbnails": True,
                "thumbnail_formats": True,  # Fixed Width, Height, Proportional, Square
            },
            "credentials": [
                {
                    "key": "imx_api",
                    "label": "API Key",
                    "required": True,
                    "description": "Required for gallery management and the IMX API transport",
                },
                {
                    "key": "imx_user",
                    "label": "Username",
                    "required": True,
                    "description": "Required before uploading to IMX.to",
                },
                {
                    "key": "imx_pass",
                    "label": "Password",
                    "required": True,
                    "secret": True,
                    "description": "Required before uploading to IMX.to",
                },
            ],
            "limits": {
                "max_file_size": 50 * 1024 * 1024,  # 50MB
                "allowed_formats": [".jpg", ".jpeg", ".png", ".gif", ".webp"],
                "rate_limit": "API rate limited (handled by service)",
                "max_resolution": (15000, 15000),
                "min_resolution": (1, 1),
            },
        }

    @property
    def settings_schema(self) -> List[Dict[str, Any]]:
        """Declarative UI schema for IMX settings."""
        return [
            {
                "type": "dropdown",
                "key": "thumbnail_size",
                "label": "Thumbnail Size",
                "values": ["100", "150", "180", "250", "300", "600"],
                "default": "180",
                "required": True,
            },
            {
                "type": "dropdown",
                "key": "thumbnail_format",
                "label": "Thumbnail Format",
                "values": ["Fixed Width", "Fixed Height", "Proportional", "Square"],
                "default": "Fixed Width",
                "required": True,
            },
            {
                "type": "inline_group",
                "fields": [
                    {"type": "label", "text": "Auto Covers:", "width": 100},
                    {
                        "type": "dropdown",
                        "key": "cover_count",
                        "values": [str(i) for i in range(11)],
                        "default": "0",
                        "width": 80,
                    },
                ],
            },
            {
                "type": "checkbox",
                "key": "save_links",
                "label": "Save Links.txt",
                "default": False,
                "advanced": True,
            },
            {
                "type": "separator",
                "advanced": True,
            },
            {
                "type": "text",
                "key": "gallery_id",
                "label": "Gallery ID (Optional)",
                "default": "",
                "placeholder": "Leave blank for auto-gallery",
                "advanced": True,
            },
        ]

    def validate_configuration(self, config: Dict[str, Any]) -> List[str]:
        """Custom validation for IMX configuration."""
        errors = []
        helpers.validate_cover_count(config, errors)
        return errors

    def prepare_group(
        self, group, config: Dict[str, Any], context: Dict[str, Any], creds: Dict[str, Any]
    ) -> None:
        """
        Prepare group for upload.
        Handles both Auto-Gallery creation and Manual Gallery configuration.
        """
        require_upload_credentials(creds)
        # One API request creates the gallery and uploads its first real image.
        # Remaining uploads receive the returned gallery_id from UploadManager.
        if config.get("auto_gallery"):
            if getattr(group, "gallery_service", "") == self.id and getattr(
                group, "gallery_id", ""
            ):
                config["gallery_id"] = group.gallery_id
                return  # Retry/selected batch: keep the already-created gallery.
            files = context.get("pending_files", [])
            if not files:
                raise ImxApiError("No pending image is available to create the IMX gallery.")
            cancel_event = context.get("cancel_event")
            if cancel_event is not None and cancel_event.is_set():
                raise ImxApiError("IMX gallery creation cancelled before upload.")
            # The gallery-creating upload takes JPG, PNG, or GIF only; other
            # allowed types (such as .webp) upload into the gallery afterwards.
            first_file = next((path for path in files if can_seed_gallery(path)), None)
            if first_file is None:
                raise ImxApiError(
                    "IMX creates a gallery from a JPG, PNG, or GIF image, and this batch "
                    "has none. Add one, or turn off auto-gallery for this batch."
                )
            first_config = config.copy()
            if first_file in context.get("cover_files", []):
                first_config["thumbnail_size"] = "600"
            spec = self.build_http_request(first_file, first_config, creds)
            fields = {
                k: v["value"] for k, v in spec["multipart_fields"].items() if v["type"] == "text"
            }
            result = create_gallery_with_image(
                creds.get("imx_api", ""), group.title, first_file, fields=fields
            )
            group.gallery_id = result.gallery_id
            group.gallery_name = result.gallery_name
            group.gallery_url = f"https://imx.to/g/{result.gallery_id}"
            group.gallery_service = self.id
            config["gallery_id"] = result.gallery_id
            context.setdefault("completed_uploads", []).append(
                (first_file, result.image_url, result.thumbnail_url)
            )
            logger.info(f"Created IMX gallery for batch: {group.title} (ID: {result.gallery_id})")

        # 2. Handle Manual Gallery (if not using auto-gallery)
        # Ensure config has 'gallery_id' set if it was manually provided
        elif config.get("gallery_id"):
            manual_gid = config.get("gallery_id", "").strip()
            logger.info(f"Using manual gallery ID: {manual_gid}")

    def build_http_request(
        self, file_path: str, config: Dict[str, Any], creds: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Build HTTP request specification for IMX.to upload.
        """
        require_upload_credentials(creds)
        # Map thumbnail size to IMX API ID
        size_map = {"100": "1", "150": "6", "180": "2", "250": "3", "300": "4", "600": "5"}
        thumb_size_raw = config.get("thumbnail_size") or config.get("imx_thumb")
        thumb_size_value = str(thumb_size_raw) if thumb_size_raw else "180"
        thumb_size = size_map.get(thumb_size_value, "2")

        # Map thumbnail format to IMX API ID
        format_map = {"Fixed Width": "1", "Fixed Height": "4", "Proportional": "2", "Square": "3"}
        thumb_format_raw = config.get("thumbnail_format") or config.get("imx_format")
        thumb_format_value = str(thumb_format_raw) if thumb_format_raw else "Fixed Width"
        thumb_format = format_map.get(thumb_format_value, "1")

        # Build multipart fields
        multipart_fields = {
            "image": {"type": "file", "value": file_path},
            "format": {"type": "text", "value": "json"},
            "adult": {"type": "text", "value": "1"},
            "upload_type": {"type": "text", "value": "file"},
            "simple_upload": {"type": "text", "value": "Upload"},
            "thumbnail_size": {"type": "text", "value": thumb_size},
            "thumb_size_container": {"type": "text", "value": thumb_size},  # Legacy name fix
            "thumbnail_format": {"type": "text", "value": thumb_format},
        }

        # Add gallery ID if specified.
        gallery_id = self._gallery_id_from_config(config)
        if gallery_id:
            multipart_fields["gallery_id"] = {"type": "text", "value": gallery_id}

        return {
            "url": "https://api.imx.to/v1/upload.php",
            "method": "POST",
            "headers": {
                "X-API-Key": creds.get("imx_api", ""),
            },
            "multipart_fields": multipart_fields,
            "response_parser": dict(RESPONSE_PARSER),
        }

    # --- Python upload path ---

    def build_raw_upload_request(
        self,
        file_path: str,
        config: Dict[str, Any],
        session_values: Dict[str, str],
        creds: Dict[str, Any],
    ) -> Dict[str, Any]:
        """The same request as the legacy spec: IMX's upload needs no session."""
        return helpers.raw_request_from_spec(self.build_http_request(file_path, config, creds))

    def parse_upload_response(
        self, file_path, response, transport, session_values, session_state
    ) -> UploadResult:
        result = parse_json_upload(
            response,
            file_path=file_path,
            secrets=session_state.secrets,
            **json_parser_options(RESPONSE_PARSER),
        )
        if not result.ok:
            return result
        return dataclasses.replace(result, thumb=canonical_thumbnail_url(result.thumb))

    @staticmethod
    def _gallery_id_from_config(config: Dict[str, Any]) -> str:
        for key in ("gallery_id", "selected_gallery_id", "imx_gallery_id"):
            value = str(config.get(key) or "").strip()
            if value:
                return value
        return ""

    def initialize_session(self, config: Dict[str, Any], creds: Dict[str, Any]) -> Dict[str, Any]:
        return {}

    def upload_file(
        self,
        file_path: str,
        group,
        config: Dict[str, Any],
        context: Dict[str, Any],
        progress_callback,
    ):
        pass
