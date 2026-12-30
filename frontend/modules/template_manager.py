# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Template management and rendering utilities."""

import json
import os
import re
import shutil
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from loguru import logger

from .config import has_turbo_link

# The shared lock and unique-temp-file writer for JSON files in the user data
# directory, so template saves follow the same rules as the other stores there.
from .viper_storage import _STORAGE_LOCK, _atomic_write_json

_USER_DATA_DIR = os.path.join(os.path.expanduser("~"), ".conniesuploader")
DEFAULT_TEMPLATE_FILE = os.path.join(_USER_DATA_DIR, "templates.json")
LEGACY_TEMPLATE_FILE = os.path.abspath("user_templates.json")
TEMPLATE_EXPORT_VERSION = 1


class TemplateValidationError(ValueError):
    """Raised when a template is unsafe or incomplete."""

    def __init__(self, errors: List[str]) -> None:
        self.errors = errors
        super().__init__("\n".join(errors))


class TemplateManager:
    # Tag arguments end at the first "]", except inside a value quoted right after
    # "=" (separator="[hr]", gallery_name="[HD] Set"); a quoted value stays on one line.
    # The alternatives never overlap, so a tag that never closes fails in linear time.
    _QUOTED_VALUE = r"\s*(?:\"[^\"\n]*\"|'[^'\n]*')"
    _TAG_ARGUMENTS = r"(?:\s+(?:=" + _QUOTED_VALUE + r"|=(?!" + _QUOTED_VALUE + r")|[^\]=])*)?"
    TEMPLATE_TAG_PATTERN = re.compile(
        r"\[(?P<tag>else|/if|/for|if"
        + _TAG_ARGUMENTS
        + r"|for\s+(?:image|cover)"
        + _TAG_ARGUMENTS
        + r")\]",
        re.IGNORECASE,
    )
    CONDITIONAL_START_PATTERN = re.compile(
        r"^if(?:\s+(.+))?$",
        re.IGNORECASE,
    )
    CONDITIONAL_EXPRESSION_PATTERN = re.compile(r"^#?([A-Za-z_][A-Za-z0-9_]*)#?(?:\s*=\s*(.+))?$")
    LOOP_START_PATTERN = re.compile(r"^for\s+(image|cover)(?:\s+(.+))?$", re.IGNORECASE)
    LOOP_SEPARATOR_PATTERN = re.compile(
        r"(?:separator|sep)\s*=\s*(\"[^\"]*\"|'[^']*'|\S+)",
        re.IGNORECASE,
    )
    HASH_PLACEHOLDER_PATTERN = re.compile(r"#([A-Za-z_][A-Za-z0-9_]*)#")
    NUMERIC_ZERO_PATTERN = re.compile(r"[+-]?(?:0+(?:\.0*)?|\.0+)")
    # Never substituted by the renderer; kept only to point people at the # placeholders.
    UNSUPPORTED_BRACE_PLACEHOLDERS = {
        "{viewer}": "#image_url#",
        "{thumb}": "#thumb_url#",
        "{direct}": "#direct_url#",
    }
    HTML_TAG_PATTERN = re.compile(
        r"<\s*/?\s*(?:a|b|body|br|center|div|em|font|h[1-6]|html|i|img|p|span|strong|table|td|tr|u)\b[^>]*>",
        re.IGNORECASE,
    )
    # A tag name followed directly by "]" or "=": [b], [/url], [size=2]. A Markdown
    # link such as [I love this](...) is not a BBCode tag.
    BBCODE_TAG_PATTERN = re.compile(
        r"\[/?(?:b|i|u|s|url|img|center|left|right|size|color|font|quote|code|list"
        r"|spoiler|hr|indent|align|table|tr|td|sup|sub|email)(?:=[^\]\n]*)?\]",
        re.IGNORECASE,
    )
    MARKDOWN_SYNTAX_PATTERN = re.compile(
        r"!?\[[^\[\]\n]*\]\([^()\s]+\)"  # [text](url) and ![alt](url)
        r"|^[ \t]{0,3}#{1,6}[ \t]+\S"  # "# Heading" (not "#batch_name#")
        r"|\*\*[^*\n]+\*\*",  # **bold**
        re.MULTILINE,
    )
    ALLOWED_PLACEHOLDERS = {
        "all_images",
        "all_full_images",
        "batch_name",
        "cover_count",
        "cover_image",
        "cover_images",
        "cover_url",
        "direct_url",
        "folder_size",
        "gallery_id",
        "gallery_link",
        "gallery_name",
        "image_count",
        "image_url",
        "service",
        "thread_id",
        "thread_name",
        "thumb_size",
        "thumb_url",
        "upload_date",
    }
    IMAGE_OUTPUT_MARKERS = (
        "#all_images#",
        "#all_full_images#",
        "#cover_image#",
        "#cover_images#",
        "#cover_url#",
        "#image_url#",
        "#thumb_url#",
        "#direct_url#",
    )
    # Keys of the export_templates_file() format; a file with any of them is an export.
    EXPORT_METADATA_KEYS = ("version", "exported_at", "templates")
    CATEGORY_ALL = "All"
    CUSTOM_CATEGORY = "Custom"
    BUILTIN_TEMPLATE_CATEGORY_ORDER = [
        "BBCode",
        "Markdown",
        "HTML",
        "Forum",
        "ViperGirls",
        CUSTOM_CATEGORY,
    ]
    BUILTIN_TEMPLATE_CATEGORIES = {
        "BBCode": "BBCode",
        "Basic List": "BBCode",
        "Cover + Gallery ID": "BBCode",
        "Markdown": "Markdown",
        "Reddit Markdown": "Markdown",
        "HTML": "HTML",
        "HTML Page Wrapper": "HTML",
        "Vipr Forum (Center)": "Forum",
        "Vipr Forum (Simple)": "Forum",
        "ViperGirls Gallery Post": "ViperGirls",
        "ViperGirls Compact Grid": "ViperGirls",
        "ViperGirls Full Image Post": "ViperGirls",
    }
    OUTPUT_FORMAT_BY_CATEGORY = {
        "BBCode": "BBCode",
        "Forum": "BBCode",
        "ViperGirls": "BBCode",
        "Markdown": "Markdown",
        "HTML": "HTML",
    }

    def __init__(self, filepath: Optional[str] = None) -> None:
        self.defaults = {
            "BBCode": "[center]\n[if gallery_link][url=#gallery_link#]Click here for Gallery[/url]\n\n[/if]#all_images#\n[/center]",
            "Markdown": "[if gallery_link][Click here for Gallery](#gallery_link#)\n\n[/if]#all_images#",
            "HTML": '[if gallery_link]<center><a href="#gallery_link#">Click here for Gallery</a></center><br><br>[/if]#all_images#',
            "Basic List": "#all_images#",
            "Vipr Forum (Center)": "[center][url=#gallery_link#][b]📂 Open Full Gallery[/b][/url][/center]\n\n#all_images#",
            "Vipr Forum (Simple)": "[b]Gallery:[/b] [url=#gallery_link#]#gallery_name#[/url]\n\n#all_images#",
            "Reddit Markdown": "[📂 View Gallery](#gallery_link#)\n\n#all_images#",
            "HTML Page Wrapper": "<html>\n<body>\n<h3><a href='#gallery_link#'>View Gallery</a></h3>\n<hr>\n#all_images#\n</body>\n</html>",
            "Cover + Gallery ID": "[center]#cover_image#\n\n[b]Gallery ID:[/b] #gallery_id#\n[url=#gallery_link#]Click to View Gallery[/url][/center]\n\n#all_images#",
            "ViperGirls Gallery Post": "[center][b]#batch_name#[/b]\n[if gallery_link][url=#gallery_link#]Open Gallery[/url]\n[/if][if thread_name][size=1]Target: #thread_name# (thread #thread_id#)[/size]\n[/if]\n#cover_images#\n\n#all_images#[/center]",
            "ViperGirls Compact Grid": "[center][for image separator=space][url=#image_url#][img]#thumb_url#[/img][/url][/for][/center]",
            "ViperGirls Full Image Post": "[center][b]#batch_name#[/b]\n\n[for image separator=blankline][img]#direct_url#[/img][/for]\n\n[if gallery_link][url=#gallery_link#]Gallery[/url][/if][/center]",
        }

        self.image_formats = {
            "BBCode": "[url=#image_url#][img]#thumb_url#[/img][/url]",
            "Markdown": "[![Image](#thumb_url#)](#image_url#)",
            "HTML": '<a href="#image_url#"><img src="#thumb_url#"></a>',
        }
        self.full_image_formats = {
            "BBCode": "[img]#image_url#[/img]",
            "Markdown": "![]( #image_url# )",
            "HTML": '<img src="#image_url#">',
        }

        self.templates = self.defaults.copy()
        self.uses_default_path = filepath is None
        self.filepath = filepath or DEFAULT_TEMPLATE_FILE
        if self.uses_default_path:
            self._migrate_legacy_templates()
        self.recovery_issue: Optional[Dict[str, Any]] = None
        self._saved_state: Dict[str, str] = {}
        # Keep recovery and normalization together. Never write the in-memory
        # defaults over a file we could neither read nor back up.
        with _STORAGE_LOCK:
            self._load()
            if not self.recovery_issue or self.recovery_issue["backup_path"]:
                self.save(validate=False, replace=True)

    def _migrate_legacy_templates(self) -> None:
        if os.path.exists(self.filepath) or not os.path.exists(LEGACY_TEMPLATE_FILE):
            return

        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.filepath)), exist_ok=True)
            shutil.copy2(LEGACY_TEMPLATE_FILE, self.filepath)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = f"{LEGACY_TEMPLATE_FILE}.migrated-{stamp}.bak"
            os.replace(LEGACY_TEMPLATE_FILE, backup_path)
            logger.info(
                f"Migrated templates to {self.filepath}; legacy file preserved at {backup_path}"
            )
        except OSError as exc:
            logger.error(f"Could not migrate legacy templates: {exc}")

    @staticmethod
    def _read_json_file(filepath: str) -> Any:
        # utf-8-sig also reads files that an editor such as Notepad saved with a BOM.
        with open(filepath, "r", encoding="utf-8-sig") as f:
            return json.load(f)

    @staticmethod
    def _split_text_entries(saved: Dict[Any, Any]) -> Tuple[Dict[str, str], List[str]]:
        """Return the entries whose content is text, and the names of the others."""
        kept = {
            name: content
            for name, content in saved.items()
            if isinstance(name, str) and isinstance(content, str)
        }
        dropped = [str(name) for name in saved if name not in kept]
        return kept, dropped

    def load(self) -> None:
        with _STORAGE_LOCK:
            self._load()

    def _load(self) -> None:
        # What the file held when this window last read or wrote it; save() applies
        # only the differences from it, so other windows' saves are kept.
        self.recovery_issue = None
        self._saved_state = self.defaults.copy()
        try:
            saved = self._read_json_file(self.filepath)
            if not isinstance(saved, dict):
                raise ValueError("Template file must contain a JSON object.")
        except FileNotFoundError:
            return
        except OSError as e:
            # A transient read error is not evidence of corrupt data.
            self._report_recovery(str(e), "Saved templates could not be read.", None)
            return
        except ValueError as e:
            self._report_recovery(
                str(e),
                "Saved templates could not be loaded. Using defaults.",
                self._backup_unreadable_file(),
            )
            logger.error(f"Error loading templates: {e}")
            return

        kept, dropped = self._split_text_entries(saved)
        self.templates.update(kept)
        self._saved_state.update(kept)
        if dropped:
            self._report_recovery(
                self._dropped_entries_message(dropped),
                "Skipped unreadable entries and kept the other templates.",
                self._backup_unreadable_file(),
            )
            logger.warning(f"Skipped template entries that are not text: {', '.join(dropped)}")

    def _report_recovery(self, error: str, message: str, backup_path: Optional[str]) -> None:
        if backup_path:
            message += " A backup of the original file was saved."
        else:
            message += " No backup was made. The original file was left unchanged."
        self.recovery_issue = {
            "filepath": os.path.abspath(self.filepath),
            "backup_path": backup_path,
            "error": error,
            "message": message,
        }

    def _dropped_entries_message(self, dropped: List[str]) -> str:
        message = (
            f"Skipped {len(dropped)} saved template(s) whose content is not text: "
            f"{', '.join(dropped)}. The other templates were kept."
        )
        if any(name in self.defaults for name in dropped):
            message += " Built-in templates among them use their default text."
        return message

    def save(self, validate: bool = True, *, replace: bool = False) -> None:
        """Write the templates to disk.

        By default only this window's changes since it last read or wrote the file
        (added, edited, deleted names) are applied to the file's current contents,
        so templates saved meanwhile by another window are kept. ``replace=True``
        writes exactly ``self.templates``.
        """
        if validate:
            self.validate_all_templates(raise_on_error=True)

        try:
            with _STORAGE_LOCK:
                merged = dict(self.templates) if replace else self._merge_with_file()
                _atomic_write_json(self.filepath, merged)
        except OSError as e:
            logger.error(f"Error saving templates: {e}")
            raise
        self._saved_state = dict(merged)
        self.templates = {**self.defaults, **merged}

    def _merge_with_file(self) -> Dict[str, str]:
        on_disk = self._read_saved_templates()
        if on_disk is None:
            return dict(self.templates)
        merged = dict(on_disk)
        names = list(self._saved_state) + [
            name for name in self.templates if name not in self._saved_state
        ]
        for name in names:
            ours = self.templates.get(name)
            if ours == self._saved_state.get(name):
                continue
            if ours is None:
                merged.pop(name, None)
            else:
                merged[name] = ours
        return merged

    def _read_saved_templates(self) -> Optional[Dict[str, str]]:
        """Only a missing file can be safely created from scratch during a save."""
        try:
            saved = self._read_json_file(self.filepath)
            if not isinstance(saved, dict) or self._split_text_entries(saved)[1]:
                raise ValueError("The file contains invalid template entries.")
        except FileNotFoundError:
            return None
        except ValueError as exc:
            raise OSError(
                "Cannot safely overwrite the damaged templates file. "
                "Repair the file or reopen the app to retry recovery."
            ) from exc
        return saved

    def _backup_unreadable_file(self) -> Optional[str]:
        try:
            folder = os.path.dirname(os.path.abspath(self.filepath))
            base_name = os.path.basename(self.filepath)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            backup_path = os.path.join(folder, f"{base_name}.broken-{stamp}.bak")
            shutil.copy2(self.filepath, backup_path)
            return backup_path
        except Exception as e:
            logger.error(f"Could not preserve broken template file: {e}")
            return None

    def get_recovery_issue(self) -> Optional[Dict[str, Any]]:
        if not self.recovery_issue:
            return None
        return dict(self.recovery_issue)

    def _save_changes(self, updated: Dict[str, str], *, replace: bool = False) -> None:
        """Keep the active templates intact if an editor operation fails to persist."""
        previous = self.templates
        self.templates = updated
        try:
            self.save(validate=replace, replace=replace)
        except (OSError, ValueError):
            self.templates = previous
            raise

    def restore_defaults(self) -> None:
        self._save_changes(self.defaults.copy(), replace=True)
        self.recovery_issue = None

    def get_template(self, fmt: str) -> str:
        return self.templates.get(fmt, self.defaults.get(fmt, ""))

    def set_template(self, fmt: str, content: str, validate: bool = True) -> None:
        clean_name = str(fmt or "").strip()
        if not clean_name:
            raise TemplateValidationError(["Template name is required."])
        if validate:
            self.validate_template(content, raise_on_error=True, template_name=clean_name)
        self._save_changes({**self.templates, clean_name: content})

    def add_template(self, name: str, content: str) -> None:
        self.set_template(name, content)

    def is_builtin_template(self, name: str) -> bool:
        """Built-in templates always exist: every load restores them, so they can be
        edited but not deleted or renamed away."""
        return name in self.defaults

    def delete_template(self, name: str) -> None:
        if self.is_builtin_template(name):
            raise TemplateValidationError(
                [
                    f"'{name}' is a built-in template and can't be deleted. "
                    "Use Duplicate to make a copy you can rename or delete."
                ]
            )
        if name in self.templates:
            updated = dict(self.templates)
            del updated[name]
            self._save_changes(updated)

    def duplicate_template(self, source_name: str, new_name: str) -> None:
        if source_name not in self.templates:
            raise KeyError(source_name)
        self.set_template(new_name, self.templates[source_name])

    def rename_template(self, old_name: str, new_name: str, content: Optional[str] = None) -> None:
        if old_name not in self.templates:
            raise KeyError(old_name)
        clean_name = str(new_name or "").strip()
        if not clean_name:
            raise TemplateValidationError(["Template name is required."])
        if clean_name != old_name and self.is_builtin_template(old_name):
            raise TemplateValidationError(
                [
                    f"'{old_name}' is a built-in template and can't be renamed. "
                    "Use Duplicate to copy it under a new name."
                ]
            )
        template_content = self.templates[old_name] if content is None else content
        self.validate_template(template_content, raise_on_error=True, template_name=clean_name)
        updated = dict(self.templates)
        if clean_name != old_name:
            updated.pop(old_name, None)
        updated[clean_name] = template_content
        self._save_changes(updated)

    def get_all_templates(self) -> Dict[str, str]:
        return dict(self.templates)

    def get_template_category(self, name: str) -> str:
        return self.BUILTIN_TEMPLATE_CATEGORIES.get(name, self.CUSTOM_CATEGORY)

    def resolve_output_format(self, name: str, content: Optional[str] = None) -> str:
        """Return "BBCode", "Markdown" or "HTML" for the template ``name``.

        Built-in templates use their category's format. A custom template's format
        comes from ``content`` (default: its saved text), so a duplicate of a
        built-in keeps that built-in's format; see ``detect_output_format``.
        """
        category = self.BUILTIN_TEMPLATE_CATEGORIES.get(name)
        if category is not None:
            return self.OUTPUT_FORMAT_BY_CATEGORY.get(category, "BBCode")
        text = self.templates.get(name, "") if content is None else content
        return self.detect_output_format(name, text)

    def detect_output_format(self, name: str, content: str) -> str:
        """Guess a custom template's format from its text, then from its name.

        HTML tags mean HTML, BBCode tags mean BBCode, Markdown links, images,
        headings or bold text mean Markdown. Text with none of those follows a
        name containing "Markdown" or "HTML", and is BBCode otherwise.
        """
        text = str(content or "")
        if self.HTML_TAG_PATTERN.search(text):
            return "HTML"
        if self.BBCODE_TAG_PATTERN.search(text):
            return "BBCode"
        if self.MARKDOWN_SYNTAX_PATTERN.search(text):
            return "Markdown"
        lowered_name = str(name or "").lower()
        if "markdown" in lowered_name:
            return "Markdown"
        if "html" in lowered_name:
            return "HTML"
        return "BBCode"

    def template_warnings(self, name: str, content: str) -> List[str]:
        warnings: List[str] = []
        if has_turbo_link(content) or re.search(
            r"""\[if\s+#?service#?\s*=\s*["']?turboimagehost\b""", content or "", re.I
        ):
            warnings.append(
                "TurboImageHost has retired. Review old links and host conditions in a copy of this template."
            )
        category = self.get_template_category(name)
        if self.resolve_output_format(name) == "BBCode" and category in {
            "BBCode",
            "Forum",
            "ViperGirls",
        }:
            if self.HTML_TAG_PATTERN.search(str(content or "")):
                warnings.append(
                    "This template is treated as BBCode, but it contains HTML tags. "
                    "ViperGirls/forum posts should use BBCode tags such as [b], [url], and [img]."
                )
        return warnings

    def get_category_names(self, include_all: bool = True) -> List[str]:
        present = {self.get_template_category(name) for name in self.templates}
        ordered = [
            category for category in self.BUILTIN_TEMPLATE_CATEGORY_ORDER if category in present
        ]
        remaining = sorted(present.difference(ordered))
        categories = ordered + remaining
        return ([self.CATEGORY_ALL] + categories) if include_all else categories

    def get_all_keys(self, category: Optional[str] = None) -> List[str]:
        keys = list(self.templates.keys())
        standards = ["BBCode", "Markdown", "HTML"]
        builtins = [name for name in self.defaults if name in keys and name not in standards]
        custom = sorted(
            [name for name in keys if name not in standards and name not in self.defaults]
        )
        ordered = [s for s in standards if s in keys] + builtins + custom
        if category and category != self.CATEGORY_ALL:
            ordered = [name for name in ordered if self.get_template_category(name) == category]
        return ordered

    def filter_template_names(
        self,
        query: str,
        category: Optional[str] = None,
    ) -> List[str]:
        needle = str(query or "").strip().lower()
        keys = self.get_all_keys(category)
        if not needle:
            return keys
        return [
            name
            for name in keys
            if needle in name.lower()
            or needle in str(self.templates.get(name, "")).lower()
            or needle in self.get_template_category(name).lower()
        ]

    def export_templates_file(self, filepath: str, names: Optional[List[str]] = None) -> int:
        selected_names = names if names is not None else self.get_all_keys()
        templates = {
            name: self.templates[name] for name in selected_names if name in self.templates
        }
        export_data = {
            "version": TEMPLATE_EXPORT_VERSION,
            "exported_at": datetime.now().replace(microsecond=0).isoformat(),
            "templates": templates,
        }
        folder = os.path.dirname(os.path.abspath(filepath))
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(export_data, f, indent=4)
            f.write("\n")
        return len(templates)

    def _read_import_templates(self, filepath: str) -> Dict[str, Any]:
        """Return the name -> content entries of an export file or a plain template map."""
        raw_data = self._read_json_file(filepath)
        if not isinstance(raw_data, dict):
            raise TemplateValidationError(["Import file must contain a template object."])
        if any(key in raw_data for key in self.EXPORT_METADATA_KEYS):
            raw_templates = raw_data.get("templates")
            if not isinstance(raw_templates, dict):
                raise TemplateValidationError(
                    [
                        'This file is not a template export: its "templates" entry must map '
                        "template names to template text."
                    ]
                )
            return raw_templates
        return raw_data

    def import_name_conflicts(self, filepath: str) -> List[str]:
        """Names in the import file that already exist, as the import would see them."""
        names = dict.fromkeys(
            str(raw_name or "").strip() for raw_name in self._read_import_templates(filepath)
        )
        return [name for name in names if name in self.templates]

    def import_templates_file(
        self,
        filepath: str,
        overwrite: bool = True,
    ) -> Tuple[int, int, List[str]]:
        raw_templates = self._read_import_templates(filepath)

        imported = 0
        skipped = 0
        errors = []
        updated = dict(self.templates)
        seen_names = set()
        for raw_name, raw_content in raw_templates.items():
            name = str(raw_name or "").strip()
            if not name:
                skipped += 1
                errors.append("Skipped a template with no name.")
                continue
            if name in seen_names:
                skipped += 1
                errors.append(
                    f'{name}: skipped "{raw_name}" because the file already has a template '
                    "with this name (spaces around names are ignored)."
                )
                continue
            seen_names.add(name)
            if not isinstance(raw_content, str):
                skipped += 1
                errors.append(f"{name}: skipped because its content is not text.")
                continue
            content = raw_content
            if name in updated and not overwrite:
                skipped += 1
                continue

            template_errors = self.validate_template(content, template_name=name)
            if template_errors:
                skipped += 1
                errors.extend(f"{name}: {error}" for error in template_errors)
                continue

            updated[name] = content
            imported += 1

        self._save_changes(updated)
        return imported, skipped, errors

    def validate_all_templates(self, raise_on_error: bool = False) -> Dict[str, List[str]]:
        errors = {
            name: template_errors
            for name, content in self.templates.items()
            for template_errors in [self.validate_template(content, template_name=name)]
            if template_errors
        }
        if errors and raise_on_error:
            flat_errors = [
                f"{name}: {error}"
                for name, template_errors in errors.items()
                for error in template_errors
            ]
            raise TemplateValidationError(flat_errors)
        return errors

    def validate_template(
        self,
        content: str,
        raise_on_error: bool = False,
        template_name: Optional[str] = None,
    ) -> List[str]:
        template = str(content or "")
        errors = []

        if not template.strip():
            errors.append("Template cannot be empty.")

        unknown_names = {
            name
            for name in self.HASH_PLACEHOLDER_PATTERN.findall(template)
            if name not in self.ALLOWED_PLACEHOLDERS
        }
        structure_errors, conditional_names = self._validate_template_structure(template)
        unknown = sorted(
            unknown_names.union(
                name for name in conditional_names if name not in self.ALLOWED_PLACEHOLDERS
            )
        )
        if unknown:
            errors.append("Unknown placeholder(s): " + ", ".join(f"#{name}#" for name in unknown))
        brace_placeholders = [
            brace for brace in self.UNSUPPORTED_BRACE_PLACEHOLDERS if brace in template
        ]
        if brace_placeholders:
            errors.append(
                "Unsupported placeholder(s): "
                + ", ".join(brace_placeholders)
                + ". Use "
                + ", ".join(
                    f"{self.UNSUPPORTED_BRACE_PLACEHOLDERS[brace]} instead of {brace}"
                    for brace in brace_placeholders
                )
                + "; inside [for image]...[/for] they refer to each image in turn."
            )
        errors.extend(structure_errors)

        if not any(marker in template for marker in self.IMAGE_OUTPUT_MARKERS):
            errors.append(
                "Template needs an image output placeholder such as #all_images#, "
                "#all_full_images#, #cover_images#, #cover_image#, or #cover_url#."
            )

        if errors and raise_on_error:
            raise TemplateValidationError(errors)
        return errors

    def _validate_template_structure(self, template: str) -> Tuple[List[str], List[str]]:
        errors: List[str] = []
        conditional_names: List[str] = []
        stack: List[Dict[str, Any]] = []

        for match in self.TEMPLATE_TAG_PATTERN.finditer(template):
            raw_tag = match.group("tag").strip()
            kind = self._template_tag_kind(raw_tag)

            if kind == "if_start":
                name, _expected, valid = self._parse_condition_tag(raw_tag)
                if valid and name:
                    conditional_names.append(name)
                else:
                    errors.append(f"Invalid conditional tag: {match.group(0)}")
                stack.append({"kind": "if", "tag": match.group(0), "has_else": False})
                continue

            if kind == "else":
                if not stack or stack[-1]["kind"] != "if":
                    errors.append("Template has an [else] without a matching [if].")
                elif stack[-1]["has_else"]:
                    errors.append("Template has more than one [else] in an [if] block.")
                else:
                    stack[-1]["has_else"] = True
                continue

            if kind == "if_end":
                if not stack or stack[-1]["kind"] != "if":
                    errors.append("Template has a closing [/if] without a matching [if].")
                else:
                    stack.pop()
                continue

            if kind in {"for_image_start", "for_cover_start"}:
                loop_name = "image" if kind == "for_image_start" else "cover"
                stack.append({"kind": "for", "tag": match.group(0), "loop_name": loop_name})
                continue

            if kind == "for_end":
                if not stack or stack[-1]["kind"] != "for":
                    errors.append(
                        "Template has a closing [/for] without a matching [for image] or [for cover]."
                    )
                else:
                    stack.pop()

        for entry in reversed(stack):
            if entry["kind"] == "if":
                errors.append("Template has an unclosed [if] block.")
            elif entry["kind"] == "for":
                loop_name = entry.get("loop_name", "image")
                errors.append(f"Template has an unclosed [for {loop_name}] block.")

        return errors, conditional_names

    @staticmethod
    def _clean_expected_value(value: str) -> str:
        expected = str(value or "").strip()
        if len(expected) >= 2 and expected[0] == expected[-1] and expected[0] in {"'", '"'}:
            return expected[1:-1].strip()
        return expected

    @staticmethod
    def _decode_separator(value: str) -> str:
        return str(value).replace("\\r", "\r").replace("\\n", "\n").replace("\\t", "\t")

    @staticmethod
    def _clean_separator_value(value: str) -> str:
        raw_value = str(value or "").strip()
        if len(raw_value) >= 2 and raw_value[0] == raw_value[-1] and raw_value[0] in {"'", '"'}:
            return raw_value[1:-1]
        return raw_value

    def _template_tag_kind(self, raw_tag: str) -> str:
        tag = raw_tag.strip()
        lower = tag.lower()
        if lower == "else":
            return "else"
        if lower == "/if":
            return "if_end"
        if lower == "/for":
            return "for_end"
        if self.CONDITIONAL_START_PATTERN.fullmatch(tag):
            return "if_start"
        loop_match = self.LOOP_START_PATTERN.fullmatch(tag)
        if loop_match:
            loop_name = str(loop_match.group(1) or "").lower()
            return "for_cover_start" if loop_name == "cover" else "for_image_start"
        return "text"

    def _parse_condition_tag(self, raw_tag: str) -> Tuple[str, Optional[str], bool]:
        match = self.CONDITIONAL_START_PATTERN.fullmatch(raw_tag.strip())
        if not match:
            return "", None, False

        expression = str(match.group(1) or "").strip()
        if not expression:
            return "", None, False

        expr_match = self.CONDITIONAL_EXPRESSION_PATTERN.fullmatch(expression)
        if not expr_match:
            return "", None, False

        expected = expr_match.group(2)
        return (
            expr_match.group(1),
            self._clean_expected_value(expected) if expected is not None else None,
            True,
        )

    def _condition_matches(self, name: str, expected: Optional[str], data: Dict[str, Any]) -> bool:
        actual_value = data.get(name, "")
        text = self._restore_hashes(str(actual_value)).strip()
        if expected is not None:
            return text == expected
        # A count of 0 (cover_count, image_count, ...) means "none", not "has a value".
        return bool(text) and not self.NUMERIC_ZERO_PATTERN.fullmatch(text)

    def _loop_separator_from_tag(self, raw_tag: str) -> str:
        match = self.LOOP_START_PATTERN.fullmatch(raw_tag.strip())
        attrs = str(match.group(2) or "") if match else ""
        sep_match = self.LOOP_SEPARATOR_PATTERN.search(attrs)
        value = self._clean_separator_value(sep_match.group(1)) if sep_match else "newline"
        normalized = value.strip().lower().replace("_", "").replace("-", "").replace(" ", "")
        separators = {
            "space": " ",
            "newline": "\n",
            "line": "\n",
            "blankline": "\n\n",
            "blank": "\n\n",
            "none": "",
            "empty": "",
            "comma": ", ",
        }
        return separators.get(normalized, self._decode_separator(value))

    @staticmethod
    def _image_values(image: Tuple[str, str, str]) -> Tuple[str, str, str]:
        viewer_url = image[0] if len(image) > 0 and image[0] is not None else ""
        thumb_url = image[1] if len(image) > 1 and image[1] is not None else viewer_url
        direct_url = image[2] if len(image) > 2 and image[2] is not None else viewer_url
        return str(viewer_url), str(thumb_url), str(direct_url)

    def _image_context(
        self,
        data: Dict[str, Any],
        image: Tuple[str, str, str],
    ) -> Dict[str, Any]:
        viewer_url, thumb_url, direct_url = self._image_values(image)
        image_data = dict(data)
        image_data["image_url"] = viewer_url
        image_data["thumb_url"] = thumb_url
        image_data["direct_url"] = direct_url
        return image_data

    def _parse_template_nodes(
        self,
        template_content: str,
    ) -> List[Tuple[Any, ...]]:
        nodes, _position, _stop = self._parse_nodes(template_content, 0, set())
        return nodes

    def _parse_nodes(
        self,
        template_content: str,
        start_position: int,
        stop_tags: set,
    ) -> Tuple[List[Tuple[Any, ...]], int, str]:
        nodes: List[Tuple[Any, ...]] = []
        position = start_position

        for match in self.TEMPLATE_TAG_PATTERN.finditer(template_content, start_position):
            if match.start() < position:
                continue

            raw_tag = match.group("tag").strip()
            kind = self._template_tag_kind(raw_tag)
            if kind in stop_tags:
                if match.start() > position:
                    nodes.append(("text", template_content[position : match.start()]))
                return nodes, match.end(), kind

            if match.start() > position:
                nodes.append(("text", template_content[position : match.start()]))

            if kind == "if_start":
                name, expected, valid = self._parse_condition_tag(raw_tag)
                true_nodes, next_position, stop_kind = self._parse_nodes(
                    template_content,
                    match.end(),
                    {"else", "if_end"},
                )
                false_nodes: List[Tuple[Any, ...]] = []
                if stop_kind == "else":
                    false_nodes, next_position, _stop_kind = self._parse_nodes(
                        template_content,
                        next_position,
                        {"if_end"},
                    )
                nodes.append(
                    (
                        "if",
                        name if valid else "",
                        expected,
                        true_nodes,
                        false_nodes,
                    )
                )
                position = next_position
                continue

            if kind in {"for_image_start", "for_cover_start"}:
                separator = self._loop_separator_from_tag(raw_tag)
                body_nodes, next_position, _stop_kind = self._parse_nodes(
                    template_content,
                    match.end(),
                    {"for_end"},
                )
                node_kind = "for_cover" if kind == "for_cover_start" else "for_image"
                nodes.append((node_kind, separator, self._trim_loop_layout(body_nodes)))
                position = next_position
                continue

            position = match.end()

        if position < len(template_content):
            nodes.append(("text", template_content[position:]))

        return nodes, len(template_content), ""

    @staticmethod
    def _trim_loop_layout(body_nodes: List[Tuple[Any, ...]]) -> List[Tuple[Any, ...]]:
        """Drop the one line break written right after ``[for ...]`` and right before ``[/for]``.

        Those line breaks only lay the loop out on its own lines in the editor; the
        separator alone decides what goes between images.
        """
        nodes = list(body_nodes)
        if nodes and nodes[0][0] == "text":
            text = nodes[0][1]
            for line_break in ("\r\n", "\n"):
                if text.startswith(line_break):
                    nodes[0] = ("text", text[len(line_break) :])
                    break
        if nodes and nodes[-1][0] == "text":
            text = nodes[-1][1]
            for line_break in ("\r\n", "\n"):
                if text.endswith(line_break):
                    nodes[-1] = ("text", text[: -len(line_break)])
                    break
        return nodes

    # While a template renders, "#" inside inserted values (batch and gallery names,
    # URLs) is swapped for this private-use character so a later replacement pass can
    # never read user text as a placeholder. apply() swaps it back at the end.
    _HASH_GUARD = "\ue000"

    @classmethod
    def _guard_hashes(cls, value: Any) -> Any:
        return value.replace("#", cls._HASH_GUARD) if isinstance(value, str) else value

    @classmethod
    def _restore_hashes(cls, text: str) -> str:
        return text.replace(cls._HASH_GUARD, "#")

    def _replace_placeholders(
        self,
        content: str,
        data: Dict[str, Any],
        skip_keys: Optional[set] = None,
    ) -> str:
        skip_keys = skip_keys or set()
        for key, value in data.items():
            if key in skip_keys:
                continue
            content = content.replace(f"#{key}#", str(value))
        return content

    def _format_image(
        self, image_format: str, data: Dict[str, Any], viewer: str, thumb: str, direct: str
    ) -> str:
        image_data = dict(data)
        image_data["image_url"] = viewer
        image_data["thumb_url"] = thumb
        image_data["direct_url"] = direct
        return self._replace_placeholders(image_format, image_data)

    def _image_list_values(
        self,
        data: Dict[str, Any],
        image_format: str,
        full_image_format: str,
        covers: List[Tuple[str, str, str]],
        images: List[Tuple[str, str, str]],
    ) -> Dict[str, Any]:
        """Return ``data`` plus #all_images#, #all_full_images#, #cover_count#, #cover_images#."""
        values = dict(data)
        values["all_images"] = " ".join(
            self._format_image(image_format, values, viewer, thumb, direct)
            for viewer, thumb, direct in images
        )
        values["all_full_images"] = " ".join(
            self._format_image(full_image_format, values, direct, thumb, direct)
            for _viewer, thumb, direct in images
        )
        values["cover_count"] = len(covers)
        values["cover_images"] = " ".join(
            self._format_image(image_format, values, viewer, thumb, direct)
            for viewer, thumb, direct in covers
        )
        return values

    @staticmethod
    def _safe_nonnegative_int(value: Any, default: int = 0) -> int:
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return default

    def _cover_requirements_from_nodes(
        self,
        nodes: List[Tuple[Any, ...]],
        data: Dict[str, Any],
    ) -> Tuple[int, bool]:
        cover_slots = 0
        uses_auto_covers = False
        for node in nodes:
            kind = node[0]
            if kind == "text":
                text = str(node[1])
                cover_slots += text.count("#cover_image#") + text.count("#cover_url#")
                if "#cover_images#" in text:
                    uses_auto_covers = True
            elif kind == "if":
                _kind, name, expected, true_nodes, false_nodes = node
                selected_nodes = (
                    true_nodes if self._condition_matches(name, expected, data) else false_nodes
                )
                child_slots, child_auto = self._cover_requirements_from_nodes(selected_nodes, data)
                cover_slots += child_slots
                uses_auto_covers = uses_auto_covers or child_auto
            elif kind == "for_cover":
                uses_auto_covers = True
        return cover_slots, uses_auto_covers

    def _render_nodes(
        self,
        nodes: List[Tuple[Any, ...]],
        data: Dict[str, Any],
        images: List[Tuple[str, str, str]],
        cover_images: Optional[List[Tuple[str, str, str]]] = None,
        conditions: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Render ``nodes``; ``[if]`` tests read ``conditions`` (default: ``data``)."""
        cover_images = cover_images or []
        conditions = data if conditions is None else conditions
        rendered: List[str] = []
        for node in nodes:
            kind = node[0]
            if kind == "text":
                rendered.append(node[1])
            elif kind == "if":
                _kind, name, expected, true_nodes, false_nodes = node
                selected_nodes = (
                    true_nodes
                    if self._condition_matches(name, expected, conditions)
                    else false_nodes
                )
                rendered.append(
                    self._render_nodes(selected_nodes, data, images, cover_images, conditions)
                )
            elif kind in {"for_image", "for_cover"}:
                _kind, separator, body_nodes = node
                blocks = []
                for image in images if kind == "for_image" else cover_images:
                    image_data = self._image_context(data, image)
                    block = self._render_nodes(
                        body_nodes,
                        image_data,
                        images,
                        cover_images,
                        self._image_context(conditions, image),
                    )
                    blocks.append(self._replace_placeholders(block, image_data))
                rendered.append(separator.join(blocks))
        return "".join(rendered)

    def _render_template(
        self,
        template_content: str,
        data: Dict[str, Any],
        images: List[Tuple[str, str, str]],
        cover_images: Optional[List[Tuple[str, str, str]]] = None,
    ) -> str:
        return self._render_nodes(
            self._parse_template_nodes(template_content),
            data,
            images,
            cover_images,
        )

    def process_conditionals(self, template_content: str, data: Dict[str, Any]) -> str:
        return self._render_template(template_content, data, [])

    def remove_unresolved_conditionals(self, template_content: str) -> str:
        """Remove app-only conditional syntax before output reaches forums."""
        return self.TEMPLATE_TAG_PATTERN.sub("", template_content)

    def apply(
        self,
        format_mode: str,
        data: Dict[str, Any],
        images: List[Tuple[str, str, str]],
        *,
        template_content: Optional[str] = None,
    ) -> str:
        """Render the saved template or an unsaved editor draft without changing the store."""
        template = self.get_template(format_mode) if template_content is None else template_content
        output_format = self.resolve_output_format(format_mode, template)
        nodes = self._parse_template_nodes(template)
        data = {key: self._guard_hashes(value) for key, value in data.items()}
        images = [tuple(self._guard_hashes(part) for part in image) for image in images]
        if images:
            first_image = images[0]
            first_viewer = first_image[0] if len(first_image) > 0 else ""
            first_thumb = first_image[1] if len(first_image) > 1 else first_viewer
            first_direct = first_image[2] if len(first_image) > 2 else first_viewer
        else:
            first_viewer = ""
            first_thumb = ""
            first_direct = ""
        data.setdefault("image_url", first_viewer)
        data.setdefault("thumb_url", first_thumb)
        data.setdefault("direct_url", first_direct)
        data.setdefault("image_count", len(images))
        data.setdefault("folder_size", "")

        image_values = [self._image_values(img) for img in images]
        img_fmt = self.image_formats.get(output_format, self.image_formats["BBCode"])
        full_fmt = self.full_image_formats.get(output_format, self.full_image_formats["BBCode"])
        selected_cover_count = self._safe_nonnegative_int(data.get("cover_count"), 0)

        def condition_values(cover_total: int) -> Dict[str, Any]:
            values = self._image_list_values(
                data,
                img_fmt,
                full_fmt,
                image_values[:cover_total],
                image_values[cover_total:],
            )
            # #cover_image# and #cover_url# start with the first image whether or not
            # it was selected as a cover.
            first = image_values[0] if image_values else None
            values["cover_image"] = self._format_image(img_fmt, values, *first) if first else ""
            values["cover_url"] = (
                first[1] if first else str(data.get("cover_url") or data.get("thumb_url") or "")
            )
            return values

        def covers_used(conditions: Dict[str, Any]) -> int:
            cover_slots, uses_auto_covers = self._cover_requirements_from_nodes(nodes, conditions)
            cover_total = max(cover_slots, selected_cover_count if uses_auto_covers else 0)
            return min(cover_total, len(images))

        # [if] tests may read the cover and image lists, and those lists depend on how
        # many covers the chosen branches use. Pick one set of values for every test, so
        # the branches that decide the covers are exactly the branches that are rendered
        # and no image is set aside as a cover without being output.
        guess = min(selected_cover_count, len(images))
        conditions = condition_values(guess)
        cover_count = covers_used(conditions)
        if cover_count != guess:
            settled = condition_values(cover_count)
            if covers_used(settled) == cover_count:
                conditions = settled

        covers_extracted = image_values[:cover_count]
        filtered_images = image_values[cover_count:]
        data = self._image_list_values(data, img_fmt, full_fmt, covers_extracted, filtered_images)

        content = self._render_nodes(nodes, data, filtered_images, covers_extracted, conditions)

        covers_to_use = covers_extracted.copy()

        def cover_repl(match):
            placeholder = match.group(0)
            if covers_to_use:
                viewer_url, thumb_url, direct_url = covers_to_use.pop(0)
            else:
                viewer_url = str(data.get("image_url", ""))
                thumb_url = str(data.get("cover_url") or data.get("thumb_url", ""))
                direct_url = str(data.get("direct_url", viewer_url))

            if placeholder == "#cover_image#":
                image_data = dict(data)
                image_data["image_url"] = viewer_url
                image_data["thumb_url"] = thumb_url
                image_data["direct_url"] = direct_url
                return self._replace_placeholders(img_fmt, image_data)
            return thumb_url

        content = re.sub(r"#cover_image#|#cover_url#", cover_repl, content)

        content = self._replace_placeholders(content, data, skip_keys={"cover_image", "cover_url"})
        return self._restore_hashes(content)
