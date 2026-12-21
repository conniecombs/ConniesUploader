# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Regression tests for folder/file import: bad files, limits, duplicates, sorting."""

import os
import queue
from threading import Lock
from unittest.mock import Mock, patch

import pytest

from modules import config
from modules import file_handler
from modules.exceptions import InvalidFileException
from modules.ui.Main_Window import file_queue
from modules.ui.main_window import UploaderApp
from tests.app_factory import make_app
from tests.test_main_window_contract import FakeExecutor, FakeFrame, FakeGroup, FakeLabel, FakeVar


def _touch(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def _import_app(separate_batches=False):
    app = make_app()
    app.lock = Lock()
    app.lbl_eta = FakeLabel()
    app.var_show_previews = FakeVar(False)
    app.var_separate_batches = FakeVar(separate_batches)
    # make_app() builds the window without a Tk interpreter; real tkinter's
    # update_idletasks() would recurse looking for one.
    app.update_idletasks = lambda: None
    app.activity = []
    app.import_checks = []
    app.add_activity = lambda message, level="info": app.activity.append((level, message))
    app._set_completion_summary = lambda summary: None
    app._set_import_checks = lambda issues: app.import_checks.append(list(issues))
    app._refresh_queue_state = lambda: None

    def create_group(title, refresh=True):
        group = FakeGroup(title)
        app.groups.append(group)
        return group

    app._create_group = create_group
    return app


def _drain_rows(app):
    while app.pending_ui_rows:
        _epoch, filepath, group, _preview = app.pending_ui_rows.popleft()
        group.add_file(filepath)
        app.file_widgets[filepath] = {"group": group, "state": "pending"}
        app.pending_filepaths.discard(filepath)


# --- E10: size text --------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (1048575, "1 MB"),
        (1073741823, "1 GB"),
        (1024 * 1024 - 5000, "1019.12 KB"),
        (1048576, "1 MB"),
    ],
)
def test_format_file_size_promotes_unit_when_rounding_reaches_1024(size, expected):
    assert file_handler.format_file_size(size) == expected


# --- E6: natural sort ------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("name", ["x1²2.jpg", "1²2.jpg", "³.jpg", "a①b.jpg"])
def test_natural_sort_key_tolerates_non_ascii_digit_characters(name):
    config.natural_sort_key(name)


@pytest.mark.unit
def test_natural_sort_key_orders_ascii_numbers_numerically():
    names = ["img10.jpg", "img2.jpg", "x1²2.jpg", "img1.jpg"]
    assert sorted(names, key=config.natural_sort_key) == [
        "img1.jpg",
        "img2.jpg",
        "img10.jpg",
        "x1²2.jpg",
    ]


@pytest.mark.unit
def test_folder_with_superscript_digit_name_imports(tmp_path):
    folder = tmp_path / "Set"
    for name in ("1.jpg", "2.jpg", "x1²2.jpg"):
        _touch(str(folder / name))

    result = _import_app()._scan_import_inputs([str(folder)])

    assert result["file_count"] == 3
    assert result["rejected_details"] == []


@pytest.mark.unit
def test_import_worker_failure_still_completes_the_import():
    app = _import_app()
    app.ui_queue = queue.Queue()
    import_id, epoch = app._register_import()

    def explode(_inputs, _mode):
        raise RuntimeError("scan blew up")

    app._scan_import_inputs = explode

    UploaderApp._scan_import_worker(app, import_id, epoch, ["/x"], None, False, False)

    item = app.ui_queue.get_nowait()
    assert item[0] == "import_complete"
    UploaderApp._handle_import_complete(app, *item[1:])
    assert app.active_import_ids == set()
    assert any("scan blew up" in issue for issue in app.import_checks[-1])


@pytest.mark.unit
@pytest.mark.parametrize(
    ("choices", "expected"),
    [
        ([True], {"Album": ["a.jpg"], "Set2": ["b.jpg"], "Set10": ["c.jpg"], "Sub": ["d.jpg"]}),
        ([False, True], {"Album": ["a.jpg"], "Set2": ["b.jpg"], "Set10": ["c.jpg", "d.jpg"]}),
        ([False, False], {"Album": ["a.jpg", "b.jpg", "c.jpg", "d.jpg"]}),
    ],
)
def test_add_folder_groups_in_one_background_walk(tmp_path, monkeypatch, choices, expected):
    root = tmp_path / "Album"
    for name in ("a.jpg", "Set10/c.jpg", "Set10/Sub/d.jpg", "Set2/b.jpg", "Empty/info.txt"):
        _touch(str(root / name))
    app = _import_app()
    app.import_executor = FakeExecutor()
    monkeypatch.setattr(file_queue.filedialog, "askdirectory", lambda: str(root))
    monkeypatch.setattr(file_queue.messagebox, "askyesno", Mock(side_effect=choices))

    with patch.object(os, "walk", wraps=os.walk) as walk:
        app.add_folder()
        walk.assert_not_called()
        [(worker, args)] = app.import_executor.calls
        worker(*args)
        walk.assert_called_once()
    event = app.ui_queue.get_nowait()
    app._handle_import_complete(*event[1:])
    _drain_rows(app)
    assert [group.title for group in app.groups] == list(expected)
    for group in app.groups:
        assert [os.path.basename(path) for path in group.files] == expected[group.title]


@pytest.mark.unit
def test_recursive_scan_applies_limit_to_whole_batches_independently(tmp_path, monkeypatch):
    monkeypatch.setattr(file_handler, "MAX_SCAN_FILES", 1)
    root = tmp_path / "Album"
    for name in ("a.jpg", "Big/b.jpg", "Big/c.jpg", "Big/Sub/d.jpg"):
        _touch(str(root / name))

    result = _import_app()._scan_import_inputs([str(root)], "recursive")

    assert [name for name, _ in result["folder_batches"]] == ["Album", "Sub"]
    assert result["file_count"] == 2
    assert result["rejected_details"][0].startswith("Big: Too many files")


@pytest.mark.unit
def test_import_completion_retries_full_queue_until_delivered_or_cleared(monkeypatch):
    app = _import_app()
    put = Mock(side_effect=[queue.Full, None])
    monkeypatch.setattr(app.ui_queue, "put", put)
    import_id, epoch = app._register_import()
    app._scan_import_worker(import_id, epoch, [], None, False, False)
    assert put.call_count == 2
    assert app._import_in_progress()
    app._handle_import_complete(*put.call_args.args[0][1:])
    assert not app._import_in_progress()

    def clear_while_full(*args, **kwargs):
        app._clear_import_work()
        raise queue.Full

    put.side_effect = clear_while_full
    import_id, epoch = app._register_import()
    app._scan_import_worker(import_id, epoch, [], None, False, False)
    assert put.call_count == 3
    assert not app._import_in_progress()


def _ready_queue():
    app = _import_app()
    del app._refresh_queue_state
    app.btn_start = FakeFrame()
    app.btn_clear_list = FakeFrame()
    app.btn_retry_failed = FakeFrame()
    app.lbl_file_summary = FakeLabel()
    app.empty_queue_frame = FakeFrame()
    app._host_readiness_for = lambda service: {}
    app.var_service = FakeVar("pixhost.cc")
    app.import_executor = FakeExecutor()
    app.file_widgets = {"old.jpg": {"state": "failed"}, "ready.jpg": {"state": "pending"}}
    app.groups = [FakeGroup("Existing", list(app.file_widgets))]
    return app


@pytest.mark.unit
def test_start_and_retries_wait_for_scans_and_final_ui_row(tmp_path, monkeypatch):
    app = _ready_queue()
    monkeypatch.setattr(config, "UI_QUEUE_BATCH_SIZE", 1)
    app._apply_auto_covers_to_group = Mock()

    def create_row(path, image, group, **kwargs):
        group.add_file(path)
        app.file_widgets[path] = {"group": group, "state": "pending"}
        app.pending_filepaths.discard(path)

    app._create_row = create_row
    app._process_files([_touch(str(tmp_path / f"{i}.jpg")) for i in range(2)])
    [(worker, args)] = app.import_executor.calls

    def assert_blocked():
        assert app.btn_start.options["state"] == "disabled"
        assert app.btn_retry_failed.options["state"] == "disabled"
        assert app.btn_clear_list.options["state"] == "normal"
        app.start_upload()
        app.retry_failed()
        app._retry_file("old.jpg")
        assert app.file_widgets["old.jpg"]["state"] == "failed"
        assert all(level == "warning" and "import" in text for level, text in app.activity[-3:])

    assert_blocked()
    worker(*args)
    app._process_ui_queue()
    assert len(app.pending_ui_rows) == 1
    assert_blocked()
    app._process_ui_queue()
    assert app.btn_start.options["state"] == "normal"
    assert app.btn_start.options["text"] == "Start Upload (3)"
    assert app.btn_retry_failed.options["state"] == "normal"


@pytest.mark.unit
def test_controls_recover_after_empty_import_and_deleted_rows(tmp_path):
    app = _ready_queue()
    app._process_files([str(tmp_path)])
    [(worker, args)] = app.import_executor.calls
    worker(*args)
    app._process_ui_queue()
    assert app.btn_start.options["state"] == "normal"

    deleted = FakeGroup("Deleted")
    app._enqueue_rows_for_group(["gone.jpg"], deleted, False, app.import_epoch)
    app._refresh_queue_state()
    assert app.btn_start.options["state"] == "disabled"
    deleted.destroy()
    app._process_ui_queue()
    assert app.btn_start.options["state"] == "normal"
    assert app.btn_retry_failed.options["state"] == "normal"


@pytest.mark.unit
def test_retry_recovers_when_an_upload_outlasts_an_import(tmp_path):
    app = _ready_queue()
    app.is_uploading = True
    app._process_files([str(tmp_path)])
    [(worker, args)] = app.import_executor.calls
    worker(*args)
    app._process_ui_queue()
    assert app.btn_retry_failed.options["state"] == "disabled"

    app.is_uploading = False
    app._refresh_start_button_state()
    assert app.btn_retry_failed.options["state"] == "normal"


# --- E8: scan limit counts only importable files ---------------------------


@pytest.mark.unit
def test_folder_scan_limit_ignores_files_that_would_not_be_queued(tmp_path, monkeypatch):
    monkeypatch.setattr(file_handler, "MAX_SCAN_FILES", 5)
    for index in range(5):
        _touch(str(tmp_path / f"{index}.jpg"))
    _touch(str(tmp_path / "zz_notes" / "readme.txt"))

    assert len(file_handler.get_files_from_directory(str(tmp_path))) == 5

    _touch(str(tmp_path / "zz_more" / "6.jpg"))
    with pytest.raises(InvalidFileException, match="Too many files"):
        file_handler.get_files_from_directory(str(tmp_path))


@pytest.mark.unit
def test_scan_inputs_limit_ignores_non_images_and_duplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(file_handler, "MAX_SCAN_FILES", 5)
    folder = tmp_path / "big"
    for index in range(5):
        _touch(str(folder / f"{index}.jpg"))
    notes = _touch(str(tmp_path / "notes.txt"))

    assert len(file_handler.scan_inputs([str(folder), notes])) == 5
    assert len(file_handler.scan_inputs([str(folder)] * 3)) == 5


# --- E1: one bad file must not reject a whole folder -----------------------


@pytest.mark.unit
def test_oversized_file_is_skipped_without_rejecting_folder(tmp_path):
    folder = tmp_path / "Set1"
    for name in ("1.jpg", "2.jpg", "3.jpg"):
        _touch(str(folder / name))
    with open(folder / "huge.png", "wb") as handle:
        handle.truncate(config.MAX_FILE_SIZE + 1)

    result = _import_app()._scan_import_inputs([str(folder)])

    assert result["file_count"] == 3
    assert [os.path.basename(f) for f in result["folder_batches"][0][1]] == [
        "1.jpg",
        "2.jpg",
        "3.jpg",
    ]
    assert len(result["rejected_details"]) == 1
    assert result["rejected_details"][0].startswith("huge.png: ")
    assert "too large" in result["rejected_details"][0]


@pytest.mark.unit
@pytest.mark.skipif(not hasattr(os, "symlink"), reason="symlinks unavailable")
def test_dangling_symlink_is_skipped_without_rejecting_folder(tmp_path):
    folder = tmp_path / "Set1"
    for name in ("1.jpg", "2.jpg"):
        _touch(str(folder / name))
    os.symlink(str(folder / "gone.jpg"), str(folder / "dangling.jpg"))

    result = _import_app()._scan_import_inputs([str(folder)])

    assert result["file_count"] == 2
    assert result["folder_count"] == 1
    assert len(result["rejected_details"]) == 1
    assert result["rejected_details"][0].startswith("dangling.jpg: ")


@pytest.mark.unit
def test_folder_with_only_bad_files_reports_them_not_empty(tmp_path):
    folder = tmp_path / "Set1"
    folder.mkdir()
    with open(folder / "huge.png", "wb") as handle:
        handle.truncate(config.MAX_FILE_SIZE + 1)

    result = _import_app()._scan_import_inputs([str(folder)])

    assert result["file_count"] == 0
    assert result["empty_folders"] == []
    assert result["rejected_details"][0].startswith("huge.png: ")


@pytest.mark.unit
def test_partial_import_lists_each_skipped_file_in_import_checks(tmp_path):
    folder = tmp_path / "Set1"
    for name in ("1.jpg", "2.jpg"):
        _touch(str(folder / name))
    with open(folder / "huge.png", "wb") as handle:
        handle.truncate(config.MAX_FILE_SIZE + 1)
    app = _import_app()

    app._process_files([str(folder)])
    _drain_rows(app)

    assert [(g.title, len(g.files)) for g in app.groups] == [("Set1", 2)]
    assert any(issue.startswith("huge.png: ") for issue in app.import_checks[-1])
    assert "(1 rejected)" in app.lbl_eta.text


# --- E9: one canonical path form for duplicate detection --------------------


@pytest.mark.unit
@pytest.mark.skipif(not hasattr(os, "symlink"), reason="symlinks unavailable")
def test_same_image_via_symlinked_folder_and_as_file_is_queued_once(tmp_path):
    root = tmp_path.resolve()
    real = root / "real" / "Set1"
    _touch(str(real / "1.jpg"))
    os.symlink(str(root / "real"), str(root / "link"))
    via_link_dir = os.path.join(str(root), "link", "Set1")
    via_link_file = os.path.join(via_link_dir, "1.jpg")
    app = _import_app()

    app._process_files([via_link_dir])
    _drain_rows(app)
    app._process_files([via_link_file])
    _drain_rows(app)

    assert len(app.file_widgets) == 1
    assert [(g.title, len(g.files)) for g in app.groups if g.files] == [("Set1", 1)]


@pytest.mark.unit
def test_dropped_file_is_queued_under_its_canonical_path(tmp_path):
    image = _touch(str(tmp_path / "a" / ".." / "a" / "1.jpg"))

    result = _import_app()._scan_import_inputs([image])

    assert result["misc_files"] == [str((tmp_path / "a" / "1.jpg").resolve())]


# --- E7: no empty batch for a re-dropped folder/file -----------------------


@pytest.mark.unit
def test_dropping_already_queued_folder_does_not_create_empty_group(tmp_path):
    folder = tmp_path / "Set1"
    for name in ("1.jpg", "2.jpg"):
        _touch(str(folder / name))
    app = _import_app()

    app._process_files([str(folder)])
    _drain_rows(app)
    app._process_files([str(folder)])
    _drain_rows(app)

    assert [(g.title, len(g.files)) for g in app.groups] == [("Set1", 2)]
    assert app.lbl_eta.text == "No new files were added."


@pytest.mark.unit
def test_separate_batches_redrop_does_not_create_empty_group(tmp_path):
    loose = _touch(str(tmp_path / "x.png"))
    app = _import_app(separate_batches=True)

    app._process_files([loose])
    _drain_rows(app)
    app._process_files([loose])
    _drain_rows(app)

    assert [(g.title, len(g.files)) for g in app.groups] == [("x.png", 1)]


@pytest.mark.unit
def test_misc_group_not_created_when_all_loose_files_are_duplicates(tmp_path):
    loose = _touch(str(tmp_path / "x.png"))
    app = _import_app()
    app._process_files([loose])
    _drain_rows(app)
    app.groups[0].title = "Renamed"

    app._process_files([loose])
    _drain_rows(app)

    assert [g.title for g in app.groups] == ["Renamed"]
