# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Desktop upload window, queue and publishing tools."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Slot
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from modules import config
from modules.credentials_manager import CredentialsManager
from modules.settings_manager import SettingsManager
from modules.template_manager import TemplateManager
from modules.upload_results import collect_secrets, redact_secrets

from .checks import select_jobs
from .credentials import CredentialsDialog
from .desktop import DEFAULT_PANES, DEFAULT_SIZE, ControlRow, DesktopPreferences
from .feedback import Feedback, copy_text
from .imports import Importer
from .queue_view import QueueView
from .settings import HostSettings
from .tools import WindowTools, run_dialog
from .uploads import UploadSession


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings_manager=None,
        templates=None,
        credentials=None,
        output_dir=None,
        history_dir=None,
    ):
        super().__init__()
        self.setWindowTitle(f"Connie’s Uploader {config.APP_VERSION}")
        self.resize(*DEFAULT_SIZE)
        self.setMinimumSize(560, 460)
        self.store = settings_manager or SettingsManager()
        self.settings = self.store.load()
        self._preferences_saved = False
        self.templates = templates or TemplateManager()
        self.credentials = credentials
        self._closed = False
        self.view = QueueView()
        self.host = HostSettings(self.settings)
        self.imports = Importer(self.view)
        self.uploads = UploadSession(
            self.view, self.templates, history_dir or Path(config.USER_DATA_DIR, "history")
        )
        self._build(output_dir or self.settings.get("qt_output_directory") or Path.cwd() / "Output")
        self._setup_tray()
        self.desktop = DesktopPreferences(self)
        self.tools = WindowTools(self)
        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self._estimate)
        self.host.changed.connect(self._host_changed)
        self.host.service.currentIndexChanged.connect(self.refresh)
        self.view.queue_changed.connect(self.refresh)
        self.view.files_dropped.connect(self.import_paths)
        self.view.files_dropped_on_batch.connect(self.import_paths)
        self.view.retry_requested.connect(lambda paths: self.start(retry=True, paths=paths))
        self.view.remove_requested.connect(self._remove)
        self.view.options_requested.connect(self.tools.batch_options)
        self.view.activity.connect(self.note)
        self.view.selectionModel().selectionChanged.connect(self._selection)
        self.uploads.changed.connect(self.refresh)
        self.uploads.activity.connect(self.note)
        self.uploads.completed.connect(self._complete)
        self.imports.changed.connect(self.refresh)
        self.imports.activity.connect(self.note)
        self.imports.report.connect(self.feedback.import_report)
        self._cover_count = self.host.cover_count
        self.refresh()
        self.note(
            "Ready. Choose Batch options to set a template or forum target. Scheduled posting is off."
        )
        self.view.setFocus()
        QShortcut("F6", self, lambda: self._focus_pane(1))
        QShortcut("Shift+F6", self, lambda: self._focus_pane(-1))
        QApplication.instance().focusChanged.connect(self._show_focus)
        # The rows may wrap after focus moves or while the window shrinks.
        # Wait for the scroll areas to apply their new layout before revealing it.
        for area in self.sidebar, self.centralWidget():
            for bar in area.horizontalScrollBar(), area.verticalScrollBar():
                bar.rangeChanged.connect(self._show_focus, Qt.QueuedConnection)

    @Slot()
    def _show_focus(self):
        # Label mnemonics and F6 bypass QScrollArea's normal Tab handling.
        current = QApplication.focusWidget()
        if current is None or current.window() is not self:
            return
        if self.sidebar.isAncestorOf(current):
            self.sidebar.ensureWidgetVisible(current, 8, 8)
        if self.centralWidget().widget().isAncestorOf(current):
            self.centralWidget().ensureWidgetVisible(current, 8, 8)

    def _focus_pane(self, direction):
        panes = (
            (self.view, self.view),
            (self.feedback, self.feedback.currentWidget()),
            (self.sidebar, self.host.service),
        )
        active = [(p, first) for p, first in panes if p.isVisible() and p.isEnabled()]
        focus = self.focusWidget()
        for i, (pane, _) in enumerate(active):
            if focus is pane or (focus and pane.isAncestorOf(focus)):
                active[(i + direction) % len(active)][1].setFocus(Qt.ShortcutFocusReason)
                return
        self.view.setFocus(Qt.ShortcutFocusReason)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "desktop"):
            self.desktop.fit_panes(event.size())

    @staticmethod
    def _button(layout, title, callback, shortcut=None):
        button = QPushButton(title)
        if shortcut:
            button.setShortcut(shortcut)
            button.setToolTip(f"{title} ({button.shortcut().toString(QKeySequence.NativeText)})")
        button.clicked.connect(lambda: callback())
        layout.addWidget(button)
        return button

    def _build(self, directory):
        panel = QWidget()
        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setFocusPolicy(Qt.NoFocus)
        self.setCentralWidget(scroll)
        layout = QVBoxLayout(panel)
        header = ControlRow(layout)
        header.left.addWidget(QLabel("<h2>Upload queue</h2>"))
        self.count = QLabel()
        header.left.addWidget(self.count)
        header.left.addStretch()
        bar = header.right
        self.add_files = self._button(bar, "Add files…", self._files, QKeySequence.Open)
        self.add_folder = self._button(bar, "Add folder…", self._folder, "Ctrl+Shift+O")
        self.check_button = self._button(
            bar, "Check upload", self.check_upload, "Ctrl+Shift+Return"
        )
        self.clear_button = self._button(bar, "Clear list", self._confirm_clear, "Ctrl+Delete")

        self.splitter = split = QSplitter()
        layout.addWidget(split, 1)
        self.sidebar = QScrollArea()
        self.sidebar.setAccessibleName("Upload settings")
        self.sidebar.setFocusPolicy(Qt.NoFocus)
        self.sidebar.setWidgetResizable(True)
        self.sidebar.setFrameShape(QScrollArea.NoFrame)
        self.sidebar.setMinimumWidth(290)
        fields = QWidget()
        self.sidebar.setWidget(fields)
        left = QVBoxLayout(fields)
        left.setContentsMargins(0, 0, 8, 0)
        split.addWidget(self.sidebar)
        host_box = QGroupBox("Destination")
        host_layout = QVBoxLayout(host_box)
        host_layout.addWidget(self.host)
        host_actions = QHBoxLayout()
        host_layout.addLayout(host_actions)
        self._button(host_actions, "Host credentials…", self._credentials)
        self._button(host_actions, "Galleries…", lambda: self.tools.galleries())
        left.addWidget(host_box)

        box = QGroupBox("Queue and output")
        form = QFormLayout(box)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.mode = QComboBox()
        self.mode.addItem("One batch per folder", "recursive")
        self.mode.addItem("One combined batch", "single")
        self.mode.addItem("Immediate subfolders", "immediate")
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.settings.get("qt_folder_mode"))))
        self.mode.setAccessibleName("Folder grouping")
        form.addRow("Fol&ders", self.mode)
        self.template = QComboBox()
        self.template.setAccessibleName("Output template")
        self.template.setAccessibleDescription("Choose the default template for upload output.")
        self.template.addItems(self.templates.get_all_keys())
        self.template.setCurrentText(self.settings.get("output_format") or "BBCode")
        self.template.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.template.setMinimumContentsLength(12)
        template_row = QHBoxLayout()
        template_row.addWidget(self.template, 1)
        editor = self._button(template_row, "Edit…", lambda: self.tools.templates())
        editor.setAccessibleName("Edit output templates")
        template_label = QLabel("Te&mplate")
        template_label.setBuddy(self.template)
        form.addRow(template_label, template_row)
        self.previews = QCheckBox("Show thumbnails on import")
        self.separate = QCheckBox("Separate batch for each loose file")
        self.auto_copy = QCheckBox("Copy output on completion")
        for field, key, default in (
            (self.previews, "show_previews", True),
            (self.separate, "separate_batches", False),
            (self.auto_copy, "auto_copy", False),
        ):
            field.setChecked(bool(self.settings.get(key, default)))
            form.addRow(field)
        left.addWidget(box)
        self._button(left, "Save preferences", self._save_preferences)
        left.addStretch()

        right = QWidget()
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes(DEFAULT_PANES)
        queue_layout = QVBoxLayout(right)
        queue_layout.setContentsMargins(6, 0, 0, 0)
        editing = ControlRow(queue_layout)
        self.hint = QLabel("Drop images or folders here")
        editing.left.addWidget(self.hint)
        editing.left.addStretch()
        edit = editing.right
        self.batch_options = self._button(
            edit, "Batch options…", lambda: self.tools.batch_options(), "Ctrl+B"
        )
        self.cover = self._button(edit, "Mark cover", lambda: self.view.set_covers(True))
        self.uncover = self._button(edit, "Unmark", lambda: self.view.set_covers(False))
        self.remove = self._button(edit, "Remove", self._remove)
        QShortcut(QKeySequence.Delete, self.view, self._remove, context=Qt.WidgetShortcut)
        self.view.setAccessibleName("Upload queue")
        self.view.setAccessibleDescription("F6 moves between the queue, reports and settings.")
        queue_layout.addWidget(self.view, 1)
        self.feedback = Feedback(self)
        self.activity = self.feedback.activity
        queue_layout.addWidget(self.feedback)
        folder = QHBoxLayout()
        queue_layout.addLayout(folder)
        destination = QLabel("&Output")
        folder.addWidget(destination)
        self.output_dir = QLineEdit(str(directory))
        destination.setBuddy(self.output_dir)
        self.output_dir.setAccessibleName("Output folder")
        self.output_dir.setReadOnly(True)
        folder.addWidget(self.output_dir, 1)
        self.browse = self._button(folder, "Choose…", self._choose_output)
        self.browse.setAccessibleName("Choose output folder")
        self.open_button = self._button(folder, "Open", self._open_output)
        self.open_button.setAccessibleName("Open saved output folder")

        footer = ControlRow(layout)
        actions = footer.left
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Overall progress")
        actions.addWidget(self.progress, 1)
        self.copy_button = self._button(actions, "Copy output", self._copy)
        self.schedule_button = self._button(
            actions, "Schedule output…", lambda: self.tools.schedule()
        )
        self.save_button = self._button(actions, "Save output again", self._retry_save)
        actions = footer.right
        self.retry = self._button(actions, "Retry failed", lambda: self.start(retry=True), "Ctrl+R")
        self.stop_button = self._button(actions, "Stop", self.stop, "Esc")
        self.upload = self._button(actions, "Start upload", self.start, "Ctrl+Return")
        self.upload.setMinimumSize(134, 36)
        self.upload.setDefault(True)
        self.state = QLabel()
        self.statusBar().addWidget(self.state, 1)
        self.eta = QLabel()
        self.statusBar().addWidget(self.eta)

    def _tray_available(self):
        if not self.tray.isSystemTrayAvailable():
            return False
        if sys.platform == "win32" and QApplication.platformName() == "windows":
            # Qt can report an available tray even on a desktop without Explorer.
            from .explorer import shell_tray_available

            return shell_tray_available()
        return True

    def _setup_tray(self):
        self._quitting = False
        icon = self.windowIcon()
        if icon.isNull():
            icon = self.style().standardIcon(QStyle.SP_FileDialogListView)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(self.windowTitle())
        menu = QMenu(self)
        menu.addAction("Restore", self._restore)
        menu.addAction("Scheduled posts…", self._tray_schedule)
        menu.addAction("Quit", self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._restore)
        self.to_tray = QCheckBox("Close to tray")
        self.to_tray.setEnabled(self._tray_available() and not icon.isNull())
        self.to_tray.setToolTip(
            "Closing hides the window and keeps uploads running. Use File → Exit to quit."
            if self.to_tray.isEnabled()
            else "A system tray is unavailable on this desktop."
        )
        self.to_tray.toggled.connect(self.tray.setVisible)
        self.statusBar().addPermanentWidget(self.to_tray)

    def _restore(self, reason=QSystemTrayIcon.Trigger):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
            self.show()
            self.raise_()
            self.activateWindow()

    def _tray_schedule(self):
        self._restore()
        if dialog := QApplication.activeModalWidget():
            dialog.raise_()
            dialog.activateWindow()
        else:
            self.tools.scheduled()

    def note(self, text):
        self.activity.appendPlainText(str(text))

    def _estimate(self):
        run = self.uploads.run
        self.eta.setText(run.estimate() if run and self.uploads.phase == "Uploading" else "")

    def _host_changed(self):
        if self._cover_count != self.host.cover_count:
            self._cover_count = self.host.cover_count
            self.view.set_auto_covers(self._cover_count)

    def _selection(self):
        selected = self.view.selectionModel().selectedRows()
        editable = not self.uploads.busy and not self.imports.busy
        any_files = any(i.internalId() for i in selected)
        self.cover.setEnabled(editable and any_files)
        self.uncover.setEnabled(editable and any_files)
        self.remove.setEnabled(editable and bool(selected))
        self.batch_options.setEnabled(editable and bool(selected))
        self.tools.batch_action.setEnabled(self.batch_options.isEnabled())
        self.hint.setText(
            f"{len(selected)} selected" if selected else "Drop images or folders here"
        )

    def refresh(self):
        busy = self.uploads.busy or self.imports.busy
        counts = [batch.progress for batch in self.view.batches]
        total = sum(p.total for p in counts)
        finished = sum(p.finished for p in counts)
        failed = sum(p.unsuccessful for p in counts)
        images = "image" if total == 1 else "images"
        groups = "batch" if len(counts) == 1 else "batches"
        self.count.setText(f"{total:,} {images}  ·  {len(counts)} {groups}")
        state = "Importing" if self.imports.busy else self.uploads.phase or "Ready"
        label = f"{state}   ·   {finished:,} / {total:,} finished   ·   {failed:,} unsuccessful"
        if self.uploads.unsaved:
            label += f"   ·   {len(self.uploads.unsaved)} incomplete saves"
        self.state.setText(label)
        run = self.uploads.run
        if self.uploads.busy and run:
            self.progress.setRange(0, 100)
            self.progress.setValue(int(run.fraction * 100))
            self.progress.setFormat(f"{len(run.finished):,} / {run.total:,}  ·  %p%")
            if not self.clock.isActive():
                self.clock.start()
        else:
            self.clock.stop()
            self.progress.setFormat("%p%")
            self.progress.setRange(0, 0 if self.imports.busy else max(1, total))
            self.progress.setValue(finished)
        self._estimate()
        self.feedback.fix_button.setEnabled(not busy)
        for widget in (self.sidebar, self.browse, self.add_files, self.add_folder):
            widget.setEnabled(not busy)
        self.clear_button.setEnabled(bool(counts) or self.imports.busy)
        can_start = not busy and self.host.plugin is not None
        self.upload.setEnabled(can_start and any(b.pending_count for b in self.view.batches))
        self.retry.setEnabled(can_start and bool(failed))
        self.check_button.setEnabled(self.upload.isEnabled() or self.retry.isEnabled())
        self.stop_button.setEnabled(self.imports.busy or self.uploads.can_stop)
        self.copy_button.setEnabled(not busy and bool(self.uploads.texts))
        self.schedule_button.setEnabled(self.copy_button.isEnabled())
        self.save_button.setVisible(bool(self.uploads.unsaved))
        self.save_button.setEnabled(not busy)
        self.open_button.setEnabled(bool(self.uploads.files))
        self._selection()
        self.tools.refresh(busy)

    def _files(self):
        patterns = " ".join("*" + ext for ext in config.VALID_EXTENSIONS)
        paths, _ = QFileDialog.getOpenFileNames(self, "Add images", "", f"Images ({patterns})")
        self.import_paths(paths)

    def _folder(self):
        path = QFileDialog.getExistingDirectory(self, "Add folder")
        if path:
            self.import_paths([path])

    def import_paths(self, paths, target=None):
        if not self.uploads.busy:
            self.imports.start(
                paths,
                mode=self.mode.currentData(),
                separate=self.separate.isChecked(),
                previews=self.previews.isChecked(),
                covers=self.host.cover_count,
                target=target,
            )

    def _remove(self):
        if self.remove.isEnabled():
            groups = self.view.selected_groups()
            if groups and not self.view.selected_paths():
                count = sum(len(group.files) for group in groups)
                if (
                    QMessageBox.question(
                        self,
                        "Remove whole batches?",
                        f"Remove all images in the selected batches from the queue?\n\n"
                        f"Batches: {len(groups):,}   Images: {count:,}\nFiles on disk will be kept.",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    != QMessageBox.Yes
                ):
                    return
            incomplete = [g for g in self.view.groups if g.batch.progress.unsuccessful]
            if self.view.remove_selected():
                self.uploads.recheck(incomplete)
                self._summary()

    def _choose_output(self):
        path = QFileDialog.getExistingDirectory(self, "Save uploads to", self.output_dir.text())
        if path:
            self.output_dir.setText(path)
            self.refresh()

    def _open_output(self):
        # A change of destination after the run must not hide its saved files.
        folder = (
            Path(self.uploads.files[-1]).parent
            if self.uploads.files
            else Path(self.output_dir.text())
        )
        self._open_folder(folder)

    def _open_history(self):
        self._open_folder(Path(self.uploads.history_dir))

    def _open_folder(self, folder):
        while not folder.is_dir() and folder.parent != folder:
            folder = folder.parent
        if not folder.is_dir() or not QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(folder.absolute()))
        ):
            self.note("Could not open the folder. Check the path and permissions.")

    def _load_credentials(self):
        if self.credentials is None:
            try:
                self.credentials = CredentialsManager.load_all_credentials()
            except Exception:
                self.note(
                    "The keyring is unavailable. Choose anonymous upload or unlock it and try again."
                )
                return False
        return True

    def _credentials(self):
        if self._load_credentials():
            fields = self.host.plugin.metadata.get("credentials") if self.host.plugin else None
            key = fields[0]["key"] if fields else None
            run_dialog(CredentialsDialog(self.credentials, self, focus_key=key))

    def _configuration(self, save=False):
        cfg = self.host.preferences() if save else self.host.configuration()
        cfg.update(
            output_format=self.template.currentText(),
            auto_copy=self.auto_copy.isChecked(),
            separate_batches=self.separate.isChecked(),
            show_previews=self.previews.isChecked(),
        )
        if save:
            cfg.update(self.desktop.preferences())
            cfg.update(
                qt_output_directory=self.output_dir.text(), qt_folder_mode=self.mode.currentData()
            )
        return cfg

    def _save_preferences(self):
        issue = self.store.get_recovery_issue()
        if issue and not issue.get("backup_path") and not self._preferences_saved:
            choice = QMessageBox.question(
                self,
                "Replace unreadable settings?",
                "The original settings could not be read or backed up. Saving will replace "
                "the original file. Choose No to make a backup first.\n\nReplace it now?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if choice != QMessageBox.Yes:
                return
        try:
            self.store.save(self._configuration(save=True))
        except Exception:
            self.note("Could not save preferences. Check the settings file and permissions.")
        else:
            self._preferences_saved = True
            self.note("Saved preferences.")

    def check_upload(self):
        self.start(retry=not self.upload.isEnabled(), check_only=True)

    def start(self, *, retry=False, paths=None, check_only=False):
        if self.imports.busy or self.uploads.busy:
            return
        plugin = self.host.plugin
        if plugin is None:
            self.note(config.TURBO_RETIRED_MESSAGE)
            self.host.service.setFocus()
            return
        checks = select_jobs(self.view.groups, plugin.id, retry=retry, paths=paths)
        needs_account = plugin.metadata.get("credentials") and (
            plugin.id == "imgur.com" or not self.host.anonymous.isChecked()
        )
        if needs_account or any(g.selected_thread for g in checks.jobs):
            if not self._load_credentials():
                checks.problem("Unlock your keyring and check credentials.", "credentials")
        try:
            cfg = self._configuration()
            account = self.credentials or {}
            checks.validate(
                settings=cfg,
                plugin=plugin,
                directory=self.output_dir.text(),
                history=self.uploads.history_dir,
                host_issues=self.host.issues(account),
                credentials=account,
            )
            if not checks.issues:
                if check_only:
                    self.uploads.check_engine(cfg)
                else:
                    self.uploads.start(
                        cfg,
                        plugin,
                        self.host.upload_credentials(account),
                        self.output_dir.text(),
                        checks,
                        confirm=self.tools.confirm,
                    )
        except Exception as exc:
            message = redact_secrets(str(exc), collect_secrets(self.credentials or {}))
            checks.problem(f"Could not check or start upload. {message}")
        self.feedback.upload_report(checks, show=check_only)
        if checks.issues:
            self.note("\n".join(checks.issues[:5]))
        elif check_only:
            self.note("Upload checks passed. No files were sent.")
        elif self.uploads.busy:
            self.feedback.results.setPlainText("Upload in progress.")
            self.feedback.setCurrentWidget(self.activity)
        for detail in checks.details:
            if detail.startswith("Select ") or "Automatic gallery" in detail:
                self.note(detail)
        self.refresh()

    def stop(self):
        if self.imports.busy:
            self.imports.stop()
        else:
            self.uploads.stop()

    def _confirm_clear(self):
        if self.uploads.busy or self.imports.busy:
            if (
                QMessageBox.question(
                    self,
                    "Stop and clear the queue?",
                    "Clear list stops work and removes all batches from the queue. "
                    "An upload or forum reply already sent may still finish. "
                    "Choose No to keep the queue.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
        self.clear()

    def clear(self):
        self.imports.stop()
        self.uploads.clear()
        self.feedback.reset()
        self.feedback.setCurrentWidget(self.activity)
        self.note("Queue cleared.")

    def _copy(self):
        if self.uploads.texts:
            text = "\n\n".join(self.uploads.texts)
            copied = copy_text(text)
            if self.uploads.run:
                self.uploads.run.copied = copied
                self._summary()
            self.note(
                "Copied upload output."
                if copied
                else "Clipboard unavailable. Try Copy output again."
            )

    def _retry_save(self):
        self.uploads.retry_save(self.output_dir.text())
        self._summary()

    def _summary(self):
        run = self.uploads.run
        if run and run.elapsed is not None:
            self.feedback.results.setPlainText(
                run.summary(self.uploads.files, self.uploads.unsaved)
            )

    def _complete(self):
        if self.uploads.settings.get("auto_copy") and self.uploads.texts:
            self._copy()
        self.note(
            f"Finished. {len(self.uploads.files)} file(s) saved. "
            f"{len(self.uploads.unsaved)} incomplete save(s)."
        )
        self._summary()
        self.feedback.reveal(self.feedback.results)

    def quit(self):
        # Quit bypasses close-to-tray without changing the user's preference
        # if they cancel the confirmation for active work.
        if self._quitting:
            return
        self._quitting = True
        try:
            if self.close():
                QApplication.quit()
            elif not self.isVisible():
                self._restore()
        finally:
            self._quitting = False

    def closeEvent(self, event):
        if (
            not self._quitting
            and not self._closed
            and self.to_tray.isChecked()
            and self.tray.isVisible()
            and self._tray_available()
        ):
            self.hide()
            event.ignore()
            return
        if not self._closed:
            if self.uploads.busy or self.uploads.unsaved:
                message = "Closing stops uploads and queued posts and discards unsaved output. An active reply may still finish. Quit?"
                if (
                    QMessageBox.question(
                        self,
                        "Quit uploader?",
                        message,
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No,
                    )
                    != QMessageBox.Yes
                ):
                    event.ignore()
                    return
            self.shutdown()
        super().closeEvent(event)

    def shutdown(self):
        if not self._closed:
            self._closed = True
            self.clock.stop()
            self.tray.hide()
            self.tools.stop_scheduler()
            self.imports.close()
            self.uploads.close()
