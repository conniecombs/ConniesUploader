# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Round trips through the shared settings file, using isolated hosts and credentials."""

import json
from pathlib import Path
from unittest.mock import Mock

import customtkinter as ctk
import pytest
from PySide6.QtWidgets import QPushButton

from modules import config
from modules.gallery_service import GalleryRecord
from modules.plugin_manager import PluginManager
from modules.settings_manager import SettingsManager
from modules.ui.main_window import UploaderApp
from modules.ui_qt.checks import select_jobs
from modules.ui_qt.queue_view import QueueGroup
from tests.test_gallery_selection import _gallery_app
from tests.test_main_window_contract import FakeGroup, FakeVar
from tests.test_upload_session import _output_app
from tests_qt.test_settings import choose, panel


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(config, "LEGACY_SETTINGS_FILE", "")
    return SettingsManager()


def tk_settings(store, monkeypatch):
    """Run the Tk renderer and validators without opening a display."""
    app, view = _gallery_app(PluginManager())
    app.settings = store.load()
    monkeypatch.setattr(ctk, "set_appearance_mode", lambda mode: None)
    for name in ("CTkFrame", "CTkLabel", "CTkButton", "CTkCheckBox", "CTkEntry"):
        monkeypatch.setattr(ctk, name, Mock())
    monkeypatch.setattr(ctk, "StringVar", FakeVar)
    monkeypatch.setattr(ctk, "BooleanVar", FakeVar)
    monkeypatch.setattr("modules.plugins.schema_renderer.MouseWheelComboBox", Mock())
    monkeypatch.setattr("modules.widgets.MouseWheelComboBox", Mock())
    view.parent = Mock()
    view._build_frames()
    assert all(view.service_handles.values())
    app._apply_settings()
    return app, view


def test_qt_settings_survive_a_tk_save_on_another_host(qtbot, store, monkeypatch):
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

    tk, view = tk_settings(store, monkeypatch)
    assert tk.var_service.get() == "pixhost.cc"
    assert view.get_value("imagebam.com", "save_links") is True
    assert not view.get_value("pixhost.cc", "save_links")
    view.set_value("imx.to", "thumbnail_size", "250")
    store.save(tk._gather_settings())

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
def test_imagebam_save_links_controls_tk_output(qtbot, store, monkeypatch, tmp_path, enabled):
    host = panel(qtbot, service="imagebam.com")
    assert not host.links.isChecked()
    host.links.setChecked(enabled)
    store.save(host.preferences())
    tk, _ = tk_settings(store, monkeypatch)
    group = FakeGroup("Batch", ["/Set/a.jpg"])
    group.selected_template = "BBCode"
    app = _output_app(tmp_path, [("/Set/a.jpg", "http://v/a", "http://t/a")])
    app.settings = tk._gather_settings()
    app.var_auto_copy.set(False)
    UploaderApp.generate_group_output(app, group)
    assert bool(list(Path(app.output_dir).glob("*_links.txt"))) is enabled


def test_manual_vipr_id_survives_tk_validation_until_user_changes_gallery(
    qtbot, store, monkeypatch
):
    host = panel(qtbot, service="vipr.im")
    host.fields["vipr_gal_id"].setText("345")
    store.save(host.preferences())
    tk, view = tk_settings(store, monkeypatch)
    plugin = view.service_plugins["vipr.im"]
    assert plugin._gallery_id_from_config(tk._gather_settings()) == "345"
    plugin.vipr_galleries_map["Another"] = "567"
    view.set_value("vipr.im", "vipr_gallery_name", "Another")
    assert plugin._gallery_id_from_config(tk._gather_settings()) == "567"
    view.set_value("vipr.im", "vipr_gallery_name", "None")
    store.save(tk._gather_settings())
    restored = panel(qtbot, **store.load())
    assert restored.fields["vipr_gal_id"].text() == ""


def test_unresolved_vipr_name_survives_until_explicit_resolution(qtbot, store, monkeypatch):
    tk, view = tk_settings(store, monkeypatch)
    tk.var_service.set("vipr.im")
    view.set_value("vipr.im", "vipr_gallery_name", "Summer 2026")
    store.save(tk._gather_settings())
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


def test_legacy_plain_fields_are_mapped_before_defaults(qtbot, store, monkeypatch):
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
    tk, view = tk_settings(store, monkeypatch)
    assert view.get_value("pixhost.cc", "content_type") == "Adult"
    assert view.get_value("pixhost.cc", "thumbnail_size") == "250"
    assert view.get_value("imagebam.com", "content_type") == "Safe"
    assert not view.get_value("imagebam.com", "save_links")
    assert not view.get_value("vipr.im", "save_links")
    assert view.get_value("turboimagehost", "save_links") is True
    store.save(tk._gather_settings())
    host = panel(qtbot, **store.load())
    assert host.cover_count == 4 and host.links.isChecked()
    choose(host, "imx.to")
    assert not host.links.isChecked() and host.cover_count == 0
