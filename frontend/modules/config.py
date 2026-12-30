# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

# modules/config.py
import sys
import re
from loguru import logger
import os

# --- Version ---
APP_VERSION = "4.0.0"
USER_AGENT = f"ConniesUploader/{APP_VERSION}"

# --- Constants ---
TURBO_SERVICE_ID = "turboimagehost"
TURBO_RETIRED_MESSAGE = "TurboImageHost has retired. Choose another image host to upload."

PIXHOST_SERVICE_ID = "pixhost.cc"
PIXHOST_LEGACY_SERVICE_ID = "pixhost.to"
PIXHOST_SERVICE_ALIASES = (PIXHOST_SERVICE_ID, PIXHOST_LEGACY_SERVICE_ID)
PIXHOST_BASE_URL = "https://pixhost.cc"
PIXHOST_API_BASE_URL = "https://api.pixhost.cc"

IMX_URL = "https://api.imx.to/v1/upload.php"
PIX_URL = f"{PIXHOST_API_BASE_URL}/images"
PIX_COVERS_URL = f"{PIXHOST_API_BASE_URL}/covers"
PIX_GALLERIES_URL = f"{PIXHOST_API_BASE_URL}/galleries"
IMX_LOGIN_URL = "https://imx.to/login.php"
IMX_DASHBOARD_URL = "https://imx.to/user/dashboard"
IMX_GALLERY_ADD_URL = "https://imx.to/user/gallery/add"
IMX_GALLERY_EDIT_URL = "https://imx.to/user/gallery/edit"


# VIPR Constants
VIPR_HOME_URL = "https://vipr.im/"
VIPR_LOGIN_URL = "https://vipr.im/"
VIPR_AJAX_URL = "https://vipr.im/"

# IMAGEBAM Constants
IMAGEBAM_HOME_URL = "https://www.imagebam.com/"
IMAGEBAM_LOGIN_URL = "https://www.imagebam.com/auth/login"
IMAGEBAM_SESSION_URL = "https://www.imagebam.com/upload/session"
IMAGEBAM_UPLOAD_URL = "https://www.imagebam.com/upload"
IMAGEBAM_GALLERIES_URL = "https://www.imagebam.com/my/galleries"


# Historical page links and thumbnail links may use different subdomains.
_TURBO_LINK = re.compile(r"(?<![\w-])(?:turboimagehost\.com|turboimg\.net)(?![\w-]|\.[\w-])", re.I)


def has_turbo_link(text: str) -> bool:
    """Flag retired domains locally without opening any stored URL."""
    return bool(_TURBO_LINK.search(text or ""))


def normalize_service_id(service_id: str) -> str:
    service_id = str(service_id or "").strip()
    if service_id.casefold() in {
        TURBO_SERVICE_ID,
        "turboimagehost.com",
        "www.turboimagehost.com",
        "turbo",
    }:
        return TURBO_SERVICE_ID
    if service_id == PIXHOST_LEGACY_SERVICE_ID:
        return PIXHOST_SERVICE_ID
    return service_id


def normalize_pixhost_url(url: str) -> str:
    url = str(url or "").strip()
    if not url:
        return ""
    return (
        url.replace("https://pixhost.to", PIXHOST_BASE_URL)
        .replace("http://pixhost.to", PIXHOST_BASE_URL)
        .replace("https://api.pixhost.to", PIXHOST_API_BASE_URL)
        .replace("http://api.pixhost.to", PIXHOST_API_BASE_URL)
    )


SUPPORTED_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp")
# Alias for backward compatibility - centralized extension validation
VALID_EXTENSIONS = SUPPORTED_EXTENSIONS
USER_DATA_DIR = os.path.join(os.path.expanduser("~"), ".conniesuploader")
SETTINGS_FILE = os.path.join(USER_DATA_DIR, "user_settings.json")
LEGACY_SETTINGS_FILE = os.path.abspath("user_settings.json")
CRASH_LOG_FILE = os.environ.get("CONNIESUPLOADER_CRASH_LOG_FILE", "crash_log.log")
UI_THUMB_SIZE = (40, 40)

# Upload Configuration
# DEFAULT_THREAD_COUNT is the primary simultaneous-file upload limit (legacy "threads").
DEFAULT_THREAD_COUNT = 5
MIN_THREAD_COUNT = 1
MAX_THREAD_COUNT = 10
MAX_SERVICE_THREAD_COUNT = MAX_THREAD_COUNT
# Outer sidecar job-pool size (multiple groups / cover+standard jobs). Does not
# force sequential file uploads when set to 1.
DEFAULT_WORKER_COUNT = 8
MIN_WORKER_COUNT = 1
MAX_WORKER_COUNT = 16
DEFAULT_UPLOAD_TIMEOUT = 120  # seconds

# Thread Pool Configuration
IMPORT_WORKERS = 2
THUMBNAIL_WORKERS = 4
GO_WORKER_POOL_SIZE = 8

# Auto-Post Configuration
POST_COOLDOWN_SECONDS = 1.5

# Sidecar Configuration
SIDECAR_RESTART_DELAY_SECONDS = 2  # Initial restart delay before exponential backoff
SIDECAR_MAX_RESTARTS = 5  # Maximum restart attempts before giving up

# File Size Limits (in bytes)
# App-wide per-file cap, shared with the Go sidecar (core.MaxUploadFileSize).
# Host plugins may declare a lower limits["max_file_size"]; preflight uses that.
MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MiB = 104,857,600 bytes
MAX_FILENAME_LENGTH = 255
MAX_SCAN_FILES = 1000  # Maximum images accepted from a single scan/batch

# Keyring Services
KEYRING_SERVICE_API = "ImageUploader:imx_api_key"
KEYRING_SERVICE_USER = "ImageUploader:imx_username"
KEYRING_SERVICE_PASS = "ImageUploader:imx_password"
KEYRING_SERVICE_VIPR_USER = "ImageUploader:vipr_username"
KEYRING_SERVICE_VIPR_PASS = "ImageUploader:vipr_password"
KEYRING_SERVICE_IB_USER = "ImageUploader:imagebam_username"
KEYRING_SERVICE_IB_PASS = "ImageUploader:imagebam_password"
KEYRING_SERVICE_IMGUR_CLIENT_ID = "ImageUploader:imgur_client_id"
KEYRING_SERVICE_IMGUR_ACCESS_TOKEN = "ImageUploader:imgur_access_token"
# NEW: ViperGirls Forum Credentials
KEYRING_SERVICE_VG_USER = "ImageUploader:vipergirls_username"
KEYRING_SERVICE_VG_PASS = "ImageUploader:vipergirls_password"

# --- Logging Setup ---
logger.remove()
# Only log to stderr if it exists (fixes EXE crash)
if sys.stderr:
    logger.add(sys.stderr, level="INFO")
# Explorer and read-only application folders can supply an unwritable
# working directory. Keep logging best-effort so the window can still open.
for _log_path in dict.fromkeys((CRASH_LOG_FILE, os.path.join(USER_DATA_DIR, "crash_log.log"))):
    try:
        logger.add(
            _log_path,
            rotation="1 MB",
            retention="10 days",
            level="DEBUG",
            backtrace=True,
            # Keep local variables, including account secrets, out of exceptions.
            diagnose=False,
        )
    except OSError:
        continue
    CRASH_LOG_FILE = _log_path
    break
else:
    logger.warning("Could not open the application log.")


def natural_sort_key(s: str):
    # Only ASCII 0-9 runs are numbers: str.isdigit() also accepts characters
    # such as "²" that int() cannot parse. re.split with one capture group puts
    # the captured digit runs at the odd indexes.
    return [
        int(text) if index % 2 else text.lower()
        for index, text in enumerate(re.split(r"([0-9]+)", s))
    ]


def resource_path(relative_path):
    """Get absolute path to resource, works for dev and for PyInstaller"""
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)
