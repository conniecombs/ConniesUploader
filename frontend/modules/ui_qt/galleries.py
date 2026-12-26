# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Gallery Manager for the Qt desktop. All network and cache work runs off the GUI thread."""

from functools import partial

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
)

from modules.config import PIXHOST_SERVICE_ID
from modules.gallery_cache import GalleryCache
from modules.gallery_service import (
    CREATE_SUPPORTED,
    DELETE_SUPPORTED,
    LIST_SUPPORTED,
    SERVICE_LABELS,
    GalleryResult,
    GalleryService,
    GalleryStatus,
    parse_pixhost_gallery_import,
)
from modules.imx_api import ImxApiError, require_upload_credentials, validate_gallery_name
from modules.sidecar import SidecarBridge
from modules.upload_results import collect_secrets, redact_secrets

from .credentials import CredentialsDialog
from .tasks import Task


def check_gallery_assignments(groups, settings):
    """Prevent a later change of host or auto-gallery from silently overriding a pick."""
    for group in groups:
        if not getattr(group, "gallery_assigned", False):
            continue
        if group.gallery_service != settings["service"]:
            raise ValueError(
                f"{group.title} has a gallery on {group.gallery_service}. "
                "Select that host or change the assignment in Gallery Manager."
            )
        if settings.get("auto_gallery"):
            raise ValueError(
                f"{group.title} has an assigned gallery. Turn off One gallery per folder "
                "or clear the assignment in Gallery Manager."
            )


def _assign(group, record):
    group.gallery_assigned = record is not None
    group.gallery_id = record.id if record else ""
    group.gallery_name = record.name if record else ""
    group.gallery_service = record.service if record else ""
    group.gallery_url = record.url if record else ""
    group.gallery_upload_hash = record.upload_hash if record else ""
    # The dispatch plan also reads metadata from galleries created automatically.
    group.pix_data = {}


def _valid_id(record):
    value = record.id.replace("_", "") if record.service == "imx.to" else record.id
    return value.isalnum()


class _Records(QAbstractTableModel):
    """Display just the public gallery data, without a widget for each cell."""

    headers = ("Gallery", "ID / hash", "Last used (UTC)")

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        record = self.rows[index.row()]
        if role == Qt.ToolTipRole:
            return record.url
        if role == Qt.DisplayRole:
            if index.column() == 0:
                return ("★  " if record.raw.get("pinned") else "") + record.name
            if index.column() == 1:
                return record.id
            return (record.raw.get("last_used_at") or "")[:16].replace("T", " ")


def _request(
    task, *, service, action, cache, credentials, session, record=None, page=1, name="", image=""
):
    """Run one action against an immutable selection of host and inputs."""
    result = GalleryResult(GalleryStatus.SUCCESS, "", service, cached=True, record=record)
    if action == "saved":
        result.message = (
            "Pixhost lists saved galleries only. Create one or import a public link."
            if service == PIXHOST_SERVICE_ID
            else "Showing saved galleries. Refresh from host to check your account."
        )
    elif action in {"use", "assign"}:
        try:
            cache.mark_used(record)
        except OSError:
            # A read-only cache should not prevent using a confirmed host record.
            result.message = "Could not save last-used information in the gallery cache."
        return result
    elif action == "pin":
        result.message = "Gallery pinned." if cache.toggle_pinned(record) else "Gallery unpinned."
    elif action == "remove":
        cache.remove_record(service, record.id)
        result.message = "Removed the local copy."
    elif action == "import":
        # Importing a public URL over a previously created gallery would erase
        # its private upload hash. Prefer the existing, more complete record.
        existing = next((r for r in cache.records_for_service(service) if r.id == record.id), None)
        if existing:
            result.record = existing
            result.message = "Gallery already saved."
        else:
            cache.upsert_record(record)
            result.message = "Imported the Pixhost gallery."
    else:
        api = GalleryService(None if service == "imx.to" else SidecarBridge.get(), credentials)
        if service == "imx.to":
            api.set_imx_php_session(session)
        if action == "create":
            result = api.create_gallery(service, name, initial_image=image)
        elif action == "delete":
            result = api.delete_gallery(service, record)
        elif action == "sync":

            def progress(number, total):
                if task.cancelled.is_set():
                    raise InterruptedError
                task.report(f"Syncing page {number} · {total} galleries found")

            result = api.sync_all_galleries(service, progress_callback=progress)
        else:
            result = api.list_galleries(service, page=page)
        if task.cancelled.is_set():
            return
        if (
            result.service != service
            or (result.record and result.record.service != service)
            or any(r.service != service for r in result.records)
        ):
            raise ValueError("Unexpected host in gallery response")
        if result.ok:
            try:
                if action == "delete":
                    cache.remove_record(service, record.id)
                elif result.record:
                    cache.upsert_record(result.record)
                else:
                    cache.upsert_records(service, result.records)
            except OSError:
                # Preserve a confirmed create result even if its local copy failed.
                result.message += " Could not update the local gallery cache."
                if action == "create" and result.record:
                    result.records = [result.record]
                return result

    saved = cache.records_for_service(service)
    if (
        action == "list"
        and service != "imx.to"
        and (result.ok or result.status == GalleryStatus.EMPTY)
    ):
        live = {r.id for r in result.records}
        saved = [r for r in saved if r.id in live]
    elif not result.ok and saved:
        result.message += " Showing saved galleries."
    result.records = saved
    return result


class GalleryManager(QDialog):
    """Select a default gallery or assign one to the selected pending batches."""

    def __init__(self, host, credentials, groups=(), parent=None, *, cache=None):
        super().__init__(parent)
        self.setWindowTitle("Gallery Manager")
        self.resize(810, 550)
        self.host = host
        self.credentials = credentials
        self.groups = [g for g in groups if g.batch.pending_count == len(g.files)]
        self.cache = cache or GalleryCache()
        self.session = ""
        self.task = None
        self.action = ""
        self.records = []
        self._build()
        self._switch_host()

    def _build(self):
        layout = QVBoxLayout(self)

        def row():
            line = QHBoxLayout()
            layout.addLayout(line)
            return line

        def button(line, text, callback):
            control = QPushButton(text)
            control.setAutoDefault(False)
            control.clicked.connect(lambda: callback())
            line.addWidget(control)
            return control

        top = row()
        self.service = QComboBox()
        for service, label in SERVICE_LABELS.items():
            if self.host.service.findData(service) >= 0:
                self.service.addItem(label, service)
        self.service.setCurrentIndex(max(0, self.service.findData(self.host.service.currentData())))
        self.service.setAccessibleName("Gallery host")
        self.service.currentIndexChanged.connect(self._switch_host)
        top.addWidget(self.service, 1)
        self.refresh = button(top, "Refresh from host", self._refresh)
        self.more = button(top, "Next page", lambda: self._run("list", page=self.page + 1))
        self.sync = button(top, "Sync all", lambda: self._run("sync"))
        self.cookie = button(top, "IMX session…", self._session)
        self.login = button(top, "Host credentials…", self._credentials)

        filters = row()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by gallery name, ID or URL")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        filters.addWidget(self.search, 1)
        self.sort = QComboBox()
        self.sort.addItems(["Name", "ID / hash", "Last used"])
        self.sort.currentIndexChanged.connect(self._filter)
        filters.addWidget(QLabel("Sort by"))
        filters.addWidget(self.sort)
        self.count = QLabel()
        filters.addWidget(self.count)
        self.table = QTableView()
        self.model = _Records(self.table)
        self.table.setModel(self.model)
        self.table.setAccessibleName("Galleries")
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 150)
        self.table.setColumnWidth(2, 164)
        self.table.selectionModel().selectionChanged.connect(self._buttons)
        layout.addWidget(self.table, 1)
        tools = row()
        self.pin = button(tools, "Pin", lambda: self._run("pin", record=self.selected))
        self.copy = button(tools, "Copy ID", lambda: self._copy(self.selected.id))
        self.link = button(tools, "Copy URL", lambda: self._copy(self.selected.url))
        self.open = button(tools, "Open gallery", self._open)
        tools.addStretch()
        self.remove = button(tools, "Remove saved…", self._remove)
        self.delete = button(tools, "Delete on host…", self._remove)

        create = row()
        self.name = QLineEdit()
        self.name.setPlaceholderText("New gallery name")
        create.addWidget(self.name, 1)
        self.create = button(create, "Create gallery", self._create)
        self.import_url = QLineEdit()
        self.import_url.setPlaceholderText("Existing Pixhost URL or hash")
        create.addWidget(self.import_url, 1)
        self.import_button = button(create, "Import", self._import)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(44)
        layout.addWidget(self.status)

        bottom = row()
        self.clear = button(bottom, "Clear assignments", self._clear)
        bottom.addStretch()
        button(bottom, "Close", self.reject)
        assign_label = (
            "Assign to 1 pending batch"
            if len(self.groups) == 1
            else (
                f"Assign to {len(self.groups)} pending batches"
                if self.groups
                else "Assign to selection"
            )
        )
        self.assign = button(
            bottom, assign_label, lambda: self._run("assign", record=self.selected)
        )
        self.assign.setToolTip(
            "Select pending batches in the queue before opening Gallery Manager."
        )
        self.use = button(bottom, "Use as default", lambda: self._run("use", record=self.selected))

    @property
    def selected(self):
        rows = self.table.selectionModel().selectedRows()
        if rows:
            return self.model.rows[rows[0].row()]

    @property
    def service_id(self):
        return self.service.currentData()

    def _switch_host(self):
        if self.task:
            self.task.cancel()
        self.page = 0
        self.records = []
        self.search.clear()
        self.name.clear()
        self.import_url.clear()
        self._filter()
        service = self.service_id
        pixhost = service == PIXHOST_SERVICE_ID
        imx = service == "imx.to"
        self.refresh.setText("Reload saved" if pixhost else "Refresh from host")
        for widget in (self.sync, self.more, self.cookie):
            widget.setVisible(imx)
        self.login.setVisible(service in LIST_SUPPORTED)
        self.delete.setVisible(service in DELETE_SUPPORTED)
        self.remove.setVisible(pixhost)
        self.import_url.setVisible(pixhost)
        self.import_button.setVisible(pixhost)
        self.name.setVisible(service in CREATE_SUPPORTED)
        self.create.setVisible(service in CREATE_SUPPORTED)
        self.create.setText("Upload first image and create…" if imx else "Create gallery")
        self._run("saved")

    def _filter(self):
        query = self.search.text().strip().casefold()
        rows = [
            r for r in self.records if not query or query in f"{r.name} {r.id} {r.url}".casefold()
        ]
        field = self.sort.currentIndex()
        if field == 2:
            rows.sort(key=lambda r: r.raw.get("last_used_at") or "", reverse=True)
        else:
            rows.sort(key=lambda r: (r.name if field == 0 else r.id).casefold())
        rows.sort(key=lambda r: not r.raw.get("pinned"))
        self.model.set_rows(rows)
        self.count.setText(f"{len(rows)} of {len(self.records)}")
        self._buttons()

    def _buttons(self):
        ready = self.task is None
        self.service.setEnabled(self.action in {"", "saved", "list", "sync"})
        for control in (
            self.refresh,
            self.sync,
            self.cookie,
            self.login,
            self.create,
            self.name,
            self.import_url,
            self.import_button,
            self.table,
        ):
            control.setEnabled(ready)
        self.more.setEnabled(ready and bool(self.page))
        self.clear.setVisible(any(getattr(g, "gallery_assigned", False) for g in self.groups))
        self.clear.setEnabled(ready)
        record = self.selected
        chosen = ready and record is not None
        self.pin.setText("Unpin" if record and record.raw.get("pinned") else "Pin")
        for control in (self.pin, self.copy, self.remove):
            control.setEnabled(chosen)
        valid = chosen and _valid_id(record)
        self.use.setEnabled(valid)
        self.delete.setEnabled(valid)
        self.assign.setEnabled(valid and bool(self.groups))
        self.link.setEnabled(chosen and bool(record.url))
        self.open.setEnabled(chosen and QUrl(record.url).scheme() in {"http", "https"})

    def _run(self, action, **kwargs):
        self.status.setText("Working…")
        self.task = Task()
        self.action = action
        self._buttons()
        self.task.progress.connect(self.status.setText)
        self.task.finished.connect(self._finish)
        self.task.failed.connect(self._error)
        self.task.start(
            partial(
                _request,
                action=action,
                service=self.service_id,
                cache=self.cache,
                credentials=dict(self.credentials),
                session=self.session,
                **kwargs,
            )
        )

    @Slot(object)
    def _error(self, exc):
        self.status.setText(
            "Could not confirm the operation. Check the host before retrying."
            if self.action in {"create", "delete"}
            else "Gallery operation failed. Check your connection and local cache."
        )
        self.task = None
        self.action = ""
        self._buttons()

    @Slot(object)
    def _finish(self, result):
        action = self.action
        self.action = ""
        self.task = None
        record = result.record
        if action in {"assign", "use"}:
            if result.message:
                QMessageBox.warning(self, "Gallery cache", result.message)
            if action == "use":
                self.host.select_gallery(record)
            else:
                self.host.service.setCurrentIndex(self.host.service.findData(record.service))
                self.host.auto_gallery.setChecked(False)
                for group in self.groups:
                    _assign(group, record)
            self.accept()
            return

        self.status.setText(
            redact_secrets(result.message, collect_secrets(self.credentials, extra=[self.session]))
        )
        if action == "list" and (result.ok or result.status == GalleryStatus.EMPTY):
            self.page = result.page if result.ok else 0
        elif action == "sync" and result.ok:
            self.page = 0
        self.records = result.records
        if result.ok and action in {"create", "import"}:
            self.name.clear()
            self.import_url.clear()
            self.search.clear()
        self._filter()
        if result.ok and record:
            for n, item in enumerate(self.model.rows):
                if item.id == record.id:
                    self.table.selectRow(n)
                    break

    def _refresh(self):
        self._run("list" if self.service_id in LIST_SUPPORTED else "saved")

    def _session(self):
        value, ok = QInputDialog.getText(
            self,
            "IMX session",
            "PHPSESSID for this window only (leave blank to clear)",
            QLineEdit.Password,
        )
        if ok:
            self.session = value.strip()
            self._refresh()

    def _credentials(self):
        dialog = CredentialsDialog(self.credentials, self)
        saved = dialog.exec()
        dialog.deleteLater()
        if saved:
            self.session = ""
            self._refresh()

    def _create(self):
        name = self.name.text().strip()
        if not name:
            self.status.setText("Enter a gallery name.")
            return
        image = ""
        if self.service_id == "imx.to":
            try:
                require_upload_credentials(self.credentials)
                validate_gallery_name(name)
            except ImxApiError as exc:
                self.status.setText(str(exc))
                return
            image, _ = QFileDialog.getOpenFileName(
                self,
                "Upload the first image and create the gallery on IMX",
                "",
                "IMX images (*.jpg *.jpeg *.png *.gif)",
            )
            if not image:
                return
        self._run("create", name=name, image=image)

    def _import(self):
        try:
            record = parse_pixhost_gallery_import(self.import_url.text(), self.name.text())
        except ValueError:
            record = None
        if not record:
            self.status.setText("Enter a Pixhost gallery URL or alphanumeric hash.")
            return
        self._run("import", record=record)

    def _remove(self):
        record = self.selected
        local = self.service_id == PIXHOST_SERVICE_ID
        prompt = QMessageBox(self)
        prompt.setTextFormat(Qt.PlainText)
        prompt.setWindowTitle("Remove saved gallery" if local else "Delete gallery on host")
        prompt.setText(
            f"Remove {record.name} ({record.id}) from the local cache only?"
            if local
            else f"Delete {record.name} ({record.id}) and all its images from {self.service_id}?"
        )
        prompt.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        prompt.setDefaultButton(QMessageBox.No)
        if prompt.exec() == QMessageBox.Yes:
            self._run("remove" if local else "delete", record=record)
        prompt.deleteLater()

    def _copy(self, value):
        QApplication.clipboard().setText(value)
        self.status.setText("Copied to clipboard.")

    def _open(self):
        if not QDesktopServices.openUrl(QUrl(self.selected.url)):
            self.status.setText("Could not open the gallery. Use Copy URL instead.")

    def _clear(self):
        for group in self.groups:
            if getattr(group, "gallery_assigned", False):
                _assign(group, None)
        self.accept()

    def done(self, result):
        if self.task:
            if self.action in {"create", "delete"}:
                self.status.setText("Wait for the host to confirm the change before closing.")
                return
            self.task.cancel()
        self.session = ""
        super().done(result)
