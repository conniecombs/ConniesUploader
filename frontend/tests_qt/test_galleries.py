# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Exercise the real gallery widgets with an isolated cache and offline services."""

from threading import Event, current_thread
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from modules.gallery_cache import GalleryCache
from modules.gallery_service import GalleryRecord, GalleryResult, GalleryService, GalleryStatus
from modules.sidecar import SidecarBridge
from modules.ui_qt.galleries import GalleryManager, check_gallery_assignments
from modules.ui_qt.queue_view import QueueGroup
from modules.ui_qt.settings import HostSettings
from modules.upload_galleries import gallery_for_group
from modules.upload_plan import gallery_config


def wait(qtbot, dialog):
    qtbot.waitUntil(lambda: dialog.task is None)


def choose(qtbot, dialog, service):
    dialog.service.setCurrentIndex(dialog.service.findData(service))
    wait(qtbot, dialog)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(SidecarBridge, "get", staticmethod(lambda: object()))
    return GalleryCache(str(tmp_path / "gallery.json"))


def manager(qtbot, cache, service="pixhost.cc", *, groups=(), credentials=None, **settings):
    host = HostSettings(dict(service=service, **settings))
    qtbot.addWidget(host)
    dialog = GalleryManager(host, credentials or {}, groups, cache=cache)
    qtbot.addWidget(dialog)
    dialog.show()
    wait(qtbot, dialog)
    return dialog


def pending(name):
    group = QueueGroup(name, [name])
    group.batch.add(name)
    return group


def test_pixhost_create_import_pin_and_select(qtbot, cache, monkeypatch):
    dialog = manager(qtbot, cache, auto_gallery=True)
    assert "saved" in dialog.status.text() and not dialog.use.isEnabled()
    gui = current_thread()
    service = "pixhost.cc"
    record = GalleryRecord(service, "p123", "Created", "https://pixhost.cc/gallery/p123", "key")

    def create(self, host, name, *, initial_image):
        assert current_thread() != gui and host == service and name == record.name
        assert not initial_image
        return GalleryResult(GalleryStatus.SUCCESS, "Created", host, [record], record)

    monkeypatch.setattr(GalleryService, "create_gallery", create)
    dialog.name.setText("Created")
    dialog.create.click()
    assert not dialog.create.isEnabled()
    wait(qtbot, dialog)
    assert dialog.selected.id == "p123"
    dialog.pin.click()
    wait(qtbot, dialog)
    assert dialog.selected.raw["pinned"]
    dialog.import_url.setText("https://pixhost.to/gallery/p123")
    dialog.import_button.click()
    wait(qtbot, dialog)
    assert dialog.selected.upload_hash == "key"
    dialog.import_url.setText("invalid value!")
    dialog.import_button.click()
    assert "alphanumeric" in dialog.status.text()
    dialog.import_url.setText("new")
    dialog.name.setText("Alternative")
    dialog.import_button.click()
    wait(qtbot, dialog)
    assert len(dialog.model.rows) == 2 and dialog.selected.name == "Alternative"
    dialog.search.setText("P123")
    assert len(dialog.model.rows) == 1
    dialog.table.selectRow(0)
    dialog.use.click()
    wait(qtbot, dialog)
    cfg = dialog.host.configuration()
    assert not cfg["auto_gallery"] and cfg["gallery_hash"] == "p123"
    assert cfg["gallery_upload_hash"] == "key"
    assert cache.records_for_service(service)[0].raw["last_used_at"]
    dialog.host.fields["gallery_hash"].clear()
    assert "gallery_upload_hash" not in dialog.host.configuration()


@pytest.mark.parametrize(
    "service, key, gid",
    [
        ("vipr.im", "vipr_gal_id", "86"),
        ("imx.to", "gallery_id", "gallery_42"),
        ("imagebam.com", "gallery_id", "816"),
    ],
)
def test_refresh_use_and_restore_host_fields(qtbot, cache, monkeypatch, service, key, gid):
    record = GalleryRecord(service, gid, "Set")
    fetch = Mock(return_value=GalleryResult(GalleryStatus.SUCCESS, "Loaded", service, [record]))
    monkeypatch.setattr(GalleryService, "list_galleries", fetch)
    dialog = manager(qtbot, cache)
    choose(qtbot, dialog, service)
    assert fetch.call_count == 0
    assert dialog.create.isVisible() == (service != "imagebam.com")
    dialog.refresh.click()
    wait(qtbot, dialog)
    fetch.assert_called_once_with(service, page=1)
    dialog.table.selectRow(0)
    dialog.use.click()
    wait(qtbot, dialog)
    assert dialog.host.fields[key].text() == gid
    saved = dialog.host.preferences()
    assert saved["service"] == service
    restored = HostSettings(saved)
    qtbot.addWidget(restored)
    cfg = restored.configuration()
    assert cfg[key] == gid
    assert gallery_for_group(object(), service, cfg)["name"] == "Set"


def test_imx_seed_is_an_explicit_upload_and_cancel_does_nothing(qtbot, cache, monkeypatch):
    create = Mock(
        return_value=GalleryResult(GalleryStatus.ERROR, "Failed with mypassword", "imx.to")
    )
    monkeypatch.setattr(GalleryService, "create_gallery", create)
    credentials = {"imx_user": "user", "imx_pass": "mypassword", "imx_api": "key"}
    dialog = manager(qtbot, cache, "imx.to", credentials=credentials)
    choose_image = Mock(side_effect=[("", ""), ("first.jpg", "")])
    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose_image)
    dialog.name.setText("Forbidden/name")
    dialog.create.click()
    choose_image.assert_not_called()
    dialog.name.setText("Works")
    dialog.create.click()
    create.assert_not_called()
    dialog.create.click()
    wait(qtbot, dialog)
    create.assert_called_once_with("imx.to", "Works", initial_image="first.jpg")
    assert "mypassword" not in dialog.status.text() and "Failed" in dialog.status.text()
    assert dialog.name.text() == "Works" and dialog.create.isEnabled()


def test_imx_pages_sync_and_offline_cache_fallback(qtbot, cache, monkeypatch):
    service = "imx.to"
    one, two = [GalleryRecord(service, str(i), f"Row {i}") for i in (1, 2)]
    fetch = Mock(
        side_effect=[
            GalleryResult(GalleryStatus.SUCCESS, "Loaded", service, [one]),
            GalleryResult(GalleryStatus.SUCCESS, "Loaded", service, [two], page=2),
            GalleryResult(GalleryStatus.LOGIN_FAILED, "Login failed.", service),
        ]
    )
    monkeypatch.setattr(GalleryService, "list_galleries", fetch)

    def sync(self, service, progress_callback):
        progress_callback(1, 2)
        return GalleryResult(GalleryStatus.SUCCESS, "Done", service, [one, two])

    monkeypatch.setattr(GalleryService, "sync_all_galleries", sync)
    dialog = manager(qtbot, cache, service)
    dialog.refresh.click()
    wait(qtbot, dialog)
    assert dialog.more.isEnabled()
    dialog.more.click()
    wait(qtbot, dialog)
    assert len(dialog.records) == 2
    dialog.sync.click()
    wait(qtbot, dialog)
    assert not dialog.more.isEnabled() and dialog.status.text() == "Done"
    dialog.refresh.click()
    wait(qtbot, dialog)
    assert "Login failed" in dialog.status.text() and len(dialog.records) == 2


def test_assignment_is_local_to_pending_batches_and_survives_dispatch(qtbot, cache):
    first, other = pending("1.png"), pending("2.png")
    service = "pixhost.cc"
    record = GalleryRecord(service, "assigned", "Gallery", upload_hash="paired")
    cache.upsert_record(record)
    dialog = manager(qtbot, cache, groups=[first], pix_gallery_hash="manual", auto_gallery=True)
    dialog.table.selectRow(0)
    dialog.assign.click()
    wait(qtbot, dialog)
    cfg = dialog.host.configuration()
    assert cfg["gallery_hash"] == "manual" and not cfg["auto_gallery"]
    check_gallery_assignments([first, other], cfg)
    assert gallery_config(first, cfg)["gallery_upload_hash"] == "paired"
    assert gallery_for_group(first, service, cfg)["name"] == "Gallery"
    assert gallery_config(other, cfg)["gallery_hash"] == "manual"
    with pytest.raises(ValueError, match="assigned gallery"):
        check_gallery_assignments([first], dict(cfg, auto_gallery=True))
    with pytest.raises(ValueError, match="pixhost"):
        check_gallery_assignments([first], dict(cfg, service="vipr.im"))
    clear = manager(qtbot, cache, groups=[first])
    clear.clear.click()
    check_gallery_assignments([first], dict(cfg, auto_gallery=True))
    assert gallery_config(first, cfg)["gallery_hash"] == "manual"
    assert not gallery_config(first, cfg).get("gallery_upload_hash")


@pytest.mark.parametrize("operation", ["close", "switch"])
def test_late_result_cannot_change_a_new_view(qtbot, cache, monkeypatch, operation):
    started, release, finished = Event(), Event(), Event()
    service = "vipr.im"

    def fetch(*args, **kwargs):
        started.set()
        assert release.wait(3)
        finished.set()
        return GalleryResult(
            GalleryStatus.SUCCESS, "Late", service, [GalleryRecord(service, "99", "Late")]
        )

    monkeypatch.setattr(GalleryService, "list_galleries", fetch)
    dialog = manager(qtbot, cache, service)
    dialog.refresh.click()
    destroyed_on = []
    dialog.task.destroyed.connect(lambda: destroyed_on.append(current_thread()))
    try:
        qtbot.waitUntil(started.is_set)
        if operation == "switch":
            choose(qtbot, dialog, "pixhost.cc")
        else:
            dialog.reject()
    finally:
        release.set()
    qtbot.waitUntil(finished.is_set)
    qtbot.waitUntil(lambda: bool(destroyed_on))
    assert destroyed_on == [current_thread()]
    assert not dialog.records and not cache.records_for_service(service)


def test_delete_requires_confirmation_and_success(qtbot, cache, monkeypatch):
    service = "vipr.im"
    record = GalleryRecord(service, "33", "Saved")
    cache.upsert_record(record)
    dialog = manager(qtbot, cache, service)
    confirm = Mock(side_effect=[QMessageBox.No, QMessageBox.Yes, QMessageBox.Yes])
    monkeypatch.setattr(QMessageBox, "exec", confirm)
    remove = Mock(
        side_effect=[
            GalleryResult(GalleryStatus.ERROR, "Failed", service),
            GalleryResult(GalleryStatus.SUCCESS, "Deleted", service),
        ]
    )
    monkeypatch.setattr(GalleryService, "delete_gallery", remove)
    dialog.table.selectRow(0)
    dialog.delete.click()
    remove.assert_not_called()
    dialog.delete.click()
    wait(qtbot, dialog)
    assert len(cache.records_for_service(service)) == 1
    dialog.table.selectRow(0)
    dialog.delete.click()
    wait(qtbot, dialog)
    assert len(cache.records_for_service(service)) == 0


def test_read_only_cache_does_not_lose_new_gallery_or_repeat_creation(qtbot, cache, monkeypatch):
    service = "pixhost.cc"
    record = GalleryRecord(service, "42", "Created", upload_hash="private")
    create = Mock(
        return_value=GalleryResult(GalleryStatus.SUCCESS, "Created", service, record=record)
    )
    monkeypatch.setattr(GalleryService, "create_gallery", create)
    monkeypatch.setattr(cache, "save", Mock(side_effect=PermissionError))
    warning = Mock()
    monkeypatch.setattr(QMessageBox, "warning", warning)
    dialog = manager(qtbot, cache)
    dialog.name.setText(record.name)
    dialog.create.click()
    wait(qtbot, dialog)
    assert dialog.selected.id == record.id
    assert "cache" in dialog.status.text()
    dialog.use.click()
    wait(qtbot, dialog)
    warning.assert_called_once()
    create.assert_called_once()
    assert dialog.host.configuration()["gallery_upload_hash"] == "private"


def test_background_exception_redacted_and_host_controls_reenabled(qtbot, cache, monkeypatch):
    monkeypatch.setattr(GalleryService, "create_gallery", Mock(side_effect=RuntimeError("secret")))
    dialog = manager(qtbot, cache)
    dialog.name.setText("Redacted")
    dialog.create.click()
    wait(qtbot, dialog)
    assert "secret" not in dialog.status.text()
    assert "confirm" in dialog.status.text()
    assert dialog.service.isEnabled() and dialog.create.isEnabled()
