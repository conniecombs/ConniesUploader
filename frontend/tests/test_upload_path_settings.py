# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Persistence of the legacy_upload_parsing escape hatch."""

import json

import pytest

from modules import config
from modules.settings_manager import SettingsManager


@pytest.fixture
def settings_file(tmp_path, monkeypatch):
    path = tmp_path / "user_settings.json"
    monkeypatch.setattr(config, "SETTINGS_FILE", str(path))
    monkeypatch.setattr(config, "LEGACY_SETTINGS_FILE", str(tmp_path / "none.json"), raising=False)
    return path


def test_legacy_upload_parsing_defaults_off(settings_file):
    manager = SettingsManager()
    assert manager.defaults["legacy_upload_parsing"] is False
    assert manager.load()["legacy_upload_parsing"] is False
    assert manager.SETTINGS_SCHEMA["properties"]["legacy_upload_parsing"] == {"type": "boolean"}


@pytest.mark.parametrize(("stored", "loaded"), [(True, True), ("true", True), ("nope", False)])
def test_legacy_upload_parsing_is_read_from_the_settings_file(settings_file, stored, loaded):
    settings_file.write_text(json.dumps({"legacy_upload_parsing": stored}), encoding="utf-8")
    assert SettingsManager().load()["legacy_upload_parsing"] is loaded
