# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""
Pixhost.cc plugin - Schema-based implementation with Go sidecar uploads.

Uploads run through the Go sidecar's transport; this plugin builds each
upload request and reads Pixhost's JSON answer (the Python upload path).
It also manages UI, configuration validation, and gallery coordination.
"""

from typing import Dict, Any, List
from .base import ImageHostPlugin
from . import helpers
from .. import api, config as app_config
from ..upload_results import UploadResult, json_parser_options, parse_json_upload
from loguru import logger

# Pixhost has no status field: an answer without show_url (or a non-2xx one)
# is a failure, reported with the host's error message. Shared by the legacy
# spec and the Python parser.
RESPONSE_PARSER = {
    "type": "json",
    "url_path": "show_url",
    "thumb_path": "th_url",
}


class PixhostPlugin(ImageHostPlugin):
    """Pixhost.cc image hosting plugin using schema-based UI."""

    @property
    def id(self) -> str:
        return app_config.PIXHOST_SERVICE_ID

    @property
    def name(self) -> str:
        return "Pixhost.cc"

    @property
    def metadata(self) -> Dict[str, Any]:
        """Plugin metadata for Pixhost.cc"""
        return {
            "version": app_config.APP_VERSION,
            "author": "Connie's Uploader Team",
            "description": (
                "Upload images to Pixhost.cc with gallery support and cover image handling"
            ),
            "website": app_config.PIXHOST_BASE_URL,
            "implementation": "python",  # Python upload path; the sidecar is its transport
            "features": {
                "galleries": True,
                "covers": True,
                "authentication": "none",
                "direct_links": True,
                "custom_thumbnails": True,
            },
            "credentials": [],  # No credentials required
            "limits": {
                "max_file_size": 10 * 1024 * 1024,
                "allowed_formats": [".jpg", ".jpeg", ".png", ".gif"],
                "rate_limit": "Unlimited (respectful use)",
                "max_resolution": (15000, 15000),
                "min_resolution": (1, 1),
            },
        }

    @property
    def settings_schema(self) -> List[Dict[str, Any]]:
        """
        Declarative UI schema for Pixhost settings.
        """
        return [
            {
                "type": "dropdown",
                "key": "content_type",
                "label": "Content Type",
                "values": ["Safe", "Adult"],
                "default": "Safe",
                "required": True,
                "help": "Content rating for uploaded images",
            },
            {
                "type": "dropdown",
                "key": "thumbnail_size",
                "label": "Thumbnail Size",
                "values": ["150", "200", "250", "300", "350", "400", "450", "500"],
                "default": "200",
                "required": True,
                "help": "Size of thumbnail images in pixels",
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
                "help": "Save upload links to a text file",
                "advanced": True,
            },
            {
                "type": "separator",
                "advanced": True,
            },
            {
                "type": "text",
                "key": "gallery_hash",
                "label": "Gallery Hash (Optional)",
                "default": "",
                "placeholder": "Leave blank for auto-gallery",
                "help": "Existing gallery hash to upload to",
                "advanced": True,
            },
        ]

    def validate_configuration(self, config: Dict[str, Any]) -> List[str]:
        """
        Custom validation for Pixhost configuration.
        """
        errors = []

        # Validate gallery hash format if provided (using helper)
        gallery_hash = config.get("gallery_hash", "")
        helpers.validate_gallery_id(gallery_hash, errors, alphanumeric=True)

        # Convert cover_count to int for storage (using helper)
        helpers.validate_cover_count(config, errors)

        return errors

    # --- Upload Implementation (Go Sidecar Handles Uploads) ---

    def build_http_request(
        self, file_path: str, config: Dict[str, Any], creds: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Build HTTP request specification for Pixhost.cc upload.
        """
        # Map content type to Pixhost API value
        # Support both schema key ("content_type") and UI key ("pix_content")
        raw_content = config.get("content_type") or config.get("pix_content", "Safe")
        content_type = "1" if raw_content == "Adult" else "0"

        # Get thumbnail size with type coercion (UI may pass int or str)
        # Support both schema key ("thumbnail_size") and UI key ("pix_thumb")
        thumb_size = str(config.get("thumbnail_size") or config.get("pix_thumb", "200"))

        # Build multipart fields
        multipart_fields = {
            "img": {"type": "file", "value": file_path},
            "content_type": {"type": "text", "value": content_type},
            "max_th_size": {"type": "text", "value": thumb_size},
        }

        # Add gallery hash if specified
        gallery_hash = config.get("gallery_hash", "").strip()
        if gallery_hash:
            multipart_fields["gallery_hash"] = {"type": "text", "value": gallery_hash}

        gallery_upload_hash = config.get("gallery_upload_hash", "").strip()
        if gallery_upload_hash:
            multipart_fields["gallery_upload_hash"] = {
                "type": "text",
                "value": gallery_upload_hash,
            }

        return {
            "url": f"{app_config.PIXHOST_API_BASE_URL}/images",
            "method": "POST",
            "headers": {"Accept": "application/json"},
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
        """The same request as the legacy spec: Pixhost's upload needs no session."""
        return helpers.raw_request_from_spec(self.build_http_request(file_path, config, creds))

    def parse_upload_response(
        self, file_path, response, transport, session_values, session_state
    ) -> UploadResult:
        return parse_json_upload(
            response,
            file_path=file_path,
            secrets=session_state.secrets,
            **json_parser_options(RESPONSE_PARSER),
        )

    def initialize_session(self, config: Dict[str, Any], creds: Dict[str, Any]) -> Dict[str, Any]:
        """Stub - Go sidecar handles session initialization."""
        return {}

    def prepare_group(
        self, group, config: Dict[str, Any], context: Dict[str, Any], creds: Dict[str, Any]
    ) -> None:
        """
        Prepare group for upload.

        Handles both Auto-Gallery creation and Manual Gallery configuration.
        """
        # 1. Handle Auto-Gallery (One Gallery Per Folder)
        if config.get("auto_gallery"):
            clean_title = group.title.replace("[", "").replace("]", "").strip()
            new_data = api.create_pixhost_gallery(clean_title)

            if new_data:
                # Store gallery info on the group object
                group.pix_data = new_data
                group.gallery_id = new_data.get("gallery_hash", "")
                group.gallery_name = new_data.get("gallery_name") or clean_title
                group.gallery_url = new_data.get("gallery_url", "")
                group.gallery_service = app_config.PIXHOST_SERVICE_ID
                group.gallery_upload_hash = new_data.get("gallery_upload_hash", "")

                # Store gallery_hash in config so it's used for uploads
                config["gallery_hash"] = group.gallery_id
                config["gallery_upload_hash"] = new_data.get("gallery_upload_hash", "")

                # Add to context for finalization by UploadManager
                if "created_galleries" not in context:
                    context["created_galleries"] = []
                context["created_galleries"].append(
                    {
                        **new_data,
                        "gallery_name": group.gallery_name,
                        "gallery_url": group.gallery_url,
                    }
                )

                logger.info(f"Created Pixhost gallery: {clean_title}")
            else:
                logger.warning(f"Failed to create gallery for: {group.title}")

        # 2. Handle Manual Gallery (if not using auto-gallery or if creation failed)
        # The UI sends 'pix_gallery_hash', but the uploader needs 'gallery_hash'
        if not config.get("gallery_hash"):
            manual_hash = config.get("pix_gallery_hash", "").strip()
            if manual_hash:
                config["gallery_hash"] = manual_hash
                logger.info(f"Using manual gallery hash: {manual_hash}")

    def upload_file(
        self,
        file_path: str,
        group,
        config: Dict[str, Any],
        context: Dict[str, Any],
        progress_callback,
    ):
        """Stub - Go sidecar handles file uploads via build_http_request()."""
        pass

    def finalize_batch(self, context: Dict[str, Any]) -> None:
        """Stub - Go sidecar handles batch finalization."""
        pass
