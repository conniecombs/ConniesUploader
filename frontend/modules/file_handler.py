# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""File handling utilities for image processing and validation."""

from __future__ import annotations

import base64
import io
import os
import re
from pathlib import Path
from typing import Iterable, List, Literal, Optional, Tuple, Union

from PIL import Image
from loguru import logger

from modules import config
from modules.exceptions import InvalidFileException
from modules.sidecar import SidecarBridge

VALID_EXTENSIONS = config.VALID_EXTENSIONS
MAX_SCAN_FILES = getattr(config, "MAX_SCAN_FILES", 1000)
FolderMode = Literal["single", "recursive", "immediate"]


def validate_file_extension(file_path: str) -> bool:
    """Validate that a file has a supported image extension."""
    filename = os.path.basename(file_path)
    if not filename.lower().endswith(VALID_EXTENSIONS):
        supported = ", ".join(VALID_EXTENSIONS)
        raise InvalidFileException(
            f"File '{filename}' has an unsupported format. Supported formats: {supported}"
        )
    return True


def validate_regular_file(file_path: str) -> bool:
    """Validate that a path points to a regular, non-symlink file."""
    path = Path(file_path)
    try:
        if path.is_symlink():
            raise InvalidFileException(f"File '{path.name}' is a symlink and is not allowed.")
        if not path.is_file():
            raise InvalidFileException(f"Path '{path}' is not a regular file.")
    except OSError as exc:
        raise InvalidFileException(f"Could not validate file '{path}': {exc}") from exc
    return True


def validate_file_size(file_path: str, max_size: int = None) -> bool:
    """Validate that a file is not too large.

    This intentionally fails closed when file metadata cannot be read. Allowing
    files through after an OSError can admit broken paths, special files, or
    permission-protected files into later image processing/upload code.
    """
    if max_size is None:
        max_size = config.MAX_FILE_SIZE

    validate_regular_file(file_path)

    try:
        file_size = os.path.getsize(file_path)
    except OSError as exc:
        raise InvalidFileException(
            f"Could not check file size for '{os.path.basename(file_path)}': {exc}"
        ) from exc

    if file_size > max_size:
        max_size_mb = max_size / (1024 * 1024)
        file_size_mb = file_size / (1024 * 1024)
        raise InvalidFileException(
            f"File '{os.path.basename(file_path)}' is too large "
            f"({file_size_mb:.1f}MB). Maximum allowed size is {max_size_mb:.1f}MB."
        )
    return True


def format_file_size(size_bytes: Union[int, float]) -> str:
    """Format a byte count with up to two decimal places."""
    try:
        size = max(0, int(size_bytes))
    except (TypeError, ValueError):
        size = 0

    units = ("B", "KB", "MB", "GB", "TB")
    value = float(size)
    unit_index = 0
    while value >= 1024 and unit_index < len(units) - 1:
        value /= 1024.0
        unit_index += 1

    if units[unit_index] == "B":
        return f"{size} B"
    # 1048575 bytes is 1023.999 KB, which rounds to "1024.00": show "1 MB" instead.
    if round(value, 2) >= 1024 and unit_index < len(units) - 1:
        value /= 1024.0
        unit_index += 1
    amount = f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{amount} {units[unit_index]}"


def total_file_size(file_paths: Iterable[str]) -> int:
    """Return the readable regular-file bytes for a batch of paths."""
    total = 0
    for file_path in file_paths:
        try:
            path = Path(file_path)
            if path.is_symlink() or not path.is_file():
                continue
            total += path.stat().st_size
        except (OSError, TypeError, ValueError) as exc:
            logger.warning(f"Skipping unreadable file size for {file_path}: {exc}")
    return total


def format_file_collection_size(file_paths: Iterable[str]) -> str:
    """Format the combined size of readable files in a batch."""
    return format_file_size(total_file_size(file_paths))


def canonical_path(file_path: str) -> str:
    """Return the single path form used for queued files (symlinks resolved).

    Folder scans and dropped files must agree on it, or the same image reached
    through a symlinked folder is queued twice.
    """
    try:
        return str(Path(file_path).resolve())
    except (OSError, RuntimeError):
        return os.path.abspath(file_path)


def _validate_media_file(file_path: str, validate_size: bool) -> None:
    """Raise InvalidFileException unless the path is a queueable image file."""
    validate_file_extension(file_path)
    validate_regular_file(file_path)
    if validate_size:
        validate_file_size(file_path)


def scan_inputs(inputs: Union[str, List[str]], validate_size: bool = True) -> List[str]:
    """Scan inputs (files or folders) and return valid image paths.

    Only unique image files that would be queued count towards MAX_SCAN_FILES.
    """
    if isinstance(inputs, str):
        inputs = [inputs]
    if not inputs:
        return []

    media_files: List[str] = []
    seen = set()

    def add(file_path: str) -> None:
        file_path = os.path.abspath(file_path)
        if file_path in seen:
            return
        if len(media_files) >= MAX_SCAN_FILES:
            raise InvalidFileException(
                f"Too many files selected. Maximum allowed per batch is {MAX_SCAN_FILES}."
            )
        seen.add(file_path)
        media_files.append(file_path)

    for item in inputs:
        if os.path.isfile(item):
            if item.lower().endswith(VALID_EXTENSIONS):
                _validate_media_file(item, validate_size)
                add(item)
        elif os.path.isdir(item):
            for file_path in get_files_from_directory(item, validate_size=validate_size):
                add(file_path)
        else:
            logger.warning(f"Skipping inaccessible path: {item}")

    return sorted(media_files)


def get_files_from_directory(
    directory: str,
    validate_size: bool = True,
    rejected: Optional[List[Tuple[str, str]]] = None,
) -> List[str]:
    """Recursively get all valid image files from a directory as one batch."""
    batches = get_folder_batches(directory, "single", validate_size, rejected)
    return batches.get(Path(), [])


def get_folder_batches(
    directory: str,
    mode: FolderMode,
    validate_size: bool = True,
    rejected: Optional[List[Tuple[str, str]]] = None,
    *,
    cancelled=None,
) -> dict[Path, List[str]]:
    """Walk once, grouping by relative folder, first subfolder, or selected root.

    Symlinked directories are not followed to avoid recursive loops and escaping
    the selected tree. Symlinked files are resolved and must stay inside it.

    An image file that cannot be used (too large, dangling symlink, unreadable)
    is skipped, not fatal for the folder; ``(path, reason)`` is appended to
    ``rejected`` when a list is given.
    """
    batches: dict[Path, List[str]] = {}
    over_limit = set()
    base_dir = Path(directory).resolve()

    if not base_dir.is_dir():
        logger.warning(f"Skipping non-directory path: {directory}")
        return batches

    try:
        for root, dirs, filenames in os.walk(base_dir, followlinks=False):
            if cancelled is not None and cancelled.is_set():
                return {}
            dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
            relative = Path(root).relative_to(base_dir)
            if mode == "recursive":
                batch = relative
            elif mode == "immediate" and relative.parts:
                batch = Path(relative.parts[0])
            else:
                batch = Path()
            if batch in over_limit:
                continue

            for filename in filenames:
                if cancelled is not None and cancelled.is_set():
                    return {}
                if not filename.lower().endswith(VALID_EXTENSIONS):
                    continue

                file_path = Path(root) / filename
                try:
                    resolved = Path(canonical_path(str(file_path)))
                    if not resolved.is_relative_to(base_dir):
                        logger.warning(f"Skipping path outside selected directory: {file_path}")
                        continue
                    _validate_media_file(str(resolved), validate_size)
                except (InvalidFileException, OSError, RuntimeError) as exc:
                    logger.warning(f"Skipping unusable file {file_path}: {exc}")
                    if rejected is not None:
                        rejected.append((str(file_path), str(exc)))
                    continue

                # Only files that would be queued count towards the limit.
                files = batches.setdefault(batch, [])
                if len(files) >= MAX_SCAN_FILES:
                    reason = f"Too many files found. Maximum allowed per batch is {MAX_SCAN_FILES}."
                    if mode == "single" or rejected is None:
                        raise InvalidFileException(reason)
                    # Reject the entire oversized batch but keep independent siblings.
                    rejected.append((str(base_dir / batch), reason))
                    over_limit.add(batch)
                    del batches[batch]
                    break
                files.append(os.path.abspath(str(resolved)))
    except OSError as exc:
        raise InvalidFileException(f"Error scanning directory '{directory}': {exc}") from exc

    return batches


def generate_thumbnail(file_path: str) -> Optional[Image.Image]:
    """Generate thumbnail using the Go sidecar process."""
    try:
        validate_file_extension(file_path)
        validate_regular_file(file_path)
    except InvalidFileException as exc:
        logger.warning(f"Thumbnail validation failed for {file_path}: {exc}")
        return None

    payload = {"action": "generate_thumb", "files": [file_path], "config": {"width": "100"}}

    bridge = SidecarBridge.get()
    resp = bridge.request_sync(payload, timeout=2)

    if resp.get("status") == "success" and resp.get("data"):
        try:
            image_data = base64.b64decode(resp["data"])
            return Image.open(io.BytesIO(image_data))
        except Exception as exc:
            logger.warning(f"Thumbnail decode error for {file_path}: {exc}")
            return None
    return None


def sanitize_filename(filename: str, max_length: int = 200) -> str:
    """Sanitize a filename to prevent security issues and filesystem errors."""
    filename = "".join(c for c in filename if c >= " " and c != "\x00")
    filename = filename.replace("..", "").replace("./", "").replace(".\\", "")
    filename = "".join(c if (c.isalnum() or c in (" ", "_", "-")) else "_" for c in filename)
    filename = re.sub(r"[ _]+", "_", filename)
    filename = filename.strip("_ ")

    reserved_names = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
    }
    if filename.upper() in reserved_names:
        filename = f"file_{filename}"

    if not filename:
        filename = "untitled"

    if len(filename) > max_length:
        filename = filename[:max_length].rstrip("_ ")

    return filename
