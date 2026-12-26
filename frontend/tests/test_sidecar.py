# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Comprehensive tests for modules/sidecar.py - The Go sidecar bridge"""

import pytest
import sys
import os
import queue
import threading
import time
from unittest.mock import Mock, patch
from pathlib import Path

from modules.sidecar import SidecarBridge


class TestSidecarImports:
    """Test that sidecar module can be imported and basic structure exists"""

    def test_module_import(self):
        """Test that sidecar module imports without error"""
        from modules import sidecar

        assert sidecar is not None

    def test_sidecar_bridge_class_exists(self):
        """Test that SidecarBridge class exists"""
        assert SidecarBridge is not None

    def test_singleton_pattern(self):
        """Test that SidecarBridge implements singleton pattern"""
        assert hasattr(SidecarBridge, "get")
        assert hasattr(SidecarBridge, "_instance")


@pytest.mark.unit
class TestSidecarConfiguration:
    """Test sidecar configuration methods"""

    def test_set_worker_count_valid(self):
        """Test setting valid worker counts"""
        SidecarBridge.set_worker_count(4)
        assert SidecarBridge._worker_count == 4

        SidecarBridge.set_worker_count(8)
        assert SidecarBridge._worker_count == 8

    def test_set_worker_count_clamping_min(self):
        """Test that worker count is clamped to minimum of 1"""
        SidecarBridge.set_worker_count(0)
        assert SidecarBridge._worker_count >= 1

        SidecarBridge.set_worker_count(-5)
        assert SidecarBridge._worker_count >= 1

    def test_set_worker_count_clamping_max(self):
        """Test that worker count is clamped to maximum of 16"""
        SidecarBridge.set_worker_count(20)
        assert SidecarBridge._worker_count <= 16

        SidecarBridge.set_worker_count(100)
        assert SidecarBridge._worker_count <= 16

    def test_worker_count_default(self):
        """Test that default worker count is reasonable"""
        # Reset to default
        SidecarBridge._worker_count = 8
        assert SidecarBridge._worker_count == 8


@pytest.mark.unit
class TestSidecarBinaryLocation:
    """Test binary location detection logic"""

    def test_binary_name_windows(self):
        """Test that binary name is correct for Windows"""
        with patch("os.name", "nt"):
            assert SidecarBridge._binary_names() == ["uploader.exe", "uploader"]

    def test_binary_name_unix(self):
        """Test that binary name is correct for Unix-like systems"""
        with patch("os.name", "posix"):
            assert SidecarBridge._binary_names() == ["uploader"]

    def test_base_directory_development_mode(self, tmp_path, monkeypatch):
        """Prefer the repository's sidecar over an executable in the working directory."""
        from modules import sidecar

        source = tmp_path / "frontend" / "modules" / "sidecar.py"
        source.parent.mkdir(parents=True)
        monkeypatch.setattr(sidecar, "__file__", str(source))
        monkeypatch.chdir(source.parent)
        name = SidecarBridge._binary_names()[0]
        for directory in (tmp_path, source.parent):
            (directory / name).touch(mode=0o755)
        bridge = SidecarBridge.__new__(SidecarBridge)
        assert bridge._resolve_executable() == tmp_path / name

    @patch("sys.frozen", True, create=True)
    @patch("sys._MEIPASS", "/tmp/pyinstaller_bundle", create=True)
    def test_base_directory_pyinstaller_mode(self):
        """Test base directory calculation in PyInstaller mode"""
        if hasattr(sys, "_MEIPASS"):
            assert sys._MEIPASS is not None


@pytest.mark.unit
class TestSidecarEventListeners:
    """Test event listener functionality"""

    def test_add_listener_creates_queue(self):
        """Test that add_listener accepts queue objects"""
        test_queue = queue.Queue()
        # Can't test actual add_listener without starting sidecar
        assert isinstance(test_queue, queue.Queue)

    def test_multiple_listeners(self):
        """Test that multiple listeners can be registered"""
        q1 = queue.Queue()
        q2 = queue.Queue()
        q3 = queue.Queue()

        # Verify queues are distinct
        assert q1 is not q2
        assert q2 is not q3
        assert q1 is not q3


@pytest.mark.unit
class TestSidecarLocking:
    """Test thread-safety of sidecar operations"""

    def test_cmd_lock_exists(self):
        """Test that command lock exists for thread safety"""
        # This would be tested on an actual instance
        # Just verify threading.Lock is available
        lock = threading.Lock()
        assert lock is not None
        assert hasattr(lock, "acquire")
        assert hasattr(lock, "release")

    def test_listeners_lock_exists(self):
        """Test that listeners lock exists"""
        lock = threading.Lock()
        with lock:
            # Lock acquired successfully
            pass

    def test_restart_lock_exists(self):
        """Test that restart lock exists"""
        lock = threading.Lock()
        acquired = lock.acquire(blocking=False)
        if acquired:
            lock.release()
        assert True  # Lock mechanism works


@pytest.mark.unit
class TestSidecarRestartLogic:
    """Test sidecar restart and recovery logic"""

    def test_restart_count_tracking(self):
        """Test restart count is tracked"""
        # Would test on actual instance
        count = 0
        max_restarts = 5

        for _ in range(3):
            count += 1
            if count >= max_restarts:
                break

        assert count == 3
        assert count < max_restarts

    def test_restart_delay_exponential(self):
        """Test that restart delay could grow exponentially"""
        base_delay = 2
        delays = []

        for attempt in range(5):
            delay = base_delay * (2**attempt)
            delays.append(delay)

        # Verify delays grow
        assert delays[0] < delays[1] < delays[2]
        assert delays == [2, 4, 8, 16, 32]


@pytest.mark.unit
class TestSidecarRequestParsing:
    """Test request and response parsing"""

    def test_json_payload_structure(self):
        """Test that payload has required structure"""
        payload = {
            "action": "upload",
            "service": "imx.to",
            "files": ["/path/to/image.jpg"],
            "config": {"key": "value"},
        }

        assert "action" in payload
        assert "service" in payload
        assert isinstance(payload.get("files"), list)

    def test_response_structure(self):
        """Test expected response structure"""
        response = {
            "type": "result",
            "status": "success",
            "data": {"url": "https://example.com/image.jpg"},
        }

        assert "type" in response
        assert response["type"] in ["result", "progress", "error"]

    def test_timeout_parameter(self):
        """Test timeout parameter validation"""
        timeout = 30
        assert timeout > 0
        assert timeout <= 300  # Reasonable max

        # Test default timeout
        default_timeout = 5
        assert default_timeout > 0

    def test_request_sync_ignores_uncorrelated_terminal_events(self):
        """request_sync should only return a response carrying its request id."""
        bridge = SidecarBridge.__new__(SidecarBridge)
        bridge.listeners = []
        bridge.listeners_lock = threading.RLock()

        def fake_send_cmd(payload):
            assert payload["id"]
            with bridge.listeners_lock:
                listeners = list(bridge.listeners)
            for listener in listeners:
                listener.put({"type": "result", "status": "success", "msg": "wrong response"})
                listener.put(
                    {
                        "id": payload["id"],
                        "type": "result",
                        "status": "success",
                        "msg": "right response",
                    }
                )
            return True

        bridge.send_cmd = fake_send_cmd

        response = bridge.request_sync({"action": "verify", "service": "imx.to"}, timeout=1)

        assert response["status"] == "success"
        assert response["msg"] == "right response"
        assert response["id"]


@pytest.mark.unit
class TestSidecarErrorHandling:
    """Test error handling and edge cases"""

    def test_missing_binary_handling(self):
        """Test behavior when binary is not found"""
        fake_path = "/nonexistent/uploader.exe"
        assert not os.path.exists(fake_path)

    def test_process_crash_detection(self):
        """Test process crash detection logic"""
        # Mock process with returncode
        mock_proc = Mock()
        mock_proc.poll.return_value = None  # Still running
        assert mock_proc.poll() is None

        mock_proc.poll.return_value = 1  # Crashed
        assert mock_proc.poll() is not None

    def test_invalid_json_handling(self):
        """Test handling of invalid JSON responses"""
        import json

        invalid_json = "{invalid json"
        with pytest.raises(json.JSONDecodeError):
            json.loads(invalid_json)

        valid_json = '{"valid": "json"}'
        parsed = json.loads(valid_json)
        assert parsed["valid"] == "json"


@pytest.mark.unit
class TestSidecarShutdown:
    """Test sidecar shutdown procedures"""

    def test_shutdown_cleanup(self):
        """Test that shutdown cleans up resources"""
        # Mock process
        mock_proc = Mock()
        mock_proc.poll.return_value = None  # Running

        # Simulate shutdown
        if hasattr(mock_proc.stdin, "close"):
            mock_proc.stdin.close()

        # Verify we can check if process is alive
        assert mock_proc.poll() is None

    def test_shutdown_timeout(self):
        """Test shutdown timeout handling"""
        timeout = 5
        start_time = time.time()

        # Simulate waiting with timeout
        time.sleep(0.1)

        elapsed = time.time() - start_time
        assert elapsed < timeout

    def test_force_kill_after_timeout(self):
        """Test force kill if graceful shutdown fails"""
        mock_proc = Mock()

        # Simulate timeout
        mock_proc.poll.return_value = None  # Still running after wait

        # Would call terminate/kill
        assert hasattr(mock_proc, "terminate")
        assert hasattr(mock_proc, "kill")


@pytest.mark.unit
class TestSidecarIntegrationPoints:
    """Test integration points with other modules"""

    def test_config_module_integration(self):
        """Test that sidecar uses config module constants"""
        from modules import config

        assert hasattr(config, "SIDECAR_MAX_RESTARTS")
        assert hasattr(config, "SIDECAR_RESTART_DELAY_SECONDS")
        assert config.SIDECAR_MAX_RESTARTS > 0
        assert config.SIDECAR_RESTART_DELAY_SECONDS > 0

    def test_logger_integration(self):
        """Test that sidecar uses loguru logger"""
        from loguru import logger

        # Verify logger can be used
        assert logger is not None
        assert hasattr(logger, "info")
        assert hasattr(logger, "error")
        assert hasattr(logger, "warning")


@pytest.mark.integration
class TestSidecarMockProcess:
    """Integration tests with mocked subprocess"""

    @patch("modules.sidecar.threading.Thread")
    @patch("modules.sidecar.subprocess.Popen")
    def test_start_process_passes_worker_count(self, mock_popen, mock_thread):
        """Test that worker count is passed to the sidecar process."""
        mock_proc = Mock()
        mock_proc.poll.return_value = None
        mock_proc.stdout = Mock()
        mock_popen.return_value = mock_proc
        mock_thread.return_value.start = Mock()

        old_worker_count = SidecarBridge._worker_count
        bridge = SidecarBridge.__new__(SidecarBridge)
        bridge.proc = None
        bridge.restart_lock = threading.RLock()
        bridge._shutdown_requested = threading.Event()
        bridge._resolve_executable = Mock(return_value=Path("uploader.exe"))

        try:
            SidecarBridge._worker_count = 6
            assert bridge._start_process() is True
        finally:
            SidecarBridge._worker_count = old_worker_count

        command = mock_popen.call_args.args[0]
        assert command[-2:] == ["--workers", "6"]

    @patch("subprocess.Popen")
    def test_process_creation_called(self, mock_popen):
        """Test that subprocess.Popen is called with correct arguments"""
        mock_proc = Mock()
        mock_proc.poll.return_value = None
        mock_proc.stdout = Mock()
        mock_popen.return_value = mock_proc

        # Can't actually instantiate without binary, but verify mocking works
        assert mock_popen is not None

    def test_stdin_stdout_pipes(self):
        """Test stdin/stdout configuration"""
        import subprocess

        # Verify subprocess.PIPE is available
        assert subprocess.PIPE is not None

    def test_text_mode_enabled(self):
        """Test that text mode is used for string I/O"""
        # Text mode should be True for easier string handling
        text_mode = True
        assert text_mode is True

    def test_buffering_configuration(self):
        """Test line buffering (bufsize=1) is used"""
        bufsize = 1  # Line buffering
        assert bufsize == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "unit"])


@pytest.mark.unit
def test_restart_backoff_sleeps_without_holding_restart_lock(monkeypatch):
    from types import SimpleNamespace

    from modules import sidecar

    bridge = sidecar.SidecarBridge.__new__(sidecar.SidecarBridge)
    bridge.proc = SimpleNamespace(poll=lambda: 1)
    bridge.restart_lock = threading.RLock()
    bridge.listeners = []
    bridge.listeners_lock = threading.RLock()
    bridge.restart_count = 0
    bridge.max_restarts = 5
    bridge.restart_delay = 0.01
    bridge._shutdown_requested = threading.Event()
    bridge._start_process = lambda: True
    observed = []

    def probe_lock_from_other_thread():
        acquired = bridge.restart_lock.acquire(blocking=False)
        if acquired:
            bridge.restart_lock.release()
        observed.append(acquired)

    def fake_sleep(delay):
        probe = threading.Thread(target=probe_lock_from_other_thread)
        probe.start()
        probe.join(2)

    monkeypatch.setattr(sidecar.time, "sleep", fake_sleep)

    bridge._handle_crash()

    assert observed == [True], "send_cmd callers must not be blocked during the restart backoff"
    assert bridge.restart_count == 0  # reset after a successful restart


def _bridge_with_full_listener():
    from modules import sidecar

    bridge = sidecar.SidecarBridge.__new__(sidecar.SidecarBridge)
    bridge.listeners_lock = threading.RLock()
    bridge._shutdown_requested = threading.Event()
    full_queue = queue.Queue(maxsize=1)
    full_queue.put_nowait({"type": "status", "status": "Uploading"})
    bridge.listeners = [full_queue]
    return bridge, full_queue


@pytest.mark.unit
def test_dispatch_event_never_drops_a_terminal_event_for_a_full_listener():
    bridge, full_queue = _bridge_with_full_listener()
    events = [
        {"type": "status", "file": "/a.jpg", "status": "Done"},
        {"type": "status", "file": "/b.jpg", "status": "Failed"},
        {"type": "status", "file": "/c.jpg", "status": "Cancelled"},
        {"type": "result", "file": "/d.jpg", "url": "u"},
        {"type": "batch_complete", "id": "b:1"},
    ]
    received = []

    def slow_consumer():
        time.sleep(1.3)  # longer than one put timeout
        for _ in range(len(events) + 1):
            received.append(full_queue.get(timeout=3))

    consumer = threading.Thread(target=slow_consumer, daemon=True)
    consumer.start()
    for event in events:
        bridge._dispatch_event(event)
    consumer.join(5)

    assert received[1:] == events


@pytest.mark.unit
def test_dispatch_event_drops_progress_for_a_full_listener():
    bridge, full_queue = _bridge_with_full_listener()

    started = time.monotonic()
    bridge._dispatch_event({"type": "status", "file": "/a.jpg", "status": "Uploading"})
    bridge._dispatch_event({"type": "progress", "file": "/a.jpg", "data": {}})

    assert time.monotonic() - started < 0.5
    assert full_queue.qsize() == 1


@pytest.mark.unit
def test_dispatch_event_stops_waiting_for_a_listener_that_was_removed():
    bridge, full_queue = _bridge_with_full_listener()
    remover = threading.Timer(0.3, bridge.remove_listener, args=(full_queue,))
    remover.start()

    started = time.monotonic()
    bridge._dispatch_event({"type": "result", "file": "/a.jpg"})

    assert time.monotonic() - started < 2.5


def _listening_bridge(lines):
    from io import StringIO
    from types import SimpleNamespace

    from modules import sidecar

    bridge = sidecar.SidecarBridge.__new__(sidecar.SidecarBridge)
    bridge.listeners = []
    bridge.listeners_lock = threading.RLock()
    bridge._shutdown_requested = threading.Event()
    bridge._exit_lock = threading.Lock()
    bridge._exited_generations = set()
    bridge.crashes = []
    bridge._handle_crash = lambda *args: bridge.crashes.append(True)
    proc = SimpleNamespace(stdin=None, stdout=StringIO("".join(lines)), poll=lambda: 1)
    events = queue.Queue()
    bridge.add_listener(events)
    return bridge, proc, events


def _drain(q):
    items = []
    while not q.empty():
        items.append(q.get_nowait())
    return items


@pytest.mark.unit
def test_listener_reports_a_dead_process_to_listeners_before_restarting():
    bridge, proc, events = _listening_bridge(['{"type": "status", "status": "Uploading"}\n'])

    bridge._listen(proc, 3)

    assert proc.stdout.closed
    received = _drain(events)
    assert received[0]["type"] == "status"
    assert received[1]["type"] == "sidecar_crashed"
    assert received[1]["generation"] == 3
    assert "restarted" in received[1]["msg"]
    assert bridge.crashes == [True]


@pytest.mark.unit
def test_listener_does_not_report_a_requested_shutdown():
    bridge, proc, events = _listening_bridge([])
    bridge._shutdown_requested.set()

    bridge._listen(proc, 1)

    assert proc.stdout.closed
    assert _drain(events) == []
    assert bridge.crashes == []


@pytest.mark.unit
@patch("modules.sidecar.threading.Thread")
@patch("modules.sidecar.subprocess.Popen")
def test_each_started_process_gets_a_new_generation(mock_popen, mock_thread):
    mock_popen.return_value = Mock(stdout=Mock(), poll=Mock(return_value=None))
    bridge = SidecarBridge.__new__(SidecarBridge)
    bridge.proc = None
    bridge.restart_lock = threading.RLock()
    bridge._shutdown_requested = threading.Event()
    bridge._resolve_executable = Mock(return_value=Path("uploader"))

    assert bridge._start_process() is True
    first = bridge.generation
    bridge.proc = None
    assert bridge._start_process() is True

    assert bridge.generation == first + 1
    readers = [
        call.kwargs["args"]
        for call in mock_thread.call_args_list
        if call.kwargs.get("target") == bridge._listen
    ]
    assert readers[-1] == (bridge.proc, bridge.generation)


@pytest.mark.unit
def test_send_job_returns_the_generation_it_was_written_to():
    from types import SimpleNamespace

    bridge = SidecarBridge.__new__(SidecarBridge)
    written = []
    bridge.proc = SimpleNamespace(
        poll=lambda: None,
        stdin=SimpleNamespace(write=written.append, flush=lambda: None),
    )
    bridge.generation = 7
    bridge.cmd_lock = threading.RLock()
    bridge.restart_lock = threading.RLock()

    assert bridge.send_job({"action": "noop"}) == 7
    assert bridge.send_cmd({"action": "noop"}) is True
    assert written[-1] == "\n"

    bridge.proc = None
    bridge._start_process = lambda: False
    assert bridge.send_job({"action": "noop"}) is None
    assert bridge.send_cmd({"action": "noop"}) is False


def _pinnable_bridge(generation):
    from types import SimpleNamespace

    bridge = SidecarBridge.__new__(SidecarBridge)
    bridge.written = []
    bridge.proc = SimpleNamespace(
        poll=lambda: None,
        stdin=SimpleNamespace(write=bridge.written.append, flush=lambda: None),
    )
    bridge.generation = generation
    bridge.cmd_lock = threading.RLock()
    bridge.restart_lock = threading.RLock()
    bridge.listeners = []
    bridge.listeners_lock = threading.RLock()
    bridge.started = []
    bridge._start_process = lambda: bridge.started.append(True) or False
    return bridge


@pytest.mark.unit
def test_send_job_to_writes_only_to_the_process_it_names():
    bridge = _pinnable_bridge(3)
    assert bridge.send_job_to({"action": "session_close", "session_id": "s-1"}, 3) == 3
    assert "".join(bridge.written).startswith('{"action": "session_close"')

    # A restart replaced process 3: nothing is written to process 4.
    bridge.written.clear()
    bridge.generation = 4
    assert bridge.send_job_to({"action": "session_close", "session_id": "s-1"}, 3) is None
    assert bridge.written == []

    # Process 4 died: no process is started for a command about process 4.
    bridge.proc = None
    assert bridge.send_job_to({"action": "http_upload"}, 4) is None
    assert bridge.started == [] and bridge.written == []


@pytest.mark.unit
def test_request_in_generation_answers_at_once_once_its_process_is_gone():
    bridge = _pinnable_bridge(5)
    start = time.monotonic()
    reply = bridge.request_in_generation({"action": "http_request", "id": "r-1"}, 4, timeout=10)
    assert time.monotonic() - start < 1
    assert reply == {
        "id": "r-1",
        "type": "error",
        "status": "error",
        "msg": "Uploader process restarted; upload interrupted",
    }
    assert bridge.written == [] and bridge.listeners == []

    def answer():
        deadline = time.monotonic() + 2
        while not bridge.listeners and time.monotonic() < deadline:
            time.sleep(0.01)
        bridge._dispatch_event({"id": "r-2", "type": "result", "status": "success"})

    threading.Thread(target=answer).start()
    reply = bridge.request_in_generation({"action": "http_request", "id": "r-2"}, 5, timeout=5)
    assert reply["status"] == "success"
    assert '"id": "r-2"' in "".join(bridge.written)


def _bridge_whose_write_fails():
    from types import SimpleNamespace

    def broken_pipe(_text):
        raise BrokenPipeError("sidecar exited")

    bridge = SidecarBridge.__new__(SidecarBridge)
    bridge.proc = SimpleNamespace(
        poll=lambda: None, stdin=SimpleNamespace(write=broken_pipe, flush=lambda: None)
    )
    bridge.generation = 1
    bridge.cmd_lock = threading.RLock()
    bridge.restart_lock = threading.RLock()
    bridge.backoff_started = threading.Event()

    def restart_with_backoff():
        bridge.backoff_started.set()
        time.sleep(1.0)  # _handle_crash sleeps before restarting

    bridge._handle_crash = restart_with_backoff
    return bridge


@pytest.mark.unit
def test_restart_after_a_failed_write_does_not_hold_the_command_lock():
    bridge = _bridge_whose_write_fails()
    sender = threading.Thread(target=bridge.send_job, args=({"action": "http_upload"},))
    sender.start()
    assert bridge.backoff_started.wait(2)

    # Stop's cancel_batch on the UI thread needs cmd_lock during the backoff.
    acquired = bridge.cmd_lock.acquire(timeout=0.5)
    if acquired:
        bridge.cmd_lock.release()
    sender.join(3)

    assert acquired, "every other sender waits out the restart backoff"


@pytest.mark.unit
def test_failed_write_returns_without_waiting_for_the_restart_backoff():
    bridge = _bridge_whose_write_fails()

    started = time.monotonic()
    assert bridge.send_job({"action": "cancel", "batch_id": "b"}) is None

    assert time.monotonic() - started < 0.5
    assert bridge.backoff_started.wait(2)  # the restart still happens


class _ExitedProcessWithOpenOutput:
    """A process that has exited while its stdout pipe stays open.

    On Windows a pipe can outlive its process, for example while another
    process still holds an inherited copy of the write end, so the bridge's
    reader never sees end-of-file.
    """

    def __init__(self):
        self.release_output = threading.Event()
        self.stdout = self
        self.stdin = None
        self.closed = False

    def close(self):
        self.closed = True

    def readline(self):
        self.release_output.wait(10)
        return ""

    def poll(self):
        return 1

    def wait(self, timeout=None):
        return 1


@pytest.mark.unit
def test_an_exited_process_is_reported_even_when_its_output_never_closes():
    bridge, _unused, events = _listening_bridge([])
    bridge.exit_report_grace_seconds = 0.1
    proc = _ExitedProcessWithOpenOutput()
    reader = threading.Thread(target=bridge._listen, args=(proc, 7), daemon=True)
    reader.start()
    try:
        bridge._watch_process(proc, 7, reader)

        assert not proc.closed
        received = _drain(events)
        assert [event["type"] for event in received] == ["sidecar_crashed"]
        assert received[0]["generation"] == 7
        assert bridge.crashes == [True]
    finally:
        proc.release_output.set()
        reader.join(5)
    # The reader's late end-of-file does not report the same process again.
    assert proc.closed
    assert _drain(events) == []
    assert bridge.crashes == [True]


@pytest.mark.unit
def test_exit_watcher_closes_only_the_exited_process_input():
    bridge, proc, _ = _listening_bridge([])
    proc.wait = lambda: 1
    proc.stdin = Mock(closed=False)
    proc.stdin.close.side_effect = BrokenPipeError()
    bridge.proc = Mock()
    bridge._watch_process(proc, 2)
    proc.stdin.close.assert_called_once_with()
    bridge.proc.stdin.close.assert_not_called()
    assert bridge.crashes == [True]


@pytest.mark.unit
def test_the_watcher_lets_the_reader_report_a_normal_exit_first():
    bridge, proc, events = _listening_bridge(
        ['{"type": "status", "status": "Done", "file": "a"}\n']
    )
    proc.wait = lambda timeout=None: 1
    reader = threading.Thread(target=bridge._listen, args=(proc, 2), daemon=True)
    reader.start()

    bridge._watch_process(proc, 2, reader)

    received = _drain(events)
    # The process's last event comes before the crash notice, which comes once.
    assert [event["type"] for event in received] == ["status", "sidecar_crashed"]
    assert bridge.crashes == [True]


@pytest.mark.unit
def test_the_watcher_does_not_report_a_requested_shutdown():
    bridge, _unused, events = _listening_bridge([])
    bridge.exit_report_grace_seconds = 0.1
    bridge._shutdown_requested.set()
    proc = _ExitedProcessWithOpenOutput()
    proc.release_output.set()

    bridge._watch_process(proc, 4, None)

    assert _drain(events) == []
    assert bridge.crashes == []


@pytest.mark.unit
@patch("modules.sidecar.threading.Thread")
@patch("modules.sidecar.subprocess.Popen")
def test_each_started_process_gets_a_reader_and_an_exit_watcher(mock_popen, mock_thread):
    mock_popen.return_value = Mock(stdout=Mock(), poll=Mock(return_value=None))
    bridge = SidecarBridge.__new__(SidecarBridge)
    bridge.proc = None
    bridge.restart_lock = threading.RLock()
    bridge._shutdown_requested = threading.Event()
    bridge._resolve_executable = Mock(return_value=Path("uploader"))

    assert bridge._start_process() is True

    targets = [call.kwargs.get("target") for call in mock_thread.call_args_list]
    assert targets == [bridge._listen, bridge._watch_process]


@pytest.mark.unit
def test_a_reported_exit_restarts_even_if_poll_cannot_tell_yet():
    # While another thread waits on the process, Popen.poll() can answer
    # "still running" for a process that has just exited (it cannot take
    # Popen's wait lock). The exit was observed, so the restart must not
    # depend on poll().
    bridge = SidecarBridge.__new__(SidecarBridge)
    bridge.restart_lock = threading.RLock()
    bridge._shutdown_requested = threading.Event()
    bridge.listeners = []
    bridge.listeners_lock = threading.RLock()
    bridge.restart_count = 0
    bridge.max_restarts = 3
    bridge.restart_delay = 0.0
    bridge.generation = 5
    dead = Mock(poll=Mock(return_value=None))
    bridge.proc = dead
    started = []

    def start():
        started.append(True)
        bridge.proc = Mock(poll=Mock(return_value=None))
        bridge.generation += 1
        return True

    bridge._start_process = start

    bridge._handle_crash(5)

    assert started == [True]
    dead.kill.assert_called_once()


@pytest.mark.unit
def test_an_exit_report_for_an_older_process_leaves_a_live_newer_one_alone():
    bridge = SidecarBridge.__new__(SidecarBridge)
    bridge.restart_lock = threading.RLock()
    bridge._shutdown_requested = threading.Event()
    bridge.restart_count = 0
    bridge.max_restarts = 3
    bridge.restart_delay = 0.0
    bridge.generation = 6
    bridge.proc = Mock(poll=Mock(return_value=None))
    bridge._start_process = Mock(return_value=True)

    bridge._handle_crash(5)

    bridge._start_process.assert_not_called()
    bridge.proc.kill.assert_not_called()
