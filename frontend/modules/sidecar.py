# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Thread-safe bridge for the Go upload sidecar process.

The bridge owns sidecar startup, shutdown, event fan-out, and synchronous
request helpers used by GUI code. It is intentionally defensive because it sits
between UI threads and a long-running subprocess.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, TextIO, Tuple

from loguru import logger

from . import config

JsonDict = Dict[str, Any]

# Event sent to listeners when a sidecar process exits without a shutdown
# request. Jobs written to that process (its "generation") are lost.
SIDECAR_CRASHED_EVENT = "sidecar_crashed"
PROCESS_RESTARTED_MSG = "Uploader process restarted; upload interrupted"
# Reply message of a request whose wait ended because its batch was cancelled.
REQUEST_CANCELLED_MSG = "Upload cancelled"
# Events a listener must receive (see SidecarBridge._dispatch_event). A raw
# upload's "result" is among them; its non-terminal "Uploaded" status is not.
TERMINAL_STATUSES = frozenset({"Done", "Failed", "Cancelled"})
TERMINAL_EVENT_TYPES = frozenset(
    {"result", "error", "batch_complete", SIDECAR_CRASHED_EVENT, "sidecar_stopped"}
)
_LATE_REPLIES_INIT_LOCK = threading.Lock()


class SidecarBridge:
    """Singleton process bridge for the Go sidecar."""

    _instance: Optional["SidecarBridge"] = None
    _instance_lock = threading.Lock()
    _worker_count: int = 8
    _min_workers: int = 1
    _max_workers: int = 16
    # Number of sidecar processes started so far; each process is identified
    # by the generation it was started with.
    generation: int = 0

    @classmethod
    def set_worker_count(cls, count: int) -> None:
        """Set the worker count and restart the sidecar if already running."""
        try:
            requested_count = int(count)
        except (TypeError, ValueError):
            logger.warning(f"Invalid worker count {count!r}; keeping {cls._worker_count}")
            return

        new_count = max(cls._min_workers, min(requested_count, cls._max_workers))
        if new_count == cls._worker_count:
            return

        cls._worker_count = new_count
        instance = cls._instance
        if instance and instance.is_process_alive():
            logger.info(f"Worker count changed to {new_count}; restarting sidecar")
            instance.restart_for_config_change()

    @classmethod
    def shutdown_if_started(cls) -> None:
        """Close an existing bridge without starting one for an idle window."""
        with cls._instance_lock:
            instance = cls._instance
        if instance is not None and not instance._shutdown_requested.is_set():
            instance.shutdown()

    @classmethod
    def get(cls) -> "SidecarBridge":
        """Return the process bridge singleton."""
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    # How long the exit watcher lets the stdout reader finish delivering a dead
    # process's last events (and report the exit itself) before reporting it.
    exit_report_grace_seconds = 2.0

    def __init__(self) -> None:
        self.proc: Optional[subprocess.Popen[str]] = None
        self.cmd_lock = threading.RLock()
        self.restart_lock = threading.RLock()
        self.listeners: List[queue.Queue[JsonDict]] = []
        self.listeners_lock = threading.RLock()
        self.restart_count = 0
        self.max_restarts = int(config.SIDECAR_MAX_RESTARTS)
        self.restart_delay = float(config.SIDECAR_RESTART_DELAY_SECONDS)
        self._shutdown_requested = threading.Event()
        self._listener_thread: Optional[threading.Thread] = None
        self._watcher_thread: Optional[threading.Thread] = None
        # Generations whose exit was already reported; the reader and the exit
        # watcher may both notice the same exit.
        self._exit_lock = threading.Lock()
        self._exited_generations: Set[int] = set()
        # Requests whose wait ended without a reply: id -> (generation of the
        # process it went to, name of the method that undoes a late reply).
        self._late_replies_lock = threading.Lock()
        self._late_replies: Dict[str, Tuple[Optional[int], str]] = {}

        self._start_process()

    @staticmethod
    def _binary_names() -> List[str]:
        if os.name != "nt":
            return ["uploader"]
        return ["uploader.exe", "uploader"]

    def _resolve_executable(self) -> Optional[Path]:
        """Find the bundled or development sidecar executable."""
        binary_names = self._binary_names()
        candidates: List[Path] = []

        if getattr(sys, "frozen", False):
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                candidates.extend(Path(meipass) / name for name in binary_names)
            candidates.extend(Path(sys.executable).resolve().parent / name for name in binary_names)
        else:
            candidates.extend(Path(__file__).resolve().parents[2] / name for name in binary_names)

        candidates.extend(Path.cwd() / name for name in binary_names)

        unique_candidates: List[Path] = []
        seen_candidates = set()
        for candidate in candidates:
            if candidate in seen_candidates:
                continue
            seen_candidates.add(candidate)
            unique_candidates.append(candidate)

        for candidate in unique_candidates:
            if candidate.is_file():
                return candidate

        logger.error(f"Sidecar executable '{binary_names[0]}' was not found")
        for index, candidate in enumerate(unique_candidates, start=1):
            logger.error(f"Search path {index}: {candidate}")
        return None

    def _start_process(self) -> bool:
        """Start the sidecar process if it is not already alive."""
        if self._shutdown_requested.is_set():
            logger.debug("Skipping sidecar start because shutdown was requested")
            return False

        with self.restart_lock:
            if self.is_process_alive():
                return True

            exe = self._resolve_executable()
            if exe is None:
                return False

            startupinfo = None
            if os.name == "nt":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            try:
                self.proc = subprocess.Popen(
                    [str(exe), "--workers", str(self._worker_count)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    startupinfo=startupinfo,
                )
            except OSError as exc:
                logger.exception(f"Failed to start sidecar: {exc}")
                self.proc = None
                return False

            self.generation += 1
            self._listener_thread = threading.Thread(
                target=self._listen,
                args=(self.proc, self.generation),
                name="SidecarListener",
                daemon=True,
            )
            self._listener_thread.start()
            self._watcher_thread = threading.Thread(
                target=self._watch_process,
                args=(self.proc, self.generation, self._listener_thread),
                name="SidecarExitWatcher",
                daemon=True,
            )
            self._watcher_thread.start()
            logger.info(f"Sidecar started: {exe} (workers: {self._worker_count})")
            return True

    def add_listener(self, q: queue.Queue[JsonDict]) -> None:
        """Register a queue to receive sidecar events."""
        with self.listeners_lock:
            if q not in self.listeners:
                self.listeners.append(q)

    def remove_listener(self, q: queue.Queue[JsonDict]) -> None:
        """Unregister a sidecar event queue."""
        with self.listeners_lock:
            try:
                self.listeners.remove(q)
            except ValueError:
                pass

    def is_process_alive(self) -> bool:
        """Return True when the sidecar process exists and is running."""
        return self.proc is not None and self.proc.poll() is None

    def _is_process_alive(self) -> bool:
        """Backward-compatible alias for older callers."""
        return self.is_process_alive()

    def _listen(self, proc: Any = None, generation: Optional[int] = None) -> None:
        """Read stdout from one sidecar process and dispatch JSON events."""
        if proc is None:
            proc = self.proc
        if generation is None:
            generation = self.generation
        if proc is None or proc.stdout is None:
            return

        # Only the reader closes its own pipe. Closing from shutdown could
        # block on readline if another process inherited the write end.
        with closing(proc.stdout) as stream:
            self._read_events(stream, generation)

    def _read_events(self, stream: TextIO, generation: int) -> None:
        while not self._shutdown_requested.is_set():
            try:
                line = stream.readline()
            except OSError as exc:
                logger.error(f"Sidecar stdout read failed: {exc}")
                self._process_exited(generation)
                return

            if line == "":
                if not self._shutdown_requested.is_set():
                    logger.warning("Sidecar stdout closed unexpectedly")
                    self._process_exited(generation)
                return

            line = line.strip()
            if not line:
                continue

            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                logger.warning(f"[GO-RAW] {line}")
                continue

            if not isinstance(data, dict):
                logger.warning(f"Ignoring non-object sidecar event: {data!r}")
                continue

            self._dispatch_event(data)

    def _watch_process(
        self, proc: Any, generation: int, reader: Optional[threading.Thread] = None
    ) -> None:
        """Report a process that exited even if its stdout never closes.

        The reader normally notices an exit by reaching the end of stdout, after
        it has delivered the process's last events. On Windows the pipe can stay
        open after the process is gone, for example while another process holds
        an inherited copy of its write end, and the reader then never sees the
        end. This waits for the process itself, gives the reader a moment to
        finish, and reports the exit if the reader has not.
        """
        try:
            proc.wait()
        except Exception as exc:  # a process object that cannot be waited on
            logger.debug(f"Sidecar exit watcher stopped: {exc}")
            return
        if reader is not None:
            reader.join(self.exit_report_grace_seconds)
        try:
            self._process_exited(generation)
        finally:
            # A crash bypasses _terminate_process. Clean up the pipe only
            # after reporting the exit. self.proc may already be a replacement.
            if proc.stdin is not None and not proc.stdin.closed:
                try:
                    proc.stdin.close()
                except OSError:
                    pass  # flushing a broken pipe

    def _process_exited(self, generation: int) -> None:
        """Tell listeners a process died, then restart it.

        Every job written to that process is lost, whether or not a restart
        follows, so listeners hear about it first and can end those jobs.
        Each process's exit is reported once, by the reader or the watcher.
        """
        if self._shutdown_requested.is_set():
            return
        with self._exit_lock:
            if generation in self._exited_generations:
                return
            self._exited_generations.add(generation)
        self._forget_late_replies(generation)
        self._dispatch_event(
            {
                "type": SIDECAR_CRASHED_EVENT,
                "generation": generation,
                "msg": PROCESS_RESTARTED_MSG,
            }
        )
        self._handle_crash(generation)

    def _handle_crash(self, generation: Optional[int] = None) -> None:
        """Handle sidecar crashes with bounded exponential-backoff restarts.

        ``generation`` is the process whose exit was observed (its stdout ended,
        or the exit watcher saw it exit). For the current process that is proof
        enough: Popen.poll() can still answer "running" for a just-exited
        process while another thread waits on it, so it is not asked. A report
        about an older process leaves a live newer one alone.
        """
        if self._shutdown_requested.is_set():
            return

        with self.restart_lock:
            if generation is not None and generation == self.generation and self.proc is not None:
                if self.proc.poll() is None:
                    # Gone as far as we can tell; make sure it cannot linger.
                    try:
                        self.proc.kill()
                    except OSError:
                        pass
            elif self.is_process_alive():
                return

            exit_code = self.proc.poll() if self.proc else None
            logger.error(f"Sidecar process exited unexpectedly (exit code: {exit_code})")

            if self.restart_count >= self.max_restarts:
                logger.critical(
                    f"Sidecar failed to restart after {self.max_restarts} attempts; giving up"
                )
                self._dispatch_event({"type": "sidecar_stopped", "msg": "Sidecar crash exhaustion"})
                self.proc = None
                return

            delay = self.restart_delay * (2**self.restart_count)
            self.restart_count += 1
            self.proc = None
            logger.info(
                f"Attempting sidecar restart in {delay:.1f}s "
                f"(attempt {self.restart_count}/{self.max_restarts})"
            )

        # Back off without holding restart_lock: send_cmd callers would
        # otherwise block for the whole delay instead of failing fast.
        time.sleep(delay)

        with self.restart_lock:
            if self.is_process_alive():
                return
            if self._start_process():
                logger.info("Sidecar restarted successfully")
                self.restart_count = 0

    @staticmethod
    def _is_terminal_event(data: JsonDict) -> bool:
        """Whether a listener must receive this event: it ends a file, job or process."""
        event_type = data.get("type")
        if event_type == "status":
            return data.get("status") in TERMINAL_STATUSES
        return event_type in TERMINAL_EVENT_TYPES

    def _put_until_delivered(self, listener: queue.Queue[JsonDict], data: JsonDict) -> None:
        """Wait for room in a full listener queue instead of dropping the event.

        Gives up only when the listener is removed or the bridge shuts down,
        since nobody would read the event then.
        """
        waited = False
        while True:
            try:
                listener.put(data, timeout=1.0)
                return
            except queue.Full:
                pass
            with self.listeners_lock:
                registered = listener in self.listeners
            if not registered or self._shutdown_requested.is_set():
                logger.warning("Dropping a sidecar event for a listener that is gone")
                return
            if not waited:
                waited = True
                logger.warning("A sidecar listener queue is full; waiting to deliver an event")

    def _dispatch_event(self, data: JsonDict) -> None:
        """Broadcast an event to listeners.

        Progress events are dropped when a listener's queue is full. Terminal
        events (a file's result, error, Done/Failed/Cancelled status, a job's
        batch_complete, and process crash/stop notices) are never dropped:
        the stdout reader waits for room instead.
        """
        event_type = data.get("type")
        if event_type == "log":
            logger.info(f"[GO] {data.get('msg', '')}")
        elif event_type in {"status", "result", "error", "data", "batch_complete"}:
            logger.debug(
                f"[GO-EVENT] type={event_type}, "
                f"file={data.get('file') or data.get('file_path') or 'N/A'}, "
                f"status={data.get('status', 'N/A')}"
            )

        with self.listeners_lock:
            listeners = list(self.listeners)

        must_deliver = self._is_terminal_event(data)
        stale_listeners: List[queue.Queue[JsonDict]] = []
        for listener in listeners:
            try:
                if must_deliver:
                    self._put_until_delivered(listener, data)
                else:
                    listener.put_nowait(data)
            except queue.Full:
                logger.warning("Dropping sidecar event because a listener queue is full")
            except Exception as exc:
                logger.warning(f"Removing failed sidecar listener: {exc}")
                stale_listeners.append(listener)

        if stale_listeners:
            with self.listeners_lock:
                for listener in stale_listeners:
                    try:
                        self.listeners.remove(listener)
                    except ValueError:
                        pass

        if must_deliver and data.get("id") and "_late_replies" in self.__dict__:
            self._take_late_reply(data)

    # --- Replies that arrive after their caller stopped waiting -----------------------

    def _late_reply_state(self) -> Tuple[threading.Lock, Dict[str, Tuple[Optional[int], str]]]:
        """The table of requests whose wait ended without a reply, created on first use."""
        with _LATE_REPLIES_INIT_LOCK:
            if "_late_replies" not in self.__dict__:
                self._late_replies_lock = threading.Lock()
                self._late_replies = {}
        return self._late_replies_lock, self._late_replies

    @staticmethod
    def _late_reply_handler(payload: JsonDict) -> Optional[str]:
        """How to undo ``payload`` if its reply comes after its caller stopped waiting.

        A session that opens after Python gave up on it would be used and
        closed by nobody (it would live until the idle reaper), so it is
        closed. Every other request is left as it is.
        """
        if payload.get("action") == "session_open":
            return "_close_late_session"
        return None

    def _expect_late_reply(self, request_id: str, generation: Optional[int], handler: str) -> None:
        lock, table = self._late_reply_state()
        with lock:
            table[request_id] = (generation, handler)

    def _take_late_reply(self, reply: JsonDict) -> None:
        """Run the undo step of a request whose caller stopped waiting, once."""
        lock, table = self._late_reply_state()
        with lock:
            entry = table.pop(str(reply.get("id")), None)
        if entry is None:
            return
        generation, handler = entry
        try:
            getattr(self, handler)(reply, generation)
        except Exception as exc:
            logger.warning(f"Could not undo the late reply to {reply.get('id')}: {exc}")

    def _forget_late_replies(self, generation: Optional[int]) -> None:
        """Process ``generation`` is gone: none of its requests will answer any more."""
        if "_late_replies" not in self.__dict__:
            return
        lock, table = self._late_reply_state()
        with lock:
            for request_id, (owner, _handler) in list(table.items()):
                if owner is None or generation is None or owner <= generation:
                    del table[request_id]

    def _close_late_session(self, reply: JsonDict, generation: Optional[int]) -> None:
        data = reply.get("data") if isinstance(reply.get("data"), dict) else {}
        session_id = str(data.get("session_id") or "")
        if reply.get("status") != "success" or not session_id:
            return
        logger.info(f"Closing transport session {session_id}: it opened after its caller gave up")
        payload = {
            "action": "session_close",
            "id": f"session-close:{uuid.uuid4().hex}",
            "session_id": session_id,
        }
        # Off the stdout reader thread, which must never wait on stdin. Only to
        # the process that opened it: another process never had the session.
        if generation is None:
            target, args = self.send_cmd, (payload,)
        else:
            target, args = self.send_job_to, (payload, generation)
        threading.Thread(target=target, args=args, name="SidecarLateClose", daemon=True).start()

    def send_cmd(self, payload: JsonDict) -> bool:
        """Send a JSON command to the sidecar."""
        return self.send_job(payload) is not None

    def send_job(self, payload: JsonDict) -> Optional[int]:
        """Send a JSON command; return the generation of the process it reached.

        Returns None when the command could not be written. A caller that
        tracks long-running jobs compares the generation with the one in a
        ``sidecar_crashed`` event to know whether its job was lost.
        """
        if not self.is_process_alive():
            logger.warning("Sidecar is not running; attempting restart")
            self._start_process()
        return self._write(payload, None)

    def send_job_to(self, payload: JsonDict, generation: int) -> Optional[int]:
        """Send a JSON command only to process ``generation``; return it, or None.

        For commands about something that lives in one process, such as a
        transport session: once that process is gone (dead, or replaced by a
        restart) the command is not written, and no process is started for
        it. The check and the write are one step, so a restart between them
        cannot route the command to the new process.
        """
        return self._write(payload, generation)

    def _write(self, payload: JsonDict, only_generation: Optional[int]) -> Optional[int]:
        with self.restart_lock:
            proc = self.proc
            generation = self.generation
        if only_generation is not None and generation != only_generation:
            logger.debug(
                f"Not sending {payload.get('action')}: process {only_generation} is gone "
                f"(now {generation})"
            )
            return None
        if proc is None or proc.poll() is not None or proc.stdin is None:
            logger.error("Cannot send command; sidecar is unavailable")
            return None

        with self.cmd_lock:
            try:
                json.dump(payload, proc.stdin)
                proc.stdin.write("\n")
                proc.stdin.flush()
                return generation
            except (BrokenPipeError, OSError, ValueError) as exc:
                logger.error(f"Send error: {exc}")
        # Restart off this thread and without cmd_lock: the restart backs off
        # for seconds, and other senders (Stop's cancel on the Tk thread
        # among them) must fail fast meanwhile, not wait for it.
        threading.Thread(target=self._handle_crash, name="SidecarRestart", daemon=True).start()
        return None

    def request_sync(
        self,
        payload: JsonDict,
        timeout: float = 5.0,
        cancel_event: Optional[threading.Event] = None,
    ) -> JsonDict:
        """Send a command and wait for a correlated terminal response.

        With ``cancel_event``, the wait ends (status ``cancelled``) as soon as
        the event is set, and a request is not sent once it is set.
        """
        reply, _ = self._request(payload, timeout, cancel_event, track_generation=False)
        return reply

    def request_with_generation(
        self,
        payload: JsonDict,
        timeout: float = 5.0,
        cancel_event: Optional[threading.Event] = None,
    ) -> Tuple[JsonDict, Optional[int]]:
        """``request_sync`` that also returns the process generation it reached.

        Knowing the process also lets the wait end at once when that process
        dies (``sidecar_crashed`` for its generation or ``sidecar_stopped``)
        instead of running into the timeout.
        """
        return self._request(payload, timeout, cancel_event, track_generation=True)

    def request_in_generation(
        self,
        payload: JsonDict,
        generation: int,
        timeout: float = 5.0,
        cancel_event: Optional[threading.Event] = None,
    ) -> JsonDict:
        """``request_with_generation`` sent only to process ``generation`` (``send_job_to``).

        Once that process is gone the request is not sent and is answered at
        once with PROCESS_RESTARTED_MSG: a request on a transport session
        must never reach a process that does not have the session.
        """
        reply, _ = self._request(
            payload, timeout, cancel_event, track_generation=True, only_generation=generation
        )
        return reply

    def _request(
        self,
        payload: JsonDict,
        timeout: float,
        cancel_event: Optional[threading.Event],
        track_generation: bool,
        only_generation: Optional[int] = None,
    ) -> Tuple[JsonDict, Optional[int]]:
        request_id = str(payload.get("id") or uuid.uuid4())
        payload = dict(payload)
        payload["id"] = request_id

        def reply(status: str, msg: str) -> JsonDict:
            return {"id": request_id, "type": "error", "status": status, "msg": msg}

        if cancel_event is not None and cancel_event.is_set():
            return reply("cancelled", REQUEST_CANCELLED_MSG), None

        temp_q: queue.Queue[JsonDict] = queue.Queue(maxsize=100)
        self.add_listener(temp_q)
        late_handler = self._late_reply_handler(payload)
        # True while the request was sent and its reply may still come.
        owed = False
        generation: Optional[int] = None

        try:
            if only_generation is not None:
                generation = self.send_job_to(payload, only_generation)
                sent = generation is not None
                if not sent and (self.generation != only_generation or not self.is_process_alive()):
                    return reply("error", PROCESS_RESTARTED_MSG), None
            elif track_generation:
                generation = self.send_job(payload)
                sent = generation is not None
            else:
                sent = self.send_cmd(payload)
            if not sent:
                return reply("error", "Sidecar unavailable"), None
            owed = True

            deadline = time.monotonic() + timeout
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    return reply("cancelled", REQUEST_CANCELLED_MSG), generation
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                wait = min(remaining, 0.1) if cancel_event is not None else remaining
                try:
                    item = temp_q.get(timeout=wait)
                except queue.Empty:
                    continue

                if item.get("id") == request_id:
                    owed = False
                    return item, generation
                if generation is not None and self._ends_process(item, generation):
                    owed = False  # the process is gone and will never answer
                    return reply("error", PROCESS_RESTARTED_MSG), generation

            return reply("error", "Timeout waiting for sidecar response"), generation
        finally:
            # The caller stopped waiting (timeout or cancel) for a reply that
            # may still come: from now on _dispatch_event undoes it, and a
            # reply that reached this wait's queue as it ended is undone here.
            if owed and late_handler is not None:
                self._expect_late_reply(request_id, generation, late_handler)
            self.remove_listener(temp_q)
            if owed and late_handler is not None:
                while True:
                    try:
                        item = temp_q.get_nowait()
                    except queue.Empty:
                        break
                    if item.get("id") == request_id:
                        self._take_late_reply(item)
                        break

    @staticmethod
    def _ends_process(event: JsonDict, generation: int) -> bool:
        """Whether ``event`` reports the death of process ``generation``."""
        if event.get("type") == "sidecar_stopped":
            return True
        if event.get("type") != SIDECAR_CRASHED_EVENT:
            return False
        dead = event.get("generation")
        return not isinstance(dead, int) or dead >= generation

    def restart_for_config_change(self) -> bool:
        """Restart the sidecar process to apply configuration changes."""
        logger.info("Restarting sidecar for configuration change")
        with self.restart_lock:
            self._terminate_process(grace_period=2.0)
            self.proc = None
            return self._start_process()

    def _restart_for_config_change(self) -> None:
        """Backward-compatible alias for older callers."""
        self.restart_for_config_change()

    def _terminate_process(self, grace_period: float = 5.0) -> None:
        """Terminate the current process gracefully, then forcefully if needed."""
        proc = self.proc
        if proc is None:
            return

        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass

        try:
            proc.wait(timeout=grace_period)
            logger.info("Sidecar terminated gracefully")
            return
        except subprocess.TimeoutExpired:
            logger.warning("Sidecar did not terminate gracefully; terminating")

        try:
            proc.terminate()
            proc.wait(timeout=2.0)
            logger.info("Sidecar terminated")
            return
        except subprocess.TimeoutExpired:
            logger.warning("Sidecar did not terminate; killing")
        except OSError as exc:
            logger.warning(f"Error terminating sidecar: {exc}")
            return

        try:
            proc.kill()
            proc.wait(timeout=2.0)
            logger.info("Sidecar killed")
        except OSError as exc:
            logger.error(f"Failed to kill sidecar: {exc}")

    def shutdown(self) -> None:
        """Gracefully shut down the sidecar process."""
        self._shutdown_requested.set()
        if not self.is_process_alive():
            logger.info("Sidecar already terminated")
            self.proc = None
            return

        logger.info("Shutting down sidecar process")
        self._terminate_process(grace_period=5.0)
        self.proc = None
