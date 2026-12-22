# SPDX-License-Identifier: MIT
"""Secondary windows share the queue, but exported diagnostics omit user data."""

from types import SimpleNamespace

from PySide6.QtWidgets import QDialog, QFileDialog, QPushButton

from modules import viper_storage
from modules.ui_qt.batches import BatchOptions
from modules.ui_qt.diagnostics import DiagnosticsDialog
from modules.ui_qt.templates import PREVIEW_LIMIT, TemplateEditor
from modules.ui_qt.window import MainWindow
from tests_qt.test_window import image


def test_diagnostics_export_matches_review_and_excludes_user_data(window, tmp_path, monkeypatch):
    window.credentials.update(vg_pass="secret-pass")
    window.note("private-token")
    group = window.view.add_group("private-batch", [image(tmp_path, "private-file.png")], {})
    group.selected_thread = "private-thread"
    window.uploads.texts.append("private-reply")
    dialog = DiagnosticsDialog(window)
    report = tmp_path / "report.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(report), ""))
    dialog.export()
    text = report.read_text(encoding="utf-8").strip()
    assert text == dialog.details.toPlainText()
    assert "Images: 1" in text and "PySide6" in text
    assert not any(word in text for word in ("private", "secret", str(tmp_path)))


def test_recovery_is_visible_and_separate_from_export(qtbot, tmp_path, monkeypatch):
    def store(name, backup):
        return SimpleNamespace(
            load=lambda: {},
            get_all_keys=lambda: ["BBCode"],
            get_recovery_issue=lambda: {
                "filepath": name,
                "backup_path": backup,
                "error": "bad-data",
            },
        )

    win = MainWindow(
        store("settings.json", None),
        store("templates.json", "saved.bak"),
        {},
        tmp_path / "out",
        tmp_path / "history",
    )
    qtbot.addWidget(win)
    opened = []

    def inspect(dialog):
        opened.append(dialog.details.toPlainText())
        return QDialog.Rejected

    monkeypatch.setattr(DiagnosticsDialog, "exec", inspect)
    win.show()
    next(b for b in win.statusBar().findChildren(QPushButton) if "recovery" in b.text()).click()
    win.tools.diagnostics()
    assert "settings.json" in opened[0] and "saved.bak" in opened[0] and "Unavailable" in opened[0]
    assert "Startup recovery: Yes" in opened[1]
    assert "bad-data" not in opened[1] and ".json" not in opened[1]


def test_template_rename_and_delete_refresh_active_batch_and_default(window, tmp_path, monkeypatch):
    first = window.view.add_group("Batch", [image(tmp_path, "a.png")], {})
    default = window.view.add_group("Default", [image(tmp_path, "b.png")], {})
    window.templates.add_template("Old", "#all_images#")
    window.tools._template_changed("Old", "")
    window.template.setCurrentText("Old")
    first.selected_template = "Old"

    def rename(dialog):
        assert dialog.current == "Old"
        assert dialog.preview.context["batch_name"] == "Batch"
        window.templates.rename_template("Old", "New")
        dialog.templates_changed.emit("New", "Old")
        return QDialog.Rejected

    monkeypatch.setattr(TemplateEditor, "exec", rename)
    window.tools.templates_action.trigger()
    assert first.selected_template == window.template.currentText() == "New"
    assert default.selected_template == ""
    window.templates.delete_template("New")
    window.tools._template_changed("BBCode", "")
    assert not first.selected_template and window.template.currentText() == "BBCode"


def test_large_preview_uses_full_image_count_in_conditions(window, tmp_path, qtbot):
    count = PREVIEW_LIMIT + 2
    paths = [image(tmp_path, f"{i}.png") for i in range(count)]
    group = window.view.add_group("Photos", paths, {})
    window.templates.set_template(
        "Count", f"[if image_count={count}]Full[else]Partial[/if] #image_count# #all_images#"
    )
    group.selected_template = "Count"
    dialog = BatchOptions([group], window._configuration(), window.templates, {})
    qtbot.addWidget(dialog)
    editor = TemplateEditor(
        window.templates, current="Count", preview_data=(paths, "Photos", "200", 0)
    )
    qtbot.addWidget(editor)
    editor._refresh_preview()
    window.start()
    for path in paths:
        window.uploads.manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    actual = window.uploads.texts[0]
    assert actual.startswith(f"Full {count} ")
    for preview in (dialog.preview.toPlainText(), editor.raw.toPlainText()):
        assert preview.startswith(f"Full {count} ")
        assert preview.count("[img]") == PREVIEW_LIMIT
    assert actual.count("[img]") == count


def test_options_from_selected_file_bound_preview_only(window, tmp_path, qtbot, monkeypatch):
    monkeypatch.setattr(viper_storage, "THREADS_FILE", str(tmp_path / "threads.json"))
    paths = [image(tmp_path, f"{i}.png") for i in range(PREVIEW_LIMIT + 2)]
    group = window.view.add_group("Photos", paths, {})
    group.cover_files = {paths[-1]}
    model = window.view.model()
    window.view.setCurrentIndex(model.index(2, 0, model.index(0, 0)))

    def edit(dialog):
        assert dialog.groups == [group]
        dialog.template.setCurrentText("Basic List")
        preview = dialog.preview.toPlainText()
        assert f"/{PREVIEW_LIMIT+1}/viewer" in preview
        assert f"/{PREVIEW_LIMIT}/viewer" not in preview
        dialog._apply()
        return dialog.result()

    monkeypatch.setattr(BatchOptions, "exec", edit)
    window.batch_options.click()
    assert group.selected_template == "Basic List"
    assert "Basic List" in model.index(0, 2).data()
    window.start()
    for path in paths:
        window.uploads.manager.finish(path)
    qtbot.waitUntil(lambda: not window.uploads.busy)
    text = window.uploads.texts[0]
    assert text.count("https://example.invalid") == len(paths)
    assert text.index(f"/{PREVIEW_LIMIT+1}.png") < text.index("/0.png")
