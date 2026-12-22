# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Manage ViperGirls targets and inspect posting history without importing Tk."""

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules import viper_client, viper_storage
from .credentials import CredentialsDialog
from .tasks import Task
from .viper_posts import PostListDialog, button, local_time, open_target, table


def _refresh_titles(task, snapshot, names):
    updated = dict(snapshot)
    count = 0
    for index, name in enumerate(names, 1):
        if task.cancelled.is_set():
            break
        task.report(f"Fetching thread titles… {index} of {len(names)}")
        record = snapshot[name]
        try:
            title, target, fetched = viper_client.build_site_named_thread_record(
                name,
                record.get("url") or record.get("thread_id") or "",
                existing=record,
                existing_names=updated,
                exclude=name,
            )
        except viper_storage.ThreadTargetError:
            continue
        if fetched:
            del updated[name]
            updated[title] = target
            count += 1
    return updated, count, len(names) - count


class ViperToolsDialog(QDialog):
    """Apply async title lookups to the original snapshot through the shared store."""

    destinations_removed = Signal(object)

    def __init__(self, credentials, parent=None, *, scheduling=False):
        super().__init__(parent)
        self.credentials = credentials
        self.targets = {}
        self.editing = None
        self.task = None
        self.setWindowTitle("ViperGirls posting targets")
        self.resize(940, 570)
        layout = QVBoxLayout(self)
        self.panel = QWidget()
        layout.addWidget(self.panel, 1)
        panel = QVBoxLayout(self.panel)
        panel.setContentsMargins(0, 0, 0, 0)
        account = QHBoxLayout()
        panel.addLayout(account)
        self.account = QLabel()
        account.addWidget(self.account, 1)
        credentials_button = button(account, "Credentials…", self.edit_credentials)
        self.test_button = button(account, "Test login", self.test_login)
        button(account, "Posting history…", self.history)
        button(account, "Open data folder", self.open_folder)
        tools = QHBoxLayout()
        panel.addLayout(tools)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Search names, thread IDs, tags or notes")
        self.search.setAccessibleName("Search posting targets")
        self.search.textChanged.connect(self.filter_rows)
        tools.addWidget(self.search, 1)
        self.count = QLabel()
        tools.addWidget(self.count)
        self.reload_button = button(tools, "Reload", self.reload)
        self.import_button = button(tools, "Import…", self.import_targets)
        button(tools, "Export all…", lambda: self.export(None))
        self.rows = table(
            "Saved posting targets", ["Target", "Thread ID", "Last used", "Tags", "Notes", "URL"]
        )
        self.rows.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.rows.setSortingEnabled(True)
        self.rows.sortByColumn(0, Qt.AscendingOrder)
        for col, width in enumerate((214, 80, 136, 110, 144, 190)):
            self.rows.setColumnWidth(col, width)
        self.rows.itemSelectionChanged.connect(self._actions)
        self.rows.itemDoubleClicked.connect(self.edit)
        panel.addWidget(self.rows, 1)

        actions = QHBoxLayout()
        panel.addLayout(actions)
        self.edit_button = button(actions, "Edit", self.edit)
        self.open_button = button(actions, "Open thread", self.open_thread)
        self.check_button = button(actions, "Validate", self.validate)
        self.refresh_button = button(actions, "Refresh names", self.refresh_names)
        actions.addStretch()
        self.export_button = button(
            actions, "Export selected…", lambda: self.export(self.selected())
        )
        self.delete_button = button(actions, "Delete selected…", self.delete_selected)

        self.form = QGroupBox("Add posting target")
        grid = QGridLayout(self.form)
        self.url = QLineEdit()
        self.url.setPlaceholderText("Thread URL or ID")
        self.name = QLineEdit()
        self.name.setPlaceholderText("Used if the site title is unavailable")
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("Comma-separated labels")
        self.notes = QLineEdit()
        for i, (label, field) in enumerate(
            (
                ("Thread", self.url),
                ("Fallback name", self.name),
                ("Tags", self.tags),
                ("Notes", self.notes),
            )
        ):
            row, col = divmod(i, 2)
            caption = QLabel(label)
            caption.setBuddy(field)
            grid.addWidget(caption, row, col * 2)
            grid.addWidget(field, row, col * 2 + 1)
        edit = QHBoxLayout()
        grid.addLayout(edit, 2, 0, 1, 4)
        edit.addWidget(QLabel("Saving looks up the thread title on ViperGirls."))
        edit.addStretch()
        self.cancel_edit = button(edit, "Cancel edit", self.clear_form)
        self.save_button = button(edit, "Save target", self.save_target)
        panel.addWidget(self.form)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        bottom.addWidget(self.status, 1)
        self.stop_button = button(bottom, "Stop", self.stop)
        self.stop_button.hide()
        button(bottom, "Close", self.reject)
        self._account_status()
        if scheduling:
            self.account.setText("Stop scheduled posting to change or test credentials.")
            credentials_button.setEnabled(False)
            self.test_button.setEnabled(False)
        self.reload()

    def _account_status(self):
        ready = self.credentials.get("vg_user") and self.credentials.get("vg_pass")
        self.account.setText("Forum credentials set" if ready else "Forum credentials missing")
        self.test_button.setEnabled(bool(ready))

    def edit_credentials(self):
        dialog = CredentialsDialog(self.credentials, self, forum=True)
        dialog.exec()
        dialog.deleteLater()
        self._account_status()

    def test_login(self):
        user, password = self.credentials.get("vg_user"), self.credentials.get("vg_pass")
        if user and password:
            self._start(
                "Testing login…",
                lambda task: viper_client.ViperGirlsAPI().login(user, password),
                self._login_result,
            )

    def _login_result(self, ok):
        self.status.setText("ViperGirls login succeeded." if ok else "ViperGirls login failed.")

    def history(self):
        dialog = PostingHistoryDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def open_folder(self):
        folder = Path(viper_storage.THREADS_FILE).parent
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                return
        except OSError:
            pass
        self.status.setText(f"Could not open {folder}.")

    def _start(self, message, operation, on_success):
        self.panel.setEnabled(False)
        self.stop_button.show()
        self.status.setText(message)
        self.task = Task()
        self.task.progress.connect(self.status.setText)
        self.task.finished.connect(self._finish)
        self.task.failed.connect(self._fail)
        self._on_success = on_success
        self.task.start(operation)

    @Slot(object)
    def _finish(self, result):
        callback = self._on_success
        self.stop()
        callback(result)

    @Slot(object)
    def _fail(self, error):
        self.stop()
        # Never display arbitrary transport exceptions, which can contain credentials.
        self.status.setText(
            str(error)
            if isinstance(error, viper_storage.ThreadTargetError)
            else "Could not complete the ViperGirls request."
        )

    def stop(self):
        if self.task is not None:
            self.task.cancel()
            self.task = self._on_success = None
            self.stop_button.hide()
            self.panel.setEnabled(True)
            self.status.setText("Cancelled.")

    def done(self, result):
        self.stop()
        super().done(result)

    def selected(self):
        return [item.text(0) for item in self.rows.selectedItems() if not item.isHidden()]

    def _actions(self):
        count = len(self.selected())
        self.edit_button.setEnabled(count == 1 and not self.editing)
        self.open_button.setEnabled(count == 1)
        self.check_button.setEnabled(count == 1)
        self.delete_button.setEnabled(bool(count) and not self.editing)
        self.export_button.setEnabled(bool(count))
        self.refresh_button.setEnabled(bool(self.targets) and not self.editing)
        self.refresh_button.setText("Refresh selected names" if count else "Refresh visible names")
        self.import_button.setEnabled(not self.editing)
        self.reload_button.setEnabled(not self.editing)
        self.cancel_edit.setVisible(bool(self.editing))

    def reload(self):
        try:
            targets = viper_storage.load_saved_threads(strict=True)
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            self._actions()
        else:
            self.status.clear()
            self._set_targets(targets)

    def _set_targets(self, targets):
        # Batches refer to names. Reusing a name for a different thread
        # must not redirect an existing selection to that thread.
        removed = {
            name
            for name, record in self.targets.items()
            if name not in targets or record["thread_id"] != targets[name]["thread_id"]
        }
        self.targets = targets
        self._populate()
        if removed:
            self.destinations_removed.emit(removed)

    def _populate(self):
        self.rows.clear()
        self.rows.setSortingEnabled(False)
        for name, target in self.targets.items():
            cells = [
                name,
                target["thread_id"],
                local_time(target["last_used_at"]),
                viper_storage.format_tags(target["tags"]),
                target["notes"],
                target["url"],
            ]
            item = QTreeWidgetItem(self.rows, cells)
            item.setData(0, Qt.UserRole, " ".join([*cells, target["site_title"]]).casefold())
        self.rows.setSortingEnabled(True)
        self.filter_rows()

    def filter_rows(self):
        query = self.search.text().strip().casefold()
        count = 0
        for i in range(self.rows.topLevelItemCount()):
            item = self.rows.topLevelItem(i)
            hidden = query not in item.data(0, Qt.UserRole)
            item.setHidden(hidden)
            if hidden:
                item.setSelected(False)
            else:
                count += 1
        self.count.setText(f"{count} of {len(self.targets)} targets")
        self._actions()

    def edit(self):
        names = self.selected()
        if len(names) != 1 or self.editing:
            return
        self.editing = names[0]
        record = self.targets[self.editing]
        self.form.setTitle("Edit posting target")
        self.save_button.setText("Update target")
        self.url.setText(record["url"] or record["thread_id"])
        self.name.setText(self.editing)
        self.tags.setText(viper_storage.format_tags(record["tags"]))
        self.notes.setText(record["notes"])
        self._actions()
        self.url.setFocus()

    def clear_form(self):
        self.editing = None
        self.form.setTitle("Add posting target")
        self.save_button.setText("Save target")
        for field in (self.url, self.name, self.tags, self.notes):
            field.clear()
        self._actions()

    def save_target(self):
        name = self.name.text().strip()
        url = self.url.text().strip()
        tags, notes = self.tags.text().strip(), self.notes.text().strip()
        old_name, snapshot = self.editing, self.targets
        existing = snapshot.get(old_name)
        if existing and viper_storage.extract_thread_id(url) != existing["thread_id"]:
            existing = None
        self._start(
            "Looking up thread title…",
            lambda task: viper_client.build_site_named_thread_record(
                name,
                url,
                existing=existing,
                tags=tags,
                notes=notes,
                existing_names=snapshot,
                exclude=old_name,
            ),
            self._save_result,
        )

    def _save_result(self, result):
        name, target, fetched = result
        if any(
            k != self.editing and v["thread_id"] == target["thread_id"]
            for k, v in self.targets.items()
        ):
            if (
                QMessageBox.question(
                    self,
                    "Duplicate thread",
                    "Another target uses this thread ID. Save anyway?",
                    defaultButton=QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
        updated = dict(self.targets)
        updated.pop(self.editing, None)
        updated[name] = target
        if self._commit(updated):
            self.clear_form()
            self.status.setText(
                f"Saved {name}." if fetched else f"Saved {name} without a live title."
            )

    def _commit(self, updated):
        try:
            targets = viper_storage.merge_saved_threads(self.targets, updated)
        except (OSError, ValueError) as exc:
            self.status.setText(f"Could not save targets. {exc}")
            return False
        self._set_targets(targets)
        return True

    def refresh_names(self):
        snapshot = self.targets
        names = self.selected() or [
            item.text(0)
            for item in (self.rows.topLevelItem(i) for i in range(self.rows.topLevelItemCount()))
            if not item.isHidden()
        ]
        if names:
            self._start(
                "Refreshing thread titles…",
                lambda task: _refresh_titles(task, snapshot, names),
                self._refresh_result,
            )

    def _refresh_result(self, result):
        updated, count, failed = result
        if not count or self._commit(updated):
            self.status.setText(f"Refreshed {count} names. Could not fetch {failed} titles.")

    def open_thread(self):
        target = self.targets[self.selected()[0]]
        open_target(self, target["url"], target["thread_id"])

    def validate(self):
        name = self.selected()[0]
        target = self.targets[name]
        errors = viper_storage.validate_saved_thread_record(name, target)
        self.status.setText(" ".join(errors) or f"Valid target for thread {target['thread_id']}.")

    def delete_selected(self):
        names = self.selected()
        if (
            names
            and QMessageBox.question(
                self,
                "Delete targets",
                f"Delete {len(names)} selected posting target(s)?",
                defaultButton=QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            updated = dict(self.targets)
            for name in names:
                del updated[name]
            if self._commit(updated):
                self.status.setText(f"Deleted {len(names)} target(s).")

    def import_targets(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import posting targets", "", "JSON (*.json)")
        if not path:
            return
        try:
            incoming, _, skipped = viper_storage.import_saved_threads_file(path)
        except (OSError, ValueError) as exc:
            self.status.setText(f"Could not import targets. {exc}")
            return
        duplicates = incoming.keys() & self.targets.keys()
        if duplicates:
            choice = QMessageBox.question(
                self,
                "Import targets",
                f"Overwrite {len(duplicates)} matching target(s)?",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                QMessageBox.No,
            )
            if choice == QMessageBox.Cancel:
                return
            if choice == QMessageBox.No:
                for name in duplicates:
                    del incoming[name]
                skipped += len(duplicates)
        if not incoming or self._commit({**self.targets, **incoming}):
            self.status.setText(f"Imported {len(incoming)} target(s). Skipped {skipped}.")

    def export(self, names):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export posting targets", "targets.json", "JSON (*.json)"
        )
        if not path:
            return
        try:
            if Path(path).resolve() in {
                Path(p).resolve()
                for p in (
                    viper_storage.THREADS_FILE,
                    viper_storage.POSTING_HISTORY_FILE,
                    viper_storage.SCHEDULED_POSTS_FILE,
                )
            }:
                self.status.setText(
                    "Choose a separate export file outside the active posting data."
                )
                return
            count = viper_storage.export_saved_threads_file(path, self.targets, names)
        except OSError as exc:
            self.status.setText(f"Could not export targets. {exc}")
            return
        self.status.setText(f"Exported {count} target(s).")


class PostingHistoryDialog(PostListDialog):
    def __init__(self, parent=None):
        super().__init__(
            parent,
            "ViperGirls posting history",
            ["Time (local)", "Status", "Thread ID", "Batch", "Target"],
        )
        self.copy_post = button(self.actions, "Copy post", lambda: self.copy("post_text"))
        self.copy_error = button(self.actions, "Copy error", lambda: self.copy("error"))
        self.clear_button = button(self.actions, "Clear history…", self.clear)
        self.refresh()

    def refresh(self):
        history = reversed(viper_storage.load_posting_history())
        self.populate(
            (
                (
                    p,
                    [
                        local_time(p["timestamp"]),
                        p["status"].upper(),
                        p["thread_id"],
                        p["batch_name"],
                        p["target_name"],
                    ],
                )
                for p in history
            ),
            "No ViperGirls posting attempts yet.",
        )
        self.clear_button.setEnabled(bool(self.rows.topLevelItemCount()))

    def selection_changed(self):
        super().selection_changed()
        entry = self.selected()
        self.copy_post.setEnabled(bool(entry.get("post_text")))
        self.copy_error.setEnabled(bool(entry.get("error")))

    def copy(self, key):
        text = self.selected().get(key)
        if text:
            QApplication.clipboard().setText(text)

    def clear(self):
        if (
            QMessageBox.question(
                self,
                "Clear history",
                "Clear all saved posting history?",
                defaultButton=QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        try:
            viper_storage.clear_posting_history()
        except OSError as exc:
            QMessageBox.warning(self, "Clear history", f"Could not clear posting history.\n{exc}")
            return
        self.refresh()
