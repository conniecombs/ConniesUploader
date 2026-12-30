# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Qt session coordinator. The service plugins and Go process own all host I/O."""

import os
import time
from datetime import datetime
from threading import Event

from PySide6.QtCore import QObject, QThreadPool, Qt, Signal

from modules import config, file_handler
from modules.group_output import ordered_group_files, render_output, write_new_text_file
from modules.output_files import OutputSave, failure_report
from modules.sidecar import SidecarBridge
from modules.upload_galleries import finalize_pixhost_galleries, gallery_id_from_url
from modules.upload_manager import UploadManager
from modules.upload_plan import gallery_config
from modules.upload_results import collect_secrets, redact_secrets

from .bridge import UploadInbox
from .progress import RunProgress


class UploadSession(QObject):
    changed = Signal()
    activity = Signal(str)
    completed = Signal()
    _finalized = Signal(int, list)
    _posted = Signal(int, str)

    def __init__(self, view, templates, history_dir):
        super().__init__(view)
        self.view = view
        self.templates = templates
        self.history_dir = str(history_dir)
        self.inbox = UploadInbox(self)
        self.inbox.events.connect(self._apply)
        self._finalized.connect(self._finish, Qt.QueuedConnection)
        self._posted.connect(self._end_run, Qt.QueuedConnection)
        self.posts = None
        self.cancel = Event()
        self.manager = None
        self.phase = ""
        self.run = None
        self.files = []
        self.texts = []
        self._batch_text = {}
        self.unsaved = []
        self.galleries = {}
        self.running = {}
        self.settings = {}
        self.finalizers = QThreadPool(self)
        self.finalizers.setMaxThreadCount(1)

    @property
    def busy(self):
        return bool(self.phase)

    @property
    def can_stop(self):
        if self.phase == "Finalizing galleries":
            return bool(self.posts and self.posts.ready and not self.posts.cancel.is_set())
        return self.phase in {"Uploading", "Posting"}

    def check_engine(self, settings):
        """Start the local engine only. Never dispatch work during a manual check."""
        if config.normalize_service_id(settings.get("service")) == config.TURBO_SERVICE_ID:
            raise ValueError(config.TURBO_RETIRED_MESSAGE)
        SidecarBridge.set_worker_count(
            settings.get("global_worker_count", config.DEFAULT_WORKER_COUNT)
        )
        if self.manager is None:
            self.manager = UploadManager(self.inbox, self.inbox.next_generation(), self.cancel)
        engine = self.manager.bridge
        if not engine.is_process_alive() and not engine._start_process():
            raise ValueError("The Go upload engine is unavailable. Build the uploader first.")

    def start(self, settings, plugin, credentials, directory, checks, *, confirm=None):
        if self.busy or checks.issues or not checks.jobs:
            return
        jobs = checks.jobs
        posting = [g for g in jobs if g.selected_thread]
        posts = None
        if posting:
            if confirm is None:
                raise ValueError("Forum posting requires confirmation.")
            posts = confirm(posting, settings)
            if posts is None:
                self.activity.emit("Upload and posting cancelled.")
                return

        self.check_engine(settings)
        results = self.inbox.next_generation()
        paths = [p for files in jobs.values() for p in files]
        self.cancel.clear()
        self.phase = "Uploading"
        self.view.set_busy(True)
        try:
            if self.view.queue_paths(paths) != paths:
                raise ValueError("The queue changed before the upload could start.")
            self.manager.start_batch(
                jobs,
                settings,
                credentials,
                result_queue=results,
                ui_generation=self.inbox.generation,
            )
        except Exception as exc:
            self.inbox.next_generation()
            self.cancel.set()
            try:
                self.manager.cancel_batch()
            finally:
                self.view.rollback(paths)
                self.view.set_busy(False)
                self.phase = ""
                self.changed.emit()
            raise ValueError(redact_secrets(str(exc), collect_secrets(credentials))) from None

        self.run = RunProgress(plugin.name, len(paths))
        self.settings = settings.copy()
        self.posts = posts
        self.directory = str(directory)
        self.files = []
        self.texts = []
        # Capture the order at Start. Concurrent hosts may finish the last
        # batch first, but Copy and Schedule must follow the displayed queue.
        self._batch_text = dict.fromkeys(jobs, "")
        self.galleries = {}
        self.running = {id(group): group for group in jobs}
        self.owners = {p: group for group, files in jobs.items() for p in files}
        for group in jobs:
            group.upload_service = settings["service"]
            group.upload_settings = self.settings
            group.output_directory = self.directory
            group.post_target = posts.targets.get(group, ("", "")) if posts else ("", "")
            if settings["service"] == config.PIXHOST_SERVICE_ID and not settings.get(
                "auto_gallery"
            ):
                gallery = gallery_config(group, settings)
                gallery["gallery_name"] = gallery.get("selected_gallery_name") or group.title
                self._register(gallery)
        self.activity.emit(f"Uploading {len(paths)} image(s) to {plugin.name}.")
        self.changed.emit()

    def _register(self, gallery):
        pair = gallery.get("gallery_hash"), gallery.get("gallery_upload_hash")
        if all(pair):
            self.galleries[pair] = {
                key: gallery.get(key, "")
                for key in ("gallery_hash", "gallery_upload_hash", "gallery_name")
            }

    def _apply(self, events):
        if not self.running or self.phase not in {"Uploading", "Stopping"}:
            return
        rows = []
        for kind, path, value in events:
            if kind == "group_prepared":
                if group := self.running.get(path):
                    value.apply_to(group)
            elif kind == "register_pix_gal":
                self._register(value)
            elif kind == "activity":
                self.activity.emit(str(value[0]))
            elif path in self.owners:
                group = self.owners[path]
                if kind == "gallery_url":
                    service = self.settings["service"]
                    if service == "imagebam.com" and value:
                        group.gallery_url = value
                        group.gallery_service = service
                        group.gallery_id = getattr(group, "gallery_id", "") or gallery_id_from_url(
                            service, value
                        )
                        group.gallery_name = getattr(group, "gallery_name", "") or group.title
                else:
                    rows.append((kind, path, value))

        self.view.apply_events(rows)
        self.run.observe(rows, self.owners)
        for key, group in list(self.running.items()):
            if group.batch.progress.ready:
                del self.running[key]
                self._output(group)
        if not self.running:
            self._complete()
        else:
            self.changed.emit()

    def recheck(self, incomplete):
        """Removing the last failed row can unlock the other files' saved links."""
        for group in incomplete:
            if group not in self.view.groups:
                continue
            progress = group.batch.progress
            if progress.ready and not progress.unsuccessful:
                self._output(group)
        self._collect_texts()
        self.changed.emit()

    def _collect_texts(self):
        texts = [text for text in self._batch_text.values() if text]
        if texts != self.texts:
            self.texts = texts
            self.run.copied = None

    def _output(self, group):
        progress = group.batch.progress
        current = group in self._batch_text
        now = datetime.now()
        links = ""
        rendered_ok = False
        if progress.unsuccessful:
            text = failure_report(
                group.title,
                group.upload_service,
                now,
                progress.unsuccessful,
                ordered_group_files(group),
                group.batch,
            )
        else:
            try:
                thread, thread_id = getattr(group, "post_target", ("", ""))
                rendered = render_output(
                    group,
                    group.upload_settings,
                    self.templates,
                    thread_name=thread,
                    thread_id=thread_id,
                )
                text = rendered.content
                if not text.strip():
                    raise ValueError("Template produced empty output")
                if group.upload_settings.get("save_links"):
                    links = rendered.links
                rendered_ok = True
            except Exception:
                # Keep usable links available even if a custom template is invalid.
                text = "\n".join(group.batch[p].result[0] for p in ordered_group_files(group))
                self.activity.emit(f"{group.title} could not use the template. Using raw links.")
            if current:
                self._batch_text[group] = text

        title = file_handler.sanitize_filename(group.title) or "Batch"
        save = OutputSave(
            group,
            # Rechecking an earlier batch still saves its output on disk.
            # Keep that file out of the latest run's results and scheduled text.
            self.files if current else [],
            group.output_directory,
            self.history_dir,
            f"{title}_{now:%Y%m%d_%H%M}",
            text,
            links,
            bool(progress.unsuccessful),
        )
        self.unsaved.append(save)
        self._write(save)
        # Never post when removing failed rows, retrying a save, or falling back to raw links.
        if self.posts and group in self.posts.targets:
            if rendered_ok and config.has_turbo_link(text):
                self.activity.emit(
                    f"Skipped ViperGirls post for {group.title}. Review TurboImageHost links."
                )
            elif rendered_ok and save not in self.unsaved and not self.cancel.is_set():
                self.posts.ready[group] = text
            else:
                self.activity.emit(f"Skipped ViperGirls post for {group.title}.")

    def _write(self, save):
        def saved(record):
            record.run_files.append(record.path)
            kind = "failure report" if record.report else "output"
            if record.run_files is self.files:
                self.activity.emit(f"Saved {kind} · {os.path.basename(record.path)}")
            else:
                self.activity.emit(f"Saved {kind} from an earlier upload · {record.path}")

        try:
            linked = save.write_remaining(write_new_text_file, saved)
            if linked and save.run_files is self.files and self.run:
                self.run.links.append(linked)
        except (OSError, UnicodeError) as exc:
            self.activity.emit(f"Could not save {save.part} for {save.group.title}. {exc}")
        else:
            self.unsaved.remove(save)

    def retry_save(self, directory):
        for save in list(self.unsaved):
            if not save.path or save.part == "links":
                save.directory = str(directory)
            self._write(save)
        self.changed.emit()

    def _complete(self):
        self._collect_texts()
        generation = self.inbox.generation
        galleries = list(self.galleries.values())
        self.galleries.clear()
        if not galleries:
            self._finish(generation, [])
            return
        self.phase = "Finalizing galleries"
        self.changed.emit()

        def finalize():
            self._finalized.emit(generation, finalize_pixhost_galleries(galleries))

        self.finalizers.start(finalize)

    def _finish(self, generation, messages):
        if generation != self.inbox.generation:
            return
        for message, level in messages:
            self.activity.emit(message)
            if level == "error":
                self.run.notes.append(message)
        posts = self.posts
        if posts and posts.ready and any(level == "error" for _, level in messages):
            warning = (
                "Gallery finalization failed. No ViperGirls posts were sent. "
                "Check the galleries before posting the saved output."
            )
            self.activity.emit(warning)
            self.run.notes.append(warning)
            posts.cancel.set()
        if posts and posts.ready and not posts.cancel.is_set():
            self.phase = "Posting"
            self.activity.emit(f"Sending {len(posts.ready)} ViperGirls post(s) in batch order.")
            self.changed.emit()

            def send():
                try:
                    note = posts.send()
                except Exception:
                    note = "ViperGirls posting interrupted. Check posting history before retrying."
                self._posted.emit(generation, note)

            self.finalizers.start(send)
            return
        self._end_run(generation, "")

    def _end_run(self, generation, message):
        if generation != self.inbox.generation:
            return
        self.posts = None
        self.run.elapsed = time.monotonic() - self.run.started
        if message:
            self.run.notes.append(message)
            self.activity.emit(message)
        self.owners.clear()
        self.phase = ""
        self.view.set_busy(False)
        self.changed.emit()
        self.completed.emit()

    def stop(self):
        if self.posts:
            self.posts.cancel.set()
            if self.phase == "Finalizing galleries":
                self.activity.emit("Forum posting cancelled. Finishing galleries.")
                self.changed.emit()
        if self.phase == "Posting":
            self.phase = "Stopping posts"
            self.activity.emit("Stopping queued posts. A reply already being sent may finish.")
            self.changed.emit()
        elif self.phase == "Uploading":
            self.phase = "Stopping"
            self.cancel.set()
            self.manager.cancel_batch()
            self.changed.emit()

    def _retire(self, *, close=False):
        self.stop()
        self.posts = None
        for gallery in self.inbox.retire(close=close):
            self._register(gallery)
        if self.galleries:
            galleries = list(self.galleries.values())
            self.galleries.clear()
            self.finalizers.start(lambda: finalize_pixhost_galleries(galleries))

    def clear(self):
        self._retire()
        self.running.clear()
        self.run = None
        self.owners = {}
        self.phase = ""
        self.files = []
        self.texts = []
        self._batch_text.clear()
        self.view.set_busy(False)
        self.view.clear_queue()
        self.changed.emit()

    def close(self):
        self._retire(close=True)
        self.finalizers.waitForDone()
        if self.manager:
            self.manager.shutdown()
            self.manager.bridge.shutdown()
