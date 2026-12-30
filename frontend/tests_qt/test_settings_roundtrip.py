# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Round trips through the shared settings file, using isolated hosts and credentials."""

import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton

from modules import config
from modules.gallery_service import GalleryRecord
from modules.settings_manager import SettingsManager
from modules.ui_qt.checks import select_jobs
from modules.ui_qt.queue_view import QueueGroup
from tests_qt.test_settings import choose, panel


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(config, "LEGACY_SETTINGS_FILE", "")
    return SettingsManager()


@pytest.mark.parametrize("retry", [True, False])
def test_retired_batch_is_never_rerouted_to_the_new_host(retry):
    group = QueueGroup("Older", ["one.jpg"])
    group.batch.add("one.jpg")
    group.upload_service = "turboimagehost"
    checks = select_jobs([group], "pixhost.cc", retry=retry)
    assert not checks.jobs
    assert "originals" in checks.details[0]


def test_host_settings_survive_saving_on_another_host(qtbot, store):
    host = panel(qtbot, **store.load())
    host.threads.setValue(7)
    host.workers.setValue(9)
    choose(host, "imagebam.com")
    host.anonymous.setChecked(True)
    host.links.setChecked(True)
    host.fields["gallery_id"].setText("123")
    host.fields["content_type"].setCurrentText("Adult")
    choose(host, "imgur.com")
    host.fields["title"].setText("Example")
    choose(host, "vipr.im")
    host.fields["vipr_gal_id"].setText("345")
    choose(host, "pixhost.cc")
    host.links.setChecked(False)
    store.save({**host.preferences(), "confirm_before_posting": True})

    changed = panel(qtbot, **store.load())
    assert changed.service.currentData() == "pixhost.cc"
    assert not changed.links.isChecked()
    choose(changed, "imagebam.com")
    assert changed.links.isChecked()
    choose(changed, "imx.to")
    changed.fields["thumbnail_size"].setCurrentText("250")
    store.save(changed.preferences())

    saved = store.load()
    assert saved["confirm_before_posting"] is True
    restored = panel(qtbot, **saved)
    assert restored.threads.value() == 7 and restored.workers.value() == 9
    choose(restored, "imagebam.com")
    assert restored.anonymous.isChecked() and restored.links.isChecked()
    assert restored.configuration()["gallery_id"] == "123"
    assert restored.configuration()["content_type"] == "Adult"
    choose(restored, "imx.to")
    assert restored.configuration()["thumbnail_size"] == "250"
    choose(restored, "imgur.com")
    assert restored.configuration()["title"] == "Example"
    choose(restored, "vipr.im")
    assert restored.configuration()["vipr_gal_id"] == "345"


@pytest.mark.parametrize("enabled", [False, True])
def test_imagebam_saved_links_setting_controls_output(qtbot, store, window, tmp_path, enabled):
    from tests_qt.test_window import image

    host = panel(qtbot, service="imagebam.com")
    assert not host.links.isChecked()
    host.links.setChecked(enabled)
    store.save(host.preferences())
    choose(window.host, "imagebam.com")
    window.host.links.setChecked(store.load()["imagebam_links"])
    path = image(tmp_path, "one.jpg")
    window.view.add_group("Batch", [path], {})
    window.start()
    window.uploads.manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    assert len(window.uploads.files) == 1
    assert bool(list((tmp_path / "output").glob("*_links.txt"))) is enabled


def test_manual_vipr_id_survives_until_the_user_changes_gallery(qtbot, store):
    host = panel(qtbot, service="vipr.im")
    host.fields["vipr_gal_id"].setText("345")
    store.save(host.preferences())
    edited = panel(qtbot, **store.load())
    assert edited.plugin._gallery_id_from_config(edited.configuration()) == "345"
    edited.select_gallery(GalleryRecord("vipr.im", "567", "Another"))
    assert edited.plugin._gallery_id_from_config(edited.configuration()) == "567"
    edited.fields["vipr_gal_id"].clear()
    store.save(edited.preferences())
    restored = panel(qtbot, **store.load())
    assert restored.fields["vipr_gal_id"].text() == ""


def test_unresolved_vipr_name_survives_until_explicit_resolution(qtbot, store):
    store.save({"service": "vipr.im", "vipr_gallery_name": "Summer 2026", "vipr_gal_id": "0"})
    host = panel(qtbot, **store.load())
    assert not host.fields["vipr_gal_id"].text()
    assert host.preferences()["vipr_gallery_name"] == "Summer 2026"

    group = QueueGroup("Batch", ["one.jpg"])
    group.batch.add("one.jpg")

    def issues():
        checks = select_jobs([group], "vipr.im")
        checks._galleries(host.configuration())
        return checks.issues

    assert "Summer 2026" in issues()[0]
    another = panel(qtbot, **host.preferences())
    clear = next(b for b in another.findChildren(QPushButton) if "Clear unmatched" in b.text())
    clear.click()
    assert another.preferences()["vipr_gallery_name"] == "None"
    assert clear.isHidden()
    manual = panel(qtbot, **host.preferences())
    manual.fields["vipr_gal_id"].setText("123")
    assert manual.preferences()["vipr_gallery_name"] == "123"
    manual.fields["vipr_gal_id"].clear()
    assert manual.preferences()["vipr_gallery_name"] == "None"
    host.auto_gallery.setChecked(True)
    assert not issues()
    assert host.preferences()["vipr_gallery_name"] == "Summer 2026"
    host.auto_gallery.setChecked(False)
    group.gallery_id, group.gallery_service = "22", "vipr.im"
    assert not issues()
    group.gallery_id = ""
    host.select_gallery(GalleryRecord("vipr.im", "31", "Summer 2026"))
    assert not issues() and host.configuration()["vipr_gal_id"] == "31"
    host.fields["vipr_gal_id"].clear()
    assert not issues() and host.preferences()["vipr_gallery_name"] == "None"


def test_legacy_plain_fields_are_mapped_before_defaults(qtbot, store):
    legacy = {
        "service": "pixhost.to",
        "content_type": "Adult",
        "thumbnail_size": "350",
        "cover_count": "4",
        "save_links": True,
        "pix_thumb": "250",
        "imagebam_links": "false",
        "vipr_links": "false",
        "turbo_links": "true",
    }
    Path(store.filepath).write_text(json.dumps(legacy), encoding="utf-8")
    migrated = panel(qtbot, **store.load())
    assert migrated.service.currentData() == "pixhost.cc"
    assert migrated.configuration()["content_type"] == "Adult"
    assert migrated.configuration()["thumbnail_size"] == "250"
    choose(migrated, "imagebam.com")
    assert migrated.configuration()["content_type"] == "Safe"
    assert not migrated.links.isChecked()
    choose(migrated, "vipr.im")
    assert not migrated.links.isChecked()
    # Retired preferences keep their original type.
    assert migrated.preferences()["turbo_links"] == "true"
    choose(migrated, "pixhost.cc")
    store.save(migrated.preferences())
    host = panel(qtbot, **store.load())
    assert host.cover_count == 4 and host.links.isChecked()
    choose(host, "imx.to")
    assert not host.links.isChecked() and host.cover_count == 0


@pytest.mark.parametrize(
    ("service", "alias", "other"),
    [
        ("imx.to", "imx_gallery_id", "imagebam.com"),
        ("imagebam.com", "imagebam_gallery_id", "imx.to"),
    ],
)
def test_legacy_gallery_id_stays_with_the_original_service(qtbot, store, service, alias, other):
    legacy = {"service": service, "gallery_id": "123", "auto_gallery": False}
    Path(store.filepath).write_text(json.dumps(legacy), encoding="utf-8")
    host = panel(qtbot, **store.load())
    assert host.configuration()["gallery_id"] == "123"
    choose(host, other)
    assert not host.configuration().get("gallery_id")
    assert alias not in host.configuration()
    store.save(host.preferences())
    saved = store.load()
    assert saved[alias] == "123"
    restored = panel(qtbot, **saved)
    assert restored.service.currentData() == other
    assert not restored.configuration().get("gallery_id")
    choose(restored, service)
    assert restored.configuration()["gallery_id"] == "123"
