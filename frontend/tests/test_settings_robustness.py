# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Settings file robustness: bad values, corrupt files, atomic saves, no secrets."""

import json
import os

import pytest

from modules import config
from modules.exceptions import InvalidConfigException
from modules.settings_manager import SettingsManager

_BASE = {"service": "pixhost.cc", "pix_thumb": "350", "auto_copy": True}


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", str(tmp_path / "user_settings.json"))
    monkeypatch.setattr(config, "LEGACY_SETTINGS_FILE", None)
    return SettingsManager()


def _write(manager, data=None, raw=None):
    with open(manager.filepath, "w", encoding="utf-8") as handle:
        handle.write(raw if raw is not None else json.dumps(data))


def _read(manager):
    with open(manager.filepath, encoding="utf-8") as handle:
        return json.load(handle)


# --- E5: one bad value repairs only that key --------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    ("key", "bad", "expected"),
    [
        ("imx_cover_count", "3", 3),
        ("imx_cover_count", None, 0),
        ("imx_cover_count", 11, 10),
        ("imx_cover_count", 2.5, 0),
        ("imx_cover_count", True, 0),
        ("auto_copy", "yes", False),
        ("auto_copy", "true", True),
        ("pix_thumb", 350, "350"),
        ("imx_thumb", "big", "180"),
        ("pix_content", "Spicy", "Safe"),
        ("service", None, "imx.to"),
    ],
)
def test_load_repairs_only_the_bad_key(manager, key, bad, expected):
    _write(manager, {**_BASE, key: bad})

    loaded = manager.load()

    assert loaded[key] == expected
    for other_key, value in _BASE.items():
        if other_key != key:
            assert loaded[other_key] == value
    assert manager.get_recovery_issue() is None
    assert any(key in note for note in manager.repairs)


@pytest.mark.unit
@pytest.mark.parametrize("service", ["TurboImageHost", "pixhost.cc"])
def test_retired_settings_are_passive_and_backed_up_once(manager, service, tmp_path):
    original = {
        "service": service,
        "turbo_thumb": "180",
        "turbo_cover_count": 11,
        "turbo_threads": 42,
        "gallery_id": "legacy",
        "turbo_gallery_id": "explicit",
        "save_links": True,
        "selected_gallery_by_service": {"turboimagehost": {"id": "old", "url": "old-url"}},
        "qt_anonymous_hosts": ["turboimagehost"],
        "unknown": {"keep": True},
    }
    _write(manager, original)
    loaded = manager.load()
    assert _read(manager) == original
    assert loaded["turbo_gallery_id"] == "explicit"
    assert loaded["turbo_thumb"] == "180" and loaded["turbo_threads"] == 42
    assert loaded["turbo_cover_count"] == 11
    if service == "TurboImageHost":
        assert loaded["service"] == "turboimagehost" and loaded["turbo_links"] is True
    else:
        assert loaded["pix_links"] is True and "turbo_links" not in loaded
    manager.save(loaded)
    manager.save(manager.load())
    (backup,) = tmp_path.glob("*.before-turbo-*.bak")
    assert json.loads(backup.read_text(encoding="utf-8")) == original
    assert _read(manager) == loaded


def test_legacy_flat_turbo_gallery_survives_host_change(manager):
    _write(
        manager,
        {
            "service": "turboimagehost",
            "gallery_id": "007",
            "selected_gallery_name": "Vacation",
            "selected_gallery_url": "archive",
        },
    )
    loaded = manager.load()
    loaded.update(service="pixhost.cc", gallery_id="new")
    loaded.pop("selected_gallery_name")
    loaded.pop("selected_gallery_url")
    manager.save(loaded)
    assert manager.load()["selected_gallery_by_service"]["turboimagehost"] == {
        "id": "007",
        "name": "Vacation",
        "url": "archive",
        "service": "turboimagehost",
    }


def test_turbo_backup_failure_preserves_original_and_retry_works(manager, tmp_path, monkeypatch):
    original = {"service": "turboimagehost", "gallery_id": "007", "thumbnail_size": "180"}
    _write(manager, original)
    loaded = manager.load()
    assert loaded["turbo_gallery_id"] == "007" and loaded["turbo_thumb"] == "180"
    with monkeypatch.context() as patch:

        def deny_write(fd):
            raise PermissionError("Read only")

        patch.setattr(os, "fsync", deny_write)
        with pytest.raises(InvalidConfigException):
            manager.save(loaded)
    assert _read(manager) == original and not list(tmp_path.glob("*.bak"))
    with monkeypatch.context() as patch:

        def interrupt(source, target):
            raise OSError("Interrupted")

        patch.setattr(os, "replace", interrupt)
        with pytest.raises(InvalidConfigException):
            manager.save(loaded)
    assert _read(manager) == original
    manager.save(loaded)
    assert len(list(tmp_path.glob("*.bak"))) == 1
    assert _read(manager)["turbo_gallery_id"] == "007"


def test_legacy_credentials_are_excluded_from_settings_and_backup(manager, tmp_path):
    _write(
        manager,
        {
            "service": "turboimagehost",
            "turbo_pass": "SECRET",
            "turbo_user": "SECRET",
            "imx_api": "SECRET",
            "api_key": "SECRET",
        },
    )
    loaded = manager.load()
    assert "SECRET" not in json.dumps(loaded)
    assert all("SECRET" not in p.read_text(encoding="utf-8") for p in tmp_path.iterdir())
    manager.save({**loaded, "turbo_pass": "SECRET"})
    assert "SECRET" not in json.dumps(_read(manager))


@pytest.mark.unit
def test_load_drops_bad_optional_key_without_default(manager):
    _write(manager, {**_BASE, "gallery_id": 123456, "auto_gallery": "maybe"})

    loaded = manager.load()

    assert loaded["gallery_id"] == "123456"
    assert "auto_gallery" not in loaded
    assert loaded["service"] == "pixhost.cc"


@pytest.mark.unit
def test_load_returns_a_copy_of_the_defaults(manager):
    loaded = manager.load()
    loaded["service"] = "vipr.im"

    assert manager.defaults["service"] == "imx.to"


# --- E5: corrupt file is backed up and replaced, not a crash ---------------


@pytest.mark.unit
@pytest.mark.parametrize("raw", ["", "{not json", "[]", '"text"', "\x00\x01"])
def test_corrupt_settings_file_is_backed_up_and_replaced(manager, raw):
    _write(manager, raw=raw)

    loaded = manager.load()

    assert loaded == manager.defaults
    issue = manager.get_recovery_issue()
    assert issue is not None
    with open(issue["backup_path"], encoding="utf-8") as handle:
        assert handle.read() == raw
    assert _read(manager)["service"] == manager.defaults["service"]
    assert SettingsManager().load()["service"] == manager.defaults["service"]


@pytest.mark.unit
def test_settings_saved_with_a_utf8_bom_load_instead_of_being_reset(manager):
    # Notepad and some editors save UTF-8 with a byte order mark.
    with open(manager.filepath, "w", encoding="utf-8-sig") as handle:
        json.dump(_BASE, handle)

    loaded = manager.load()

    assert manager.get_recovery_issue() is None
    assert loaded["service"] == "pixhost.cc"
    assert loaded["pix_thumb"] == "350"
    assert loaded["auto_copy"] is True
    with open(manager.filepath, encoding="utf-8-sig") as handle:
        assert json.load(handle) == _BASE


# --- E5: save validates first and writes atomically -------------------------


@pytest.mark.unit
@pytest.mark.parametrize(("bad", "expected"), [("3", 3), (None, 0)])
def test_save_repairs_bad_values_instead_of_raising_type_error(manager, bad, expected):
    manager.save({"service": "imx.to", "imx_cover_count": bad})

    assert _read(manager)["imx_cover_count"] == expected


@pytest.mark.unit
def test_failed_save_leaves_existing_file_intact(manager):
    manager.save(_BASE)
    with open(manager.filepath, encoding="utf-8") as handle:
        before = handle.read()

    with pytest.raises(InvalidConfigException):
        manager.save({**_BASE, "selected_gallery_by_service": {"imx.to": {"id": {1, 2}}}})

    with open(manager.filepath, encoding="utf-8") as handle:
        assert handle.read() == before
    assert os.listdir(os.path.dirname(manager.filepath)) == ["user_settings.json"]


# --- E5: the IMX API key never lives in the settings file -------------------


@pytest.mark.unit
def test_save_never_writes_api_key(manager):
    manager.save({**_BASE, "api_key": "SECRET"})

    assert "api_key" not in _read(manager)


@pytest.mark.unit
def test_load_scrubs_stored_api_key_from_memory_and_disk(manager):
    _write(manager, {**_BASE, "api_key": "SECRET"})

    loaded = manager.load()

    assert "api_key" not in loaded
    assert loaded["service"] == "pixhost.cc"
    with open(manager.filepath, encoding="utf-8") as handle:
        assert "SECRET" not in handle.read()
