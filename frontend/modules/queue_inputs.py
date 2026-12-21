# SPDX-License-Identifier: MIT
"""Shared file discovery and upload preflight for both desktop frontends."""

import os
import tempfile
from typing import Any, Dict, List
from loguru import logger

from modules import config, file_handler


def empty_import_result() -> Dict[str, Any]:
    return {
        "folder_batches": [],
        "misc_files": [],
        "folder_count": 0,
        "file_count": 0,
        "rejected_details": [],
        "empty_folders": [],
    }


def scan_import_inputs(
    inputs: List[str], folder_mode: file_handler.FolderMode = "single", *, cancelled=None
) -> Dict[str, Any]:
    result = empty_import_result()

    for path in inputs:
        if cancelled is not None and cancelled.is_set():
            break
        logger.debug(f"   Processing: {path}")

        if os.path.isdir(path):
            folder_name = os.path.basename(path.rstrip(os.sep)) or path
            logger.info(f"   📂 Scanning folder: {folder_name}")
            try:
                rejected_in_folder = []
                options = {"cancelled": cancelled} if cancelled is not None else {}
                batches = file_handler.get_folder_batches(
                    path, folder_mode, rejected=rejected_in_folder, **options
                )
                for rejected_path, reason in rejected_in_folder:
                    result["rejected_details"].append(
                        f"{os.path.basename(rejected_path)}: {reason}"
                    )
                for batch in sorted(batches, key=lambda p: config.natural_sort_key(str(p))):
                    files_in_folder = batches[batch]
                    files_in_folder.sort(key=config.natural_sort_key)
                    logger.info(f"      ✓ Found {len(files_in_folder)} valid image(s)")
                    result["folder_batches"].append((batch.name or folder_name, files_in_folder))
                    result["folder_count"] += 1
                    result["file_count"] += len(files_in_folder)
                if not batches and not rejected_in_folder:
                    logger.warning(f"      ⚠ No valid images in folder: {folder_name}")
                    result["empty_folders"].append(folder_name)
            except Exception as e:
                logger.error(f"      ✗ Error scanning folder {folder_name}: {e}", exc_info=True)
                result["rejected_details"].append(f"{folder_name}: could not scan folder ({e})")

        elif os.path.isfile(path):
            if path.lower().endswith(file_handler.VALID_EXTENSIONS):
                try:
                    file_handler.validate_file_size(path)
                    logger.debug(f"      ✓ Valid image file: {os.path.basename(path)}")
                    # Same path form as folder scans, so duplicates are detected.
                    result["misc_files"].append(file_handler.canonical_path(path))
                    result["file_count"] += 1
                except Exception as e:
                    logger.warning(f"      ⚠ Rejected file {os.path.basename(path)}: {e}")
                    result["rejected_details"].append(f"{os.path.basename(path)}: {e}")
            else:
                ext = os.path.splitext(path)[1]
                logger.warning(
                    f"      ⚠ Rejected (invalid extension): {os.path.basename(path)} ({ext})"
                )
                result["rejected_details"].append(
                    f"{os.path.basename(path)}: unsupported extension {ext or '(none)'}"
                )
        else:
            logger.warning(f"      ⚠ Path does not exist or is not accessible: {path}")
            result["rejected_details"].append(
                f"{os.path.basename(path) or path}: not found or inaccessible"
            )

    result["misc_files"].sort(key=config.natural_sort_key)
    return result


def check_upload_files(plugin, pending_by_group):
    limits = plugin.metadata.get("limits", {})
    allowed = tuple(
        str(ext).lower() for ext in limits.get("allowed_formats", file_handler.VALID_EXTENSIONS)
    )
    max_size = int(limits.get("max_file_size", config.MAX_FILE_SIZE))

    invalid_files: List[str] = []
    invalid_file_paths: List[str] = []
    for files in pending_by_group.values():
        for file_path in files:
            name = os.path.basename(file_path)
            try:
                if not os.path.isfile(file_path):
                    raise ValueError("file is missing or not accessible")
                if allowed and not file_path.lower().endswith(allowed):
                    raise ValueError(f"not supported by {plugin.name}")
                file_handler.validate_file_size(file_path, max_size)
            except Exception as exc:
                invalid_files.append(f"{name}: {exc}")
                invalid_file_paths.append(file_path)
    return invalid_files, invalid_file_paths


def assert_folder_writable(folder: str) -> None:
    os.makedirs(folder, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=folder, prefix=".conniesuploader_") as handle:
        handle.write(b"ok")
        handle.flush()
