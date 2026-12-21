# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Tk template editor and preview window."""

import html
import os
import re
import tempfile
import tkinter as tk
import urllib.parse
import webbrowser
from datetime import datetime
from tkinter import colorchooser, filedialog, messagebox
from typing import List, Optional, Tuple

import customtkinter as ctk
import pyperclip

from . import file_handler
from .template_manager import TemplateValidationError
from .widgets import MouseWheelComboBox


class TemplateEditor(ctk.CTkToplevel):
    PLACEHOLDER_CATEGORIES = {
        "Images": [
            ("All Images", "#all_images#"),
            ("Full Images", "#all_full_images#"),
            ("All Covers", "#cover_images#"),
            ("Cover{s}", "#cover_image#"),
            ("Cover Count", "#cover_count#"),
            ("Image URL", "#image_url#"),
            ("Thumb URL", "#thumb_url#"),
            ("Direct URL", "#direct_url#"),
            ("Thumb Size", "#thumb_size#"),
            ("Image Count", "#image_count#"),
            ("Folder Size", "#folder_size#"),
            (
                "Cover Loop",
                "[for cover separator=newline]\n[url=#image_url#][img]#thumb_url#[/img][/url]\n[/for]",
            ),
            (
                "Loop: Newline",
                "[for image separator=newline]\n[url=#image_url#][img]#thumb_url#[/img][/url]\n[/for]",
            ),
            (
                "Loop: Blank Line",
                "[for image separator=blankline]\n[url=#image_url#][img]#thumb_url#[/img][/url]\n[/for]",
            ),
            (
                "Loop: Space",
                "[for image separator=space][url=#image_url#][img]#thumb_url#[/img][/url][/for]",
            ),
        ],
        "Gallery": [
            ("Gallery Link", "#gallery_link#"),
            ("Gallery Name", "#gallery_name#"),
            ("Gallery ID", "#gallery_id#"),
        ],
        "Batch": [
            ("Batch Name", "#batch_name#"),
            ("Folder Size", "#folder_size#"),
            ("Upload Date", "#upload_date#"),
        ],
        "Service": [
            ("Service", "#service#"),
        ],
        "ViperGirls": [
            ("Thread Name", "#thread_name#"),
            ("Thread ID", "#thread_id#"),
        ],
    }

    def __init__(
        self, parent, template_mgr, current_mode="BBCode", data_callback=None, update_callback=None
    ):
        super().__init__(parent)
        self.mgr = template_mgr
        self.data_callback = data_callback
        self.update_callback = update_callback
        self.initial_mode = current_mode
        self.current_template_name = current_mode
        self.loaded_content = ""
        self.last_preview_output = ""
        self.title("Template Editor")
        self.geometry("980x760")
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._init_ui()

    def _init_ui(self):
        main = ctk.CTkFrame(self)
        main.pack(fill="both", expand=True, padx=15, pady=15)
        top = ctk.CTkFrame(main, fg_color="transparent")
        top.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(top, text="Edit Format:", font=("Segoe UI", 12, "bold")).pack(side="left")
        self.fmt = ctk.StringVar(value=self.initial_mode)
        self.template_search_var = ctk.StringVar(value="")
        self.template_category_var = ctk.StringVar(value=self.mgr.CATEGORY_ALL)
        all_keys = self.mgr.get_all_keys()
        self.cb_fmt = MouseWheelComboBox(
            top,
            variable=self.fmt,
            values=all_keys,
            state="readonly",
            command=self._handle_template_change,
        )
        self.cb_fmt.pack(side="left", padx=10)
        ctk.CTkLabel(top, text="Category").pack(side="left", padx=(4, 4))
        self.cb_category = MouseWheelComboBox(
            top,
            variable=self.template_category_var,
            values=self.mgr.get_category_names(),
            state="readonly",
            command=lambda _choice: self._refresh_template_lists(self.current_template_name),
            width=120,
        )
        self.cb_category.pack(side="left", padx=(0, 6))
        ctk.CTkLabel(top, text="Search").pack(side="left", padx=(12, 4))
        search_entry = ctk.CTkEntry(top, textvariable=self.template_search_var, width=190)
        search_entry.pack(side="left", padx=(0, 6))
        self.template_search_var.trace_add(
            "write", lambda *_: self._refresh_template_lists(self.current_template_name)
        )
        self.template_empty_label = ctk.CTkLabel(top, text="", text_color="gray")
        self.template_empty_label.pack(side="left", padx=(4, 0))

        preset_frame = ctk.CTkFrame(main)
        preset_frame.pack(fill="x", pady=(0, 5))
        ctk.CTkLabel(preset_frame, text="Saved Templates:", font=("Segoe UI", 11, "bold")).pack(
            side="left", padx=5
        )
        self.saved_tmpl_var = ctk.StringVar(value=self.initial_mode)
        self.cb_saved = MouseWheelComboBox(
            preset_frame, variable=self.saved_tmpl_var, values=all_keys, state="readonly"
        )
        self.cb_saved.pack(side="left", fill="x", expand=True, padx=5, pady=5)
        ctk.CTkButton(preset_frame, text="Load", width=60, command=self.load_saved_template).pack(
            side="left", padx=5
        )
        ctk.CTkButton(
            preset_frame, text="Duplicate", width=82, command=self.duplicate_current
        ).pack(side="left", padx=3)
        ctk.CTkButton(preset_frame, text="Rename", width=74, command=self.rename_current).pack(
            side="left", padx=3
        )
        ctk.CTkButton(
            preset_frame,
            text="Delete",
            width=64,
            fg_color="#B23B3B",
            hover_color="#8F2D2D",
            command=self.delete_current,
        ).pack(side="left", padx=(3, 5))
        ctk.CTkButton(preset_frame, text="Import", width=68, command=self.import_templates).pack(
            side="left", padx=3
        )
        ctk.CTkButton(preset_frame, text="Export", width=68, command=self.export_templates).pack(
            side="left", padx=3
        )
        toolbar = ctk.CTkFrame(main, height=35)
        toolbar.pack(fill="x", pady=(5, 0))
        for text, mode in [("B", "Bold"), ("I", "Italic"), ("U", "Underline")]:
            ctk.CTkButton(
                toolbar, text=text, width=30, command=lambda m=mode: self.format_text(m)
            ).pack(side="left", padx=2, pady=2)
        ctk.CTkButton(
            toolbar, text="Color", width=50, command=lambda: self.format_complex("Color")
        ).pack(side="left", padx=2, pady=2)
        ctk.CTkFrame(toolbar, width=2, height=20, fg_color="gray").pack(side="left", padx=5)
        ctk.CTkLabel(toolbar, text="Size:", width=30).pack(side="left", padx=(5, 2))
        self.cb_size = MouseWheelComboBox(
            toolbar,
            width=60,
            values=["1", "2", "3", "4", "5", "6", "7"],
            command=lambda v: self.apply_from_combo("Size", v),
        )
        self.cb_size.pack(side="left", padx=2)
        self.cb_size.set("")
        ctk.CTkLabel(toolbar, text="Font:", width=30).pack(side="left", padx=(5, 2))
        self.cb_font = MouseWheelComboBox(
            toolbar,
            width=120,
            values=["Arial", "Courier New", "Times New Roman", "Verdana", "Segoe UI", "Helvetica"],
            command=lambda v: self.apply_from_combo("Font", v),
        )
        self.cb_font.pack(side="left", padx=2)
        self.cb_font.set("")
        placeholder_panel = ctk.CTkFrame(main)
        placeholder_panel.pack(fill="x", pady=(5, 5))
        placeholder_panel.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(placeholder_panel, text="Placeholders", font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, sticky="w", padx=(8, 6), pady=6
        )
        self.placeholder_category_var = ctk.StringVar(value="Images")
        self.placeholder_category_menu = ctk.CTkOptionMenu(
            placeholder_panel,
            variable=self.placeholder_category_var,
            values=list(self.PLACEHOLDER_CATEGORIES),
            command=lambda _choice: self._render_placeholder_buttons(),
            width=120,
        )
        self.placeholder_category_menu.grid(row=0, column=1, sticky="w", padx=(0, 8), pady=6)
        self.placeholder_buttons_frame = ctk.CTkFrame(placeholder_panel, fg_color="transparent")
        self.placeholder_buttons_frame.grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6)
        )
        self._render_placeholder_buttons()

        self.txt = ctk.CTkTextbox(main, wrap="word", font=("Consolas", 12))
        self.txt.pack(fill="both", expand=True, pady=(0, 15))
        btn = ctk.CTkFrame(main, fg_color="transparent")
        btn.pack(fill="x")
        ctk.CTkButton(btn, text="Preview in Browser", command=self.generate_preview).pack(
            side="left"
        )
        ctk.CTkButton(btn, text="Copy Preview Output", command=self.copy_preview_output).pack(
            side="left", padx=(8, 0)
        )
        ctk.CTkButton(
            btn,
            text="Restore Defaults",
            command=self.restore_defaults,
            fg_color="gray",
            hover_color="#666666",
        ).pack(side="left", padx=(8, 0))
        ctk.CTkButton(btn, text="Save As New...", command=self.save_as_new, fg_color="green").pack(
            side="right", padx=(5, 0)
        )
        ctk.CTkButton(btn, text="Save Current", command=self.save).pack(side="right")
        self.load_curr()

    def get_tags(self, mode, value=None):
        fmt = self.mgr.resolve_output_format(self.current_template_name, self._editor_content())
        if mode == "Bold":
            return (
                ("[b]", "[/b]")
                if fmt == "BBCode"
                else (("**", "**") if fmt == "Markdown" else ("<b>", "</b>"))
            )
        if mode == "Italic":
            return (
                ("[i]", "[/i]")
                if fmt == "BBCode"
                else (("*", "*") if fmt == "Markdown" else ("<i>", "</i>"))
            )
        if mode == "Underline":
            return ("[u]", "[/u]") if fmt == "BBCode" else ("<u>", "</u>")
        if mode == "Color":
            return (
                (f"[color={value}]", "[/color]")
                if fmt == "BBCode"
                else (f'<span style="color:{value}">', "</span>")
            )
        if mode == "Size":
            return (
                (f"[size={value}]", "[/size]")
                if fmt == "BBCode"
                else (f'<span style="font-size:{value}px">', "</span>")
            )
        if mode == "Font":
            return (
                (f"[font={value}]", "[/font]")
                if fmt == "BBCode"
                else (f'<span style="font-family:{value}">', "</span>")
            )
        return ("", "")

    def format_text(self, mode):
        try:
            start = self.txt.index("sel.first")
            end = self.txt.index("sel.last")
            s_tag, e_tag = self.get_tags(mode)
            selected = self.txt.get(start, end)
            self.txt.delete(start, end)
            self.txt.insert(start, f"{s_tag}{selected}{e_tag}")
        except tk.TclError:
            self.txt.insert("insert", "".join(self.get_tags(mode)))

    def format_complex(self, mode):
        val = None
        if mode == "Color":
            color = colorchooser.askcolor(title="Select Color")
            if color and color[1]:
                val = color[1]
        if val:
            self.apply_from_combo(mode, val)

    def apply_from_combo(self, mode, value):
        if not value:
            return
        try:
            start = self.txt.index("sel.first")
            end = self.txt.index("sel.last")
            s_tag, e_tag = self.get_tags(mode, value)
            selected = self.txt.get(start, end)
            self.txt.delete(start, end)
            self.txt.insert(start, f"{s_tag}{selected}{e_tag}")
        except tk.TclError:
            self.txt.insert("insert", "".join(self.get_tags(mode, value)))

    def ins(self, v):
        self.txt.insert("insert", v)
        self.txt.focus()

    @classmethod
    def supported_placeholder_values(cls) -> List[str]:
        return [
            value
            for placeholders in cls.PLACEHOLDER_CATEGORIES.values()
            for _label, value in placeholders
        ]

    def _render_placeholder_buttons(self):
        for widget in self.placeholder_buttons_frame.winfo_children():
            widget.destroy()

        category = self.placeholder_category_var.get()
        placeholders = self.PLACEHOLDER_CATEGORIES.get(category, [])
        if not placeholders:
            ctk.CTkLabel(
                self.placeholder_buttons_frame,
                text="No placeholders in this category.",
                text_color="gray",
            ).grid(row=0, column=0, sticky="w", padx=6, pady=4)
            return

        for index, (label, value) in enumerate(placeholders):
            row = index // 4
            column = index % 4
            ctk.CTkButton(
                self.placeholder_buttons_frame,
                text=label,
                width=118,
                height=24,
                command=lambda v=value: self.ins(v),
            ).grid(row=row, column=column, sticky="w", padx=3, pady=3)

    def _editor_content(self) -> str:
        return self.txt.get("0.0", "end").strip()

    def is_dirty(self) -> bool:
        return self._editor_content() != self.loaded_content

    def _handle_template_change(self, choice=None):
        self.load_curr(choice or self.fmt.get())

    def _confirm_discard_changes(self) -> bool:
        if not self.is_dirty():
            return True

        result = messagebox.askyesnocancel(
            "Unsaved Template",
            "Save changes to the current template before continuing?",
        )
        if result is None:
            return False
        if result:
            return self.save(show_success=False)
        return True

    def _refresh_template_lists(self, selected: str) -> None:
        keys = self.mgr.filter_template_names(
            self.template_search_var.get(),
            self.template_category_var.get(),
        )
        self.cb_saved.configure(values=keys)
        self.cb_fmt.configure(values=keys)
        self.cb_category.configure(values=self.mgr.get_category_names())
        self.template_empty_label.configure(text="No matching templates." if not keys else "")
        if selected:
            # Always show the template being edited, even when a filter hides it from
            # the dropdown list, so the selector never names a different template.
            self.cb_fmt.set(selected)
            self.cb_saved.set(selected)
            self.fmt.set(selected)
            self.saved_tmpl_var.set(selected)

    def _show_template_in_lists(self, name: str) -> None:
        """Relax the Category, then the Search filter, when they hide ``name``."""

        def visible() -> bool:
            return name in self.mgr.filter_template_names(
                self.template_search_var.get(),
                self.template_category_var.get(),
            )

        if visible():
            return
        self.template_category_var.set(self.mgr.CATEGORY_ALL)
        if not visible():
            self.template_search_var.set("")

    def _show_validation_errors(self, title: str, exc: Exception) -> None:
        if isinstance(exc, TemplateValidationError):
            messagebox.showerror(title, "Fix these template issues:\n\n" + "\n".join(exc.errors))
            return
        messagebox.showerror(title, str(exc))

    def _confirm_template_warnings(self, name: str, content: str) -> bool:
        warnings = self.mgr.template_warnings(name, content)
        if not warnings:
            return True
        return messagebox.askyesno(
            "Template Warning",
            "Review this template before saving:\n\n" + "\n".join(warnings) + "\n\nSave anyway?",
        )

    def _load_template_content(self, name: str) -> None:
        self.txt.delete("0.0", "end")
        content = self.mgr.get_template(name)
        self.txt.insert("0.0", content)
        self.current_template_name = name
        self.loaded_content = content.strip()
        self._show_template_in_lists(name)
        self._refresh_template_lists(name)

    def load_curr(self, name=None):
        target_name = name or self.fmt.get()
        if target_name == self.current_template_name and self.loaded_content:
            return
        if not self._confirm_discard_changes():
            self._refresh_template_lists(self.current_template_name)
            return
        self._load_template_content(target_name)

    def load_saved_template(self):
        sel = self.saved_tmpl_var.get()
        if not sel:
            return
        self.load_curr(sel)

    def save(self, show_success: bool = True) -> bool:
        # The template whose text is in the editor. Not self.fmt: the Edit Format
        # combobox writes its variable before its command runs, so while switching
        # templates fmt already names the next template.
        name = self.current_template_name
        content = self._editor_content()
        if not self._confirm_template_warnings(name, content):
            return False
        try:
            self.mgr.set_template(name, content)
        except (TemplateValidationError, OSError) as exc:
            self._show_validation_errors("Template Not Saved", exc)
            return False

        self.current_template_name = name
        self.loaded_content = content
        self._refresh_template_lists(name)
        if show_success:
            messagebox.showinfo("Saved", f"Template '{name}' updated.")
        if self.update_callback:
            self.update_callback(name)
        return True

    def save_as_new(self):
        dialog = ctk.CTkInputDialog(text="Enter name:", title="Save As New")
        new_name = dialog.get_input()
        if not new_name:
            return
        clean_name = new_name.strip()
        if clean_name in self.mgr.templates and not messagebox.askyesno(
            "Replace Template",
            f"Replace existing template '{clean_name}'?",
        ):
            return
        content = self._editor_content()
        if not self._confirm_template_warnings(clean_name, content):
            return
        try:
            self.mgr.set_template(clean_name, content)
        except (TemplateValidationError, OSError) as exc:
            self._show_validation_errors("Template Not Saved", exc)
            return
        self._load_template_content(clean_name)
        messagebox.showinfo("Success", f"Created: {clean_name}")
        if self.update_callback:
            self.update_callback(clean_name)

    def duplicate_current(self):
        source_name = self.current_template_name
        dialog = ctk.CTkInputDialog(
            text=f"Duplicate '{source_name}' as:", title="Duplicate Template"
        )
        new_name = dialog.get_input()
        if not new_name:
            return
        clean_name = new_name.strip()
        if clean_name in self.mgr.templates and not messagebox.askyesno(
            "Replace Template",
            f"Replace existing template '{clean_name}'?",
        ):
            return
        content = self._editor_content()
        if not self._confirm_template_warnings(clean_name, content):
            return
        try:
            self.mgr.set_template(clean_name, content)
        except (TemplateValidationError, OSError) as exc:
            self._show_validation_errors("Duplicate Failed", exc)
            return
        self._load_template_content(clean_name)
        messagebox.showinfo("Template Duplicated", f"Created: {clean_name}")
        if self.update_callback:
            self.update_callback(clean_name)

    def rename_current(self):
        old_name = self.current_template_name
        if self.mgr.is_builtin_template(old_name):
            messagebox.showinfo(
                "Built-in Template",
                f"'{old_name}' is a built-in template and can't be renamed.\n\n"
                "Use Duplicate to copy it under a new name.",
            )
            return
        dialog = ctk.CTkInputDialog(text=f"Rename '{old_name}' to:", title="Rename Template")
        new_name = dialog.get_input()
        if not new_name:
            return
        clean_name = new_name.strip()
        if (
            clean_name != old_name
            and clean_name in self.mgr.templates
            and not messagebox.askyesno(
                "Replace Template",
                f"Replace existing template '{clean_name}'?",
            )
        ):
            return
        content = self._editor_content()
        if not self._confirm_template_warnings(clean_name, content):
            return
        try:
            self.mgr.rename_template(old_name, clean_name, content)
        except (TemplateValidationError, OSError, KeyError) as exc:
            self._show_validation_errors("Rename Failed", exc)
            return
        self._load_template_content(clean_name)
        messagebox.showinfo("Template Renamed", f"Renamed to: {clean_name}")
        if self.update_callback:
            if clean_name != old_name:
                # Batches using the old name follow the rename.
                self.update_callback(clean_name, renamed_from=old_name)
            else:
                self.update_callback(clean_name)

    def _reset_builtin_template(self, name: str) -> None:
        original = self.mgr.defaults[name]
        if self.mgr.get_template(name) == original and not self.is_dirty():
            messagebox.showinfo(
                "Built-in Template",
                f"'{name}' is a built-in template and can't be deleted.\n\n"
                "Use Duplicate to make a copy you can rename or delete.",
            )
            return
        if not messagebox.askyesno(
            "Built-in Template",
            f"'{name}' is a built-in template and can't be deleted.\n\n"
            "Reset it to its original text instead? Your changes to it will be lost.",
        ):
            return
        try:
            self.mgr.set_template(name, original)
        except (TemplateValidationError, OSError) as exc:
            self._show_validation_errors("Reset Failed", exc)
            return
        self._load_template_content(name)
        messagebox.showinfo("Template Reset", f"Reset '{name}' to its original text.")
        if self.update_callback:
            self.update_callback(name)

    def delete_current(self):
        name = self.current_template_name
        if self.mgr.is_builtin_template(name):
            self._reset_builtin_template(name)
            return
        if not messagebox.askyesno("Delete Template", f"Delete template '{name}'?"):
            return
        try:
            self.mgr.delete_template(name)
        except (TemplateValidationError, OSError) as exc:
            self._show_validation_errors("Delete Failed", exc)
            return
        keys = self.mgr.get_all_keys()
        next_name = keys[0] if keys else "BBCode"
        if not keys:
            self.mgr.restore_defaults()
            keys = self.mgr.get_all_keys()
            next_name = keys[0]
        self._load_template_content(next_name)
        messagebox.showinfo("Template Deleted", f"Deleted: {name}")
        if self.update_callback:
            self.update_callback(next_name)

    def import_templates(self):
        filepath = filedialog.askopenfilename(
            title="Import Templates",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not filepath:
            return

        overwrite = True
        try:
            duplicates = self.mgr.import_name_conflicts(filepath)
        except Exception:
            # import_templates_file() below reports why the file cannot be imported.
            duplicates = []

        if duplicates:
            overwrite = messagebox.askyesno(
                "Import Templates",
                f"{len(duplicates)} template name(s) already exist. Replace matching templates?",
            )

        try:
            imported, skipped, errors = self.mgr.import_templates_file(
                filepath, overwrite=overwrite
            )
        except (OSError, ValueError) as exc:  # bad JSON or text encoding, or wrong shape
            self._show_validation_errors("Import Failed", exc)
            return

        self._refresh_template_lists(self.current_template_name)
        if imported and self.current_template_name not in self.mgr.templates:
            self._load_template_content(self.mgr.get_all_keys()[0])
        message = f"Imported {imported} template(s). Skipped {skipped} template(s)."
        if errors:
            message += "\n\n" + "\n".join(errors[:8])
            if len(errors) > 8:
                message += f"\n...and {len(errors) - 8} more issue(s)."
        messagebox.showinfo("Import Complete", message)
        if imported and self.update_callback:
            self.update_callback(self.current_template_name)

    def export_templates(self):
        filepath = filedialog.asksaveasfilename(
            title="Export Templates",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        if not filepath:
            return
        try:
            exported = self.mgr.export_templates_file(filepath)
        except OSError as exc:
            messagebox.showerror("Export Failed", f"Could not export templates:\n{exc}")
            return
        messagebox.showinfo("Export Complete", f"Exported {exported} template(s).")

    def restore_defaults(self):
        if not messagebox.askyesno(
            "Restore Defaults",
            "Restore the built-in templates and remove saved custom templates?",
        ):
            return

        self.mgr.restore_defaults()
        self.current_template_name = "BBCode"
        self.loaded_content = ""
        self._load_template_content("BBCode")
        messagebox.showinfo("Templates Restored", "Default templates have been restored.")
        if self.update_callback:
            self.update_callback("BBCode")

    def close(self):
        if self._confirm_discard_changes():
            self.destroy()

    def generate_preview(self):
        preview = self._build_preview_output()
        if not preview:
            return
        raw, curr_fmt, size = preview
        self.last_preview_output = raw

        final_html = self.build_preview_html(raw, curr_fmt, str(size))
        try:
            with tempfile.NamedTemporaryFile(
                "w", delete=False, suffix=".html", encoding="utf-8"
            ) as f:
                f.write(final_html)
                path = f.name
            webbrowser.open("file://" + path)
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def copy_preview_output(self):
        preview = self._build_preview_output()
        if not preview:
            return
        raw, _curr_fmt, _size = preview
        self.last_preview_output = raw
        try:
            pyperclip.copy(raw)
            messagebox.showinfo("Preview Copied", "Raw preview output copied to clipboard.")
        except (OSError, pyperclip.PyperclipException) as exc:
            messagebox.showerror("Copy Failed", f"Could not copy preview output:\n{exc}")

    def _build_preview_output(self) -> Optional[Tuple[str, str, str]]:
        if not self.data_callback:
            messagebox.showwarning(
                "Preview Unavailable",
                "Preview needs files from the upload queue. Add one or more images, then try again.",
            )
            return None

        content = self._editor_content()
        errors = self.mgr.validate_template(content)
        if errors:
            messagebox.showerror(
                "Preview", "Fix these template issues before previewing:\n\n" + "\n".join(errors)
            )
            return None

        try:
            preview_data = self.data_callback()
        except Exception as exc:
            messagebox.showerror("Preview Unavailable", f"Could not prepare preview data:\n{exc}")
            return None

        cover_count = 0
        if preview_data:
            if len(preview_data) >= 4:
                files, title, size, cover_count = preview_data[:4]
            else:
                files, title, size = preview_data[:3]
        else:
            files, title, size = None, None, None

        if not files:
            messagebox.showwarning(
                "Preview Unavailable",
                "Add one or more image files to the upload queue before previewing a template.",
            )
            return None
        if not size or not str(size).isdigit():
            size = "200"

        mock = []
        for file_path in files:
            path_url = f"file:///{urllib.parse.quote(file_path.replace(os.sep, '/'))}"
            mock.append((path_url, path_url, path_url))

        curr_fmt = self.current_template_name
        output_fmt = self.mgr.resolve_output_format(curr_fmt, content)
        existed = curr_fmt in self.mgr.templates
        orig = self.mgr.templates.get(curr_fmt)
        self.mgr.templates[curr_fmt] = content
        ctx = {
            "batch_name": title,
            "gallery_link": "http://localhost/preview",
            "gallery_name": title,
            "gallery_id": "PREV_123",
            "cover_url": mock[0][1] if mock else "",
            "cover_count": self.mgr._safe_nonnegative_int(cover_count, 0),
            "folder_size": file_handler.format_file_collection_size(files),
            "image_count": len(mock),
            "thumb_size": str(size),
            "service": "preview",
            "thread_name": "Preview Thread",
            "thread_id": "PREV_THREAD",
            "upload_date": datetime.now().strftime("%Y-%m-%d"),
        }
        try:
            raw = self.mgr.apply(curr_fmt, ctx, mock)
        finally:
            if existed:
                self.mgr.templates[curr_fmt] = orig
            else:
                self.mgr.templates.pop(curr_fmt, None)
        return raw, output_fmt, str(size)

    @staticmethod
    def build_preview_html(raw: str, curr_fmt: str, size: str) -> str:
        rendered = raw if curr_fmt == "HTML" else html.escape(raw).replace("\n", "<br>")
        if curr_fmt != "HTML":
            rendered = re.sub(r"\[url=(.*?)\]", r'<a href="\1">', rendered)
            rendered = rendered.replace("[/url]", "</a>")
            rendered = re.sub(
                r"\[img\](.*?)\[/img\]", f'<img src="\\1" style="max-width:{size}px">', rendered
            )

        raw_output = html.escape(raw)
        return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Template Preview</title>
<style>
body {{ padding: 20px; font-family: Segoe UI, Arial, sans-serif; color: #202124; }}
h1 {{ font-size: 20px; margin: 0 0 18px; }}
h2 {{ font-size: 15px; margin: 22px 0 8px; }}
.preview {{ border: 1px solid #d0d7de; border-radius: 6px; padding: 14px; }}
pre {{ white-space: pre-wrap; word-break: break-word; border: 1px solid #d0d7de; border-radius: 6px; padding: 14px; background: #f6f8fa; }}
</style>
</head>
<body>
<h1>Template Preview</h1>
<h2>Rendered Preview</h2>
<div class="preview">{rendered}</div>
<h2>Raw Generated Output</h2>
<pre>{raw_output}</pre>
</body>
</html>"""
