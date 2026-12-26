# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Qt to Go to local fake hosts. No live account, keyring or upload service."""

import json
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from modules import config
from modules.plugins import imagebam, imgur, imx, turbo, vipr
from modules.settings_manager import SettingsManager
from modules.template_manager import TemplateManager
from modules.ui_qt.window import MainWindow
from tests.imagebam_fakes import FakeImageBamServer, VIEW_URL
from tests.test_python_upload_path_e2e import FakePixhost, bridge, sidecar_binary  # noqa: F401
from tests.test_turbo_upload_path_e2e import FakeTurbo
from tests.test_vipr_e2e import CREDS, FakeVipr, expected_link

pytestmark = [pytest.mark.integration, pytest.mark.requires_go]


def _api_server(monkeypatch, service):
    """Reuse the loopback multipart reader for the two fixed-endpoint JSON APIs."""
    if service == "imx.to":
        plugin = imx.ImxPlugin
        viewer = "https://imx.to/i/queue"
        reply = {
            "status": "success",
            "data": {"image_url": viewer, "thumbnail_url": "https://image.imx.to/u/t/queue.jpg"},
        }
    else:
        plugin = imgur.ImgurPlugin
        viewer = "https://i.imgur.com/queue.jpg"
        reply = {"success": True, "data": {"link": viewer}}
    server = FakePixhost()
    build = plugin.build_http_request

    def local_request(self, *args, **kwargs):
        return {**build(self, *args, **kwargs), "url": server.url + "/upload"}

    def upload(handler):
        body = handler.read_body()
        if handler.path != "/upload" or b'filename="queue.jpg"' not in body:
            return handler.send_error(400)
        data = json.dumps(reply).encode()
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    monkeypatch.setattr(plugin, "build_http_request", local_request)
    monkeypatch.setattr(server.server.RequestHandlerClass, "do_POST", upload)
    return server, viewer


@pytest.fixture(
    params=["pixhost.cc", "vipr.im", "imagebam.com", "turboimagehost", "imx.to", "imgur.com"]
)
def host(request, monkeypatch):
    service = request.param
    if service == "pixhost.cc":
        server = FakePixhost()
        monkeypatch.setattr(config, "PIXHOST_API_BASE_URL", server.url)
        expected = "https://pixhost.example/show/1/queue.jpg"
    elif service == "vipr.im":
        server = FakeVipr()
        monkeypatch.setattr(vipr, "BASE_URL", server.url + "/")
        expected = expected_link("queue.jpg")[0]
    elif service == "imagebam.com":
        server = FakeImageBamServer()
        monkeypatch.setattr(imagebam, "IMAGEBAM_URL", server.url)
        monkeypatch.setattr(imagebam, "RESULT_POLL_DELAYS_MS", (20, 40, 80))
        expected = VIEW_URL.format("ME001")
    elif service == "turboimagehost":
        server = FakeTurbo()
        monkeypatch.setattr(turbo, "BASE_URL", server.url)
        expected = f"{server.url}/p/5000/queue.jpg.html"
    else:
        server, expected = _api_server(monkeypatch, service)
    try:
        yield service, expected
    finally:
        server.close()


def test_saved_host_link(qtbot, tmp_path, monkeypatch, host, bridge):  # noqa: F811
    service, expected = host
    monkeypatch.setattr(config, "SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(config, "LEGACY_SETTINGS_FILE", "")
    credentials = {
        **CREDS,
        "imx_user": "test-user",
        "imx_pass": "test-password",
        "imx_api": "test-api",
        "imgur_client_id": "test-client",
    }
    window = MainWindow(
        settings_manager=SettingsManager(),
        templates=TemplateManager(str(tmp_path / "templates.json")),
        credentials=credentials,
        output_dir=tmp_path / "output",
        history_dir=tmp_path / "history",
    )
    qtbot.addWidget(window, before_close_func=lambda widget: widget.shutdown())
    window.auto_copy.setChecked(False)
    window.show()
    window.host.service.setCurrentIndex(window.host.service.findData(service))
    window.host.auto_gallery.setChecked(False)
    assert window.host.plugin.id == service
    assert not window.host.issues(credentials)
    path = str(tmp_path / "queue.jpg")
    image = QImage(64, 64, QImage.Format_RGB32)
    image.fill(QColor("orange"))
    assert image.save(path)
    group = window.view.add_group("Test", [path], {})
    window.start()
    assert window.uploads.busy, window.activity.toPlainText()
    assert window.uploads.manager.bridge is bridge
    qtbot.waitUntil(lambda: not window.uploads.busy, timeout=30000)
    item = group.batch[path]
    assert item.state == "success", item.error
    assert item.result[0] == expected
    assert group.batch.progress.ready and not window.uploads.unsaved
    (output,) = map(Path, window.uploads.files)
    assert output.parent == tmp_path / "output"
    assert expected in output.read_text(encoding="utf-8")
    assert (tmp_path / "history" / output.name).read_bytes() == output.read_bytes()
    window.close()
