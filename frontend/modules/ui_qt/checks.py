# SPDX-License-Identifier: MIT
# Copyright (c) 2026 conniecombs

"""Validate the exact jobs chosen for Start or Retry before starting any upload."""

from dataclasses import dataclass, field

from modules import config, queue_inputs, viper_storage
from modules.imx_api import ImxApiError, validate_gallery_name
from modules.upload_galleries import gallery_for_group

from .galleries import check_gallery_assignments


@dataclass
class UploadChecks:
    jobs: dict = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)
    invalid_titles: list[tuple[object, str]] = field(default_factory=list)
    fixes: set[str] = field(default_factory=set)

    def problem(self, text, action=""):
        self.issues.append(text)
        if action:
            self.fixes.add(action)

    def validate(self, plugin, settings, directory, history, host_issues, credentials):
        if host_issues:
            self.issues.extend(host_issues)
            self.fixes.add("credentials")
        if not self.jobs:
            self.problem("No matching files to upload.")
            return

        count = sum(map(len, self.jobs.values()))
        self.details.insert(0, f"{plugin.name} · Images: {count:,} · Batches: {len(self.jobs):,}")
        errors, self.invalid = queue_inputs.check_upload_files(plugin, self.jobs)
        if errors:
            self.issues.extend(errors)
            self.fixes.add("files")
        for folder, label, action in (
            (directory, "Output", "folder"),
            (history, "History", "history"),
        ):
            try:
                queue_inputs.assert_folder_writable(folder)
            except OSError as exc:
                self.problem(f"{label} folder is not writable. {folder} · {exc}", action)
        self._galleries(settings)
        self._forum(credentials)

    def _galleries(self, settings):
        service = settings["service"]
        vipr_name = str(settings.get("vipr_gallery_name") or "").strip()
        for group in self.jobs:
            try:
                check_gallery_assignments([group], settings)
            except ValueError as exc:
                self.problem(str(exc), "galleries")
                continue
            if settings.get("auto_gallery"):
                if service == "imx.to" and not (
                    getattr(group, "gallery_service", "") == service
                    and getattr(group, "gallery_id", "")
                ):
                    try:
                        validate_gallery_name(group.title)
                    except ImxApiError as exc:
                        if group.pending:
                            self.invalid_titles.append((group, group.title))
                            self.problem(
                                f"{group.title} · {exc} Rename the batch with F2.", "rename"
                            )
                        else:
                            self.problem(f"{group.title} · {exc}", "galleries")
                self.details.append(f"{group.title} · Automatic gallery")
            elif gallery := gallery_for_group(group, service, settings):
                gallery_id = gallery["id"]
                self.details.append(
                    f"{group.title} · {gallery['name']} ({gallery_id}) {gallery['url']}"
                )
                if service != gallery["service"]:
                    self.problem(f"{group.title} has a gallery for a different host.", "galleries")
                elif (
                    gallery_id
                    and not (
                        gallery_id.replace("_", "") if service == "imx.to" else gallery_id
                    ).isalnum()
                ):
                    self.problem(f"{group.title} has an invalid gallery ID.", "galleries")
            elif service == "vipr.im" and vipr_name not in {"", "None"}:
                self.problem(
                    f'Vipr gallery "{vipr_name}" has no upload ID. Select it again, '
                    "enter its ID or clear the unmatched gallery.",
                    "galleries",
                )
                vipr_name = ""  # One warning covers all unassigned batches.

    def _forum(self, credentials):
        groups = [g for g in self.jobs if g.selected_thread]
        if not groups:
            return
        if not all(str(credentials.get(key) or "").strip() for key in ("vg_user", "vg_pass")):
            self.problem(
                "Enter your ViperGirls username and password in ViperGirls tools.", "forum"
            )
        try:
            threads = viper_storage.load_saved_threads(strict=True)
        except (OSError, viper_storage.ThreadTargetError):
            self.problem("Could not read the saved ViperGirls targets.", "forum")
            return
        for group in groups:
            name = group.selected_thread
            thread_id = viper_storage.thread_id_from_record(threads.get(name))
            if not thread_id or name == "Do Not Post":
                self.problem(
                    f'Choose a valid ViperGirls target for "{group.title}" in Batch options.',
                    "forum",
                )
            else:
                self.details.append(f"{group.title} → {name} (thread {thread_id})")


def select_jobs(groups, service, *, retry=False, paths=None):
    result = UploadChecks()
    selected = set(paths) if paths is not None else None
    for group in groups:
        if (
            config.normalize_service_id(getattr(group, "upload_service", ""))
            == config.TURBO_SERVICE_ID
        ):
            result.details.append(
                f"{group.title} used TurboImageHost. Start a new batch from the originals."
            )
            continue
        if retry:
            files = [
                p
                for p in group.files
                if group.batch[p].unsuccessful and (selected is None or p in selected)
            ]
            if files and getattr(group, "upload_service", service) != service:
                result.details.append(f"Select {group.upload_service} to retry {group.title}.")
                continue
        else:
            files = group.batch.pending()
        if files:
            result.jobs[group] = files
    return result
