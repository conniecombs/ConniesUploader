# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Real Qt settings widgets, credential boundaries and upload configuration."""

import json
from copy import deepcopy

import pytest

from modules import config
from modules.settings_manager import SettingsManager
from modules.ui_qt.settings import HostSettings
from modules.upload_manager import UploadManager
from modules.upload_plan import gallery_config


def panel(qtbot, **settings):
    widget = HostSettings(settings)
    qtbot.addWidget(widget)
    widget.show()
    return widget


def choose(widget, service):
    index = widget.service.findData(service)
    assert index >= 0
    widget.service.setCurrentIndex(index)


@pytest.mark.parametrize(
    "host, key, size, credentials",
    [
        ("pixhost.cc", "pix_thumb", "350", {}),
        ("imagebam.com", "imagebam_thumb", "300", {}),
        ("imgur.com", "imgur_thumb", "b", {"imgur_client_id": "client"}),
        ("turboimagehost", "turbo_thumb", "600", {}),
        ("vipr.im", "vipr_thumb", "500x500", {"vipr_user": "u", "vipr_pass": "p"}),
        ("imx.to", "imx_thumb", "250", {"imx_api": "key", "imx_user": "u", "imx_pass": "p"}),
    ],
)
def test_plugin_controls_produce_upload_configuration(qtbot, host, key, size, credentials):
    widget = panel(qtbot, service=host, **{key: size})
    assert widget.plugin.id == host
    assert widget.issues(credentials) == []
    assert widget.upload_credentials({**credentials, "vg_pass": "other"}) == credentials
    widget.threads.setValue(7)
    widget.links.setChecked(True)
    if "cover_count" in widget.fields:
        widget.fields["cover_count"].setCurrentText("3")
    cfg = widget.configuration()
    assert cfg["thumbnail_size"] == cfg[key] == size
    assert cfg["save_links"] is True
    assert UploadManager._normalize_job_config(cfg)["threads"] == 7
    covers = 3 if "cover_count" in widget.fields else 0
    assert (
        widget.cover_count
        == cfg["cover_count"]
        == UploadManager._cover_count_for_service(cfg)
        == covers
    )


def test_roundtrip_keeps_each_hosts_fields_and_unrelated_settings(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(config, "LEGACY_SETTINGS_FILE", "")
    store = SettingsManager()
    initial = dict(
        service="pixhost.to",
        pix_content="Adult",
        pix_links=True,
        pix_cover_count=4,
        global_thread_limit=99,
        legacy_upload_parsing=True,
        another_control={"x": [1]},
        imgur_thumb="Large (640 px)",
        api_key="SENSITIVE",
        imx_api="SENSITIVE",
        vg_pass="SENSITIVE",
    )
    original = deepcopy(initial)
    widget = panel(qtbot, **initial)
    assert widget.service.currentData() == "pixhost.cc"
    assert widget.threads.value() == config.MAX_THREAD_COUNT
    assert widget.links.isChecked() and widget.cover_count == 4
    with qtbot.waitSignal(widget.changed):
        choose(widget, "imgur.com")
    assert not widget.links.isChecked() and widget.cover_count == 0
    assert widget.fields["thumbnail_size"].currentData() == "l"
    widget.fields["title"].setText("Album title")
    widget.fields["content_type"].setCurrentText("NSFW")
    cfg = widget.configuration()
    assert cfg["mature"] is True
    cfg["another_control"]["x"].append(2)
    store.save(widget.preferences())
    assert initial == original
    assert "SENSITIVE" not in (tmp_path / "settings.json").read_text(encoding="utf-8")
    restored = panel(qtbot, **store.load())
    assert restored.configuration()["title"] == "Album title"
    choose(restored, "pixhost.cc")
    cfg = restored.configuration()
    assert cfg["content_type"] == "Adult" and cfg["save_links"]
    assert "mature" not in cfg and "title" not in cfg
    assert cfg["legacy_upload_parsing"] and cfg["another_control"] == {"x": [1]}


def test_pixhost_hash_must_match_visible_gallery_and_service(qtbot):
    widget = panel(
        qtbot,
        service="pixhost.to",
        pix_gallery_hash="one",
        selected_gallery_id="old",
        gallery_upload_hash="old",
        selected_gallery_upload_hash="old",
        selected_gallery_by_service={"pixhost.to": {"id": "one", "upload_hash": "paired"}},
    )
    cfg = widget.configuration()
    assert (cfg["gallery_hash"], cfg["gallery_upload_hash"]) == ("one", "paired")
    widget.auto_gallery.setChecked(True)
    assert widget.preferences()["pix_gallery_hash"] == "one"
    assert not widget.fields["gallery_hash"].isEnabled()
    cfg = widget.configuration()
    assert not cfg["gallery_hash"] and not cfg.get("gallery_upload_hash")
    widget.auto_gallery.setChecked(False)
    choose(widget, "imagebam.com")
    cfg = widget.configuration()
    assert not gallery_config(object(), cfg).get("gallery_hash")
    assert "paired" not in json.dumps(cfg)
    choose(widget, "pixhost.cc")
    widget.fields["gallery_hash"].setText("new")
    assert "paired" not in json.dumps(widget.preferences())
    assert not widget.configuration().get("selected_gallery_id")
    widget.fields["gallery_hash"].setText("invalid hash")
    assert widget.issues({})


def test_credentials_and_anonymous_mode_are_scoped_to_one_host(qtbot):
    widget = panel(qtbot, service="imagebam.com")
    creds = {
        "imagebam_user": "u",
        "imagebam_pass": "secret",
        "vg_pass": "secret",
        "imgur_client_id": "client",
        "imgur_access_token": "secret",
    }
    assert widget.issues({"imagebam_user": "u"})
    widget.anonymous.setChecked(True)
    assert widget.upload_credentials(creds) == {} and not widget.issues(creds)
    widget.auto_gallery.setChecked(True)
    assert widget.issues(creds)
    choose(widget, "imgur.com")
    assert not widget.anonymous.isChecked()
    assert not widget.configuration()["auto_gallery"]
    assert widget.issues({})
    assert not widget.issues({"imgur_access_token": "secret"})
    widget.anonymous.setChecked(True)
    assert widget.issues({"imgur_access_token": "secret"})
    assert widget.upload_credentials(creds) == {"imgur_client_id": "client"}
    choose(widget, "imagebam.com")
    assert widget.anonymous.isChecked()
    choose(widget, "imx.to")
    assert len(widget.issues({"imx_api": "  "})) == 3
    assert "secret" not in json.dumps(widget.preferences())


def test_vipr_restores_only_matching_named_gallery_and_uses_visible_id(qtbot):
    widget = panel(
        qtbot,
        service="vipr.im",
        vipr_gallery_name="Set",
        vipr_gal_id="0",
        selected_gallery_by_service={"vipr.im": {"name": "Set", "id": "48"}},
    )
    assert widget.fields["vipr_gal_id"].text() == "48"
    assert widget.plugin._gallery_id_from_config(widget.configuration()) == "48"
    widget.fields["vipr_gal_id"].clear()
    assert widget.plugin._gallery_id_from_config(widget.configuration()) == "0"
    widget.fields["vipr_gal_id"].setText("77")
    assert widget.plugin._gallery_id_from_config(widget.configuration()) == "77"
    assert widget.preferences()["selected_gallery_by_service"] == {}
