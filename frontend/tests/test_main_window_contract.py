# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

import os
from collections import deque
from pathlib import Path
import queue
from types import SimpleNamespace
from threading import Event, Lock
from unittest.mock import Mock

import pytest

from modules import config
from modules.gallery_service import GalleryRecord
from modules.ui.main_window import UploaderApp
from tests.app_factory import make_app


class FakeLabel:
    def __init__(self):
        self.text = None

    def configure(self, **kwargs):
        self.text = kwargs.get("text", self.text)


class FakeFrame:
    def __init__(self):
        self.mapped = False
        self.options = {}
        self.destroyed = False
        self.pack_args = None
        self.pack_kwargs = {}

    def winfo_ismapped(self):
        return self.mapped

    def winfo_exists(self):
        return not self.destroyed

    def winfo_children(self):
        return []

    def pack(self, *args, **kwargs):
        self.mapped = True
        self.pack_args = args
        self.pack_kwargs = kwargs

    def pack_forget(self):
        self.mapped = False

    def configure(self, **kwargs):
        self.options.update(kwargs)

    def destroy(self):
        self.destroyed = True


class FakeGroup(FakeFrame):
    def __init__(self, title, files=None):
        super().__init__()
        self.title = title
        self.files = list(files or [])
        self.cover_files = []
        self.cover_selection_manual = False
        self.selected_thread = "Do Not Post"
        self.batch_index = None
        self.is_completed = False
        self.prog_value = None
        self.prog = SimpleNamespace(set=lambda value: setattr(self, "prog_value", value))
        self.lbl_counts = FakeLabel()

    def mark_complete(self):
        self.is_completed = True

    def add_file(self, filepath):
        if filepath not in self.files:
            self.files.append(filepath)

    def remove_file(self, filepath):
        if filepath in self.files:
            self.files.remove(filepath)
        if filepath in self.cover_files:
            self.cover_files.remove(filepath)

    def is_cover_file(self, filepath):
        return filepath in self.cover_files

    def set_cover_file(self, filepath, is_cover=True, manual=True):
        if filepath not in self.files:
            return False
        changed = False
        if is_cover and filepath not in self.cover_files:
            self.cover_files.append(filepath)
            changed = True
        elif not is_cover and filepath in self.cover_files:
            self.cover_files.remove(filepath)
            changed = True
        if manual:
            self.cover_selection_manual = True
        return changed

    def auto_select_covers(self, count):
        if self.cover_selection_manual:
            return
        self.cover_files = self.files[: int(count)]

    def cover_filepaths(self):
        cover_set = set(self.cover_files)
        return [filepath for filepath in self.files if filepath in cover_set]


class FakeBridge:
    def __init__(self, alive=True, starts=False):
        self.alive = alive
        self.starts = starts

    def is_process_alive(self):
        return self.alive

    def _start_process(self):
        self.alive = self.starts
        return self.starts


class FakePlugin:
    def __init__(self, plugin_id, name, metadata):
        self.id = plugin_id
        self.name = name
        self.metadata = metadata


class FakeVar:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class FakeSettingsView:
    def __init__(self):
        self.values = {}

    def set_value(self, service_id, key, value):
        self.values[(service_id, key)] = value


class FakeExecutor:
    def __init__(self):
        self.calls = []

    def submit(self, fn, *args):
        self.calls.append((fn, args))
        return SimpleNamespace()


class FakeProgress:
    def __init__(self):
        self.value = None
        self.options = {}

    def set(self, value):
        self.value = value

    def configure(self, **kwargs):
        self.options.update(kwargs)


class FakeActivityText:
    def __init__(self):
        self.text = ""
        self.state = None
        self.tags = []
        self.seen = []

    def configure(self, **kwargs):
        if "state" in kwargs:
            self.state = kwargs["state"]

    def delete(self, start, end):
        if start == "1.0":
            self.text = ""

    def index(self, _index):
        return "1.0"

    def insert(self, _index, text):
        self.text += text

    def tag_add(self, *args):
        self.tags.append(args)

    def see(self, index):
        self.seen.append(index)


def main_window_source():
    paths = [Path("modules/ui/main_window.py")]
    paths.extend(sorted(Path("modules/ui/Main_Window").glob("*.py")))
    return "\n".join(path.read_text(encoding="utf-8") for path in paths)


@pytest.mark.unit
def test_main_window_has_visible_add_queue_buttons():
    source = main_window_source()

    assert "self.btn_add_files = ctk.CTkButton" in source
    assert 'text="Add Files", command=self.add_files' in source
    assert "self.btn_add_folder = ctk.CTkButton" in source
    assert 'text="Add Folder", command=self.add_folder' in source


@pytest.mark.unit
def test_main_window_title_uses_short_app_name():
    source = main_window_source()

    assert 'self.title(f"Connie\'s Uploader {config.APP_VERSION}")' in source
    assert "Connie's Uploader Ultimate {config.APP_VERSION}" not in source


@pytest.mark.unit
def test_preview_data_uses_storage_thumbnail_value_for_readable_service_label():
    class FakeSettingsView:
        def get_raw_config(self, service_id):
            return {"thumbnail_size": "Medium (320 px)"}

        def normalize_value(self, service_id, key, value):
            assert service_id == "imgur.com"
            assert key == "thumbnail_size"
            assert value == "Medium (320 px)"
            return "m"

    app = make_app()
    app.groups = [FakeGroup("Batch", ["image.jpg"])]
    app.var_service = FakeVar("imgur.com")
    app.settings_view = FakeSettingsView()

    files, title, size, cover_count = UploaderApp.get_preview_data(app)

    assert files == ["image.jpg"]
    assert title == "Batch"
    assert size == "m"
    assert cover_count == 0


@pytest.mark.unit
def test_queue_rows_have_compact_cover_toggle_and_readable_fallbacks():
    source = main_window_source()

    assert "preview_requested=True" in source
    assert "preview_requested=preview_requested" in source
    assert "elif preview_requested:" in source
    assert 'text="No preview"' in source
    assert 'text="Waiting"' in source
    assert "cover_toggle = ctk.CTkCheckBox" in source
    assert 'text="Cover"' in source
    assert "_set_cover_from_toggle" in source
    assert "btn_remove =" not in source
    assert 'text="Retry"' in source
    assert '"cover": cover_toggle' in source
    assert '"cover_var": cover_var' in source
    assert '"retry": btn_retry' in source
    assert '"error_label": error_label' in source
    assert '"actions": row_actions' in source
    assert '"retry_slot": retry_slot' in source
    assert 'text="::"' in source
    assert '"drag_handle": drag_handle' in source


@pytest.mark.unit
def test_queue_rows_use_stable_action_lane_and_wrapping_text():
    source = main_window_source()

    assert 'row_actions = ctk.CTkFrame(row, fg_color="transparent", width=176, height=30)' in source
    assert "row_actions.pack_propagate(False)" in source
    assert (
        'retry_slot = ctk.CTkFrame(row_actions, fg_color="transparent", width=64, height=30)'
        in source
    )
    assert "retry_slot.pack_propagate(False)" in source
    assert "def update_text_wrap(event):" in source
    assert "filename_label.configure(wraplength=wraplength)" in source
    assert "error_label.configure(wraplength=wraplength)" in source


@pytest.mark.unit
def test_worker_count_is_in_global_advanced_section():
    source = main_window_source()

    assert "def _create_global_advanced_section" in source
    assert "def _create_thread_limit_control" in source
    assert 'text="Advanced App Settings +"' in source
    assert 'text="Job Workers:"' in source
    assert 'text="Simultaneous Uploads:"' in source
    assert "thread_limit_entry = ctk.CTkEntry" in source
    assert "set_global_threads(self.menu_thread_var.get())" in source
    # Worker Count must not force sequential file uploads.
    assert 'upload_cfg["global_thread_limit"] = 1' not in source
    assert 'cfg["imagebam_threads"] = 1' not in source
    assert 'add_cascade(label="Set Thread Limit"' not in source
    assert "self._create_thread_limit_control(out_frame)" in source
    assert "self._create_global_advanced_section(out_frame)" in source


@pytest.mark.unit
def test_global_thread_limit_is_bounded_without_rewriting_service_thread_vars():
    app = make_app()
    app.menu_thread_var = FakeVar(config.DEFAULT_THREAD_COUNT)
    app._last_global_thread_limit_value = config.DEFAULT_THREAD_COUNT
    for _, var_name, default in UploaderApp._service_thread_var_specs():
        setattr(app, var_name, FakeVar(default))

    UploaderApp.set_global_threads(app, 99)

    assert app.menu_thread_var.get() == config.MAX_THREAD_COUNT
    assert app._last_global_thread_limit_value == config.MAX_THREAD_COUNT
    for _, var_name, default in UploaderApp._service_thread_var_specs():
        assert getattr(app, var_name).get() == default

    UploaderApp.set_global_threads(app, 0)

    assert app.menu_thread_var.get() == config.MIN_THREAD_COUNT
    for _, var_name, default in UploaderApp._service_thread_var_specs():
        assert getattr(app, var_name).get() == default


def _settings_app():
    app = make_app()
    app.var_service = FakeVar("imx.to")
    app.var_global_worker_count = FakeVar(99)
    app.menu_thread_var = FakeVar(99)
    app._last_global_thread_limit_value = config.DEFAULT_THREAD_COUNT
    for _, var_name, default in UploaderApp._service_thread_var_specs():
        setattr(app, var_name, FakeVar(default))
    app.settings = {}
    app.var_auto_copy = FakeVar(False)
    app.var_confirm_before_posting = FakeVar(True)
    app.var_auto_gallery = FakeVar(False)
    app.var_show_previews = FakeVar(True)
    app.var_separate_batches = FakeVar(False)
    app.var_appearance_mode = FakeVar("System")
    return app


@pytest.mark.unit
def test_gather_settings_preserves_qt_preferences_without_forwarding_unknown_keys():
    app = _settings_app()
    desktop = {
        "qt_output_directory": "images",
        "qt_folder_mode": "immediate",
        "qt_window": "12345678",
        "qt_sidebar_width": 378,
        "qt_close_to_tray": True,
        "qt_anonymous_hosts": ["imgur.com"],
    }
    app.settings = {**desktop, "appearance_mode": "Light", "qt_token": "private"}
    gathered = UploaderApp._gather_settings(app)
    assert {key: gathered[key] for key in desktop} == desktop
    assert gathered["appearance_mode"] == "System"
    assert "qt_token" not in gathered


@pytest.mark.unit
def test_gather_settings_clamps_worker_and_changed_global_thread_limit():
    app = _settings_app()

    gathered = UploaderApp._gather_settings(app)

    assert gathered["global_worker_count"] == config.MAX_WORKER_COUNT
    assert gathered["global_thread_limit"] == config.MAX_THREAD_COUNT
    assert gathered["confirm_before_posting"] is True
    assert app.var_global_worker_count.get() == config.MAX_WORKER_COUNT
    for thread_key, var_name, default in UploaderApp._service_thread_var_specs():
        assert gathered[thread_key] == default
        assert getattr(app, var_name).get() == default


@pytest.mark.unit
def test_template_recovery_actions_are_available_from_main_window():
    source = main_window_source()

    assert "def reset_templates_to_defaults" in source
    assert "def _show_template_recovery_notice" in source
    assert 'text="Open Broken File"' in source
    assert 'text="Restore Defaults"' in source
    assert "get_recovery_issue" in source


@pytest.mark.unit
def test_host_readiness_reports_account_free_host_ready():
    app = make_app()
    app.creds = {}
    app.var_auto_gallery = FakeVar(False)
    app.service_plugins = {
        "pixhost.cc": FakePlugin(
            "pixhost.cc",
            "Pixhost.cc",
            {
                "features": {"authentication": "none"},
                "credentials": [],
            },
        )
    }

    readiness = UploaderApp._host_readiness_for(app, "pixhost.cc")

    assert readiness["level"] == "ready"
    assert readiness["message"] == "Pixhost.cc ready - no account required."
    assert readiness["action_required"] is False


@pytest.mark.unit
def test_host_readiness_reports_missing_required_credentials():
    app = make_app()
    app.creds = {}
    app.var_auto_gallery = FakeVar(False)
    app.service_plugins = {
        "imx.to": FakePlugin(
            "imx.to",
            "IMX.to",
            {
                "features": {"authentication": "required"},
                "credentials": [
                    {"key": "imx_api", "label": "API Key", "required": True},
                ],
            },
        )
    }

    readiness = UploaderApp._host_readiness_for(app, "imx.to")

    assert readiness["level"] == "error"
    assert readiness["message"] == "IMX.to needs API Key before upload."
    assert readiness["action_required"] is True


@pytest.mark.unit
def test_host_readiness_reports_imgur_api_requirement():
    app = make_app()
    app.creds = {"imgur_client_id": "", "imgur_access_token": ""}
    app.var_auto_gallery = FakeVar(False)
    app.service_plugins = {
        "imgur.com": FakePlugin(
            "imgur.com",
            "Imgur",
            {
                "features": {"authentication": "optional"},
                "credentials": [
                    {"key": "imgur_client_id", "label": "Client ID", "required": False},
                    {
                        "key": "imgur_access_token",
                        "label": "Access Token",
                        "required": False,
                    },
                ],
            },
        )
    }

    readiness = UploaderApp._host_readiness_for(app, "imgur.com")

    assert readiness["level"] == "error"
    assert readiness["message"] == "Imgur needs a Client ID or Access Token before upload."
    assert readiness["action_required"] is True


@pytest.mark.unit
def test_host_readiness_requires_imx_upload_username_and_password():
    from modules.plugins.imx import ImxPlugin

    app = make_app()
    app.creds = {"imx_api": "api-key", "imx_user": "", "imx_pass": ""}
    app.var_auto_gallery = FakeVar(True)
    app.service_plugins = {"imx.to": ImxPlugin()}
    readiness = UploaderApp._host_readiness_for(app, "imx.to")
    assert readiness["level"] == "error"
    assert readiness["message"] == "IMX.to needs Username, Password before upload."
    assert readiness["action_required"] is True


@pytest.mark.unit
def test_host_readiness_credentials_button_uses_full_width_layout():
    app = make_app()
    app.var_service = FakeVar("imgur.com")
    app.lbl_host_readiness = FakeFrame()
    app.btn_host_credentials = FakeFrame()
    app._host_readiness_for = lambda service_id: {
        "level": "error",
        "message": "Imgur needs a Client ID or Access Token before upload.",
        "action_required": True,
    }
    app._refresh_start_button_state = lambda readiness=None: None

    UploaderApp._refresh_host_readiness(app)

    assert app.lbl_host_readiness.options["text"] == (
        "Imgur needs a Client ID or Access Token before upload."
    )
    assert app.btn_host_credentials.mapped is True
    assert app.btn_host_credentials.pack_kwargs["fill"] == "x"
    assert "side" not in app.btn_host_credentials.pack_kwargs


@pytest.mark.unit
def test_start_button_disabled_until_pending_files_exist():
    app = make_app()
    app.lock = Lock()
    app.file_widgets = {}
    app.is_uploading = False
    app.btn_start = FakeFrame()

    UploaderApp._refresh_start_button_state(app)

    assert app.btn_start.options["text"] == "Start Upload"
    assert app.btn_start.options["state"] == "disabled"
    assert app.btn_start.options["fg_color"] == "#5A5A5A"


@pytest.mark.unit
def test_start_button_enabled_with_pending_files_and_ready_host():
    app = make_app()
    app.lock = Lock()
    app.file_widgets = {
        "one.jpg": {"state": "pending"},
        "two.jpg": {"state": "pending"},
        "done.jpg": {"state": "success"},
    }
    app.groups = [FakeGroup("Set", list(app.file_widgets))]
    app.is_uploading = False
    app.btn_start = FakeFrame()
    app.creds = {}
    app.var_auto_gallery = FakeVar(False)
    app.var_service = FakeVar("pixhost.cc")
    app.service_plugins = {
        "pixhost.cc": FakePlugin(
            "pixhost.cc",
            "Pixhost.cc",
            {
                "features": {"authentication": "none"},
                "credentials": [],
            },
        )
    }

    UploaderApp._refresh_start_button_state(app)

    assert app.btn_start.options["text"] == "Start Upload (2)"
    assert app.btn_start.options["state"] == "normal"
    assert app.btn_start.options["fg_color"] == "#1F6AA5"


@pytest.mark.unit
def test_start_button_disabled_when_host_needs_attention():
    app = make_app()
    app.lock = Lock()
    app.file_widgets = {"one.jpg": {"state": "pending"}}
    app.groups = [FakeGroup("Set", list(app.file_widgets))]
    app.is_uploading = False
    app.btn_start = FakeFrame()
    app.creds = {}
    app.var_auto_gallery = FakeVar(False)
    app.var_service = FakeVar("imx.to")
    app.service_plugins = {
        "imx.to": FakePlugin(
            "imx.to",
            "IMX.to",
            {
                "features": {"authentication": "required"},
                "credentials": [
                    {"key": "imx_api", "label": "API Key", "required": True},
                ],
            },
        )
    }

    UploaderApp._refresh_start_button_state(app)

    assert app.btn_start.options["text"] == "Fix Host Settings"
    assert app.btn_start.options["state"] == "disabled"
    assert app.btn_start.options["fg_color"] == "#5A5A5A"


@pytest.mark.unit
def test_start_button_disabled_while_uploading():
    app = make_app()
    app.lock = Lock()
    app.file_widgets = {"one.jpg": {"state": "pending"}}
    app.is_uploading = True
    app.btn_start = FakeFrame()
    app.btn_stop = FakeFrame()

    UploaderApp._refresh_start_button_state(app)

    assert app.btn_start.options["text"] == "Uploading..."
    assert app.btn_start.options["state"] == "disabled"
    assert app.btn_start.options["fg_color"] == "#5A5A5A"
    assert app.btn_stop.options["state"] == "normal"
    assert app.btn_stop.options["fg_color"] == "#FF3B30"


@pytest.mark.unit
def test_stop_button_is_gray_when_upload_is_inactive():
    app = make_app()
    app.btn_stop = FakeFrame()

    UploaderApp._configure_stop_button(app, False)

    assert app.btn_stop.options["state"] == "disabled"
    assert app.btn_stop.options["fg_color"] == "#5A5A5A"


@pytest.mark.unit
def test_start_upload_without_pending_files_uses_inline_feedback(monkeypatch):
    from modules.ui import main_window

    app = make_app()
    app.groups = []
    app.lock = Lock()
    app.lbl_eta = FakeLabel()
    checks = []
    activity = []
    refreshed = []
    app._set_upload_checks = lambda issues: checks.append(list(issues))
    app.add_activity = lambda message, level="info": activity.append((message, level))
    app._refresh_start_button_state = lambda: refreshed.append(True)

    def fail_showinfo(*_args, **_kwargs):
        raise AssertionError("No pending upload feedback should stay inline.")

    monkeypatch.setattr(main_window.messagebox, "showinfo", fail_showinfo)

    UploaderApp.start_upload(app)

    expected = "No pending files to upload. Add files or retry failed items."
    assert checks == [[]]
    assert app.lbl_eta.text == expected
    assert activity == [(expected, "warning")]
    assert refreshed == [True]


@pytest.mark.unit
def test_open_output_folder_without_files_uses_inline_feedback(monkeypatch):
    from modules.ui import main_window

    app = make_app()
    app.current_output_files = []
    app.lbl_eta = FakeLabel()
    activity = []
    app.add_activity = lambda message, level="info": activity.append((message, level))

    def fail_showinfo(*_args, **_kwargs):
        raise AssertionError("No-output feedback should stay inline.")

    monkeypatch.setattr(main_window.messagebox, "showinfo", fail_showinfo)

    UploaderApp.open_output_folder(app)

    expected = "No output files have been generated yet."
    assert app.lbl_eta.text == expected
    assert activity == [(expected, "warning")]


@pytest.mark.unit
def test_process_files_without_valid_images_uses_inline_import_checks(tmp_path, monkeypatch):
    from modules.ui import main_window

    bad_file = tmp_path / "notes.txt"
    bad_file.write_text("not an image", encoding="utf-8")

    app = make_app()
    app.lbl_eta = FakeLabel()
    app.var_show_previews = FakeVar(True)
    app.update_idletasks = lambda: None
    app._set_completion_summary = lambda summary: None
    import_checks = []
    activity = []
    app._set_import_checks = lambda issues: import_checks.append(list(issues))
    app.add_activity = lambda message, level="info": activity.append((message, level))

    def fail_showwarning(*_args, **_kwargs):
        raise AssertionError("Invalid import feedback should stay inline.")

    monkeypatch.setattr(main_window.messagebox, "showwarning", fail_showwarning)

    UploaderApp._process_files(app, [str(bad_file)])

    assert app.lbl_eta.text == "No valid image files found."
    assert import_checks[0] == []
    assert import_checks[-1][0].startswith("No valid image files found. Supported formats:")
    assert import_checks[-1][1] == "Rejected files: 1"
    assert import_checks[-1][2] == "notes.txt: unsupported extension .txt"
    assert activity[-1] == (
        "No valid image files found. Check Import Checks for details.",
        "warning",
    )


@pytest.mark.unit
def test_process_files_submits_background_import_without_scanning_inline(monkeypatch):
    app = make_app()
    app.lock = Lock()
    app.lbl_eta = FakeLabel()
    app.var_show_previews = FakeVar(True)
    app.var_separate_batches = FakeVar(False)
    app.import_executor = FakeExecutor()
    app._set_completion_summary = lambda summary: None
    app._set_import_checks = lambda issues: None
    app.update_idletasks = lambda: None
    activity = []
    app.add_activity = lambda message, level="info": activity.append((message, level))

    def fail_inline_scan(_inputs):
        raise AssertionError("Folder scanning should happen in the import executor.")

    monkeypatch.setattr(app, "_scan_import_inputs", fail_inline_scan)

    UploaderApp._process_files(app, ["C:/large/folder"])

    assert app.lbl_eta.text == "Scanning 1 item(s)..."
    assert activity == [("Processing 1 selected item(s).", "info")]
    assert app.active_import_ids == {1}
    assert len(app.import_executor.calls) == 1
    submitted_fn, submitted_args = app.import_executor.calls[0]
    assert submitted_fn.__name__ == "_scan_import_worker"
    assert submitted_args[:3] == (1, 0, [os.path.normpath("C:/large/folder")])


@pytest.mark.unit
def test_import_complete_buffers_rows_and_ui_loop_creates_them_in_batches(monkeypatch):
    app = make_app()
    app.lock = Lock()
    app.ui_queue = queue.Queue()
    app.import_epoch = 0
    app.import_counter = 1
    app.active_import_ids = {1}
    app.pending_filepaths = set()
    app.pending_ui_rows = deque()
    app.pending_thumbnails = {}
    app.file_widgets = {}
    app.groups = []
    app.image_refs = set()
    app.lbl_eta = FakeLabel()
    app.thumb_executor = FakeExecutor()
    app._set_import_checks = lambda issues: None
    app.add_activity = lambda message, level="info": None
    refreshed = []
    cover_refreshes = []
    created_rows = []

    def fake_create_group(title, refresh=True):
        group = FakeGroup(title)
        app.groups.append(group)
        return group

    def fake_create_row(
        fp,
        pil_image,
        group_widget,
        preview_requested=True,
        thumbnail_pending=False,
        refresh=True,
    ):
        group_widget.add_file(fp)
        app.file_widgets[fp] = {"group": group_widget, "state": "pending"}
        app.pending_filepaths.discard(fp)
        created_rows.append((fp, preview_requested, thumbnail_pending, refresh))

    app._create_group = fake_create_group
    app._create_row = fake_create_row
    app._refresh_queue_state = lambda: refreshed.append(True)
    app._apply_auto_covers_to_group = lambda group, files=None: cover_refreshes.append(
        (group.title, list(files or []))
    )
    monkeypatch.setattr(config, "UI_QUEUE_BATCH_SIZE", 2)

    result = {
        "folder_batches": [("Folder", ["a.jpg", "b.jpg", "c.jpg"])],
        "misc_files": [],
        "folder_count": 1,
        "file_count": 3,
        "rejected_details": [],
        "empty_folders": [],
    }

    UploaderApp._handle_import_complete(app, 1, 0, result, None, True, False)

    assert app.active_import_ids == set()
    assert len(app.pending_ui_rows) == 3
    assert app.pending_filepaths == {"a.jpg", "b.jpg", "c.jpg"}
    assert app.thumb_executor.calls[0][1][0] == ["a.jpg", "b.jpg", "c.jpg"]

    UploaderApp._process_ui_queue(app)

    assert [row[0] for row in created_rows] == ["a.jpg", "b.jpg"]
    assert all(row[2] is True and row[3] is False for row in created_rows)
    assert cover_refreshes == [("Folder", ["a.jpg", "b.jpg"])]
    assert app.lbl_eta.text == "Loading files... 1 remaining"

    UploaderApp._process_ui_queue(app)

    assert [row[0] for row in created_rows] == ["a.jpg", "b.jpg", "c.jpg"]
    assert cover_refreshes[-1] == ("Folder", ["c.jpg"])
    assert app.lbl_eta.text == "Files: 3"


@pytest.mark.unit
def test_clear_import_work_invalidates_pending_rows_and_stale_events():
    app = make_app()
    app.lock = Lock()
    app.ui_queue = queue.Queue()
    app.import_epoch = 0
    app.active_import_ids = {1}
    app.pending_filepaths = {"a.jpg"}
    app.pending_ui_rows = deque([(0, "a.jpg", FakeGroup("Batch"), True)])
    app.pending_thumbnails = {"a.jpg": (None,)}
    app.ui_queue.put(("thumbnail", 0, "a.jpg", None))

    UploaderApp._clear_import_work(app)

    assert app.import_epoch == 1
    assert app.active_import_ids == set()
    assert app.pending_filepaths == set()
    assert list(app.pending_ui_rows) == []
    assert app.pending_thumbnails == {}
    assert app.ui_queue.empty()


@pytest.mark.unit
def test_import_checks_panel_has_inline_retry_actions():
    source = main_window_source()

    assert "def _create_import_checks_panel" in source
    assert 'text="Import Checks"' in source
    assert "command=lambda: self._set_import_checks([])" in source
    assert 'text="Add Files"' in source
    assert 'text="Add Folder"' in source


@pytest.mark.unit
def test_refresh_queue_state_updates_summary_and_empty_state():
    app = make_app()
    app.lock = Lock()
    app.file_widgets = {}
    app.groups = []
    app.lbl_file_summary = FakeLabel()
    app.empty_queue_frame = FakeFrame()
    app.queue_actions = FakeFrame()
    app.btn_retry_failed = FakeFrame()
    app.btn_clear_list = FakeFrame()

    UploaderApp._refresh_queue_state(app)

    assert app.lbl_file_summary.text == "No files added"
    assert app.empty_queue_frame.mapped is True
    assert app.queue_actions.mapped is True
    assert app.btn_retry_failed.options["state"] == "disabled"
    assert app.btn_clear_list.options["state"] == "disabled"

    app.file_widgets = {"one.jpg": {}, "two.jpg": {}}
    app.groups = [object()]

    UploaderApp._refresh_queue_state(app)

    assert app.lbl_file_summary.text == "2 files in 1 batch"
    assert app.empty_queue_frame.mapped is False
    assert app.queue_actions.mapped is True
    assert app.btn_retry_failed.options["state"] == "normal"
    assert app.btn_clear_list.options["state"] == "normal"


@pytest.mark.unit
def test_add_activity_is_session_only_without_disk_writes(tmp_path, monkeypatch):
    app = make_app()
    app.activity_events = []
    app.activity_text = None
    app.activity_panel = None
    # Guard against any accidental disk path usage.
    monkeypatch.delattr(config, "ACTIVITY_LOG_FILE", raising=False)

    UploaderApp.add_activity(app, "Upload queued.", "info")
    UploaderApp.add_activity(app, "Uploaded a.jpg.", "success")
    UploaderApp.add_activity(app, "Failed b.jpg: timeout.", "error")

    assert app.activity_events[-1]["message"] == "Failed b.jpg: timeout."
    assert app.activity_events[-1]["level"] == "error"
    assert app.activity_events[-2]["level"] == "success"
    assert not list(tmp_path.glob("**/*")), "activity must not write files to disk"


@pytest.mark.unit
def test_selection_action_bar_removes_selected_files_as_a_batch():
    group = FakeGroup("Batch", ["one.jpg", "two.jpg", "three.jpg"])
    rows = {filepath: FakeFrame() for filepath in group.files}
    refreshed = []
    activity = []

    app = make_app()
    app.lock = Lock()
    app.groups = [group]
    app.is_uploading = False
    app.file_widgets = {
        filepath: {"row": rows[filepath], "group": group} for filepath in group.files
    }
    app.image_refs = set()
    app.selected_files = {"one.jpg", "three.jpg"}
    app.selection_anchor = "one.jpg"
    app.highlighted_row = None
    app._refresh_queue_state = lambda: refreshed.append(True)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    removed = UploaderApp._delete_selected_files(app)

    assert removed is True
    assert group.files == ["two.jpg"]
    assert set(app.file_widgets) == {"two.jpg"}
    assert app.selected_files == set()
    assert rows["one.jpg"].destroyed is True
    assert rows["three.jpg"].destroyed is True
    assert refreshed
    assert ("Removed 2 images.", "warning") in activity


@pytest.mark.unit
def test_deleting_last_image_removes_empty_batch():
    row = FakeFrame()
    image_ref = object()
    group = FakeGroup("Batch 1", ["only.jpg"])
    refreshed = []
    activity = []

    app = make_app()
    app.lock = Lock()
    app.groups = [group]
    app.file_widgets = {
        "only.jpg": {
            "row": row,
            "group": group,
            "image_ref": image_ref,
        }
    }
    app.image_refs = {image_ref}
    app.highlighted_row = None
    app._refresh_queue_state = lambda: refreshed.append(True)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    UploaderApp._delete_file(app, "only.jpg")

    assert app.file_widgets == {}
    assert image_ref not in app.image_refs
    assert group.files == []
    assert group not in app.groups
    assert group.destroyed is True
    assert row.destroyed is True
    assert refreshed
    assert ("Removed empty batch: Batch 1.", "warning") in activity


@pytest.mark.unit
def test_moving_last_image_removes_old_batch():
    old_row = FakeFrame()
    new_row = FakeFrame()
    old_group = FakeGroup("Old Batch", ["move.jpg"])
    new_group = FakeGroup("New Batch", [])
    refreshed = []
    activity = []

    app = make_app()
    app.lock = Lock()
    app.groups = [old_group, new_group]
    app.file_widgets = {"move.jpg": {"row": old_row, "group": old_group, "state": "pending"}}
    app.var_show_previews = FakeVar(False)
    app._refresh_queue_state = lambda: refreshed.append(True)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    def fake_create_row(fp, pil_image, group_widget, preview_requested=True):
        app.file_widgets[fp] = {
            "row": new_row,
            "group": group_widget,
            "state": "pending",
        }

    app._create_row = fake_create_row

    UploaderApp._move_file_to_group(app, "move.jpg", old_group, new_group)

    assert old_group.files == []
    assert old_group not in app.groups
    assert old_group.destroyed is True
    assert old_row.destroyed is True
    assert new_group.files == ["move.jpg"]
    assert app.file_widgets["move.jpg"]["row"] is new_row
    assert refreshed
    assert ("Removed empty batch: Old Batch.", "warning") in activity


@pytest.mark.unit
def test_move_file_relative_updates_upload_order_and_repacks_rows():
    group = FakeGroup("Batch", ["one.jpg", "two.jpg", "three.jpg"])
    rows = {filepath: FakeFrame() for filepath in group.files}
    refreshed = []
    activity = []

    app = make_app()
    app.lock = Lock()
    app.is_uploading = False
    app.file_widgets = {
        filepath: {"row": rows[filepath], "group": group} for filepath in group.files
    }
    app._refresh_queue_state = lambda: refreshed.append(True)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    moved = UploaderApp._move_file_relative(app, "three.jpg", "top")

    assert moved is True
    assert group.files == ["three.jpg", "one.jpg", "two.jpg"]
    assert all(row.mapped for row in rows.values())
    assert refreshed
    assert activity[-1] == ("Moved image: three.jpg.", "info")


@pytest.mark.unit
def test_row_selection_supports_ctrl_shift_and_persists_after_release():
    group = FakeGroup("Batch", ["one.jpg", "two.jpg", "three.jpg", "four.jpg"])
    rows = {filepath: FakeFrame() for filepath in group.files}

    app = make_app()
    app.lock = Lock()
    app.groups = [group]
    app.is_uploading = False
    app.file_widgets = {
        filepath: {"row": rows[filepath], "group": group} for filepath in group.files
    }
    app.selected_files = set()
    app.selection_anchor = None
    app.drag_data = {"item": None, "type": None, "widget_start": None}
    app.configure = lambda **_kwargs: None
    app.winfo_containing = lambda *_args: None

    def event(state=0):
        return SimpleNamespace(state=state, x_root=0, y_root=0)

    UploaderApp._on_row_drag_start(app, event(), rows["one.jpg"], "one.jpg")
    UploaderApp._on_row_drag_end(app, event())
    assert app.selected_files == {"one.jpg"}

    UploaderApp._on_row_drag_start(app, event(0x0004), rows["three.jpg"], "three.jpg")
    UploaderApp._on_row_drag_end(app, event(0x0004))
    assert app.selected_files == {"one.jpg", "three.jpg"}

    UploaderApp._on_row_drag_start(app, event(0x0004), rows["one.jpg"], "one.jpg")
    UploaderApp._on_row_drag_end(app, event(0x0004))
    assert app.selected_files == {"three.jpg"}

    UploaderApp._on_row_drag_start(app, event(), rows["one.jpg"], "one.jpg")
    UploaderApp._on_row_drag_end(app, event())
    UploaderApp._on_row_drag_start(app, event(0x0001), rows["three.jpg"], "three.jpg")
    UploaderApp._on_row_drag_end(app, event(0x0001))

    assert app.selected_files == {"one.jpg", "two.jpg", "three.jpg"}
    assert app.selection_anchor == "one.jpg"
    assert rows["one.jpg"].options["fg_color"] != "transparent"
    assert rows["three.jpg"].options["fg_color"] != "transparent"


@pytest.mark.unit
def test_selected_files_move_as_one_ordered_block():
    group = FakeGroup("Batch", ["one.jpg", "two.jpg", "three.jpg", "four.jpg"])
    rows = {filepath: FakeFrame() for filepath in group.files}
    refreshed = []
    activity = []

    app = make_app()
    app.lock = Lock()
    app.groups = [group]
    app.is_uploading = False
    app.file_widgets = {
        filepath: {"row": rows[filepath], "group": group} for filepath in group.files
    }
    app.selected_files = {"two.jpg", "three.jpg"}
    app.selection_anchor = "two.jpg"
    app._refresh_queue_state = lambda: refreshed.append(True)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    moved = UploaderApp._move_file_relative(app, "two.jpg", "bottom")

    assert moved is True
    assert group.files == ["one.jpg", "four.jpg", "two.jpg", "three.jpg"]
    assert app.selected_files == {"two.jpg", "three.jpg"}
    assert all(row.mapped for row in rows.values())
    assert refreshed
    assert activity[-1] == ("Moved 2 images.", "info")


@pytest.mark.unit
def test_sort_group_files_updates_upload_order_by_name_modified_and_reverse(tmp_path):
    img10 = tmp_path / "img10.jpg"
    img2 = tmp_path / "img2.jpg"
    img1 = tmp_path / "img1.jpg"
    for path in (img10, img2, img1):
        path.write_bytes(b"image")
    os.utime(img10, (1000, 1000))
    os.utime(img2, (2000, 2000))
    os.utime(img1, (3000, 3000))

    group = FakeGroup("Batch", [str(img10), str(img2), str(img1)])
    rows = {filepath: FakeFrame() for filepath in group.files}
    refreshed = []
    activity = []

    app = make_app()
    app.lock = Lock()
    app.is_uploading = False
    app.file_widgets = {
        filepath: {"row": rows[filepath], "group": group} for filepath in group.files
    }
    app._refresh_queue_state = lambda: refreshed.append(True)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    assert UploaderApp._sort_group_files(app, group, "name") is True
    assert [Path(filepath).name for filepath in group.files] == [
        "img1.jpg",
        "img2.jpg",
        "img10.jpg",
    ]

    assert UploaderApp._sort_group_files(app, group, "modified") is True
    assert [Path(filepath).name for filepath in group.files] == [
        "img10.jpg",
        "img2.jpg",
        "img1.jpg",
    ]

    assert UploaderApp._sort_group_files(app, group, "reverse") is True
    assert [Path(filepath).name for filepath in group.files] == [
        "img1.jpg",
        "img2.jpg",
        "img10.jpg",
    ]
    assert len(refreshed) == 3
    assert activity[-1] == ("Reversed batch order: Batch.", "info")


@pytest.mark.unit
def test_auto_cover_count_marks_first_images_until_user_changes_selection():
    group = FakeGroup("Batch", ["one.jpg", "two.jpg", "three.jpg"])
    buttons = {filepath: FakeFrame() for filepath in group.files}

    app = make_app()
    app.lock = Lock()
    app.file_widgets = {
        filepath: {"group": group, "cover": buttons[filepath]} for filepath in group.files
    }
    app.var_service = FakeVar("pixhost.cc")
    app.var_pix_cover_count = FakeVar("2")

    UploaderApp._apply_auto_covers_to_group(app, group)

    assert group.cover_filepaths() == ["one.jpg", "two.jpg"]
    assert buttons["one.jpg"].options["text"] == "Cover"
    assert buttons["three.jpg"].options["text"] == "Cover"
    assert buttons["three.jpg"].options["text_color"] == "gray"

    group.set_cover_file("three.jpg", True, manual=True)
    app.var_pix_cover_count.set("1")
    UploaderApp._apply_auto_covers_to_group(app, group)

    assert group.cover_filepaths() == ["one.jpg", "two.jpg", "three.jpg"]


@pytest.mark.unit
def test_selected_cover_files_are_ordered_first_for_preview_output():
    group = FakeGroup("Batch", ["one.jpg", "two.jpg", "three.jpg"])
    group.set_cover_file("three.jpg", True, manual=True)

    app = make_app()

    preview = UploaderApp._preview_group_results(app, group)

    assert preview[0][0] == "https://preview.invalid/three/viewer"


@pytest.mark.unit
def test_upload_preflight_reports_ready_summary(tmp_path):
    image_path = tmp_path / "ready.jpg"
    image_path.write_bytes(b"fake image")

    app = make_app()
    app.creds = {}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=True))
    app.service_plugins = {
        "pixhost.cc": FakePlugin(
            "pixhost.cc",
            "Pixhost",
            {
                "implementation": "go",
                "credentials": [],
                "limits": {
                    "allowed_formats": [".jpg"],
                    "max_file_size": 1024,
                },
            },
        )
    }

    issues, summary = UploaderApp._run_upload_preflight(
        app,
        {object(): [str(image_path)]},
        {"service": "pixhost.cc", "auto_copy": True},
    )

    assert issues == []
    assert summary == "Pixhost ready - 1 file in 1 batch. Output will copy to clipboard."


@pytest.mark.unit
def test_gallery_manager_selection_preserves_gallery_metadata():
    app = make_app()
    app.settings_view = FakeSettingsView()
    app.var_service = FakeVar("imx.to")
    app.selected_gallery_by_service = {}
    swapped = []
    activity = []
    app._swap_service_frame = lambda service: swapped.append(service)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    record = GalleryRecord(
        service="pixhost.cc",
        id="abc123",
        name="Site Gallery Name",
        url="https://pixhost.cc/gallery/abc123",
        upload_hash="upload456",
    )

    UploaderApp.on_gallery_created(app, "pixhost.cc", "abc123", record)

    assert app.settings_view.values[("pixhost.cc", "gallery_hash")] == "abc123"
    assert app.var_service.get() == "pixhost.cc"
    assert swapped == ["pixhost.cc"]
    assert app.selected_gallery_by_service["pixhost.cc"] == {
        "service": "pixhost.cc",
        "id": "abc123",
        "name": "Site Gallery Name",
        "url": "https://pixhost.cc/gallery/abc123",
        "upload_hash": "upload456",
    }
    assert activity[-1] == (
        "Selected gallery for pixhost.cc: Site Gallery Name (abc123).",
        "success",
    )


@pytest.mark.unit
def test_gallery_manager_can_assign_gallery_to_selected_batches(tmp_path):
    image_path = str(tmp_path / "selected.jpg")
    group = FakeGroup("Batch Alpha", [image_path])

    app = make_app()
    app.lock = Lock()
    app.file_widgets = {image_path: {"group": group}}
    app.selected_files = {image_path}
    app.var_service = FakeVar("imx.to")
    app.selected_gallery_by_service = {}
    swapped = []
    activity = []
    app._swap_service_frame = lambda service: swapped.append(service)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    record = GalleryRecord(
        service="imx.to",
        id="IMX_123",
        name="Actual Thread Gallery",
        url="https://imx.to/g/IMX_123",
    )

    UploaderApp.on_gallery_assign_to_selected_batches(app, "imx.to", "IMX_123", record)

    assert UploaderApp.gallery_selected_batch_count(app) == 1
    assert group.gallery_id == "IMX_123"
    assert group.gallery_name == "Actual Thread Gallery"
    assert group.gallery_url == "https://imx.to/g/IMX_123"
    assert group.gallery_service == "imx.to"
    assert swapped == ["imx.to"]
    assert activity[-1] == (
        "Assigned gallery Actual Thread Gallery (IMX_123) to 1 selected batch.",
        "success",
    )


@pytest.mark.unit
def test_upload_preflight_shows_selected_gallery_details_and_validates_hash(tmp_path):
    image_path = tmp_path / "ready.jpg"
    image_path.write_bytes(b"fake image")

    app = make_app()
    app.creds = {}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=True))
    app.selected_gallery_by_service = {}
    app.service_plugins = {
        "pixhost.cc": FakePlugin(
            "pixhost.cc",
            "Pixhost",
            {
                "implementation": "go",
                "credentials": [],
                "limits": {
                    "allowed_formats": [".jpg"],
                    "max_file_size": 1024,
                },
            },
        )
    }

    issues, summary = UploaderApp._run_upload_preflight(
        app,
        {FakeGroup("Batch Alpha", [str(image_path)]): [str(image_path)]},
        {
            "service": "pixhost.cc",
            "gallery_hash": "bad-hash",
            "selected_gallery_name": "Manual Hash",
        },
    )

    assert summary == ""
    assert (
        'Selected gallery for "Batch Alpha": Manual Hash (bad-hash). '
        "(https://pixhost.cc/gallery/bad-hash)"
    ) in app.preflight_detail_lines
    assert 'Gallery selected for "Batch Alpha" has an invalid gallery hash: bad-hash.' in issues


@pytest.mark.unit
def test_gallery_id_from_url_extracts_pixhost_hash():
    assert (
        UploaderApp._gallery_id_from_url("pixhost.cc", "https://pixhost.cc/gallery/tXgDH")
        == "tXgDH"
    )
    assert (
        UploaderApp._gallery_id_from_url("pixhost.cc", "https://pixhost.cc/galleries/tXgDH")
        == "tXgDH"
    )


@pytest.mark.unit
def test_upload_preflight_previews_one_gallery_per_folder(tmp_path):
    first = tmp_path / "first.jpg"
    second = tmp_path / "second.jpg"
    first.write_bytes(b"fake image")
    second.write_bytes(b"fake image")

    app = make_app()
    app.creds = {}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=True))
    app.selected_gallery_by_service = {}
    app.service_plugins = {
        "pixhost.cc": FakePlugin(
            "pixhost.cc",
            "Pixhost",
            {
                "implementation": "go",
                "credentials": [],
                "limits": {
                    "allowed_formats": [".jpg"],
                    "max_file_size": 1024,
                },
            },
        )
    }

    issues, summary = UploaderApp._run_upload_preflight(
        app,
        {
            FakeGroup("Batch Alpha", [str(first)]): [str(first)],
            FakeGroup("Batch Beta", [str(second)]): [str(second)],
        },
        {"service": "pixhost.cc", "auto_gallery": True},
    )

    assert issues == []
    assert (
        "One Gallery Per Folder will create 2 Pixhost galleries before upload: Batch Alpha, Batch Beta."
        in summary
    )
    assert app.preflight_detail_lines == [
        "One Gallery Per Folder will create 2 Pixhost galleries before upload: Batch Alpha, Batch Beta."
    ]


@pytest.mark.unit
def test_upload_preflight_allows_vipr_one_gallery_per_folder(tmp_path):
    image_path = tmp_path / "ready.jpg"
    image_path.write_bytes(b"fake image")

    app = make_app()
    app.creds = {"vipr_user": "user", "vipr_pass": "secret"}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=True))
    app.selected_gallery_by_service = {}
    app.service_plugins = {
        "vipr.im": FakePlugin(
            "vipr.im",
            "Vipr.im",
            {
                "implementation": "go",
                "credentials": [
                    {"key": "vipr_user", "label": "Username", "required": True},
                    {"key": "vipr_pass", "label": "Password", "required": True},
                ],
                "limits": {
                    "allowed_formats": [".jpg"],
                    "max_file_size": 1024,
                },
            },
        )
    }

    issues, summary = UploaderApp._run_upload_preflight(
        app,
        {FakeGroup("Batch Alpha", [str(image_path)]): [str(image_path)]},
        {"service": "vipr.im", "auto_gallery": True},
    )

    assert issues == []
    detail = "One Gallery Per Folder will create 1 Vipr.im gallery before upload: Batch Alpha."
    assert detail in summary
    assert app.preflight_detail_lines == [detail]


@pytest.mark.unit
@pytest.mark.parametrize("name, valid", [("API Gallery", True), ("Invalid:name", False)])
def test_imx_upload_preflight_uses_api_key_and_validates_gallery_names(tmp_path, name, valid):
    from modules.plugins.imx import ImxPlugin

    image_path = tmp_path / "ready.png"
    image_path.write_bytes(b"fake image")
    app = make_app()
    app.creds = {"imx_api": "key", "imx_user": "user", "imx_pass": "secret"}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=True))
    app.selected_gallery_by_service = {}
    app.service_plugins = {"imx.to": ImxPlugin()}
    group = FakeGroup(name, [str(image_path)])
    issues, summary = UploaderApp._run_upload_preflight(
        app, {group: [str(image_path)]}, {"service": "imx.to", "auto_gallery": True}
    )
    if valid:
        assert issues == []
        assert "with the first image" in summary
    else:
        assert any("1–100" in issue for issue in issues)
    assert not any("username and password" in issue for issue in issues)


@pytest.mark.unit
def test_upload_preflight_reports_specific_blockers(tmp_path):
    image_path = tmp_path / "unsupported.bmp"
    image_path.write_bytes(b"fake image")

    app = make_app()
    app.creds = {}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=False, starts=False))
    app.service_plugins = {
        "imx.to": FakePlugin(
            "imx.to",
            "IMX.to",
            {
                "implementation": "go",
                "credentials": [
                    {"key": "imx_api", "label": "API Key", "required": True},
                ],
                "limits": {
                    "allowed_formats": [".jpg", ".png"],
                    "max_file_size": 1024,
                },
            },
        )
    }

    issues, summary = UploaderApp._run_upload_preflight(
        app,
        {object(): [str(image_path)]},
        {"service": "imx.to", "auto_gallery": True},
    )

    assert summary == ""
    assert "IMX.to requires API Key. Set it in Tools > Set Credentials." in issues
    assert not any("IMX username and password" in issue for issue in issues)
    assert "Some queued files are not ready:" in issues
    assert any("unsupported.bmp: not supported by IMX.to" in issue for issue in issues)
    assert (
        "Upload engine is not running. Run build_uploader.bat to rebuild the bundled sidecar."
        in issues
    )
    assert app.preflight_action_files == [str(image_path)]
    assert "Some queued files are not ready:" in app.preflight_action_file_issue_texts


@pytest.mark.unit
def test_upload_preflight_reports_vipergirls_posting_blockers(tmp_path, monkeypatch):
    image_path = tmp_path / "ready.jpg"
    image_path.write_bytes(b"fake image")

    missing_group = FakeGroup("Missing Batch", [str(image_path)])
    missing_group.selected_thread = "Deleted Target"
    invalid_group = FakeGroup("Invalid Batch", [str(image_path)])
    invalid_group.selected_thread = "Bad Target"
    ignored_group = FakeGroup("No Post Batch", [str(image_path)])
    ignored_group.selected_thread = "Do Not Post"

    app = make_app()
    app.creds = {}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=True))
    app.service_plugins = {
        "pixhost.cc": FakePlugin(
            "pixhost.cc",
            "Pixhost",
            {
                "implementation": "go",
                "credentials": [],
                "limits": {
                    "allowed_formats": [".jpg"],
                    "max_file_size": 1024,
                },
            },
        )
    }
    monkeypatch.setattr(
        "modules.viper_storage.load_saved_threads",
        lambda: {
            "Bad Target": {
                "url": "https://vipergirls.to/not-a-thread",
                "thread_id": "",
            }
        },
    )

    issues, summary = UploaderApp._run_upload_preflight(
        app,
        {
            missing_group: [str(image_path)],
            invalid_group: [str(image_path)],
            ignored_group: [str(image_path)],
        },
        {"service": "pixhost.cc"},
    )

    assert summary == ""
    assert (
        "ViperGirls posting needs username and password. " "Set them in Tools > Set Credentials."
    ) in issues
    assert (
        'ViperGirls target "Deleted Target" selected for "Missing Batch" no longer exists.'
        in issues
    )
    assert (
        'ViperGirls target "Bad Target" selected for "Invalid Batch" has no usable thread ID.'
        in issues
    )
    assert app.preflight_action_viper_targets is True


@pytest.mark.unit
def test_upload_preflight_accepts_valid_vipergirls_posting_target(tmp_path, monkeypatch):
    image_path = tmp_path / "ready.jpg"
    image_path.write_bytes(b"fake image")

    group = FakeGroup("Ready Batch", [str(image_path)])
    group.selected_thread = "Ready Target"

    app = make_app()
    app.creds = {"vg_user": "user", "vg_pass": "password"}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=True))
    app.service_plugins = {
        "pixhost.cc": FakePlugin(
            "pixhost.cc",
            "Pixhost",
            {
                "implementation": "go",
                "credentials": [],
                "limits": {
                    "allowed_formats": [".jpg"],
                    "max_file_size": 1024,
                },
            },
        )
    }
    monkeypatch.setattr(
        "modules.viper_storage.load_saved_threads",
        lambda: {
            "Ready Target": {
                "url": "https://vipergirls.to/threads/12345-title",
                "thread_id": "12345",
            }
        },
    )

    issues, summary = UploaderApp._run_upload_preflight(
        app,
        {group: [str(image_path)]},
        {"service": "pixhost.cc"},
    )

    assert issues == []
    assert summary.startswith("Pixhost ready - 1 file in 1 batch.")
    assert app.preflight_action_viper_targets is False


@pytest.mark.unit
def test_upload_preflight_records_problem_folder_action(tmp_path):
    image_path = tmp_path / "ready.jpg"
    image_path.write_bytes(b"fake image")
    output_dir = tmp_path / "Output"

    app = make_app()
    app.creds = {}
    app.output_dir = str(output_dir)
    app.central_history_path = str(tmp_path / "history")
    app.upload_manager = SimpleNamespace(bridge=FakeBridge(alive=True))
    app.service_plugins = {
        "pixhost.cc": FakePlugin(
            "pixhost.cc",
            "Pixhost",
            {
                "implementation": "go",
                "credentials": [],
                "limits": {
                    "allowed_formats": [".jpg"],
                    "max_file_size": 1024,
                },
            },
        )
    }

    def fail_output_folder(folder):
        if folder == str(output_dir):
            raise OSError("permission denied")

    app._assert_folder_writable = fail_output_folder

    issues, summary = UploaderApp._run_upload_preflight(
        app,
        {object(): [str(image_path)]},
        {"service": "pixhost.cc", "auto_copy": True},
    )

    assert summary == ""
    assert any("Output folder is not writable: permission denied" in issue for issue in issues)
    assert app.preflight_action_folders == [{"label": "Output folder", "path": str(output_dir)}]


@pytest.mark.unit
def test_preflight_issue_handler_populates_in_window_checks():
    app = make_app()
    app.lbl_eta = FakeLabel()
    shown_checks = []
    activity = []
    refreshed = []
    app._set_upload_checks = lambda issues: shown_checks.append(list(issues))
    app.add_activity = lambda message, level="info": activity.append((message, level))
    app._refresh_start_button_state = lambda: refreshed.append(True)

    UploaderApp._handle_preflight_issues(
        app,
        ["Imgur requires a Client ID or Access Token.", "missing.jpg: file is missing"],
    )

    assert app.lbl_eta.text == "Fix 2 upload issues before uploading."
    assert shown_checks == [
        ["Imgur requires a Client ID or Access Token.", "missing.jpg: file is missing"]
    ]
    assert ("Upload blocked: 2 issues need attention.", "error") in activity
    assert ("Imgur requires a Client ID or Access Token.", "error") in activity
    assert refreshed == [True]


@pytest.mark.unit
def test_preflight_credentials_shortcut_only_for_credential_issues():
    app = make_app()

    assert UploaderApp._preflight_issues_need_credentials(
        app, ["Imgur requires a Client ID or Access Token."]
    )
    assert UploaderApp._preflight_issues_need_credentials(
        app, ["IMX.to requires API Key. Set it in Tools > Set Credentials."]
    )
    assert not UploaderApp._preflight_issues_need_credentials(
        app, ["Output folder is not writable: permission denied"]
    )


@pytest.mark.unit
def test_preflight_failures_use_in_window_checks_instead_of_modal():
    source = main_window_source()

    assert "_handle_preflight_issues(preflight_issues)" in source
    assert "Upload Preflight Failed" not in source


@pytest.mark.unit
def test_upload_checks_offer_action_buttons():
    source = main_window_source()

    assert "Set Credentials" in source
    assert "Manage ViperGirls Targets" in source
    assert "Remove Invalid Files" in source
    assert "Open Problem Folder" in source
    assert "Try Upload Again" in source


@pytest.mark.unit
def test_batch_header_offers_vipergirls_post_preview_action():
    source = Path("modules/widgets.py").read_text(encoding="utf-8")

    assert "post_preview_callback" in source
    assert 'text="Preview Post"' in source


@pytest.mark.unit
def test_upload_checks_show_only_relevant_actions():
    app = make_app()
    app.upload_checks_actions = FakeFrame()
    app.btn_upload_checks_credentials = FakeFrame()
    app.btn_upload_checks_viper_targets = FakeFrame()
    app.btn_upload_checks_remove_files = FakeFrame()
    app.btn_upload_checks_open_folder = FakeFrame()
    app.btn_upload_checks_retry = FakeFrame()
    app.preflight_action_files = []
    app.preflight_action_folders = []
    app.preflight_action_viper_targets = False

    UploaderApp._refresh_upload_check_actions(
        app, ["Output folder is not writable: permission denied"]
    )

    assert app.upload_checks_actions.mapped is True
    assert app.btn_upload_checks_credentials.mapped is False
    assert app.btn_upload_checks_viper_targets.mapped is False
    assert app.btn_upload_checks_remove_files.mapped is False
    assert app.btn_upload_checks_open_folder.mapped is False
    assert app.btn_upload_checks_retry.mapped is True
    assert app.btn_upload_checks_retry.options["state"] == "normal"
    assert app.btn_upload_checks_retry.pack_kwargs["side"] == "right"

    app.preflight_action_files = ["bad.bmp"]
    app.preflight_action_folders = [{"label": "Output folder", "path": "R:\\missing"}]
    app.preflight_action_viper_targets = True

    UploaderApp._refresh_upload_check_actions(app, ["Imgur requires a Client ID or Access Token."])

    assert app.btn_upload_checks_credentials.mapped is True
    assert app.btn_upload_checks_credentials.options["state"] == "normal"
    assert app.btn_upload_checks_viper_targets.mapped is True
    assert app.btn_upload_checks_viper_targets.options["state"] == "normal"
    assert app.btn_upload_checks_remove_files.mapped is True
    assert app.btn_upload_checks_open_folder.mapped is True
    assert app.btn_upload_checks_retry.mapped is True

    app.preflight_action_files = []
    app.preflight_action_folders = []
    app.preflight_action_viper_targets = False

    UploaderApp._refresh_upload_check_actions(app, [])

    assert app.upload_checks_actions.mapped is False
    assert app.btn_upload_checks_credentials.mapped is False
    assert app.btn_upload_checks_viper_targets.mapped is False
    assert app.btn_upload_checks_remove_files.mapped is False
    assert app.btn_upload_checks_open_folder.mapped is False
    assert app.btn_upload_checks_retry.mapped is False


@pytest.mark.unit
def test_vipergirls_queue_activity_includes_batch_target_and_thread_id():
    group = FakeGroup("Batch Alpha")
    app = make_app()
    app.saved_threads_data = {
        "My Target": {
            "url": "https://vipergirls.to/threads/98765-title",
            "thread_id": "98765",
        }
    }

    message, level = UploaderApp._vipergirls_queue_activity(app, group, "My Target")

    assert message == 'Queued ViperGirls post for "Batch Alpha" to "My Target" (thread 98765).'
    assert level == "info"


@pytest.mark.unit
def test_vipergirls_post_preview_uses_batch_target_thread_and_template_text(tmp_path):
    class FakeTemplateManager:
        def apply(self, template_name, context, group_results):
            assert template_name == "BBCode"
            assert context["gallery_name"] == "Batch Alpha"
            assert context["thumb_size"] == "200"
            assert context["batch_name"] == "Batch Alpha"
            assert context["folder_size"] == "2 KB"
            assert context["image_count"] == 1
            assert context["service"] == "pixhost.cc"
            assert context["thread_name"] == "My Target"
            assert context["thread_id"] == "98765"
            assert context["upload_date"]
            return (
                f"{context['batch_name']} [{context['thread_id']}] "
                f"{context['image_count']} -> {group_results[0][0]}"
            )

    file_path = tmp_path / "first image.jpg"
    file_path.write_bytes(b"a" * 2048)
    group = FakeGroup("Batch Alpha", [str(file_path)])
    group.selected_thread = "My Target"
    group.selected_template = "BBCode"

    app = make_app()
    app.settings = {"service": "pixhost.cc", "pix_thumb": "200"}
    app.template_mgr = FakeTemplateManager()
    app.saved_threads_data = {
        "My Target": {
            "url": "https://vipergirls.to/threads/98765-title",
            "thread_id": "98765",
        }
    }

    preview = UploaderApp._vipergirls_post_preview_data(app, group)

    assert preview["batch_name"] == "Batch Alpha"
    assert preview["target_name"] == "My Target"
    assert preview["thread_id"] == "98765"
    assert (
        "Batch Alpha [98765] 1 -> https://preview.invalid/first_image/viewer" in preview["content"]
    )
    assert preview["issues"] == []


@pytest.mark.unit
def test_generate_group_output_populates_supported_template_context(tmp_path):
    captured = {}

    class FakeTemplateManager:
        def apply(self, template_name, context, group_results):
            captured["template_name"] = template_name
            captured["context"] = dict(context)
            captured["group_results"] = list(group_results)
            return (
                f"{context['batch_name']}|{context['image_count']}|"
                f"{context['service']}|{context['thread_name']}|{context['thread_id']}"
            )

    file_path = str(tmp_path / "first.jpg")
    Path(file_path).write_bytes(b"a" * 1536)
    group = FakeGroup("Batch Alpha", [file_path])
    group.selected_template = "BBCode"
    group.selected_thread = "My Target"
    group.gallery_id = "G123"
    group.batch_index = 0

    queued = []
    activity = []
    output_dir = tmp_path / "Output"
    history_dir = tmp_path / "history"
    history_dir.mkdir()

    app = make_app()
    app.is_uploading = True  # posts are queued only while the upload runs
    app.results = [(file_path, "https://img.test/view", "https://img.test/thumb")]
    app.settings = {"service": "pixhost.cc", "pix_thumb": "200"}
    app.template_mgr = FakeTemplateManager()
    app.output_dir = str(output_dir)
    app.central_history_path = str(history_dir)
    app.current_output_files = []
    app.clipboard_buffer = []
    app.saved_threads_data = {
        "My Target": {
            "url": "https://vipergirls.to/threads/98765-title",
            "thread_id": "98765",
        }
    }
    app.auto_poster = SimpleNamespace(
        queue_post=lambda *args, **kwargs: queued.append((args, kwargs))
    )
    app.lbl_eta = FakeLabel()
    app.btn_open = FakeFrame()
    app.var_auto_copy = FakeVar(False)
    app.var_imx_links = FakeVar(False)
    app.var_pix_links = FakeVar(False)
    app.var_turbo_links = FakeVar(False)
    app.var_vipr_links = FakeVar(False)
    app.log = lambda _message: None
    app.add_activity = lambda message, level="info": activity.append((message, level))

    UploaderApp.generate_group_output(app, group)

    context = captured["context"]
    assert captured["template_name"] == "BBCode"
    # No known full-size URL for this host: #direct_url# is the thumbnail image,
    # never the viewer page.
    assert captured["group_results"] == [
        ("https://img.test/view", "https://img.test/thumb", "https://img.test/thumb")
    ]
    assert context["gallery_link"] == "https://pixhost.cc/gallery/G123"
    assert context["gallery_name"] == "Batch Alpha"
    assert context["gallery_id"] == "G123"
    assert context["cover_url"] == "https://img.test/thumb"
    assert context["thumb_size"] == "200"
    assert context["batch_name"] == "Batch Alpha"
    assert context["folder_size"] == "1.5 KB"
    assert context["image_count"] == 1
    assert context["service"] == "pixhost.cc"
    assert context["thread_name"] == "My Target"
    assert context["thread_id"] == "98765"
    assert context["upload_date"]
    assert len(app.current_output_files) == 1
    assert Path(app.current_output_files[0]).read_text(encoding="utf-8") == (
        "Batch Alpha|1|pixhost.cc|My Target|98765"
    )
    assert queued


@pytest.mark.unit
def test_group_output_waits_for_all_group_files_to_succeed():
    group = FakeGroup("Batch Alpha", ["ok.jpg", "bad.jpg"])
    generated = []
    failed_reports = []
    activity = []
    logs = []

    app = make_app()
    app.lock = Lock()
    app.file_widgets = {
        "ok.jpg": {"state": "success", "group": group},
        "bad.jpg": {"state": "failed", "group": group},
    }
    app.generate_group_output = lambda completed_group: generated.append(completed_group)

    def capture_failed_report(completed_group, failed_count=None):
        failed_reports.append((completed_group, failed_count))

    app.generate_failed_group_output = capture_failed_report
    app.log = lambda message: logs.append(message)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    UploaderApp._update_group_progress(app, "bad.jpg")

    assert group.is_completed is True
    assert group.prog_value == 1.0
    assert group.lbl_counts.text == "(2/2)"
    assert generated == []
    assert failed_reports == [(group, 1)]
    assert logs == ["Warning: Output skipped for 'Batch Alpha' because 1 upload(s) failed."]
    assert activity == [("Skipped output for Batch Alpha: 1 upload(s) failed.", "warning")]


@pytest.mark.unit
def test_group_output_generates_when_all_group_files_succeed():
    group = FakeGroup("Batch Alpha", ["one.jpg", "two.jpg"])
    generated = []

    app = make_app()
    app.lock = Lock()
    app.file_widgets = {
        "one.jpg": {
            "state": "success",
            "group": group,
            "upload_result": ("https://img.test/one", "https://img.test/one-thumb"),
        },
        "two.jpg": {
            "state": "success",
            "group": group,
            "upload_result": ("https://img.test/two", "https://img.test/two-thumb"),
        },
    }
    app.generate_group_output = lambda completed_group: generated.append(completed_group)

    UploaderApp._update_group_progress(app, "two.jpg")

    assert group.is_completed is True
    assert group.prog_value == 1.0
    assert group.lbl_counts.text == "(2/2)"
    assert generated == [group]


@pytest.mark.unit
def test_group_output_waits_for_result_urls_before_completion():
    group = FakeGroup("Batch Alpha", ["one.jpg", "two.jpg"])
    generated = []

    app = make_app()
    app.lock = Lock()
    app.results = []
    app.result_queue = queue.Queue()
    app.file_widgets = {
        "one.jpg": {
            "state": "success",
            "group": group,
            "upload_result": ("https://img.test/one", "https://img.test/one-thumb"),
        },
        "two.jpg": {"state": "success", "group": group},
    }
    app.generate_group_output = lambda completed_group: generated.append(completed_group)

    UploaderApp._update_group_progress(app, "two.jpg")

    assert group.is_completed is False
    assert generated == []

    app.result_queue.put(("two.jpg", "https://img.test/two", "https://img.test/two-thumb"))

    UploaderApp._process_result_queue(app)

    assert group.is_completed is True
    assert generated == [group]


@pytest.mark.parametrize("batch_sizes", [(1,), (50,), (3, 2)])
def test_imx_gallery_seed_completes_batches_and_writes_output(monkeypatch, tmp_path, batch_sizes):
    from threading import Event

    from modules.imx_api import ImxGalleryUpload
    from modules.plugins.imx import ImxPlugin
    from modules.upload_manager import UploadManager

    groups = [
        FakeGroup(f"Batch {index}", [f"{index}-{n}.jpg" for n in range(size)])
        for index, size in enumerate(batch_sizes)
    ]
    for group in groups:
        group.selected_template = "BBCode"
        group.selected_thread = "Do Not Post"

    monkeypatch.setattr(
        "modules.plugins.imx.create_gallery_with_image",
        lambda key, name, path, **kwargs: ImxGalleryUpload(
            name.replace(" ", ""),
            name,
            f"https://imx.to/i/{path}",
            f"https://imx.to/t/{path}",
        ),
    )
    # Run finalization deterministically, then deliver its UI callback outside the lock.
    monkeypatch.setattr(
        "modules.ui.Main_Window.runtime.threading.Thread",
        lambda target, **kwargs: SimpleNamespace(start=target),
    )
    app = make_app()
    app.lock = Lock()
    app.progress_queue, app.result_queue = queue.Queue(), queue.Queue()
    app.results = []
    app.is_uploading = True
    app.upload_count, app.upload_total = 0, sum(batch_sizes)
    app.settings = {"service": "imx.to", "auto_gallery": True}
    app.file_widgets = {
        path: {"group": group, "state": "queued", "status": FakeLabel(), "prog": FakeProgress()}
        for group in groups
        for path in group.files
    }
    app.overall_progress = FakeProgress()
    app.lbl_eta, app.btn_open = FakeLabel(), FakeFrame()
    app.output_dir = str(tmp_path / "output")
    app.central_history_path = str(tmp_path / "history")
    Path(app.central_history_path).mkdir()
    app.current_output_files, app.clipboard_buffer = [], []
    app.pix_galleries_to_finalize = []
    app.var_auto_copy = FakeVar(False)
    app.var_imx_links = FakeVar(False)
    app.template_mgr = SimpleNamespace(
        apply=lambda name, context, results: "\n".join(url for url, _, _ in results)
    )
    app.log, app.add_activity = Mock(), Mock()
    app._process_ui_queue = Mock()
    app._refresh_start_button_state = Mock()
    app._configure_stop_button = Mock()
    app._set_completion_summary = Mock()
    callbacks = []
    app.after = lambda delay, callback: callbacks.append((delay, callback))

    manager = UploadManager.__new__(UploadManager)
    manager.cancel_event = Event()
    manager.progress_queue, manager.result_queue = app.progress_queue, app.result_queue
    manager.plugin_manager = SimpleNamespace(get_plugin=lambda service: ImxPlugin())
    manager._remember_imx_gallery_use = Mock()

    def complete_remaining_files(files, cfg, creds):
        for path in files:
            app.result_queue.put((path, f"https://imx.to/i/{path}", f"https://imx.to/t/{path}"))
            app.progress_queue.put(("status", path, "Done"))

    manager._send_job = Mock(side_effect=complete_remaining_files)
    manager._dispatch_jobs(
        {group: group.files for group in groups},
        app.settings,
        {"imx_api": "key", "imx_user": "user", "imx_pass": "secret"},
    )
    while not app.progress_queue.empty() or not app.result_queue.empty():
        app.update_ui_loop()
        for delay, callback in callbacks:
            if delay == 0:
                callback()
        callbacks.clear()

    assert app.upload_count == app.upload_total
    assert app.is_uploading is False
    assert app.overall_progress.value == 1.0
    assert all(row["state"] == "success" for row in app.file_widgets.values())
    assert all(group.is_completed and group.prog_value == 1.0 for group in groups)
    assert len(app.current_output_files) == len(groups)
    for group, output_file in zip(groups, app.current_output_files):
        assert Path(output_file).read_text().splitlines() == [
            f"https://imx.to/i/{path}" for path in group.files
        ]
    app._configure_stop_button.assert_called_once_with(False)
    app._refresh_start_button_state.assert_called_once()
    summary = app._set_completion_summary.call_args.args[0]
    assert summary["uploaded_count"] == sum(batch_sizes)
    assert summary["failed_count"] == 0
    assert summary["generated_count"] == len(groups)


@pytest.mark.unit
def test_generate_group_output_skips_incomplete_or_blank_results(tmp_path):
    class FailingTemplateManager:
        def apply(self, *_args, **_kwargs):
            raise AssertionError("partial output should not be rendered")

    first = str(tmp_path / "first.jpg")
    second = str(tmp_path / "second.jpg")
    group = FakeGroup("Batch Alpha", [first, second])
    group.selected_template = "BBCode"
    group.selected_thread = "Do Not Post"
    activity = []
    logs = []

    app = make_app()
    app.results = [
        (first, "https://img.test/first", "https://img.test/first-thumb"),
        (second, "", ""),
    ]
    app.settings = {"service": "pixhost.cc"}
    app.template_mgr = FailingTemplateManager()
    app.current_output_files = []
    app.log = lambda message: logs.append(message)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    UploaderApp.generate_group_output(app, group)

    assert app.current_output_files == []
    assert logs == [
        "Warning: Output skipped for 'Batch Alpha' because only 1/2 upload result(s) were usable."
    ]
    assert activity == [("Skipped output for Batch Alpha: incomplete upload results.", "warning")]


@pytest.mark.unit
def test_generate_group_output_skips_empty_groups():
    class FailingTemplateManager:
        def apply(self, *_args, **_kwargs):
            raise AssertionError("empty output should not be rendered")

    group = FakeGroup("Batch Alpha", [])
    activity = []
    logs = []

    app = make_app()
    app.results = []
    app.settings = {"service": "pixhost.cc"}
    app.template_mgr = FailingTemplateManager()
    app.current_output_files = []
    app.log = lambda message: logs.append(message)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    UploaderApp.generate_group_output(app, group)

    assert app.current_output_files == []
    assert logs == ["Warning: Output skipped for 'Batch Alpha' because the group has no files."]
    assert activity == [("Skipped output for Batch Alpha: no files in group.", "warning")]


@pytest.mark.unit
def test_generate_group_output_uses_stored_row_results_after_retry(tmp_path):
    class FakeTemplateManager:
        def apply(self, template_name, context, group_results):
            return "\n".join(result[0] for result in group_results)

    first = str(tmp_path / "first.jpg")
    second = str(tmp_path / "second.jpg")
    group = FakeGroup("Batch Alpha", [first, second])
    group.selected_template = "BBCode"
    group.selected_thread = "Do Not Post"

    app = make_app()
    app.lock = Lock()
    app.results = [(second, "https://img.test/second", "https://img.test/second-thumb")]
    app.file_widgets = {
        first: {
            "state": "success",
            "group": group,
            "upload_result": ("https://img.test/first", "https://img.test/first-thumb"),
        },
        second: {"state": "success", "group": group},
    }
    app.settings = {"service": "imagebam.com", "imagebam_thumb": "180"}
    app.template_mgr = FakeTemplateManager()
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.current_output_files = []
    app.copyable_output_files = []
    app.clipboard_buffer = []
    app.saved_threads_data = {}
    app.auto_poster = SimpleNamespace(queue_post=lambda *args, **kwargs: None)
    app.lbl_eta = FakeLabel()
    app.btn_open = FakeFrame()
    app.var_auto_copy = FakeVar(False)
    app.var_imx_links = FakeVar(False)
    app.var_pix_links = FakeVar(False)
    app.var_turbo_links = FakeVar(False)
    app.var_vipr_links = FakeVar(False)
    app.log = lambda _message: None
    app.add_activity = lambda _message, level="info": None

    UploaderApp.generate_group_output(app, group)

    assert len(app.current_output_files) == 1
    assert app.copyable_output_files == app.current_output_files
    assert Path(app.current_output_files[0]).read_text(encoding="utf-8") == (
        "https://img.test/first\nhttps://img.test/second"
    )


@pytest.mark.unit
def test_failed_batch_report_is_written_but_not_copyable(tmp_path):
    ok_file = str(tmp_path / "ok.jpg")
    bad_file = str(tmp_path / "bad.jpg")
    group = FakeGroup("Batch Alpha", [ok_file, bad_file])
    activity = []
    logs = []

    app = make_app()
    app.lock = Lock()
    app.results = []
    app.file_widgets = {
        ok_file: {
            "state": "success",
            "group": group,
            "upload_result": (
                "https://imagebam.test/ok",
                "https://imagebam.test/ok-thumb",
            ),
        },
        bad_file: {"state": "failed", "group": group, "error": "server rejected image"},
    }
    app.settings = {"service": "imagebam.com"}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.current_output_files = []
    app.copyable_output_files = []
    app.clipboard_buffer = []
    app.btn_open = FakeFrame()
    app.var_auto_copy = FakeVar(False)
    app.log = lambda message: logs.append(message)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    UploaderApp.generate_failed_group_output(app, group, 1)

    assert len(app.current_output_files) == 1
    report_path = Path(app.current_output_files[0])
    assert report_path.name.endswith("_FAILED.txt")
    assert app.copyable_output_files == []
    assert app.btn_open.options["state"] == "normal"
    report_text = report_path.read_text(encoding="utf-8")
    assert "Batch: Batch Alpha" in report_text
    assert "Status: FAILED" in report_text
    assert "Service: imagebam.com" in report_text
    assert "Failed uploads: 1" in report_text
    assert "- ok.jpg: Uploaded" in report_text
    assert "URL: https://imagebam.test/ok" in report_text
    assert "- bad.jpg: FAILED" in report_text
    assert "Reason: server rejected image" in report_text
    assert (
        Path(app.central_history_path, report_path.name).read_text(encoding="utf-8") == report_text
    )
    assert activity == [(f"Saved failed batch report: {report_path.name}.", "warning")]
    assert logs == [f"Saved failed batch report: {report_path}"]

    summary = UploaderApp._build_completion_summary(app)

    assert summary["generated_count"] == 1
    assert summary["output_files"] == [str(report_path)]
    assert summary["copyable_output_files"] == []
    assert summary["has_copy_text"] is False


@pytest.mark.unit
def test_generate_group_output_uses_real_gallery_name_when_available(tmp_path):
    captured = {}

    class FakeTemplateManager:
        def apply(self, template_name, context, group_results):
            captured["context"] = dict(context)
            return "ok"

    file_path = str(tmp_path / "first.jpg")
    group = FakeGroup("Batch Alpha", [file_path])
    group.selected_template = "BBCode"
    group.selected_thread = "Do Not Post"
    group.gallery_id = "G123"
    group.gallery_name = "Real Site Gallery"
    group.gallery_url = "https://pixhost.cc/gallery/G123"
    group.gallery_service = "pixhost.cc"

    app = make_app()
    app.results = [(file_path, "https://img.test/view", "https://img.test/thumb")]
    app.settings = {"service": "pixhost.cc", "pix_thumb": "200"}
    app.template_mgr = FakeTemplateManager()
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.current_output_files = []
    app.clipboard_buffer = []
    app.saved_threads_data = {}
    app.auto_poster = SimpleNamespace(queue_post=lambda *args, **kwargs: None)
    app.lbl_eta = FakeLabel()
    app.btn_open = FakeFrame()
    app.var_auto_copy = FakeVar(False)
    app.var_imx_links = FakeVar(False)
    app.var_pix_links = FakeVar(False)
    app.var_turbo_links = FakeVar(False)
    app.var_vipr_links = FakeVar(False)
    app.log = lambda _message: None
    app.add_activity = lambda _message, level="info": None

    UploaderApp.generate_group_output(app, group)

    assert captured["context"]["gallery_name"] == "Real Site Gallery"
    assert captured["context"]["gallery_link"] == "https://pixhost.cc/gallery/G123"
    assert captured["context"]["gallery_id"] == "G123"


@pytest.mark.unit
def test_selected_pixhost_gallery_with_upload_hash_registers_for_finalization(tmp_path):
    image_path = str(tmp_path / "ready.jpg")
    group = FakeGroup("Batch Alpha", [image_path])

    app = make_app()
    app.pix_galleries_to_finalize = []
    app.selected_gallery_by_service = {
        "pixhost.cc": {
            "service": "pixhost.cc",
            "id": "abc123",
            "name": "Site Gallery",
            "url": "https://pixhost.cc/gallery/abc123",
            "upload_hash": "upload456",
        }
    }

    UploaderApp._register_selected_pixhost_galleries_for_finalization(
        app,
        {group: [image_path]},
        {
            "service": "pixhost.cc",
            "selected_gallery_by_service": app.selected_gallery_by_service,
        },
    )
    UploaderApp._register_selected_pixhost_galleries_for_finalization(
        app,
        {group: [image_path]},
        {
            "service": "pixhost.cc",
            "selected_gallery_by_service": app.selected_gallery_by_service,
        },
    )

    assert app.pix_galleries_to_finalize == [
        {
            "gallery_hash": "abc123",
            "gallery_upload_hash": "upload456",
            "gallery_url": "https://pixhost.cc/gallery/abc123",
            "gallery_name": "Site Gallery",
        }
    ]


@pytest.mark.unit
def test_pixhost_finalization_events_are_added_before_completion():
    activity = []
    completed = []

    app = make_app()
    app.add_activity = lambda message, level="info": activity.append((message, level))
    app._on_upload_complete = lambda: completed.append(True)

    UploaderApp._finish_pixhost_finalization(
        app,
        [("Pixhost gallery finalized: Site Gallery (abc123).", "success")],
    )

    assert activity == [("Pixhost gallery finalized: Site Gallery (abc123).", "success")]
    assert completed == [True]


@pytest.mark.unit
def test_generate_group_output_uses_selected_covers_before_standard_images(tmp_path):
    captured = {}

    class FakeTemplateManager:
        def apply(self, template_name, context, group_results):
            captured["group_results"] = list(group_results)
            captured["context"] = dict(context)
            return "ok"

    first = str(tmp_path / "first.jpg")
    second = str(tmp_path / "second.jpg")
    third = str(tmp_path / "third.jpg")
    group = FakeGroup("Batch", [first, second, third])
    group.selected_template = "BBCode"
    group.selected_thread = "Do Not Post"
    group.gallery_id = ""
    group.set_cover_file(third, True, manual=True)

    output_dir = tmp_path / "Output"
    history_dir = tmp_path / "history"
    history_dir.mkdir()

    app = make_app()
    app.results = [
        (first, "https://img.test/first", "https://img.test/t-first"),
        (second, "https://img.test/second", "https://img.test/t-second"),
        (third, "https://img.test/third", "https://img.test/t-third"),
    ]
    app.settings = {"service": "pixhost.cc", "pix_thumb": "200"}
    app.template_mgr = FakeTemplateManager()
    app.output_dir = str(output_dir)
    app.central_history_path = str(history_dir)
    app.current_output_files = []
    app.clipboard_buffer = []
    app.saved_threads_data = {}
    app.lbl_eta = FakeLabel()
    app.btn_open = FakeFrame()
    app.var_auto_copy = FakeVar(False)
    app.var_imx_links = FakeVar(False)
    app.var_pix_links = FakeVar(False)
    app.var_turbo_links = FakeVar(False)
    app.var_vipr_links = FakeVar(False)
    app.log = lambda _message: None
    app.add_activity = lambda *args, **kwargs: None

    UploaderApp.generate_group_output(app, group)

    assert captured["group_results"][0] == (
        "https://img.test/third",
        "https://img.test/t-third",
        "https://img.test/t-third",
    )
    assert captured["context"]["cover_url"] == "https://img.test/t-third"


@pytest.mark.unit
def test_remove_preflight_file_issues_keeps_unrelated_upload_checks():
    row_bad = FakeFrame()
    row_good = FakeFrame()
    group = FakeGroup("Batch", ["bad.bmp", "good.jpg"])
    activity = []

    app = make_app()
    app.lock = Lock()
    app.groups = [group]
    app.file_widgets = {
        "bad.bmp": {"row": row_bad, "group": group, "image_ref": None},
        "good.jpg": {"row": row_good, "group": group, "image_ref": None},
    }
    app.image_refs = set()
    app.highlighted_row = None
    app.preflight_issues = [
        "IMX.to requires API Key. Set it in Tools > Set Credentials.",
        "Some queued files are not ready:",
        "bad.bmp: not supported by IMX.to",
    ]
    app.preflight_action_files = ["bad.bmp"]
    app.preflight_action_file_issue_texts = [
        "Some queued files are not ready:",
        "bad.bmp: not supported by IMX.to",
    ]
    app.preflight_action_folders = []
    app.add_activity = lambda message, level="info": activity.append((message, level))
    app._refresh_queue_state = lambda: None

    UploaderApp._remove_preflight_file_issues(app)

    assert "bad.bmp" not in app.file_widgets
    assert group.files == ["good.jpg"]
    assert row_bad.destroyed is True
    assert app.preflight_issues == ["IMX.to requires API Key. Set it in Tools > Set Credentials."]
    assert app.preflight_action_files == []
    assert ("Removed 1 invalid file from the queue.", "warning") in activity


@pytest.mark.unit
def test_open_preflight_problem_folder_uses_nearest_existing_parent(tmp_path):
    opened = []
    activity = []

    app = make_app()
    app.preflight_action_folders = [
        {"label": "Output folder", "path": str(tmp_path / "missing" / "child")}
    ]
    app._open_path = lambda path: opened.append(path)
    app.add_activity = lambda message, level="info": activity.append((message, level))

    UploaderApp._open_preflight_problem_folder(app)

    assert opened == [str(tmp_path)]
    assert activity == [(f"Opened Output folder: {tmp_path}.", "info")]


@pytest.mark.unit
def test_completion_summary_counts_results_and_outputs(tmp_path):
    output_file = tmp_path / "batch.txt"
    output_file.write_text("generated output", encoding="utf-8")

    app = make_app()
    app.lock = Lock()
    app.file_widgets = {
        "one.jpg": {"state": "success"},
        "two.jpg": {"state": "failed"},
    }
    app.current_output_files = [str(output_file)]
    app.copyable_output_files = [str(output_file)]
    app.clipboard_buffer = []
    app.var_auto_copy = FakeVar(True)

    summary = UploaderApp._build_completion_summary(app)

    assert summary["uploaded_count"] == 1
    assert summary["failed_count"] == 1
    assert summary["generated_count"] == 1
    assert summary["has_copy_text"] is True
    assert summary["status_text"] == "Upload complete: 1 uploaded, 1 failed."


@pytest.mark.unit
def test_copy_completion_output_reads_generated_files(tmp_path, monkeypatch):
    from modules.ui import main_window

    output_file = tmp_path / "batch.txt"
    output_file.write_text("generated output", encoding="utf-8")
    copied = []

    app = make_app()
    app.clipboard_buffer = []
    monkeypatch.setattr(main_window.pyperclip, "copy", lambda text: copied.append(text))

    copied_ok = UploaderApp._copy_completion_output_to_clipboard(
        app,
        {"output_files": [str(output_file)]},
    )

    assert copied_ok is True
    assert copied == ["generated output"]


@pytest.mark.unit
def test_completion_summary_renders_inline_with_relevant_actions(tmp_path):
    output_file = tmp_path / "batch.txt"
    output_file.write_text("generated output", encoding="utf-8")

    app = make_app()
    app.completion_panel = FakeFrame()
    app.queue_footer = FakeFrame()
    app.lbl_completion_title = FakeFrame()
    app.lbl_completion_status = FakeFrame()
    app.lbl_completion_uploaded = FakeFrame()
    app.lbl_completion_failed = FakeFrame()
    app.lbl_completion_generated = FakeFrame()
    app.lbl_completion_clipboard = FakeFrame()
    app.lbl_completion_files = FakeFrame()
    app.lbl_completion_feedback = FakeFrame()
    app.completion_actions = FakeFrame()
    app.btn_completion_open = FakeFrame()
    app.btn_completion_copy = FakeFrame()
    app.btn_completion_schedule = FakeFrame()
    summary = {
        "uploaded_count": 3,
        "failed_count": 1,
        "generated_count": 1,
        "output_files": [str(output_file)],
        "auto_copy_requested": True,
        "copied_to_clipboard": False,
        "has_copy_text": True,
        "status_text": "Upload complete: 3 uploaded, 1 failed.",
    }

    UploaderApp._set_completion_summary(app, summary)

    assert app.current_completion_summary == summary
    assert app.completion_panel.mapped is True
    assert app.completion_panel.pack_kwargs["before"] is app.queue_footer
    assert app.completion_panel.options["border_color"] == "#FFB340"
    assert app.lbl_completion_title.options["text"] == "Upload Finished with Issues"
    assert app.lbl_completion_status.options["text"] == "Upload complete: 3 uploaded, 1 failed."
    assert app.lbl_completion_uploaded.options["text"] == "3"
    assert app.lbl_completion_failed.options["text"] == "1"
    assert app.lbl_completion_generated.options["text"] == "1"
    assert app.lbl_completion_clipboard.options["text"] == "Copy failed"
    assert app.lbl_completion_files.mapped is True
    assert app.lbl_completion_files.options["text"] == "Generated: batch.txt"
    assert app.completion_actions.mapped is True
    assert app.btn_completion_open.mapped is True
    assert app.btn_completion_copy.mapped is True
    assert app.btn_completion_schedule.mapped is True

    UploaderApp._set_completion_summary(app, None)

    assert app.completion_panel.mapped is False
    assert app.completion_actions.mapped is False
    assert app.btn_completion_open.mapped is False
    assert app.btn_completion_copy.mapped is False
    assert app.btn_completion_schedule.mapped is False


@pytest.mark.unit
def test_completion_summary_success_hides_failed_only_action():
    app = make_app()
    app.completion_panel = FakeFrame()
    app.lbl_completion_title = FakeFrame()
    app.lbl_completion_status = FakeFrame()
    app.lbl_completion_uploaded = FakeFrame()
    app.lbl_completion_failed = FakeFrame()
    app.lbl_completion_generated = FakeFrame()
    app.lbl_completion_clipboard = FakeFrame()
    app.lbl_completion_files = FakeFrame()
    app.lbl_completion_feedback = FakeFrame()
    app.completion_actions = FakeFrame()
    app.btn_completion_open = FakeFrame()
    app.btn_completion_copy = FakeFrame()
    app.btn_completion_schedule = FakeFrame()

    UploaderApp._set_completion_summary(
        app,
        {
            "uploaded_count": 1,
            "failed_count": 0,
            "generated_count": 0,
            "output_files": [],
            "auto_copy_requested": False,
            "copied_to_clipboard": False,
            "has_copy_text": False,
            "status_text": "Upload complete: 1 file uploaded.",
        },
    )

    assert app.completion_panel.options["border_color"] == "#34C759"
    assert app.lbl_completion_title.options["text"] == "Upload Complete"
    assert app.lbl_completion_clipboard.options["text"] == "Not copied"
    assert app.lbl_completion_files.mapped is False
    assert app.completion_actions.mapped is False
    assert app.btn_completion_schedule.mapped is False


@pytest.mark.unit
def test_completion_copy_again_updates_inline_feedback(monkeypatch):
    from modules.ui import main_window

    copied = []
    activity = []
    app = make_app()
    app.current_completion_summary = {
        "output_files": [],
        "has_copy_text": True,
        "copied_to_clipboard": False,
    }
    app.clipboard_buffer = ["generated output"]
    app.add_activity = lambda message, level="info": activity.append((message, level))
    rendered = []
    app._set_completion_summary = lambda summary: rendered.append(dict(summary))
    monkeypatch.setattr(main_window.pyperclip, "copy", lambda text: copied.append(text))

    UploaderApp._copy_completion_again(app)

    assert copied == ["generated output"]
    assert activity == [("Copied output to clipboard.", "success")]
    assert rendered[-1]["copied_to_clipboard"] is True
    assert rendered[-1]["feedback"] == "Copied output to clipboard."


@pytest.mark.unit
def test_upload_completion_uses_inline_summary_instead_of_modal():
    source = main_window_source()
    complete_block = source[
        source.index("def _on_upload_complete") : source.index("def _build_completion_summary")
    ]

    assert "self._set_completion_summary(summary)" in complete_block
    assert "self._show_completion_summary(summary)" not in complete_block


@pytest.mark.unit
def test_activity_events_are_capped_and_keep_latest():
    app = make_app()
    app.activity_events = []
    app.activity_text = None
    app.activity_panel = None

    for index in range(250):
        UploaderApp.add_activity(app, f"event {index}")

    assert len(app.activity_events) == 200
    assert app.activity_events[0]["message"] == "event 50"
    assert app.activity_events[-1]["message"] == "event 249"


@pytest.mark.unit
def test_activity_hide_is_respected_until_user_shows_panel():
    app = make_app()
    app.activity_events = []
    app.activity_panel = FakeFrame()
    app.activity_panel.pack()
    app.activity_text = FakeActivityText()
    app._activity_placeholder_active = True

    UploaderApp._hide_activity_panel(app)
    UploaderApp.add_activity(app, "Queued image.jpg.")

    assert app.activity_panel_user_hidden is True
    assert app.activity_panel.mapped is False
    assert app.activity_events[-1]["message"] == "Queued image.jpg."
    assert "Queued image.jpg." in app.activity_text.text
    assert app.activity_text.state == "disabled"

    UploaderApp._show_activity_panel(app)

    assert app.activity_panel_user_hidden is False
    assert app.activity_panel.mapped is True


@pytest.mark.unit
def test_activity_panel_and_execution_log_menu_contract():
    source = main_window_source()
    assert 'text="Activity"' in source
    assert "def _create_activity_panel" in source
    assert "def copy_activity" in source
    assert 'label="Show Activity"' in source
    assert 'label="Execution Log"' not in source
    assert 'label="Activity Terminal"' not in source
    assert "open_activity_terminal" not in source
    assert "ACTIVITY_LOG_FILE" not in source
    assert "class LogWindow" not in Path(
        Path(__file__).resolve().parents[1] / "modules" / "widgets.py"
    ).read_text(encoding="utf-8")


@pytest.mark.unit
def test_error_status_marks_failed_and_adds_activity_reason():
    app = make_app()
    app.lock = Lock()
    app.progress_queue = queue.Queue()
    app.upload_count = 0
    app.upload_total = 1
    app.activity_events = []
    app.activity_text = None
    app.activity_panel = None
    app.overall_progress = FakeProgress()
    status = FakeLabel()
    prog = FakeProgress()
    remove = FakeFrame()
    retry = FakeFrame()
    error_label = FakeFrame()
    app.file_widgets = {
        "failed.jpg": {
            "state": "queued",
            "status": status,
            "prog": prog,
            "remove": remove,
            "retry": retry,
            "error_label": error_label,
        }
    }
    app._update_group_progress = lambda _filepath: None
    app.progress_queue.put(("status", "failed.jpg", "error: network timeout"))

    UploaderApp._process_progress_queue(app)

    assert app.upload_count == 1
    assert app.file_widgets["failed.jpg"]["state"] == "failed"
    assert app.file_widgets["failed.jpg"]["error"] == "network timeout"
    assert status.text == "Failed"
    assert prog.value == 1.0
    assert remove.options["state"] == "normal"
    assert retry.mapped is True
    assert retry.options["state"] == "normal"
    assert error_label.mapped is True
    assert error_label.options["text"] == "Reason: network timeout"
    assert app.activity_events[-1]["message"] == "Failed failed.jpg: network timeout."


@pytest.mark.unit
def test_turbo_result_gallery_url_updates_group_metadata():
    gallery_url = "https://www.turboimagehost.com/album/394761/miscellaneous"
    group = FakeGroup("Turbo Batch", ["image.jpg"])
    app = make_app()
    app.progress_queue = queue.Queue()
    app.settings = {"service": "turboimagehost"}
    app.file_widgets = {"image.jpg": {"group": group}}
    activity = []
    app.add_activity = lambda message, level="info": activity.append((message, level))

    app.progress_queue.put(("gallery_url", "image.jpg", gallery_url))

    UploaderApp._process_progress_queue(app)

    assert group.gallery_url == gallery_url
    assert group.gallery_id == "394761"
    assert group.gallery_name == "Turbo Batch"
    assert group.gallery_service == "turboimagehost"
    assert activity == [("Turbo gallery URL captured for Turbo Batch.", "info")]


@pytest.mark.unit
def test_retry_file_resets_only_target_failed_row_and_starts_upload():
    app = make_app()
    app.lock = Lock()
    app.is_uploading = False
    activity = []
    started = []
    target_status = FakeLabel()
    target_prog = FakeProgress()
    target_retry = FakeFrame()
    target_error_label = FakeFrame()
    other_status = FakeLabel()
    other_prog = FakeProgress()
    other_retry = FakeFrame()
    other_error_label = FakeFrame()
    target_group = FakeGroup("Target Batch", ["target.jpg"])
    target_group.is_completed = True
    other_group = FakeGroup("Other Batch", ["other.jpg"])
    other_group.is_completed = True
    app.file_widgets = {
        "target.jpg": {
            "state": "failed",
            "group": target_group,
            "status": target_status,
            "prog": target_prog,
            "retry": target_retry,
            "error_label": target_error_label,
            "error": "timeout",
            "upload_result": ("https://img.test/stale", "https://img.test/stale-thumb"),
        },
        "other.jpg": {
            "state": "failed",
            "group": other_group,
            "status": other_status,
            "prog": other_prog,
            "retry": other_retry,
            "error_label": other_error_label,
            "error": "server error",
        },
    }
    target_retry.mapped = True
    target_error_label.mapped = True
    app.add_activity = lambda message, level="info": activity.append((message, level))
    app.start_upload = lambda: started.append(True)

    UploaderApp._retry_file(app, "target.jpg")

    assert app.file_widgets["target.jpg"]["state"] == "pending"
    assert app.file_widgets["target.jpg"]["error"] == ""
    assert "upload_result" not in app.file_widgets["target.jpg"]
    assert target_status.text == "Retry"
    assert target_prog.value == 0
    assert target_prog.options["progress_color"] == ["#3B8ED0", "#1F6AA5"]
    assert target_retry.mapped is False
    assert target_retry.options["state"] == "disabled"
    assert target_error_label.mapped is False
    assert target_error_label.options["text"] == ""
    assert target_group.is_completed is False
    assert app.file_widgets["other.jpg"]["state"] == "failed"
    assert app.file_widgets["other.jpg"]["error"] == "server error"
    assert other_group.is_completed is True
    assert activity == [("Retrying target.jpg.", "info")]
    assert started == [True]


@pytest.mark.unit
def test_retry_file_waits_when_upload_is_active():
    app = make_app()
    app.is_uploading = True
    activity = []
    app.add_activity = lambda message, level="info": activity.append((message, level))

    UploaderApp._retry_file(app, "target.jpg")

    assert activity == [
        ("Wait for the current upload to finish before retrying one file.", "warning")
    ]


@pytest.mark.unit
def test_copy_file_error_copies_failure_reason(monkeypatch):
    from modules.ui import main_window

    copied = []
    activity = []
    app = make_app()
    app.lock = Lock()
    app.file_widgets = {"bad.jpg": {"error": "network timeout"}}
    app.add_activity = lambda message, level="info": activity.append((message, level))
    monkeypatch.setattr(main_window.pyperclip, "copy", lambda text: copied.append(text))

    UploaderApp._copy_file_error(app, "bad.jpg")

    assert copied == ["bad.jpg: network timeout"]
    assert activity == [("Copied error for bad.jpg.", "success")]


@pytest.mark.unit
def test_friendly_row_status_labels_are_user_readable():
    app = make_app()

    assert UploaderApp._friendly_row_status(app, "") == "Waiting"
    assert UploaderApp._friendly_row_status(app, "queued") == "Queued"
    assert UploaderApp._friendly_row_status(app, "uploading file") == "Uploading"
    assert UploaderApp._friendly_row_status(app, "Done") == "Uploaded"
    assert UploaderApp._friendly_row_status(app, "error: timeout") == "Failed"


@pytest.mark.unit
def test_failed_row_context_menu_exposes_retry_action():
    source = Path("modules/dnd.py").read_text(encoding="utf-8")

    assert 'label="Retry Image"' in source
    assert 'label="Copy Error"' in source


@pytest.mark.unit
def test_queue_order_context_menus_expose_reorder_and_sort_actions():
    source = Path("modules/dnd.py").read_text(encoding="utf-8")
    row_motion_block = source[
        source.index("def _on_row_drag_motion") : source.index("def _on_row_drag_end")
    ]

    assert "pass" not in row_motion_block
    assert "_highlight_drag_target" in row_motion_block
    assert 'label="Move to Top"' in source
    assert 'label="Move Up"' in source
    assert 'label="Move Down"' in source
    assert 'label="Move to Bottom"' in source
    assert 'label="Sort Batch by Name"' in source
    assert 'label="Sort Batch by Modified Date"' in source
    assert 'label="Reverse Batch Order"' in source
    assert 'label="Remove Batch"' in source
    assert "Remove Image" in source
    assert "Selected Images" in source
    assert "self._retry_file(filepath)" in source
    assert "self._copy_file_error(filepath)" in source


@pytest.mark.unit
def test_queue_selection_bar_exposes_bulk_cover_remove_and_shortcuts():
    source = main_window_source()

    assert "self.selection_actions = ctk.CTkFrame" in source
    assert 'text="Mark Cover"' in source
    assert 'text="Clear Cover"' in source
    assert 'text="Remove"' in source
    assert 'self.bind_all("<Delete>", self._delete_selected_from_key)' in source
    assert 'self.bind_all("<c>", self._toggle_selected_cover_from_key)' in source
    assert "def _event_targets_text_input" in source


def _status_app(states):
    app = make_app()
    app.lock = Lock()
    app.progress_queue = queue.Queue()
    app.upload_count = 0
    app.upload_total = len(states)
    app.activity_events = []
    app.activity_text = None
    app.activity_panel = None
    app.overall_progress = FakeProgress()
    app.file_widgets = {}
    for name, state in states.items():
        app.file_widgets[name] = {
            "state": state,
            "status": FakeLabel(),
            "prog": FakeProgress(),
            "remove": FakeFrame(),
            "retry": FakeFrame(),
            "error_label": FakeFrame(),
        }
    app._update_group_progress = lambda _filepath: None
    return app


@pytest.mark.unit
def test_failed_then_error_status_counts_once():
    app = _status_app({"a.jpg": "queued"})
    app.progress_queue.put(("status", "a.jpg", "Failed"))
    app.progress_queue.put(("status", "a.jpg", "error: HTTP 500"))

    UploaderApp._process_progress_queue(app)

    assert app.upload_count == 1
    assert app.file_widgets["a.jpg"]["state"] == "failed"
    assert app.file_widgets["a.jpg"]["error"] == "HTTP 500"


@pytest.mark.unit
def test_cancelled_status_is_terminal_and_retryable():
    app = _status_app({"a.jpg": "uploading"})
    app.progress_queue.put(("status", "a.jpg", "Cancelled"))

    UploaderApp._process_progress_queue(app)

    row = app.file_widgets["a.jpg"]
    assert app.upload_count == 1
    assert row["state"] == "cancelled"
    assert row["status"].text == "Cancelled"
    assert row["error"] == "Upload cancelled."
    assert row["retry"].mapped is True

    app.is_uploading = False
    app._finalizing = False
    started = []
    app.start_upload = lambda: started.append(True)
    UploaderApp._retry_file(app, "a.jpg")
    assert started == [True]
    assert row["state"] == "pending"


@pytest.mark.unit
def test_stop_before_dispatch_marks_rows_cancelled():
    app = _status_app({"a.jpg": "queued", "b.jpg": "queued"})
    app.is_uploading = True
    app.cancel_event = Event()
    app.lbl_eta = FakeLabel()
    cancelled = []
    app.upload_manager = SimpleNamespace(cancel_batch=lambda: cancelled.append(True))

    UploaderApp.stop_upload(app)

    assert cancelled == [True]
    assert app.cancel_event.is_set()
    assert app.lbl_eta.text == "Stopping..."

    app.progress_queue.put(("status", "a.jpg", "Cancelled"))
    app.progress_queue.put(("status", "b.jpg", "Cancelled"))
    UploaderApp._process_progress_queue(app)

    assert app.upload_count == app.upload_total == 2


@pytest.mark.unit
def test_completion_summary_counts_cancelled():
    app = _status_app({"a.jpg": "success", "b.jpg": "failed", "c.jpg": "cancelled"})
    app.current_output_files = []
    app.clipboard_buffer = []
    app.var_auto_copy = FakeVar(False)

    summary = UploaderApp._build_completion_summary(app)

    assert summary["cancelled_count"] == 1
    assert summary["failed_count"] == 1
    assert summary["status_text"] == "Upload complete: 1 uploaded, 1 failed, 1 cancelled."


@pytest.mark.unit
def test_start_upload_refuses_while_uploading_or_finalizing():
    for flag in ("is_uploading", "_finalizing"):
        app = _status_app({"a.jpg": "pending"})
        app.groups = []
        app.is_uploading = False
        app._finalizing = False
        setattr(app, flag, True)
        started = []
        app.upload_manager = SimpleNamespace(start_batch=lambda *a, **k: started.append(True))

        UploaderApp.start_upload(app)

        assert started == []
        assert "finish" in app.activity_events[-1]["message"].lower()


@pytest.mark.unit
def test_retry_failed_refuses_while_uploading():
    app = _status_app({"a.jpg": "failed"})
    app.is_uploading = True
    app._finalizing = False
    started = []
    app.start_upload = lambda: started.append(True)

    UploaderApp.retry_failed(app)

    assert started == []
    assert app.file_widgets["a.jpg"]["state"] == "failed"


@pytest.mark.unit
def test_finish_upload_keeps_is_uploading_until_complete(monkeypatch):
    app = _status_app({})
    app.is_uploading = True
    app._finalizing = False
    app.lbl_eta = FakeLabel()
    app.pix_galleries_to_finalize = []
    scheduled = []
    app.after = lambda _delay, callback: scheduled.append(callback)

    class InlineThread:
        def __init__(self, target=None, daemon=None):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr("modules.ui.Main_Window.runtime.threading.Thread", InlineThread)

    UploaderApp.finish_upload(app)

    assert app.is_uploading is True
    assert app._finalizing is True
    assert len(scheduled) == 1

    app._refresh_start_button_state = lambda *a, **k: None
    app._configure_stop_button = lambda *a, **k: None
    app.current_output_files = []
    app.clipboard_buffer = []
    app.var_auto_copy = FakeVar(False)
    app.btn_open = FakeFrame()
    app._set_completion_summary = lambda summary: None

    UploaderApp._on_upload_complete(app)

    assert app.is_uploading is False
    assert app._finalizing is False


@pytest.mark.unit
def test_retry_button_disabled_while_uploading():
    app = make_app()
    app.btn_clear_list = FakeFrame()
    app.btn_retry_failed = FakeFrame()
    app.is_uploading = True

    UploaderApp._refresh_queue_action_buttons(app, False)

    assert app.btn_retry_failed.options["state"] == "disabled"
    assert app.btn_clear_list.options["state"] == "normal"


@pytest.mark.unit
def test_close_hides_when_tray_available():
    app = make_app()
    calls = []
    app.system_tray = SimpleNamespace(is_available=lambda: True)
    app.withdraw = lambda: calls.append("withdraw")
    app.graceful_shutdown = lambda: calls.append("shutdown")

    UploaderApp._on_close_request(app)

    assert calls == ["withdraw"]


@pytest.mark.unit
def test_close_shuts_down_without_tray():
    app = make_app()
    calls = []
    app.system_tray = SimpleNamespace(is_available=lambda: False)
    app.withdraw = lambda: calls.append("withdraw")
    app.graceful_shutdown = lambda: calls.append("shutdown")

    UploaderApp._on_close_request(app)

    assert calls == ["shutdown"]


@pytest.mark.unit
def test_close_shuts_down_before_tray_exists():
    app = make_app()
    calls = []
    app.withdraw = lambda: calls.append("withdraw")
    app.graceful_shutdown = lambda: calls.append("shutdown")

    UploaderApp._on_close_request(app)

    assert calls == ["shutdown"]


def _failed_output_app(tmp_path, group, states, selected_thread, batch_index):
    app = make_app()
    app.lock = Lock()
    app.results = []
    app.file_widgets = {
        path: {"state": state, "group": group, "error": "x"} for path, state in states.items()
    }
    app.settings = {"service": "imagebam.com"}
    app.output_dir = str(tmp_path / "Output")
    app.central_history_path = str(tmp_path / "history")
    app.current_output_files = []
    app.copyable_output_files = []
    app.clipboard_buffer = []
    app.btn_open = FakeFrame()
    app.var_auto_copy = FakeVar(False)
    app.log = lambda message: None
    app.add_activity = lambda message, level="info": None
    group.selected_thread = selected_thread
    group.batch_index = batch_index
    app.skipped = []
    app.auto_poster = SimpleNamespace(
        skip=lambda index, reason: app.skipped.append((index, reason))
    )
    return app


@pytest.mark.unit
def test_failed_group_output_skips_poster_index(tmp_path):
    bad_file = str(tmp_path / "bad.jpg")
    group = FakeGroup("Batch Alpha", [bad_file])
    app = _failed_output_app(tmp_path, group, {bad_file: "failed"}, "Thread", 3)

    UploaderApp.generate_failed_group_output(app, group, 1)

    assert app.skipped == [(3, "upload failed")]


@pytest.mark.unit
def test_cancelled_group_skips_poster_index(tmp_path):
    gone = str(tmp_path / "gone.jpg")
    group = FakeGroup("Batch Beta", [gone])
    app = _failed_output_app(tmp_path, group, {gone: "cancelled"}, "Thread", 2)

    UploaderApp.generate_failed_group_output(app, group, 1)

    assert app.skipped == [(2, "upload cancelled")]
    report_text = Path(app.current_output_files[0]).read_text(encoding="utf-8")
    assert "- gone.jpg: CANCELLED" in report_text


@pytest.mark.unit
def test_failed_group_without_target_does_not_touch_poster(tmp_path):
    bad_file = str(tmp_path / "bad.jpg")
    group = FakeGroup("Batch Gamma", [bad_file])
    app = _failed_output_app(tmp_path, group, {bad_file: "failed"}, "Do Not Post", 0)

    UploaderApp.generate_failed_group_output(app, group, 1)

    assert app.skipped == []


@pytest.mark.unit
def test_prepare_poster_session_registers_only_posting_groups_in_order():
    do_not_post = FakeGroup("One", ["a.jpg"])
    do_not_post.selected_thread = "Do Not Post"
    posting = FakeGroup("Two", ["b.jpg"])
    posting.selected_thread = "Thread"
    finished_earlier = FakeGroup("Zero", ["z.jpg"])
    finished_earlier.selected_thread = "Thread"

    app = make_app()
    app.groups = [posting, do_not_post, finished_earlier]
    app.list_container = SimpleNamespace(
        winfo_children=lambda: [finished_earlier, do_not_post, posting]
    )
    sessions = []
    app.auto_poster = SimpleNamespace(
        begin_session=lambda indexes: sessions.append(list(indexes)), saved_threads_data=None
    )
    app.saved_threads_data = {}

    UploaderApp._prepare_poster_session(
        app, {do_not_post: ["a.jpg"], posting: ["b.jpg"]}, saved_threads={}
    )

    assert finished_earlier.batch_index == 0
    assert do_not_post.batch_index == 1
    assert posting.batch_index == 2
    assert sessions == [[2]]


@pytest.mark.unit
def test_mixins_read_runtime_state_directly():
    """State set by _init_runtime_state must be read as attributes, not probed.

    Probing self.__dict__ for these names hid missing-attribute bugs from the
    tests and diverged from production, where the initializer always runs.
    Widget-presence checks (for widgets built later in _init_ui) are allowed.
    """
    import re

    state_names = set(make_app().__dict__)
    sources = sorted(Path("modules/ui/Main_Window").glob("*.py"))
    offenders = []
    for source in sources:
        text = source.read_text(encoding="utf-8")
        for name in state_names:
            patterns = (
                rf'self\.__dict__\.get\("{re.escape(name)}"',
                rf'self\.__dict__\.setdefault\("{re.escape(name)}"',
                rf'"{re.escape(name)}" (?:not )?in self\.__dict__',
            )
            for pattern in patterns:
                for match in re.finditer(pattern, text):
                    line = text.count("\n", 0, match.start()) + 1
                    offenders.append(f"{source.name}:{line} {name}")
    assert offenders == []


@pytest.mark.unit
def test_late_non_terminal_status_keeps_terminal_row_label():
    app = _status_app({"a.jpg": "uploading"})
    app.progress_queue.put(("status", "a.jpg", "Cancelled"))
    app.progress_queue.put(("status", "a.jpg", "Preparing"))

    UploaderApp._process_progress_queue(app)

    row = app.file_widgets["a.jpg"]
    assert row["state"] == "cancelled"
    assert row["status"].text == "Cancelled"
    assert app.upload_count == 1
