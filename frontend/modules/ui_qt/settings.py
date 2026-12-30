# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Qt controls for the existing upload plugins and their shared settings file."""

from copy import deepcopy

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QWidget,
)

from modules import config
from modules.credentials_manager import CredentialsManager
from modules.host_settings import (
    SERVICE_ALIASES,
    restore_host_aliases,
    settings_for_service,
    upload_settings,
)
from modules.plugin_manager import PluginManager
from modules.upload_galleries import gallery_selection_matches_field, selected_gallery_for_service

_OPTIONAL_LOGIN = {"imagebam.com", "imgur.com"}
_GALLERY_KEYS = {"gallery_id", "gallery_hash", "album_id", "vipr_gal_id"}


def _fields(schema):
    """Unwrap inline groups, carrying their label to the adjacent control."""
    label = ""
    for field in schema:
        if field["type"] == "inline_group":
            yield from _fields(field["fields"])
        elif field["type"] == "label":
            label = field["text"].rstrip(":")
        elif "key" in field:
            yield field, field.get("label", label)
            label = ""


def _control(field, value):
    if field["type"] == "dropdown":
        widget = QComboBox()
        labels = field.get("value_labels", {})
        for option in field["values"]:
            widget.addItem(labels.get(option, option), option)
        index = widget.findData(str(value))
        if index < 0:
            index = widget.findText(str(value))
        widget.setCurrentIndex(index if index >= 0 else widget.findData(field["default"]))
    elif field["type"] == "checkbox":
        widget = QCheckBox(field["label"])
        widget.setChecked(value is True)
    elif field["type"] == "text":
        widget = QLineEdit(str(value or ""))
        widget.setPlaceholderText(field.get("placeholder", ""))
    else:
        raise ValueError(f"Unsupported host setting {field['type']}")
    widget.setToolTip(field.get("help", ""))
    return widget


def _value(widget):
    if isinstance(widget, QComboBox):
        return widget.currentData()
    if isinstance(widget, QCheckBox):
        return widget.isChecked()
    return widget.text().strip()


class HostSettings(QWidget):
    """Keep each host's values separate, even when several use the same schema key."""

    changed = Signal()

    def __init__(self, settings: dict, parent=None):
        super().__init__(parent)
        self._saved = deepcopy(settings)
        self._unmatched_vipr_name = ""
        restore_host_aliases(self._saved)
        for key in CredentialsManager.SETTINGS_EXCLUSIONS:
            self._saved.pop(key, None)
        self._plugins = PluginManager()
        self._controls = {}
        self.service = QComboBox()
        self.workers = QSpinBox()
        self.workers.setRange(config.MIN_WORKER_COUNT, config.MAX_WORKER_COUNT)
        try:
            workers = int(settings.get("global_worker_count", config.DEFAULT_WORKER_COUNT))
        except (TypeError, ValueError, OverflowError):
            workers = config.DEFAULT_WORKER_COUNT
        self.workers.setValue(max(config.MIN_WORKER_COUNT, min(config.MAX_WORKER_COUNT, workers)))
        self.workers.setToolTip(
            "Number of Go workers. Changes take effect at the next engine start."
        )
        self.threads = QSpinBox()
        self.threads.setRange(config.MIN_THREAD_COUNT, config.MAX_THREAD_COUNT)
        try:
            limit = int(settings.get("global_thread_limit", config.DEFAULT_THREAD_COUNT))
        except (ValueError, TypeError, OverflowError):
            limit = config.DEFAULT_THREAD_COUNT
        self.threads.setValue(max(config.MIN_THREAD_COUNT, min(config.MAX_THREAD_COUNT, limit)))
        self.auto_gallery = QCheckBox("One gallery per folder")
        self.auto_gallery.setChecked(settings.get("auto_gallery") is True)
        self.anonymous = QCheckBox("Upload without signing in")
        saved_hosts = self._saved.pop("qt_anonymous_hosts", None)
        self._anonymous_hosts = {
            host
            for host in (saved_hosts if isinstance(saved_hosts, list) else [])
            if isinstance(host, str)
            and (
                host in _OPTIONAL_LOGIN
                or config.normalize_service_id(host) == config.TURBO_SERVICE_ID
            )
        }
        self._pages = QStackedWidget()

        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.addRow("Image host", self.service)
        self.retirement = QLabel(config.TURBO_RETIRED_MESSAGE)
        self.retirement.setWordWrap(True)
        form.addRow(self.retirement)
        form.addRow("Worker count", self.workers)
        form.addRow("Thread limit", self.threads)
        form.addRow(self.anonymous)
        form.addRow(self.auto_gallery)
        form.addRow(self._pages)
        for plugin in self._plugins.get_all_plugins():
            self.service.addItem(plugin.name, plugin.id)
            self._pages.addWidget(self._make_page(plugin))
        if not self.service.count():
            raise RuntimeError("No image host plugins could be loaded.")
        saved_service = config.normalize_service_id(settings.get("service", ""))
        if saved_service == config.TURBO_SERVICE_ID:
            # A missing combo item would otherwise silently select Pixhost.
            self.service.setPlaceholderText("Choose an image host…")
            self.service.setCurrentIndex(-1)
        else:
            index = self.service.findData(saved_service)
            if index < 0:
                index = self.service.findData(config.PIXHOST_SERVICE_ID)
            self.service.setCurrentIndex(max(0, index))
        self._show_host()
        self.service.currentIndexChanged.connect(self._show_host)
        self.auto_gallery.toggled.connect(self._show_host)
        self.anonymous.toggled.connect(self._set_anonymous)
        self.threads.valueChanged.connect(self.changed)
        self.workers.valueChanged.connect(self.changed)

    def _make_page(self, plugin):
        service = plugin.id
        values = settings_for_service(self._saved, service)
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        controls = self._controls[service] = {}
        schema = list(plugin.settings_schema)
        if service == "vipr.im":
            # Older profiles may contain a gallery name without its upload ID.
            if str(values.get("vipr_gal_id") or "") in {"", "0"}:
                record = selected_gallery_for_service(service, values)
                if record and record["service"] == service and values.get("vipr_gallery_name"):
                    values["vipr_gal_id"] = record["id"]
                    self._saved["vipr_gal_id"] = record["id"]
                else:
                    values["vipr_gal_id"] = ""
                    name = str(values.get("vipr_gallery_name") or "").strip()
                    if name and name != "None":
                        self._unmatched_vipr_name = name
        for field, label in _fields(schema):
            key = field["key"]
            control = _control(field, values.get(key, field.get("default")))
            controls[key] = control
            if isinstance(control, QCheckBox):
                form.addRow(control)
                control.toggled.connect(self.changed)
            else:
                form.addRow(label, control)
                if isinstance(control, QComboBox):
                    control.currentIndexChanged.connect(self.changed)
                else:
                    control.textChanged.connect(self.changed)
        if service == "vipr.im" and self._unmatched_vipr_name:
            # A legacy gallery selection can be saved before its first refresh.
            # Keep the name until the user replaces or dismisses it.
            gallery = controls["vipr_gal_id"]
            gallery.setPlaceholderText(f"Unmatched gallery: {self._unmatched_vipr_name}")
            clear = QPushButton("Clear unmatched gallery")
            form.addRow(clear)

            def forget_name():
                if self._unmatched_vipr_name:
                    self._unmatched_vipr_name = ""
                    gallery.setPlaceholderText("")
                    clear.hide()
                    self.changed.emit()

            clear.clicked.connect(forget_name)
            gallery.textChanged.connect(forget_name)
        return page

    @property
    def plugin(self):
        return self._plugins.get_plugin(self.service.currentData())

    @property
    def fields(self):
        return self._controls.get(self.service.currentData(), {})

    @property
    def links(self):
        return self.fields["save_links"]

    @property
    def cover_count(self) -> int:
        return int(_value(self.fields["cover_count"])) if "cover_count" in self.fields else 0

    def _show_host(self):
        service = self.service.currentData()
        self.retirement.setVisible(service is None)
        self._pages.setVisible(service is not None)
        if service:
            self._pages.setCurrentIndex(self.service.currentIndex())
        self.anonymous.setVisible(service in _OPTIONAL_LOGIN)
        with QSignalBlocker(self.anonymous):
            self.anonymous.setChecked(service in self._anonymous_hosts)
        self.auto_gallery.setVisible(service not in (None, "imgur.com"))
        for key in _GALLERY_KEYS.intersection(self.fields):
            self.fields[key].setEnabled(not self._automatic())
        self.changed.emit()

    def _set_anonymous(self, checked):
        if checked:
            self._anonymous_hosts.add(self.service.currentData())
        else:
            self._anonymous_hosts.discard(self.service.currentData())
        self.changed.emit()

    def _automatic(self):
        return self.service.currentData() != "imgur.com" and self.auto_gallery.isChecked()

    def select_gallery(self, record):
        """Apply the manager's pick through the same visible fields as manual edits."""
        service = config.normalize_service_id(record.service)
        if self.service.findData(service) < 0:
            raise ValueError("Choose a gallery from an active host.")
        selections = self._saved.get("selected_gallery_by_service")
        if not isinstance(selections, dict):
            selections = self._saved["selected_gallery_by_service"] = {}
        if service == config.PIXHOST_SERVICE_ID:
            selections.pop(config.PIXHOST_LEGACY_SERVICE_ID, None)
        selections[service] = {
            "service": service,
            "id": record.id,
            "name": record.name,
            "url": record.url,
            "upload_hash": record.upload_hash,
        }
        if service == "vipr.im":
            self._saved.update(vipr_gal_id=record.id, vipr_gallery_name=record.name)
        self.service.setCurrentIndex(self.service.findData(service))
        self.auto_gallery.setChecked(False)
        key = next(iter(_GALLERY_KEYS.intersection(self.fields)))
        self.fields[key].setText(record.id)

    def _host_values(self):
        service = self.service.currentData()
        cfg = deepcopy(self._saved)
        cfg.update(
            global_worker_count=self.workers.value(), global_thread_limit=self.threads.value()
        )
        if not service:
            return cfg
        # These keys were derived for the previous host or a previous upload.
        for key in (
            "mature",
            "cover_limit",
            "gallery_upload_hash",
            "gallery_title",
            "vipr_gallery_url",
            "vipr_gallery_id",
            "imagebam_gallery_title",
            "turbo_gallery_create",
            "turbo_gallery_name",
            "turbo_upload_id",
            "selected_gallery_id",
            "selected_gallery_name",
            "selected_gallery_url",
            "selected_gallery_upload_hash",
        ):
            cfg.pop(key, None)
        cfg.update(service=service, auto_gallery=self._automatic())
        for host, controls in self._controls.items():
            for key, control in controls.items():
                cfg.pop(key, None)
                alias = SERVICE_ALIASES[host][key]
                cfg[alias] = int(_value(control)) if key == "cover_count" else _value(control)
        return cfg

    def _snapshot(self, *, dispatch):
        cfg = self._host_values()
        if self.plugin is None:
            # Preview and preference edits remain available before host selection.
            if dispatch:
                return {"service": config.TURBO_SERVICE_ID}, [config.TURBO_RETIRED_MESSAGE]
            return cfg, []
        service = cfg["service"]
        active = {key: _value(control) for key, control in self.fields.items()}
        active["cover_count"] = self.cover_count
        if dispatch and self._automatic():
            for key in _GALLERY_KEYS.intersection(active):
                active[key] = cfg[SERVICE_ALIASES[service][key]] = ""
        errors = self.plugin.validate_configuration(active)
        cfg.update(active)
        self._resolve_galleries(cfg, dispatch)
        return (upload_settings(cfg) if dispatch else cfg), errors

    def _resolve_galleries(self, cfg, dispatch):
        service = cfg["service"]
        vipr_id = cfg.get("vipr_gal_id", "")
        if not vipr_id or vipr_id != self._saved.get("vipr_gal_id"):
            cfg["vipr_gallery_name"] = vipr_id or self._unmatched_vipr_name or "None"
        # A saved gallery's private upload hash belongs only to its matching ID.
        selections = cfg.get("selected_gallery_by_service")
        if isinstance(selections, dict):
            cfg["selected_gallery_by_service"] = {
                host: record
                for host, record in selections.items()
                if (not dispatch and config.normalize_service_id(host) == config.TURBO_SERVICE_ID)
                or (
                    isinstance(record, dict)
                    and (not dispatch or config.normalize_service_id(host) == service)
                    and config.normalize_service_id(record.get("service") or host)
                    == config.normalize_service_id(host)
                    and gallery_selection_matches_field(host, record, cfg)
                )
            }
        record = selected_gallery_for_service(service, cfg)
        if not dispatch:
            return
        if record and not self._automatic():
            for key in ("id", "name", "url", "upload_hash"):
                cfg["selected_gallery_" + key] = record[key]
            if service == config.PIXHOST_SERVICE_ID and record["upload_hash"]:
                cfg["gallery_upload_hash"] = record["upload_hash"]
        # Upload planning treats some legacy gallery aliases as fallbacks.
        # Never let an inactive host's gallery override an empty field.
        for host, aliases in SERVICE_ALIASES.items():
            if host != service:
                for key in _GALLERY_KEYS.intersection(aliases):
                    cfg.pop(aliases[key], None)

    def configuration(self) -> dict:
        """Create a new snapshot for UploadManager.start_batch."""
        return self._snapshot(dispatch=True)[0]

    def preferences(self) -> dict:
        """Keep per-host choices while another host hides their controls."""
        cfg = self._snapshot(dispatch=False)[0]
        cfg["auto_gallery"] = self.auto_gallery.isChecked()
        cfg["qt_anonymous_hosts"] = sorted(self._anonymous_hosts)
        return cfg

    def upload_credentials(self, creds: dict) -> dict:
        """Pass only the selected host's credentials to upload workers."""
        service = self.service.currentData()
        if self.plugin is None:
            return {}
        keys = {field["key"] for field in self.plugin.metadata.get("credentials", [])}
        if service in _OPTIONAL_LOGIN and self.anonymous.isChecked():
            keys.intersection_update({"imgur_client_id"})
        return {key: creds[key] for key in keys if key in creds}

    def issues(self, creds: dict) -> list[str]:
        cfg, errors = self._snapshot(dispatch=True)
        if self.plugin is None:
            return errors
        auth = self.upload_credentials(creds)
        available = {key for key, value in auth.items() if str(value or "").strip()}
        plugin = self.plugin
        for field in plugin.metadata.get("credentials", []):
            if field.get("required") and field["key"] not in available:
                errors.append(f"{plugin.name} requires {field['label']}.")
        if plugin.id == "imgur.com" and not available:
            if self.anonymous.isChecked():
                errors.append("Anonymous Imgur uploads require a Client ID.")
            else:
                errors.append("Imgur requires a Client ID or Access Token.")
        if plugin.id == "imagebam.com":
            if cfg["auto_gallery"] and len(available) != 2:
                errors.append("One gallery per folder requires ImageBam username and password.")
            elif len(available) == 1:
                errors.append(
                    f"Provide both {plugin.name} credentials or upload without signing in."
                )
        for key in ("gallery_id", "vipr_gal_id"):
            if key not in self.fields:
                continue
            value = cfg[key]
            if value and not (value.replace("_", "") if plugin.id == "imx.to" else value).isalnum():
                errors.append(f"Enter a valid {plugin.name} gallery ID.")
        return errors
