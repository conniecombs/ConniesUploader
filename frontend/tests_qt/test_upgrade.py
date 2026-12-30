# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Exercise the desktop's real profile locations across the 3.x to 4.0 upgrade."""

import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest


def test_existing_profile_survives_save_and_restart(tmp_path):
    profile = tmp_path / ".conniesuploader"
    history = profile / "history"
    history.mkdir(parents=True)
    (history / "old.txt").write_bytes(b"original output\r\n")
    gallery = {
        "service": "pixhost.to",
        "id": "abc123",
        "name": "Summer",
        "url": "https://pixhost.to/gallery/abc123",
        "upload_hash": "upload123",
    }
    target = {"thread_id": "125", "thread_name": "Archive"}
    pending = {
        **target,
        "id": "from-3x",
        "message": "Leave this overdue post alone",
        "scheduled_time": "2001-01-01T00:00:00Z",
        "status": "pending",
    }
    settings = {
        "service": "pixhost.to",
        "pix_thumb": "350",
        "pix_cover_count": 2,
        "pix_gallery_hash": gallery["id"],
        "selected_gallery_by_service": {"pixhost.to": gallery},
        "vipr_gallery_name": "Other host",
        "vipr_gal_id": "998",
        "imagebam_links": True,
        "global_worker_count": 4,
        "global_thread_limit": 3,
        "separate_batches": True,
        "show_previews": False,
        "output_format": "Café",
    }
    files = {
        "user_settings.json": settings,
        "templates.json": {"Café": "[b]#batch_name#[/b]\n#all_images#"},
        "gallery_cache.json": {"services": {"pixhost.to": {"abc123": dict(gallery, pinned=True)}}},
        "saved_threads.json": {"Archive": {"thread_id": "125", "notes": "Keep me"}},
        "posting_history.json": [{**target, "post_text": "Past post", "status": "posted"}],
        "scheduled_posts.json": [pending],
    }
    for name, data in files.items():
        (profile / name).write_text(json.dumps(data), encoding="utf-8")

    # The storage modules resolve home paths at import time. Use a fresh interpreter
    # so a fallback to the old working directory cannot touch the user's files.
    env = os.environ.copy()
    for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        env[key] = str(tmp_path)
    env.update(
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
        QT_QPA_PLATFORM="offscreen",
        PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",
        CONNIESUPLOADER_CRASH_LOG_FILE=str(tmp_path / "upgrade.log"),
    )
    subprocess.run(
        [sys.executable, "-B", "-c", "from tests_qt.test_upgrade import _upgrade; _upgrade()"],
        cwd=tmp_path,
        env=env,
        check=True,
        timeout=45,
    )
    saved = (profile / "user_settings.json").read_text(encoding="utf-8")
    assert "test-password" not in saved
    assert json.loads(saved)["global_worker_count"] == 5
    assert (history / "old.txt").read_bytes() == b"original output\r\n"
    for name in ("posting_history.json", "scheduled_posts.json", "gallery_cache.json"):
        assert json.loads((profile / name).read_text(encoding="utf-8")) == files[name]


def _upgrade():
    assert Path.home().resolve() == Path.cwd().resolve()

    from PySide6.QtWidgets import QApplication

    from modules import viper_client, viper_storage
    from modules.gallery_cache import GalleryCache
    from modules.ui_qt.window import MainWindow

    app = QApplication([])
    credentials = {
        ("ImageUploader:vipergirls_username", "user"): "test-user",
        ("ImageUploader:vipergirls_password", "pass"): "test-password",
    }
    with (
        patch(
            "keyring.get_password",
            side_effect=lambda service, user: credentials.get((service, user)),
        ),
        patch("keyring.set_password") as write_password,
        patch.object(viper_client.ViperGirlsPostScheduler, "start") as start,
    ):
        for workers in (4, 5):
            window = MainWindow()
            window.show()
            app.processEvents()
            try:
                assert not window.tools.scheduler and not window.tools.run_action.isChecked()
                assert window._load_credentials()
                assert window.credentials["vg_pass"] == "test-password"
                assert window.host.workers.value() == workers and window.host.threads.value() == 3
                assert window.separate.isChecked() and not window.previews.isChecked()
                assert window.template.currentText() == "Café"
                assert window.templates.get_template("Café") == "[b]#batch_name#[/b]\n#all_images#"
                cfg = window.host.configuration()
                assert cfg["service"] == "pixhost.cc" and cfg["thumbnail_size"] == "350"
                assert cfg["cover_count"] == 2 and cfg["gallery_upload_hash"] == "upload123"
                assert window.settings["vipr_gal_id"] == "998" and window.settings["imagebam_links"]
                assert (Path(window.uploads.history_dir) / "old.txt").is_file()
                if workers == 4:
                    window.host.workers.setValue(5)
                    window._save_preferences()
            finally:
                window.shutdown()
                window.close()
        start.assert_not_called()
        write_password.assert_not_called()

    (record,) = GalleryCache().records_for_service("pixhost.cc")
    assert record.id == "abc123" and record.raw["pinned"]
    target = viper_storage.load_saved_threads(strict=True)["Archive"]
    assert target["thread_id"] == "125" and target["notes"] == "Keep me"
    assert viper_storage.load_posting_history(strict=True)[0]["post_text"] == "Past post"
    assert viper_storage.load_scheduled_posts(strict=True)[0]["status"] == "pending"


def test_turbo_upgrade_waits_for_a_destination_and_keeps_history(qtbot, tmp_path, monkeypatch):
    from modules import config
    from modules.gallery_service import GalleryRecord
    from modules.settings_manager import SettingsManager
    from modules.template_manager import TemplateManager
    from modules.ui_qt.diagnostics import support_report
    from modules.ui_qt.window import MainWindow
    from tests_qt.test_settings import choose
    from tests_qt.test_window import image
    from tests_qt.conftest import Manager

    path = tmp_path / "user_settings.json"
    old = {
        "service": "turboimagehost",
        "thumbnail_size": "180",
        "gallery_id": "007",
        "save_links": True,
        "cover_count": 4,
        "output_format": "Archive",
        "qt_anonymous_hosts": ["turboimagehost", "imagebam.com"],
        "selected_gallery_by_service": {
            "turboimagehost": {
                "service": "turboimagehost",
                "id": "008",
                "name": "Prior selection",
                "url": "https://www.turboimagehost.com/album/008/archive",
            }
        },
        "unknown_key": True,
        "pix_thumb": "350",
    }
    path.write_text(json.dumps(old), encoding="utf-8")
    templates = tmp_path / "templates.json"
    TemplateManager(str(templates)).set_template(
        "Archive", "[if service=turboimagehost]#gallery_link#[/if]#all_images#"
    )
    before = templates.read_bytes()
    monkeypatch.setattr(config, "SETTINGS_FILE", str(path))
    monkeypatch.setattr(config, "LEGACY_SETTINGS_FILE", None)
    monkeypatch.setattr("modules.ui_qt.uploads.UploadManager", Manager)
    monkeypatch.setattr("modules.ui_qt.uploads.SidecarBridge.set_worker_count", lambda count: None)

    def open_window():
        win = MainWindow(
            SettingsManager(),
            TemplateManager(str(templates)),
            None,
            tmp_path / "output",
            tmp_path / "history",
        )
        qtbot.addWidget(win, before_close_func=lambda w: w.shutdown())
        win.show()
        return win

    with patch("keyring.get_password") as read:
        win = open_window()
        assert win.host.service.count() == 5 and win.host.service.currentIndex() == -1
        assert win.host.plugin is None and win.host.retirement.isVisible()
        assert "retired" in support_report(win)
        assert win.host.issues({}) == [config.TURBO_RETIRED_MESSAGE]
        assert win.host.upload_credentials({"turbo_user": "old"}) == {}
        win.import_paths([image(tmp_path, "test.jpg")])
        qtbot.waitUntil(lambda: not win.imports.busy)
        assert not any(b.isEnabled() for b in (win.upload, win.retry, win.check_button))
        win.check_upload()
        win.start()
        win.start(retry=True)
        assert win.uploads.manager is None
        read.assert_not_called()
        win.host.workers.setValue(3)
        win._save_preferences()
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["service"] == "turboimagehost" and saved["global_worker_count"] == 3
        assert saved["turbo_gallery_id"] == "007" and saved["turbo_thumb"] == "180"
        win.close()
        win = open_window()
        assert win.host.plugin is None
        with pytest.raises(ValueError):
            win.host.select_gallery(GalleryRecord("turboimagehost", "008", "Old"))
        win.import_paths([image(tmp_path, "fresh.jpg")])
        qtbot.waitUntil(lambda: not win.imports.busy)
        choose(win.host, "pixhost.cc")
        assert win.upload.isEnabled() and not win.host.retirement.isVisible()
        win.start()
        manager = win.uploads.manager
        [(jobs, cfg, _, _)] = manager.runs
        assert cfg["service"] == "pixhost.cc" and cfg["thumbnail_size"] == "350"
        assert cfg["cover_count"] == 0 and not cfg["save_links"]
        assert not any(key.startswith("turbo_") for key in cfg)
        assert "qt_anonymous_hosts" not in cfg
        assert "turboimagehost" not in cfg.get("selected_gallery_by_service", {})
        assert not any(value in ("007", "008") for value in cfg.values())
        for files in jobs.values():
            for file_path in files:
                manager.finish(file_path)
        qtbot.waitUntil(lambda: not win.uploads.busy)
        win._save_preferences()
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["service"] == "pixhost.cc" and saved["turbo_gallery_id"] == "007"
        assert saved["turbo_cover_count"] == 4 and saved["turbo_links"]
        assert saved["selected_gallery_by_service"] == old["selected_gallery_by_service"]
        assert set(saved["qt_anonymous_hosts"]) == set(old["qt_anonymous_hosts"])
        assert saved["output_format"] == "Archive" and saved["unknown_key"]
        assert templates.read_bytes() == before
        assert len(list(tmp_path.glob("*.before-turbo-*.bak"))) == 1
