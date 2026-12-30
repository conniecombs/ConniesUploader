# SPDX-License-Identifier: MIT
"""Interrupt real sidecar uploads and retry against the five local test hosts."""

from pathlib import Path

import pytest

from modules import upload_manager
from modules.sidecar import PROCESS_RESTARTED_MSG
from modules.ui_qt import uploads
from tests.test_python_upload_path_e2e import SlowHost, bridge, sidecar_binary  # noqa: F401
from tests.test_vipr_e2e import CREDS
from tests_qt.test_host_dispatch import host  # noqa: F401
from tests_qt.test_window import image

pytestmark = [pytest.mark.integration, pytest.mark.requires_go]


@pytest.mark.parametrize("interruption", ["stop", "crash"])
def test_interrupt_and_retry(
    window, qtbot, tmp_path, monkeypatch, host, bridge, interruption  # noqa: F811
):
    service, expected = host
    monkeypatch.setattr(uploads, "UploadManager", upload_manager.UploadManager)
    window.credentials.update(
        **CREDS,
        imx_user="test-user",
        imx_pass="test-password",
        imx_api="test-api",
        imgur_client_id="test-client",
    )
    window.host.service.setCurrentIndex(window.host.service.findData(service))
    window.host.auto_gallery.setChecked(False)
    path = image(tmp_path, "queue.jpg")
    group = window.view.add_group("Test", [path], {})
    plugin = type(window.host.plugin)
    build = plugin.build_raw_upload_request
    stalled = SlowHost()

    def hold_request(self, *args, **kwargs):
        return {**build(self, *args, **kwargs), "url": stalled.url + "/hang"}

    # Let the first request reach the server, then interrupt while the Go
    # worker waits for its reply. The retry uses the normal loopback endpoint.
    try:
        with monkeypatch.context() as patch:
            patch.setattr(plugin, "build_raw_upload_request", hold_request)
            window.upload.click()
            assert window.uploads.busy, window.activity.toPlainText()
            assert window.uploads.manager.bridge is bridge
            qtbot.waitUntil(
                lambda: "/hang" in stalled.paths or not window.uploads.busy, timeout=15000
            )
            assert "/hang" in stalled.paths, window.feedback.results.toPlainText()
            if interruption == "stop":
                window.stop_button.click()
                assert not window.retry.isEnabled()
            else:
                before = bridge.generation
                bridge.restart_delay = 0.1
                bridge.proc.kill()
                qtbot.waitUntil(
                    lambda: bridge.generation > before and bridge.is_process_alive(), timeout=15000
                )
            qtbot.waitUntil(lambda: not window.uploads.busy, timeout=15000)
    finally:
        stalled.close()

    report = Path(window.uploads.files[0]).read_text(encoding="utf-8")
    if interruption == "stop":
        assert group.batch[path].state == "cancelled"
        assert "CANCELLED" in report
    else:
        assert group.batch[path].state == "failed"
        assert PROCESS_RESTARTED_MSG in report
        assert "Retry failed images" in window.feedback.results.toPlainText()
    assert window.retry.isEnabled() and not window.copy_button.isEnabled()
    window.retry.click()
    qtbot.waitUntil(lambda: not window.uploads.busy, timeout=15000)
    assert group.batch[path].state == "success", window.activity.toPlainText()
    assert expected in window.uploads.texts[0]
    assert not window.retry.isEnabled() and window.copy_button.isEnabled()
    assert "0 failed" in window.feedback.results.toPlainText()
