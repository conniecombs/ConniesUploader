# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Connect secondary windows to the same templates, batches and account as the uploader."""

import sys
from uuid import uuid4

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QMessageBox, QPushButton

from modules import viper_client, viper_storage
from modules.group_output import ordered_group_files, thumbnail_size_for_service

from .batches import BatchOptions, confirm_posts
from .diagnostics import DiagnosticsDialog, recovery_details


def run_dialog(dialog):
    try:
        return dialog.exec()
    finally:
        dialog.deleteLater()


class WindowTools(QObject):
    scheduled_result = Signal(dict)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.scheduler = None
        self.scheduled_result.connect(self._result, Qt.QueuedConnection)
        file_menu = window.menuBar().addMenu("&File")
        self.file_actions = []
        for button in (
            window.add_files,
            window.add_folder,
            window.check_button,
            window.save_button,
        ):
            action = file_menu.addAction(button.text(), button.click)
            self.file_actions.append((action, button))
        file_menu.addSeparator()
        file_menu.addAction("E&xit", window.quit)
        menu = window.menuBar().addMenu("&Tools")
        self.credentials_action = menu.addAction("Host credentials…", window._credentials)
        self.batch_action = menu.addAction("Batch options…", self.batch_options)
        self.templates_action = menu.addAction("Template editor…", self.templates)
        self.galleries_action = menu.addAction("Gallery manager…", self.galleries)
        menu.addSeparator()
        self.viper_action = menu.addAction("ViperGirls tools…", self.viper)
        menu.addAction("Posting history…", self.history)
        self.schedule_action = menu.addAction("Schedule output…", self.schedule)
        menu.addAction("Scheduled posts…", self.scheduled)
        self.run_action = menu.addAction("Run scheduled posts")
        self.run_action.setCheckable(True)
        self.run_action.triggered.connect(self.toggle_scheduler)
        menu.addSeparator()
        if sys.platform == "win32":
            from .explorer import configure

            menu.addAction("Windows Explorer shortcut…", lambda: configure(window))
        menu.addAction("Diagnostics…", self.diagnostics)
        view = window.menuBar().addMenu("&View")
        feedback = window.feedback
        for index in range(feedback.count()):
            page = feedback.widget(index)
            view.addAction(
                feedback.tabText(index), lambda checked=False, page=page: feedback.reveal(page)
            )
        view.addAction("Clear activity", feedback.activity.clear)
        view.addSeparator()
        self.view_actions = []
        for field in (window.previews, window.separate):
            action = view.addAction(field.text())
            action.setCheckable(True)
            action.setChecked(field.isChecked())
            action.toggled.connect(field.setChecked)
            field.toggled.connect(action.setChecked)
            self.view_actions.append(action)
        view.addSeparator()
        window.desktop.add_view_menu(view)
        window.desktop.reset_action.triggered.connect(feedback.show)
        self.recovery = recovery_details(window.store, window.templates)
        if self.recovery:
            notice = QPushButton("File recovery details…")
            notice.clicked.connect(self.show_recovery)
            window.statusBar().addPermanentWidget(notice)
            window.note(
                "Some saved settings or templates could not be loaded. See File recovery details."
            )

    def refresh(self, busy):
        for action, button in self.file_actions:
            action.setEnabled(button.isEnabled())
        for action in (
            self.templates_action,
            self.galleries_action,
            self.viper_action,
            self.credentials_action,
            *self.view_actions,
        ):
            action.setEnabled(not busy)
        self.schedule_action.setEnabled(not busy and bool(self.window.uploads.texts))

    def batch_options(self):
        window = self.window
        groups = window.view.affected_groups()
        if groups and window.batch_options.isEnabled():
            dialog = BatchOptions(
                groups,
                window._configuration(),
                window.templates,
                viper_storage.load_saved_threads(),
                window,
            )
            if run_dialog(dialog):
                window.view.refresh_headings()

    def confirm(self, groups, settings):
        window = self.window
        if not window._load_credentials():
            return None
        return confirm_posts(window, groups, settings, window.templates, window.credentials)

    def templates(self):
        from .templates import TemplateEditor

        window = self.window
        groups = window.view.affected_groups() or window.view.groups
        data = None
        current = window.template.currentText()
        if groups:
            group = groups[0]
            files = ordered_group_files(group)
            current = group.selected_template or current
            cfg = window.host.configuration()
            data = (
                files,
                group.title,
                thumbnail_size_for_service(cfg["service"], cfg),
                len(group.cover_filepaths()),
                {p: window.view.queue.rows[p].preview for p in files},
            )
        editor = TemplateEditor(window.templates, window, current=current, preview_data=data)
        editor.templates_changed.connect(self._template_changed)
        run_dialog(editor)

    def _template_changed(self, name, previous):
        window = self.window
        names = window.templates.get_all_keys()

        def updated(current, default):
            if previous and current == previous:
                return name
            return current if current in names else default

        default = updated(window.template.currentText(), "BBCode")
        window.template.clear()
        window.template.addItems(names)
        window.template.setCurrentText(default)
        for group in window.view.groups:
            group.selected_template = updated(group.selected_template, "")
        window.view.refresh_headings()

    def galleries(self):
        from .galleries import GalleryManager

        window = self.window
        if window._load_credentials():
            run_dialog(
                GalleryManager(
                    window.host, window.credentials, window.view.affected_groups(), window
                )
            )
            window.view.refresh_headings()

    def viper(self):
        from .viper import ViperToolsDialog

        window = self.window
        if window._load_credentials():
            dialog = ViperToolsDialog(window.credentials, window, scheduling=bool(self.scheduler))
            dialog.destinations_removed.connect(self._reset_targets)
            run_dialog(dialog)

    def _reset_targets(self, names):
        count = 0
        for group in self.window.view.groups:
            if group.selected_thread in names:
                group.selected_thread = ""
                count += 1
        if count:
            self.window.view.refresh_headings()
            self.window.note(
                f"Posting targets changed. Reset {count} batch(es) to Do not post. "
                "Use Batch options to select a new target."
            )

    def history(self):
        from .viper import PostingHistoryDialog

        run_dialog(PostingHistoryDialog(self.window))

    def scheduled(self):
        from .scheduled import ScheduledPostsDialog

        run_dialog(ScheduledPostsDialog(self.window))

    def schedule(self):
        from .scheduled import SchedulePostDialog

        window = self.window
        if not self.schedule_action.isEnabled():
            return
        targets = viper_storage.load_saved_threads()
        if not targets:
            window.note("Add a target in ViperGirls tools before scheduling a post.")
            return
        dialog = SchedulePostDialog("\n\n".join(window.uploads.texts), targets, window)
        if run_dialog(dialog):
            try:
                viper_storage.add_scheduled_post({"id": str(uuid4()), **dialog.post})
            except (OSError, viper_storage.ViperPostError):
                window.note("Could not save the scheduled post. Check the target and data folder.")
                return
            window.note(f"Scheduled post saved for {dialog.post['thread_name']}.")
            if not self.scheduler:
                self.run_action.trigger()

    def toggle_scheduler(self, enable):
        if not enable:
            self.stop_scheduler()
            self.window.note("Scheduled posting is off. Pending posts are still saved.")
            return
        window = self.window
        if not window._load_credentials() or not all(
            window.credentials.get(key, "").strip() for key in ("vg_user", "vg_pass")
        ):
            window.note("Scheduled posting is off. Set credentials in ViperGirls tools.")
            self.run_action.setChecked(False)
            return
        if (
            QMessageBox.question(
                window,
                "Run scheduled posts?",
                "Due ViperGirls posts, including overdue ones, will be sent while this window "
                "is running. Posts with TurboImageHost links stay on hold. "
                "Close other copies of the uploader first. Start the scheduler?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            self.run_action.setChecked(False)
            window.note("Scheduled posting is off. Enable it from Tools to send pending posts.")
            return
        account = {key: window.credentials[key] for key in ("vg_user", "vg_pass")}
        self.scheduler = viper_client.ViperGirlsPostScheduler(account, self)
        self.scheduler.start()
        window.note("Scheduled posting is on for this session.")

    def put_nowait(self, event):
        # The scheduler only sees a queue interface. No widget access in the worker.
        if event.get("type") == "scheduled_post_completed":
            self.scheduled_result.emit(event)

    def _result(self, event):
        name = event["data"].get("thread_name") or "unknown thread"
        self.window.note(
            f"Scheduled post to {name} · {event['status']}. See Scheduled posts for details."
        )

    def stop_scheduler(self):
        if self.scheduler:
            self.scheduler.stop()
            self.scheduler = None
        self.run_action.setChecked(False)

    def diagnostics(self):
        run_dialog(DiagnosticsDialog(self.window))

    def show_recovery(self):
        run_dialog(DiagnosticsDialog(self.window, recovery=True))
