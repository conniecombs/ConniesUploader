# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Edit shared templates, with an offline preview of the current draft."""

import html
import re
from datetime import date
from functools import partial
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QFontDatabase, QImage, QKeySequence, QPainter, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
)

from modules.file_handler import format_file_collection_size

_JSON_FILES = "JSON files (*.json)"
PREVIEW_LIMIT = 12


def preview_errors(manager, content):
    errors = manager.validate_template(content)
    # Auto-preview runs while typing and on opening imported templates. A
    # nested loop expands once for every image at each level.
    depth = 0
    for match in manager.TEMPLATE_TAG_PATTERN.finditer(content):
        tag = match["tag"].lower()
        if tag.startswith("for"):
            depth += 1
        elif tag == "/for":
            depth -= 1
        if depth > 2:
            errors.append("Live preview supports up to two nested loops.")
            break
    return errors


def _message(value):
    # QMessageBox and tooltips auto-detect rich text, including imported names.
    return "<p>" + html.escape(str(value)).replace("\n", "<br>") + "</p>"


def _bbcode_html(raw):
    # Show common forum tags. Generated text always keeps the exact output.
    text = html.escape(raw).replace("\n", "<br>")
    text = re.sub(r"\[(/?(?:b|i|u|center))\]", r"<\1>", text, flags=re.I)
    text = re.sub(r"\[url=[^\]]*\]", "<a>", text, flags=re.I)
    text = re.sub(r"\[/url\]", "</a>", text, flags=re.I)
    text = re.sub(r"\[img\]([^\[]+)\[/img\]", r'<img src="\1">', text, flags=re.I)
    for tag, attr in (("size", "size"), ("font", "face"), ("color", "color")):
        text = re.sub(rf"\[{tag}=([^\]]+)\]", rf'<font {attr}="\1">', text, flags=re.I)
        text = re.sub(rf"\[/{tag}\]", "</font>", text, flags=re.I)
    return text


def _sample_image(number):
    image = QImage(80, 56, QImage.Format_RGB32)
    image.fill("#e2eaf3")
    with QPainter(image) as painter:
        painter.setPen("#214261")
        painter.drawText(image.rect(), Qt.AlignCenter, str(number))
    return image


class _Preview(QTextBrowser):
    """Use queue thumbnails or sample tiles, never fetch template-supplied resources."""

    def __init__(self, data):
        super().__init__()
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setAccessibleName("Rendered template preview")
        self.blank = QImage(1, 1, QImage.Format_ARGB32)
        self.blank.fill(Qt.transparent)
        self.tiles = {}
        self.images = []
        if data and data[0]:
            files, title, size, covers = data[:4]
            thumbnails = data[4] if len(data) > 4 else {}
            image_count = len(files)
            files = files[:PREVIEW_LIMIT]
            folder_size = format_file_collection_size(files)
            size = str(size).split("x")[0]
        else:
            files, title, size, covers = range(3), "Example batch", "200", 1
            image_count = len(files)
            thumbnails = {}
            folder_size = "3 MB"
        for index, path in enumerate(files, 1):
            base = f"https://preview.invalid/{index}"
            urls = (base, f"{base}/thumb.jpg", f"{base}/image.jpg")
            pixmap = thumbnails.get(path)
            tile = pixmap.toImage() if pixmap else _sample_image(index)
            self.tiles.update(dict.fromkeys(urls, tile))
            self.images.append(urls)
        self.context = dict(
            batch_name=title,
            image_count=image_count,
            gallery_link="https://preview.invalid/gallery",
            gallery_name=title,
            gallery_id="PREV_123",
            cover_count=covers,
            folder_size=folder_size,
            thumb_size=size if size.isdigit() else "200",
            service="preview",
            thread_name="Preview Thread",
            thread_id="PREV_THREAD",
            upload_date=date.today().isoformat(),
        )

    def loadResource(self, kind, url):
        if kind == QTextDocument.ImageResource:
            return self.tiles.get(url.toString(), self.blank)
        return None

    def render(self, raw, mode):
        if mode == "Markdown":
            self.setMarkdown(raw)
        else:
            self.setHtml(raw if mode == "HTML" else _bbcode_html(raw))


class TemplateEditor(QDialog):
    """Save immediately via the same TemplateManager used for uploads."""

    # New selection and previous name (only present after a successful rename).
    templates_changed = Signal(str, str)

    def __init__(self, manager, parent=None, *, current="BBCode", preview_data=None):
        super().__init__(parent)
        self.setWindowTitle("Template editor")
        self.resize(940, 630)
        self.manager = manager
        self.preview = _Preview(preview_data)
        self.timer = QTimer(self, interval=200, singleShot=True)
        self.timer.timeout.connect(self._refresh_preview)

        layout = QHBoxLayout(self)
        layout.setSpacing(16)
        self._build_library(layout)
        self._build_editor(layout, preview_data)
        self._load(current)

    def _build_library(self, layout):
        left = QVBoxLayout()
        layout.addLayout(left, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search names and text")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.category = QComboBox()
        self.category.setAccessibleName("Template category")
        self.category.currentTextChanged.connect(self._filter)
        self.names = QListWidget()
        self.names.setAccessibleName("Saved templates")
        self.names.currentTextChanged.connect(self._switch)
        left.addWidget(self.search)
        left.addWidget(self.category)
        left.addWidget(self.names, 1)
        buttons = QGridLayout()
        left.addLayout(buttons)
        self.rename_button = self._button("Rename…", partial(self._save_as, True))
        self.delete_button = self._button("Delete…", self._delete)
        buttons.addWidget(self._button("New…", self._new), 0, 0)
        buttons.addWidget(self._button("Duplicate…", partial(self._save_as, False)), 0, 1)
        buttons.addWidget(self.rename_button, 1, 0)
        buttons.addWidget(self.delete_button, 1, 1)
        buttons.addWidget(self._button("Import…", self._import), 2, 0)
        buttons.addWidget(self._button("Export all…", self._export), 2, 1)
        left.addWidget(self._button("Restore defaults…", self._restore))

    def _build_editor(self, layout, preview_data):
        right = QVBoxLayout()
        layout.addLayout(right, 3)
        top = QHBoxLayout()
        right.addLayout(top)
        self.header = QLabel()
        self.header.setTextFormat(Qt.PlainText)
        self.header.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addWidget(self.header, 1)
        insert = self._menu(top, "Insert")
        for name in sorted(self.manager.ALLOWED_PLACEHOLDERS):
            key = f"#{name}#"
            insert.addAction(key, partial(self._insert, key))
        insert.addSeparator()
        insert.addAction("Gallery condition", partial(self._wrap, "[if gallery_link]", "[/if]"))
        for item in ("image", "cover"):
            loop = insert.addMenu(f"Loop over {item}s")
            for separator in ("space", "newline", "blankline"):
                tag = f"[for {item} separator={separator}]"
                loop.addAction(separator, partial(self._wrap, tag, "[/for]", "#image_url#"))
        formatting = self._menu(top, "Format")
        for label in ("Bold", "Italic", "Underline", "Color", "Font", "Size"):
            formatting.addAction(label, partial(self._format, label))

        split = QSplitter(Qt.Vertical)
        split.setChildrenCollapsible(False)
        right.addWidget(split, 1)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.edit = QPlainTextEdit()
        self.edit.setAccessibleName("Template text")
        self.edit.setFont(font)
        self.edit.textChanged.connect(self._edited)
        split.addWidget(self.edit)
        self.raw = QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setFont(font)
        tabs = QTabWidget()
        tabs.addTab(self.preview, "Preview")
        tabs.addTab(self.raw, "Generated text")
        self.copy_button = self._button("Copy generated text", self._copy)
        tabs.setCornerWidget(self.copy_button)
        split.addWidget(tabs)
        split.setSizes([230, 300])
        if preview_data and preview_data[0]:
            count = len(preview_data[0])
            hint = f"Preview uses {min(count, PREVIEW_LIMIT)} of {count} queued images."
        else:
            hint = "Preview uses three example images."
        right.addWidget(QLabel(f"{hint} Links are simulated."))
        bottom = QHBoxLayout()
        right.addLayout(bottom)
        self.status = QLabel()
        bottom.addWidget(self.status, 1)
        self.save_button = self._button("Save", self._save)
        self.save_button.setShortcut(QKeySequence.Save)
        bottom.addWidget(self.save_button)
        bottom.addWidget(self._button("Close", self.reject))

    @staticmethod
    def _button(text, action):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(action)
        return button

    @staticmethod
    def _menu(layout, label):
        button = QPushButton(label)
        button.setAutoDefault(False)
        menu = QMenu(button)
        button.setMenu(menu)
        layout.addWidget(button)
        return menu

    def _filter(self):
        names = self.manager.filter_template_names(self.search.text(), self.category.currentText())
        with QSignalBlocker(self.names):
            self.names.clear()
            self.names.addItems(names)
            if self.current in names:
                self.names.setCurrentRow(names.index(self.current))

    def _load(self, name):
        self.current = name if name in self.manager.templates else "BBCode"
        category = self.category.currentText()
        with QSignalBlocker(self.category):
            self.category.clear()
            self.category.addItems(self.manager.get_category_names())
            self.category.setCurrentText(category)
            if self.current not in self.manager.get_all_keys(self.category.currentText()):
                self.category.setCurrentIndex(0)
        if self.current not in self.manager.filter_template_names(self.search.text()):
            self.search.clear()
        self._filter()
        builtin = self.manager.is_builtin_template(self.current)
        self.rename_button.setEnabled(not builtin)
        self.delete_button.setText("Reset…" if builtin else "Delete…")
        with QSignalBlocker(self.edit):
            self.edit.setPlainText(self.manager.get_template(self.current))
        # Qt normalizes CRLF line endings from imported templates.
        self.loaded = self.edit.toPlainText()
        self.header.setToolTip(_message(self.current))
        self._edited()

    def _switch(self, name):
        if name and name != self.current:
            if self._confirm_edits():
                self._load(name)
            else:
                self._filter()

    def _edited(self):
        content = self.edit.toPlainText()
        self.dirty = content != self.loaded
        self.mode = self.manager.resolve_output_format(self.current, content)
        self.header.setText(
            self.current if self.current == self.mode else f"{self.current}  ·  {self.mode}"
        )
        self.status.setText("Unsaved changes" if self.dirty else "Saved")
        self.save_button.setEnabled(self.dirty)
        self.copy_button.setEnabled(False)
        self.timer.start()

    def _refresh_preview(self):
        content = self.edit.toPlainText()
        errors = preview_errors(self.manager, content)
        if errors:
            self.preview.setPlainText("\n".join(errors))
            self.raw.clear()
            return
        try:
            raw = self.manager.apply(
                self.current, self.preview.context, self.preview.images, template_content=content
            )
        except RecursionError:
            self.preview.setPlainText("Too many nested blocks for a preview.")
            self.raw.clear()
            return
        self.raw.setPlainText(raw)
        self.preview.render(raw, self.mode)
        self.copy_button.setEnabled(True)

    def _copy(self):
        QApplication.clipboard().setText(self.raw.toPlainText())

    def _insert(self, key):
        self.edit.insertPlainText(key)
        self.edit.setFocus()

    def _wrap(self, start, end, default=""):
        cursor = self.edit.textCursor()
        text = cursor.selectedText().replace("\u2029", "\n") or default
        cursor.insertText(start + text + end)
        cursor.setPosition(cursor.position() - len(end))
        self.edit.setTextCursor(cursor)
        self.edit.setFocus()

    def _format(self, label):
        if label in ("Bold", "Italic", "Underline"):
            if self.mode == "Markdown" and label != "Underline":
                mark = "**" if label == "Bold" else "*"
                self._wrap(mark, mark)
                return
            tag = label[0].lower()
            start, end = tag, tag
        else:
            if label == "Color":
                color = QColorDialog.getColor(parent=self)
                if not color.isValid():
                    return
                value = color.name()
            else:
                values = (
                    list("1234567")
                    if label == "Size"
                    else [
                        "Arial",
                        "Courier New",
                        "Times New Roman",
                        "Verdana",
                        "Segoe UI",
                        "Helvetica",
                    ]
                )
                value, ok = QInputDialog.getItem(self, label, label, values, editable=False)
                if not ok:
                    return
            end = label.lower()
            start = f"{end}={value}"
            if self.mode != "BBCode":
                property_name = {"Size": "font-size", "Font": "font-family", "Color": "color"}[
                    label
                ]
                unit = "px" if label == "Size" else ""
                start, end = f'span style="{property_name}:{value}{unit}"', "span"
        if self.mode == "BBCode":
            self._wrap(f"[{start}]", f"[/{end}]")
        else:
            self._wrap(f"<{start}>", f"</{end}>")

    def _confirm(self, text):
        return (
            QMessageBox.question(
                self, "Template editor", text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            == QMessageBox.Yes
        )

    def _confirm_edits(self):
        if not self.dirty:
            return True
        choice = QMessageBox.question(
            self,
            "Unsaved changes",
            "Save the current template before continuing?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        return choice == QMessageBox.Discard or (choice == QMessageBox.Save and self._save())

    def reject(self):
        if self._confirm_edits():
            self.timer.stop()
            super().reject()

    def _changed(self, name, previous=""):
        self._load(name)
        self.templates_changed.emit(self.current, previous)

    def _write(self, name, content, previous=""):
        warnings = self.manager.template_warnings(name, content)
        if warnings and not self._confirm("\n".join(warnings) + "\n\nSave anyway?"):
            return False
        try:
            if previous:
                self.manager.rename_template(previous, name, content)
            else:
                self.manager.set_template(name, content)
        except (KeyError, OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not save template", _message(exc))
            return False
        self._changed(name, previous)
        return True

    def _save(self):
        return self._write(self.current, self.edit.toPlainText())

    def _new(self):
        name, ok = QInputDialog.getText(self, "New template", "Template name")
        name = name.strip()
        if not ok or not name:
            return
        if name in self.manager.templates:
            QMessageBox.warning(self, "Name in use", "Choose a new name for this template.")
            return
        if self._confirm_edits() and self._write(name, "#all_images#"):
            self.edit.selectAll()
            self.edit.setFocus()

    def _save_as(self, rename):
        title = "Rename template" if rename else "Duplicate template"
        name, ok = QInputDialog.getText(self, title, "New name")
        name = name.strip()
        if not ok or not name or name == self.current:
            return
        if name in self.manager.templates and not self._confirm("Replace the existing template?"):
            return
        self._write(name, self.edit.toPlainText(), self.current if rename else "")

    def _delete(self):
        if self.manager.is_builtin_template(self.current):
            if self._confirm("Reset this built-in template and discard your changes?"):
                self._write(self.current, self.manager.defaults[self.current])
            return
        if not self._confirm("Delete this template and discard any unsaved changes?"):
            return
        try:
            self.manager.delete_template(self.current)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not delete template", _message(exc))
            return
        self._changed("BBCode")

    def _restore(self):
        if not self._confirm(
            "Reset all built-in templates and remove all custom templates and edits?"
        ):
            return
        try:
            self.manager.restore_defaults()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not restore defaults", _message(exc))
            return
        self._changed("BBCode")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import templates", "", _JSON_FILES)
        if not path or not self._confirm_edits():
            return
        try:
            conflicts = self.manager.import_name_conflicts(path)
            overwrite = False
            if conflicts:
                choice = QMessageBox.question(
                    self,
                    "Import templates",
                    f"Replace {len(conflicts)} existing template(s)? Choose No to skip matches.",
                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                    QMessageBox.No,
                )
                if choice == QMessageBox.Cancel:
                    return
                overwrite = choice == QMessageBox.Yes
            imported, skipped, errors = self.manager.import_templates_file(path, overwrite)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not import templates", _message(exc))
            return
        if imported:
            self._changed(self.current)
        message = f"Imported {imported}. Skipped {skipped}."
        if errors:
            message += "\n\n" + "\n".join(errors[:8])
        QMessageBox.information(self, "Import complete", _message(message))

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export saved templates", "template-export.json", _JSON_FILES
        )
        if not path:
            return
        try:
            if Path(path).resolve() == Path(self.manager.filepath).resolve():
                raise ValueError("Choose a different path from the active templates file.")
            count = self.manager.export_templates_file(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not export templates", _message(exc))
            return
        QMessageBox.information(self, "Export complete", f"Exported {count} saved templates.")
