# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Opt-in desktop upload window, queue and publishing tools."""

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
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
    QPlainTextEdit,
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

from .credentials import CredentialsDialog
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
        self.setWindowTitle(f"Connie’s Uploader {config.APP_VERSION} · Qt preview")
        self.resize(1190, 800)
        self.setMinimumSize(930, 620)
        self.store = settings_manager or SettingsManager()
        self.settings = self.store.load()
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
        self.tools = WindowTools(self)
        self._setup_tray()
        self.host.changed.connect(self._host_changed)
        self.view.queue_changed.connect(self.refresh)
        self.view.files_dropped.connect(self.import_paths)
        self.view.selectionModel().selectionChanged.connect(self._selection)
        self.uploads.changed.connect(self.refresh)
        self.uploads.activity.connect(self.note)
        self.uploads.completed.connect(self._complete)
        self.imports.changed.connect(self.refresh)
        self.imports.activity.connect(self.note)
        self._cover_count = self.host.cover_count
        self.refresh()
        self.note(
            "Ready. Choose Batch options to set a template or forum target. Scheduled posting is off."
        )
        self.view.setFocus()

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
        self.setCentralWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(10)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        bar.addWidget(QLabel("<h2>Upload queue</h2>"))
        self.count = QLabel()
        bar.addWidget(self.count)
        bar.addStretch()
        self.add_files = self._button(bar, "Add files…", self._files, QKeySequence.Open)
        self.add_folder = self._button(bar, "Add folder…", self._folder, "Ctrl+Shift+O")
        self.clear_button = self._button(bar, "Clear list", self.clear, "Ctrl+Delete")

        split = QSplitter()
        layout.addWidget(split, 1)
        self.sidebar = QScrollArea()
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
        form.addRow("Folders", self.mode)
        self.template = QComboBox()
        self.template.addItems(self.templates.get_all_keys())
        self.template.setCurrentText(self.settings.get("output_format") or "BBCode")
        self.template.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.template.setMinimumContentsLength(12)
        template_row = QHBoxLayout()
        template_row.addWidget(self.template, 1)
        self._button(template_row, "Edit…", lambda: self.tools.templates())
        form.addRow("Template", template_row)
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
        split.setSizes([330, 810])
        queue_layout = QVBoxLayout(right)
        queue_layout.setContentsMargins(6, 0, 0, 0)
        edit = QHBoxLayout()
        queue_layout.addLayout(edit)
        self.hint = QLabel("Drop images or folders here")
        edit.addWidget(self.hint)
        edit.addStretch()
        self.batch_options = self._button(
            edit, "Batch options…", lambda: self.tools.batch_options(), "Ctrl+B"
        )
        self.cover = self._button(edit, "Mark cover", lambda: self.view.set_covers(True))
        self.uncover = self._button(edit, "Unmark", lambda: self.view.set_covers(False))
        self.remove = self._button(edit, "Remove", self._remove)
        QShortcut(QKeySequence.Delete, self.view, self._remove, context=Qt.WidgetShortcut)
        queue_layout.addWidget(self.view, 1)
        self.activity = QPlainTextEdit()
        self.activity.setReadOnly(True)
        self.activity.setMaximumBlockCount(200)
        self.activity.setMaximumHeight(112)
        self.activity.setAccessibleName("Activity and upload checks")
        queue_layout.addWidget(self.activity)
        folder = QHBoxLayout()
        queue_layout.addLayout(folder)
        folder.addWidget(QLabel("Output"))
        self.output_dir = QLineEdit(str(directory))
        self.output_dir.setReadOnly(True)
        folder.addWidget(self.output_dir, 1)
        self.browse = self._button(folder, "Choose…", self._choose_output)
        self.open_button = self._button(folder, "Open", self._open_output)

        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Overall progress")
        actions.addWidget(self.progress, 1)
        self.copy_button = self._button(actions, "Copy output", self._copy)
        self.schedule_button = self._button(
            actions, "Schedule output…", lambda: self.tools.schedule()
        )
        self.save_button = self._button(actions, "Save output again", self._retry_save)
        self.retry = self._button(actions, "Retry failed", lambda: self.start(retry=True), "Ctrl+R")
        self.stop_button = self._button(actions, "Stop", self.stop, "Esc")
        self.upload = self._button(actions, "Start upload", self.start, "Ctrl+Return")
        self.upload.setMinimumSize(134, 36)
        self.upload.setDefault(True)
        self.state = QLabel()
        self.statusBar().addWidget(self.state, 1)

    def _setup_tray(self):
        icon = self.style().standardIcon(QStyle.SP_FileDialogListView)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(self.windowTitle())
        menu = QMenu(self)
        menu.addAction("Restore", self._restore)
        menu.addAction("Quit", self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._restore)
        self.to_tray = QCheckBox("Close to tray")
        self.to_tray.setEnabled(self.tray.isSystemTrayAvailable() and not icon.isNull())
        self.to_tray.toggled.connect(self.tray.setVisible)
        self.statusBar().addPermanentWidget(self.to_tray)

    def _restore(self, reason=QSystemTrayIcon.Trigger):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def note(self, text):
        self.activity.appendPlainText(str(text))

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
        self.progress.setRange(0, 0 if self.imports.busy else max(1, total))
        self.progress.setValue(finished)
        for widget in (self.sidebar, self.browse, self.add_files, self.add_folder):
            widget.setEnabled(not busy)
        self.clear_button.setEnabled(bool(counts) or self.imports.busy)
        self.upload.setEnabled(not busy and any(b.pending_count for b in self.view.batches))
        self.retry.setEnabled(not busy and bool(failed))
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

    def import_paths(self, paths):
        if not self.uploads.busy:
            self.imports.start(
                paths,
                mode=self.mode.currentData(),
                separate=self.separate.isChecked(),
                previews=self.previews.isChecked(),
                covers=self.host.cover_count,
            )

    def _remove(self):
        if self.remove.isEnabled():
            incomplete = [g for g in self.view.groups if g.batch.progress.unsuccessful]
            if self.view.remove_selected():
                self.uploads.recheck(incomplete)

    def _choose_output(self):
        path = QFileDialog.getExistingDirectory(self, "Save uploads to", self.output_dir.text())
        if path:
            self.output_dir.setText(path)
            self.refresh()

    def _open_output(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.output_dir.text()))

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
            run_dialog(CredentialsDialog(self.credentials, self))

    def _configuration(self, save=False):
        cfg = self.host.preferences() if save else self.host.configuration()
        cfg.update(
            output_format=self.template.currentText(),
            auto_copy=self.auto_copy.isChecked(),
            separate_batches=self.separate.isChecked(),
            show_previews=self.previews.isChecked(),
        )
        if save:
            cfg.update(
                qt_output_directory=self.output_dir.text(), qt_folder_mode=self.mode.currentData()
            )
        return cfg

    def _save_preferences(self):
        try:
            self.store.save(self._configuration(save=True))
        except Exception:
            self.note("Could not save preferences. Check the settings file and permissions.")
        else:
            self.note("Saved preferences.")

    def start(self, *, retry=False):
        if self.imports.busy or self.uploads.busy:
            return
        plugin = self.host.plugin
        if plugin.metadata.get("credentials") and (
            plugin.id == "imgur.com" or not self.host.anonymous.isChecked()
        ):
            if not self._load_credentials():
                return
        try:
            issues = self.host.issues(self.credentials or {})
            if issues:
                self.note("\n".join(issues))
                return
            cfg = self._configuration()
            creds = self.host.upload_credentials(self.credentials or {})
            self.uploads.start(
                cfg, plugin, creds, self.output_dir.text(), retry=retry, confirm=self.tools.confirm
            )
        except Exception as exc:
            message = redact_secrets(str(exc), collect_secrets(self.credentials or {}))
            self.note(f"Could not start upload. {message}")
        self.refresh()

    def stop(self):
        if self.imports.busy:
            self.imports.stop()
        else:
            self.uploads.stop()

    def clear(self):
        self.imports.stop()
        self.uploads.clear()
        self.note("Queue cleared.")

    def _copy(self):
        if self.uploads.texts:
            QApplication.clipboard().setText("\n\n".join(self.uploads.texts))
            self.note("Copied upload output.")

    def _retry_save(self):
        self.uploads.retry_save(self.output_dir.text())

    def _complete(self):
        if self.uploads.settings.get("auto_copy") and self.uploads.texts:
            self._copy()
        self.note(
            f"Finished. {len(self.uploads.files)} file(s) saved. "
            f"{len(self.uploads.unsaved)} incomplete save(s)."
        )

    def quit(self):
        self.to_tray.setChecked(False)
        if self.close():
            QApplication.quit()
        elif not self.isVisible():
            self._restore()

    def closeEvent(self, event):
        if self.to_tray.isChecked() and self.tray.isSystemTrayAvailable():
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
            self.tray.hide()
            self.tools.stop_scheduler()
            self.imports.close()
            self.uploads.close()
