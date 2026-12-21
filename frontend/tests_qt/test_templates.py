# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Drive the Qt editor with real widgets and a private template file."""

import json

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPixmap, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QMessageBox,
    QPushButton,
)

from modules.template_manager import TemplateManager
from modules.ui_qt.templates import TemplateEditor


@pytest.fixture
def manager(tmp_path):
    return TemplateManager(str(tmp_path / "templates.json"))


@pytest.fixture
def editor(qtbot, manager, monkeypatch):
    window = TemplateEditor(manager)
    qtbot.addWidget(window)
    window.show()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Cancel)
    yield window
    window.edit.setPlainText(window.loaded)


def button(editor, label):
    return next(b for b in editor.findChildren(QPushButton) if b.text() == label)


def pick(editor, name):
    (item,) = editor.names.findItems(name, Qt.MatchExactly)
    editor.names.setCurrentItem(item)


def test_unsaved_switch_saves_the_previous_name_and_cancel_keeps_the_draft(
    qtbot, editor, manager, monkeypatch
):
    old = manager.get_template("BBCode")
    other = manager.get_template("Markdown")
    editor.edit.setPlainText("new #all_images#")
    pick(editor, "Markdown")
    assert editor.names.currentItem().text() == editor.current == "BBCode"
    assert manager.get_template("BBCode") == old
    assert editor.edit.toPlainText() == "new #all_images#"

    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Save)
    with qtbot.waitSignal(editor.templates_changed) as signal:
        pick(editor, "Markdown")
    assert signal.args == ["BBCode", ""]
    assert manager.get_template("BBCode") == "new #all_images#"
    assert editor.edit.toPlainText() == manager.get_template("Markdown") == other


def test_escape_and_close_can_be_cancelled(qtbot, editor, manager, monkeypatch):
    original = manager.get_template("BBCode")
    editor.edit.setPlainText("unsaved #all_images#")
    qtbot.keyClick(editor, Qt.Key_Escape)
    assert editor.isVisible()
    editor.close()
    assert editor.isVisible()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Discard)
    editor.close()
    assert not editor.isVisible()
    assert manager.get_template("BBCode") == original


def test_crlf_import_is_clean_and_closed_without_rewriting(qtbot, manager):
    content = "Heading\r\n#all_images#"
    manager.set_template("Imported", content)
    editor = TemplateEditor(manager, current="Imported")
    qtbot.addWidget(editor)
    assert not editor.dirty
    editor.close()
    assert manager.get_template("Imported") == content


def test_manage_custom_templates_and_emit_only_saved_names(editor, manager, monkeypatch):
    chosen = iter(("  New  ", "Copy", "Renamed"))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: (next(chosen), True))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    changes = []
    editor.templates_changed.connect(lambda *args: changes.append(args))
    assert not editor.rename_button.isEnabled()
    editor.category.setCurrentText("HTML")
    editor.search.setText("Wrapper")
    assert editor.names.count() == 1
    button(editor, "New…").click()
    assert editor.names.currentItem().text() == "New"
    assert editor.category.currentText() == "All"
    editor.edit.setPlainText("first #all_images#")
    editor.save_button.click()
    assert manager.get_template("New") == "first #all_images#"
    editor.edit.setPlainText("draft #all_images#")
    button(editor, "Duplicate…").click()
    assert manager.get_template("Copy") == "draft #all_images#"
    assert manager.get_template("New") == "first #all_images#"
    editor.rename_button.click()
    assert manager.get_template("Renamed") == "draft #all_images#"
    assert "Copy" not in manager.templates
    editor.delete_button.click()
    assert "Renamed" not in manager.templates
    assert changes == [("New", ""), ("New", ""), ("Copy", ""), ("Renamed", "Copy"), ("BBCode", "")]
    button(editor, "Restore defaults…").click()
    assert manager.templates == manager.defaults


def test_invalid_and_unsaved_edits_stay_out_of_uploads(qtbot, editor, manager, monkeypatch):
    warnings = []
    original = manager.get_template("BBCode")
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    editor.edit.setPlainText("#unknown#")
    qtbot.waitUntil(lambda: "Unknown placeholder" in editor.preview.toPlainText())
    assert not editor.copy_button.isEnabled()
    assert not editor.raw.toPlainText()
    editor.save_button.click()
    assert "Unknown placeholder" in warnings[-1]

    def denied(*args):
        raise PermissionError("disk unavailable")

    monkeypatch.setattr("modules.template_manager._atomic_write_json", denied)
    editor.edit.setPlainText("draft #all_images#")
    editor.save_button.click()
    assert "disk unavailable" in warnings[-1]
    assert editor.dirty and editor.save_button.isEnabled()
    assert editor.edit.toPlainText() == "draft #all_images#"
    assert manager.get_template("BBCode") == original


def test_auto_preview_bounds_nested_expansion(qtbot, editor):
    editor.edit.setPlainText("[for image]" * 4 + "#image_url#" + "[/for]" * 4)
    qtbot.waitUntil(lambda: "nested loops" in editor.preview.toPlainText())
    assert not editor.copy_button.isEnabled()
    assert not editor.raw.toPlainText()


def test_builtin_warning_and_reset(editor, manager, monkeypatch):
    original = manager.get_template("BBCode")
    editor.edit.setPlainText("<p>#all_images#</p>")
    editor.save_button.click()
    assert manager.get_template("BBCode") == original
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    editor.save_button.click()
    assert manager.get_template("BBCode") != original
    editor.delete_button.click()
    assert manager.get_template("BBCode") == editor.edit.toPlainText() == original


def test_import_conflicts_validation_and_export(editor, manager, monkeypatch, tmp_path):
    source = tmp_path / "other.json"
    original = manager.get_template("BBCode")
    source.write_text(
        json.dumps({"BBCode": "import #all_images#", "Custom": "#cover_url#", "Bad": "#bad#"}),
        encoding="utf-8",
    )
    target = tmp_path / "export.json"
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: messages.append(args[-1]))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(source), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))
    button(editor, "Import…").click()
    assert "Custom" not in manager.templates
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.No)
    button(editor, "Import…").click()
    assert "Bad" in messages[-1] and "Bad" not in manager.templates
    assert manager.get_template("Custom") == "#cover_url#"
    assert editor.edit.toPlainText() == manager.get_template("BBCode") == original
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    button(editor, "Import…").click()
    assert editor.edit.toPlainText() == manager.get_template("BBCode") == "import #all_images#"
    button(editor, "Export all…").click()
    assert json.loads(target.read_text(encoding="utf-8"))["templates"] == manager.templates


def test_export_cannot_overwrite_the_saved_template_store(editor, manager, monkeypatch, tmp_path):
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args[-1]))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (manager.filepath, ""))
    button(editor, "Export all…").click()
    assert "different path" in warnings[-1]
    assert (
        json.loads((tmp_path / "templates.json").read_text(encoding="utf-8")) == manager.templates
    )


def test_queue_preview_renders_draft_without_exposing_paths_or_loading_external_resources(
    qtbot, manager, tmp_path
):
    files = [str(tmp_path / f"private-{n}.jpg") for n in range(3)]
    thumbnail = QPixmap(23, 18)
    thumbnail.fill(Qt.green)
    editor = TemplateEditor(
        manager,
        current="HTML",
        preview_data=(files, "My batch", "250x250", 1, {files[0]: thumbnail}),
    )
    qtbot.addWidget(editor)
    editor.show()
    original = manager.get_template("HTML")
    editor.edit.setPlainText(
        "<b>#batch_name# #thumb_size# #image_count# #cover_count#</b>#cover_images# #all_images#"
    )
    qtbot.waitUntil(editor.copy_button.isEnabled)
    assert "My batch 250 3 1" in editor.preview.toPlainText()
    raw = editor.raw.toPlainText()
    assert raw.count("<img") == 3
    assert "private-" not in raw
    assert manager.get_template("HTML") == original
    document = editor.preview.document()
    tile = document.resource(
        QTextDocument.ImageResource, QUrl("https://preview.invalid/1/thumb.jpg")
    )
    assert tile.size() == thumbnail.size()
    assert thumbnail.save(str(tmp_path / "local.png"))
    blocked = document.resource(
        QTextDocument.ImageResource, QUrl.fromLocalFile(str(tmp_path / "local.png"))
    )
    assert blocked.width() == 1
    assert not editor.preview.openLinks()
    editor.edit.setPlainText(original)


@pytest.mark.parametrize(
    "name, start, end",
    [("BBCode", "[b]", "[/b]"), ("Markdown", "**", "**"), ("HTML", "<b>", "</b>")],
)
def test_formatting_and_insert_apply_to_current_selection(
    qtbot, editor, name, start, end, monkeypatch
):
    pick(editor, name)
    editor.edit.selectAll()
    action = next(
        a for a in button(editor, "Insert").menu().actions() if a.text() == "#all_images#"
    )
    action.trigger()
    assert editor.edit.toPlainText() == "#all_images#"
    editor.edit.selectAll()
    button(editor, "Format").menu().actions()[0].trigger()
    assert editor.edit.toPlainText() == start + "#all_images#" + end
    qtbot.waitUntil(editor.copy_button.isEnabled)
    copied = []
    monkeypatch.setattr(QApplication.clipboard(), "setText", copied.append)
    editor.copy_button.click()
    assert copied == [editor.raw.toPlainText()]
    assert copied[0].count("thumb.jpg") == 3
