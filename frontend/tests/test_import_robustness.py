# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Regression tests for folder/file import: bad files, limits, duplicates, sorting."""

import os

import pytest

from modules import config
from modules import file_handler
from modules.queue_inputs import scan_import_inputs
from modules.exceptions import InvalidFileException


def _touch(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


@pytest.mark.unit
@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (1048575, "1 MB"),
        (1073741823, "1 GB"),
        (1024 * 1024 - 5000, "1019.12 KB"),
        (1048576, "1 MB"),
    ],
)
def test_format_file_size_promotes_unit_when_rounding_reaches_1024(size, expected):
    assert file_handler.format_file_size(size) == expected


# --- E6: natural sort ------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("name", ["x1²2.jpg", "1²2.jpg", "³.jpg", "a①b.jpg"])
def test_natural_sort_key_tolerates_non_ascii_digit_characters(name):
    config.natural_sort_key(name)


@pytest.mark.unit
def test_natural_sort_key_orders_ascii_numbers_numerically():
    names = ["img10.jpg", "img2.jpg", "x1²2.jpg", "img1.jpg"]
    assert sorted(names, key=config.natural_sort_key) == [
        "img1.jpg",
        "img2.jpg",
        "img10.jpg",
        "x1²2.jpg",
    ]


@pytest.mark.unit
def test_folder_with_superscript_digit_name_imports(tmp_path):
    folder = tmp_path / "Set"
    for name in ("1.jpg", "2.jpg", "x1²2.jpg"):
        _touch(str(folder / name))

    result = scan_import_inputs([str(folder)])

    assert result["file_count"] == 3
    assert result["rejected_details"] == []


@pytest.mark.unit
def test_recursive_scan_applies_limit_to_whole_batches_independently(tmp_path, monkeypatch):
    monkeypatch.setattr(file_handler, "MAX_SCAN_FILES", 1)
    root = tmp_path / "Album"
    for name in ("a.jpg", "Big/b.jpg", "Big/c.jpg", "Big/Sub/d.jpg"):
        _touch(str(root / name))

    result = scan_import_inputs([str(root)], "recursive")

    assert [name for name, _ in result["folder_batches"]] == ["Album", "Sub"]
    assert result["file_count"] == 2
    assert result["rejected_details"][0].startswith("Big: Too many files")


# --- E8: scan limit counts only importable files ---------------------------


@pytest.mark.unit
def test_folder_scan_limit_ignores_files_that_would_not_be_queued(tmp_path, monkeypatch):
    monkeypatch.setattr(file_handler, "MAX_SCAN_FILES", 5)
    for index in range(5):
        _touch(str(tmp_path / f"{index}.jpg"))
    _touch(str(tmp_path / "zz_notes" / "readme.txt"))

    assert len(file_handler.get_files_from_directory(str(tmp_path))) == 5

    _touch(str(tmp_path / "zz_more" / "6.jpg"))
    with pytest.raises(InvalidFileException, match="Too many files"):
        file_handler.get_files_from_directory(str(tmp_path))


@pytest.mark.unit
def test_scan_inputs_limit_ignores_non_images_and_duplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(file_handler, "MAX_SCAN_FILES", 5)
    folder = tmp_path / "big"
    for index in range(5):
        _touch(str(folder / f"{index}.jpg"))
    notes = _touch(str(tmp_path / "notes.txt"))

    assert len(file_handler.scan_inputs([str(folder), notes])) == 5
    assert len(file_handler.scan_inputs([str(folder)] * 3)) == 5


# --- E1: one bad file must not reject a whole folder -----------------------


@pytest.mark.unit
def test_oversized_file_is_skipped_without_rejecting_folder(tmp_path):
    folder = tmp_path / "Set1"
    for name in ("1.jpg", "2.jpg", "3.jpg"):
        _touch(str(folder / name))
    with open(folder / "huge.png", "wb") as handle:
        handle.truncate(config.MAX_FILE_SIZE + 1)

    result = scan_import_inputs([str(folder)])

    assert result["file_count"] == 3
    assert [os.path.basename(f) for f in result["folder_batches"][0][1]] == [
        "1.jpg",
        "2.jpg",
        "3.jpg",
    ]
    assert len(result["rejected_details"]) == 1
    assert result["rejected_details"][0].startswith("huge.png: ")
    assert "too large" in result["rejected_details"][0]


@pytest.mark.unit
@pytest.mark.skipif(not hasattr(os, "symlink"), reason="symlinks unavailable")
def test_dangling_symlink_is_skipped_without_rejecting_folder(tmp_path):
    folder = tmp_path / "Set1"
    for name in ("1.jpg", "2.jpg"):
        _touch(str(folder / name))
    os.symlink(str(folder / "gone.jpg"), str(folder / "dangling.jpg"))

    result = scan_import_inputs([str(folder)])

    assert result["file_count"] == 2
    assert result["folder_count"] == 1
    assert len(result["rejected_details"]) == 1
    assert result["rejected_details"][0].startswith("dangling.jpg: ")


@pytest.mark.unit
def test_folder_with_only_bad_files_reports_them_not_empty(tmp_path):
    folder = tmp_path / "Set1"
    folder.mkdir()
    with open(folder / "huge.png", "wb") as handle:
        handle.truncate(config.MAX_FILE_SIZE + 1)

    result = scan_import_inputs([str(folder)])

    assert result["file_count"] == 0
    assert result["empty_folders"] == []
    assert result["rejected_details"][0].startswith("huge.png: ")


@pytest.mark.unit
def test_dropped_file_is_queued_under_its_canonical_path(tmp_path):
    image = _touch(str(tmp_path / "a" / ".." / "a" / "1.jpg"))

    result = scan_import_inputs([image])

    assert result["misc_files"] == [str((tmp_path / "a" / "1.jpg").resolve())]
