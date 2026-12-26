# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Credential management for image hosting services."""

import keyring
from typing import Dict
from modules import config


class CredentialsManager:
    """Manage host and forum credentials through the system keyring."""

    # Service credential schema - defines all credential fields for each service
    SERVICE_CONFIGS = {
        "imx.to": {
            "label": "imx.to",
            "fields": [
                {
                    "key": "imx_api",
                    "label": "IMX API Key (required):",
                    "keyring_service": config.KEYRING_SERVICE_API,
                    "keyring_username": "api",
                    "show": "*",
                    "section": "Gallery Management / API",
                },
                {
                    "key": "imx_user",
                    "label": "Username (required for uploads):",
                    "keyring_service": config.KEYRING_SERVICE_USER,
                    "keyring_username": "user",
                    "section": "Uploads",
                },
                {
                    "key": "imx_pass",
                    "label": "Password (required for uploads):",
                    "keyring_service": config.KEYRING_SERVICE_PASS,
                    "keyring_username": "pass",
                    "show": "*",
                    "section": "Uploads",
                },
            ],
        },
        "ViperGirls": {
            "label": "ViperGirls",
            "fields": [
                {
                    "key": "vg_user",
                    "label": "Username:",
                    "keyring_service": config.KEYRING_SERVICE_VG_USER,
                    "keyring_username": "user",
                    "section": "Forum Credentials",
                },
                {
                    "key": "vg_pass",
                    "label": "Password:",
                    "keyring_service": config.KEYRING_SERVICE_VG_PASS,
                    "keyring_username": "pass",
                    "show": "*",
                    "section": "Forum Credentials",
                },
            ],
        },
        "Turbo": {
            "label": "Turbo",
            "fields": [
                {
                    "key": "turbo_user",
                    "label": "Username:",
                    "keyring_service": "ImageUploader:turbo_user",
                    "keyring_username": "user",
                },
                {
                    "key": "turbo_pass",
                    "label": "Password:",
                    "keyring_service": "ImageUploader:turbo_pass",
                    "keyring_username": "pass",
                    "show": "*",
                },
            ],
        },
        "Vipr": {
            "label": "Vipr",
            "fields": [
                {
                    "key": "vipr_user",
                    "label": "Username:",
                    "keyring_service": config.KEYRING_SERVICE_VIPR_USER,
                    "keyring_username": "user",
                },
                {
                    "key": "vipr_pass",
                    "label": "Password:",
                    "keyring_service": config.KEYRING_SERVICE_VIPR_PASS,
                    "keyring_username": "pass",
                    "show": "*",
                },
            ],
        },
        "ImageBam": {
            "label": "ImageBam",
            "fields": [
                {
                    "key": "imagebam_user",
                    "label": "Email/User:",
                    "keyring_service": config.KEYRING_SERVICE_IB_USER,
                    "keyring_username": "user",
                },
                {
                    "key": "imagebam_pass",
                    "label": "Password:",
                    "keyring_service": config.KEYRING_SERVICE_IB_PASS,
                    "keyring_username": "pass",
                    "show": "*",
                },
            ],
        },
        "Imgur": {
            "label": "Imgur",
            "fields": [
                {
                    "key": "imgur_client_id",
                    "label": "Client ID:",
                    "keyring_service": config.KEYRING_SERVICE_IMGUR_CLIENT_ID,
                    "keyring_username": "client_id",
                    "section": "API",
                },
                {
                    "key": "imgur_access_token",
                    "label": "Access Token:",
                    "keyring_service": config.KEYRING_SERVICE_IMGUR_ACCESS_TOKEN,
                    "keyring_username": "access_token",
                    "show": "*",
                    "section": "API",
                },
            ],
        },
    }

    @classmethod
    def load_all_credentials(cls) -> Dict[str, str]:
        """Load credentials for all services from system keyring.

        Returns:
            Dictionary mapping credential keys to values
        """
        creds = {}
        for service_config in cls.SERVICE_CONFIGS.values():
            for field in service_config["fields"]:
                value = keyring.get_password(field["keyring_service"], field["keyring_username"])
                creds[field["key"]] = value or ""
        return creds

    @classmethod
    def save_all_credentials(cls, creds: Dict[str, str]) -> None:
        """Save credentials for all services to system keyring.

        Args:
            creds: Dictionary mapping credential keys to values
        """
        for service_config in cls.SERVICE_CONFIGS.values():
            for field in service_config["fields"]:
                key = field["key"]
                if key in creds:
                    keyring.set_password(
                        field["keyring_service"],
                        field["keyring_username"],
                        creds[key].strip(),
                    )
