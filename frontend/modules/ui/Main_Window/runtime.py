# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Runtime behavior for the main window."""

import re
import urllib.parse
from dataclasses import dataclass

from .common import (  # noqa: F401
    Any,
    AutoPoster,
    CollapsibleGroupFrame,
    ContextUtils,
    CredentialsManager,
    DND_FILES,
    Dict,
    DragDropMixin,
    GalleryManager,
    GalleryRecord,
    Image,
    ImageTk,
    List,
    Optional,
    PluginManager,
    SafeScrollableFrame,
    ScrollableFrame,
    ServiceSettingsView,
    SettingsManager,
    TemplateEditor,
    TemplateManager,
    ThreadPoolExecutor,
    TkinterDnD,
    Tuple,
    UploadManager,
    api,
    config,
    ctk,
    datetime,
    file_handler,
    filedialog,
    gallery_url_for_service,
    logger,
    messagebox,
    nullcontext,
    os,
    platform,
    pyperclip,
    queue,
    subprocess,
    sys,
    threading,
    time,
    tk,
    viper_client,
    viper_storage,
    viper_ui,
)

# Row states that end a file's part in the current upload. A row only counts
# toward completion the first time it enters one of these states.
TERMINAL_ROW_STATES = frozenset({"success", "failed", "cancelled"})
# Row states of files that belong to the running upload but have not finished.
IN_FLIGHT_ROW_STATES = frozenset({"queued", "uploading"})
GENERIC_FAILURE_REASON = "Upload failed without more detail."
CANCELLED_REASON = "Upload cancelled."
NO_LINK_REASON = "Host returned no link"


_PIXHOST_HOST = re.compile(r"^(?:t(?P<shard>\d+)|img\d*)\.pixhost\.(?:to|cc)$")


def direct_image_url(service_id: str, viewer_url: str, thumb_url: str) -> str:
    """Return a URL that is an image, for ``#direct_url#`` and ``#all_full_images#``.

    The full-size image is derived where the host's URL scheme is known:
    IMX ``.../u/t/...`` becomes ``.../u/i/...`` and Pixhost
    ``tN.pixhost.to/thumbs/...`` becomes ``imgN.pixhost.to/images/...``.
    Imgur's link (``i.imgur.com/<id>.<ext>``) is already the full image; its
    thumbnail is ``<id><size letter>.<ext>``. Otherwise the thumbnail image is
    used: the viewer URL is a web page, which an ``[img]`` tag cannot show.
    """
    thumb_url = str(thumb_url or "").strip()
    parts = urllib.parse.urlsplit(thumb_url)
    host = (parts.hostname or "").lower()
    service = config.normalize_service_id(service_id)

    if service == "imgur.com":
        viewer_url = str(viewer_url or "").strip()
        if (urllib.parse.urlsplit(viewer_url).hostname or "").lower() == "i.imgur.com":
            return viewer_url

    if service == "imx.to" and "/t/" in parts.path:
        path = parts.path.replace("/t/", "/i/", 1)
        return urllib.parse.urlunsplit(parts._replace(path=path))

    pixhost = _PIXHOST_HOST.match(host)
    if pixhost and parts.path.startswith("/thumbs/"):
        shard = pixhost.group("shard")
        image_host = f"img{shard}.{host.split('.', 1)[1]}" if shard is not None else host
        netloc = parts.netloc.lower().replace(host, image_host, 1)
        path = "/images/" + parts.path[len("/thumbs/") :]
        return urllib.parse.urlunsplit(parts._replace(netloc=netloc, path=path))

    return thumb_url


@dataclass(eq=False)
class _OutputSave:
    """Keep the rendered content and unfinished writes, never a posting request."""

    group: Any
    run_files: List[str]
    directory: str
    history_directory: str
    stem: str
    text: str
    links: str = ""
    report: bool = False
    path: str = ""


def write_new_text_file(directory: str, stem: str, tail: str, text: str) -> str:
    """Write ``text`` to a new file ``directory/stem + tail`` and return its path.

    An existing file is never replaced: on a name collision the stem gets a
    numeric suffix (``_2``, ``_3``, ...). The file is created exclusively, so
    two batches finishing in the same minute cannot race for one name.
    """
    os.makedirs(directory, exist_ok=True)
    for attempt in range(1, 10000):
        suffix = "" if attempt == 1 else f"_{attempt}"
        path = os.path.join(directory, f"{stem}{suffix}{tail}")
        try:
            handle = open(path, "x", encoding="utf-8")
        except FileExistsError:
            continue
        try:
            with handle:
                handle.write(text)
        except (OSError, UnicodeError):
            # This attempt owns the newly created path. Do not leave a
            # truncated output that looks like a successful save.
            try:
                os.remove(path)
            except OSError as exc:
                logger.warning(f"Could not remove incomplete output {path}: {exc}")
            raise
        return path
    raise FileExistsError(f"No free file name for {stem}{tail} in {directory}")


class RuntimeMixin:
    def update_ui_loop(self):
        """Main UI update loop - processes all queues and checks upload completion."""
        try:
            self._process_result_queue()
            self._process_ui_queue()
            self._process_progress_queue()

            if self.is_uploading:
                # Completion must see every result already delivered.
                self._process_result_queue()
                with self.lock:
                    if self.upload_count >= self.upload_total:
                        self.finish_upload()
        except Exception as e:
            logger.error(f"UI Loop Error: {e}", exc_info=True)
        finally:
            self.after(config.UI_UPDATE_INTERVAL_MS, self.update_ui_loop)

    def _process_result_queue(self):
        """Process upload results from result_queue."""
        touched_files = []
        try:
            while True:
                fp, img, thumb = self.result_queue.get_nowait()
                viewer_url = str(img or "").strip()
                thumb_url = str(thumb or "").strip()
                with self.lock:
                    self.results.append((fp, viewer_url, thumb_url))
                    row_data = self.file_widgets.get(fp)
                    if row_data is not None:
                        if viewer_url:
                            row_data["upload_result"] = (viewer_url, thumb_url)
                            touched_files.append(fp)
                        else:
                            row_data.pop("upload_result", None)
        except queue.Empty:
            pass

        for fp in touched_files:
            self._update_group_progress(fp)

    def _process_ui_queue(self):
        """Process import, row, and thumbnail UI work in bounded batches."""
        row_limit = config.UI_QUEUE_BATCH_SIZE
        event_limit = config.UI_QUEUE_BATCH_SIZE * 2
        processed_rows = 0
        touched_groups = {}
        try:
            while event_limit > 0:
                item = self.ui_queue.get_nowait()
                action = item[0]
                if action == "import_complete":
                    self._handle_import_complete(*item[1:])
                elif action == "thumbnail":
                    self._apply_thumbnail_result(*item[1:])
                elif action == "add":
                    f, p, g = item[1:4]
                    preview_requested = item[4] if len(item) > 4 else True
                    if self._group_widget_exists(g):
                        self._create_row(
                            f,
                            p,
                            g,
                            preview_requested=preview_requested,
                            refresh=False,
                        )
                        self._mark_group_touched(touched_groups, g, f)
                        processed_rows += 1
                event_limit -= 1
        except queue.Empty:
            pass

        while row_limit > 0 and self.pending_ui_rows:
            epoch, f, g, preview_requested = self.pending_ui_rows.popleft()
            if not self._is_import_epoch_current(epoch) or not self._group_widget_exists(g):
                with self.lock:
                    self.pending_filepaths.discard(f)
                row_limit -= 1
                continue
            self._create_row(
                f,
                None,
                g,
                preview_requested=preview_requested,
                thumbnail_pending=preview_requested,
                refresh=False,
            )
            self._mark_group_touched(touched_groups, g, f)
            processed_rows += 1
            row_limit -= 1

        if touched_groups:
            self._finish_ui_row_batch(touched_groups)
        elif row_limit < config.UI_QUEUE_BATCH_SIZE and not self.pending_ui_rows:
            # The final pending rows may have belonged to a deleted group.
            self._refresh_queue_state()

        remaining = len(self.pending_ui_rows)
        if processed_rows > 0 and (self.ui_queue.qsize() > 100 or remaining > 100):
            logger.debug(
                f"UI queue processed {processed_rows} rows, "
                f"{self.ui_queue.qsize()} events and {remaining} rows remaining"
            )

    def _mark_group_touched(
        self, touched_groups: Dict[int, Any], group_widget: Any, filepath: str
    ) -> None:
        touched = touched_groups.setdefault(id(group_widget), {"group": group_widget, "files": []})
        touched["files"].append(filepath)

    def _finish_ui_row_batch(self, touched_groups: Dict[int, Dict[str, Any]]) -> None:
        for touched in touched_groups.values():
            group = touched["group"]
            if self._group_widget_exists(group):
                self._apply_auto_covers_to_group(group, touched["files"])
        with self.lock:
            file_count = len(self.file_widgets)
        remaining = len(self.pending_ui_rows)
        self.lbl_eta.configure(
            text=(
                f"Loading files... {remaining} remaining" if remaining else f"Files: {file_count}"
            )
        )
        self._refresh_queue_state()

    def _apply_thumbnail_result(self, epoch: Optional[int], fp: str, pil_image: Any) -> None:
        if not self._is_import_epoch_current(epoch):
            return

        with self.lock:
            row_data = self.file_widgets.get(fp)
            if row_data is None:
                self.pending_thumbnails[fp] = (pil_image,)
                return

        label = row_data.get("thumbnail_label")
        if not label:
            row_data["thumbnail_pending"] = False
            return

        old_ref = row_data.get("image_ref")
        if pil_image:
            img_widget = ctk.CTkImage(
                light_image=pil_image, dark_image=pil_image, size=config.UI_THUMB_SIZE
            )
            try:
                label.configure(image=img_widget, text="")
            except (tk.TclError, AttributeError):
                return
            row_data["image_ref"] = img_widget
            self.image_refs.add(img_widget)
            if old_ref and old_ref in self.image_refs:
                self.image_refs.discard(old_ref)
        else:
            try:
                label.configure(image=None, text="No preview")
            except (tk.TclError, AttributeError, TypeError):
                label.configure(text="No preview")
            row_data["image_ref"] = None

        row_data["thumbnail_pending"] = False

    def _process_progress_queue(self):
        """Process progress updates from progress_queue (status changes, progress bars)."""
        prog_limit = config.PROGRESS_UPDATE_BATCH_SIZE
        try:
            while prog_limit > 0:
                item = self.progress_queue.get_nowait()
                if len(item) > 3 and item[3] != self._upload_generation:
                    # A Stop worker may have collected these before Clear List
                    # and then waited for this bounded queue to have space.
                    prog_limit -= 1
                    continue
                k = item[0]
                if k == "activity":
                    message, level = item[2]
                    self.add_activity(message, level)
                elif k == "register_pix_gal":
                    new_data = item[2]
                    if self._register_pixhost_gallery_for_finalization(new_data):
                        gallery_hash = str(new_data.get("gallery_hash") or "")
                        self.add_activity(
                            f"Pixhost gallery {gallery_hash} registered for finalization."
                        )
                else:
                    f = item[1]
                    v = item[2]
                    if f in self.file_widgets:
                        w = self.file_widgets[f]
                        if k == "gallery_url":
                            self._apply_result_gallery_url(f, v)
                        elif k == "status":
                            status_text = str(v or "")
                            if self._terminal_state_for_status(status_text):
                                # The upload thread queues a file's result before
                                # its terminal status, so a result that arrived
                                # after this tick's result drain is waiting now.
                                self._process_result_queue()
                            if self._apply_terminal_status(f, w, status_text):
                                pass
                            elif w.get("state") in IN_FLIGHT_ROW_STATES:
                                # A late "Preparing"/"Uploading" from a worker
                                # that lost a race with Stop must not relabel
                                # a row that already finished, nor a row added
                                # again after Clear List.
                                w["status"].configure(text=self._friendly_row_status(status_text))
                        elif k == "prog":
                            progress_value = self._normalize_progress_value(v)
                            if progress_value is not None:
                                w["prog"].set(progress_value)
                prog_limit -= 1
        except queue.Empty:
            pass

    def _queue_activity_from_worker(self, message: str, level: str = "info") -> None:
        """Thread-safe add_activity: the UI loop shows it on the Tk thread."""
        if threading.current_thread() is threading.main_thread():
            # Already on the Tk thread, which must never block on its own queue.
            self.add_activity(message, level)
            return
        try:
            self.progress_queue.put(("activity", None, (str(message), str(level))), timeout=1.0)
        except queue.Full:
            logger.warning(f"Progress queue full; activity not shown: {message}")

    @staticmethod
    def _terminal_state_for_status(status_text: str) -> Optional[str]:
        if status_text == "Done":
            return "success"
        if status_text == "Cancelled":
            return "cancelled"
        if status_text == "Failed" or status_text.lower().startswith("error"):
            return "failed"
        return None

    @staticmethod
    def _row_has_link(row: Dict[str, Any]) -> bool:
        result = row.get("upload_result")
        try:
            return bool(str(result[0] or "").strip())
        except (TypeError, IndexError):
            return False

    @staticmethod
    def _failure_reason(status_text: str) -> str:
        reason = status_text
        if reason.lower().startswith("error:"):
            reason = reason.split(":", 1)[1].strip()
        return reason if reason and reason != "Failed" else GENERIC_FAILURE_REASON

    def _apply_terminal_status(self, fp: str, row: Dict[str, Any], status_text: str) -> bool:
        """Move a row into a terminal state, counting it toward completion once.

        The sidecar reports a failure as a ``Failed`` status followed by an
        ``error`` event with the reason; the second event only refines the
        reason text. Returns False when the status is not terminal.
        """
        new_state = self._terminal_state_for_status(status_text)
        if new_state is None:
            return False
        if row.get("state") not in TERMINAL_ROW_STATES | IN_FLIGHT_ROW_STATES:
            # Not part of a running upload: a late status of a cleared upload
            # for a file added again must not end (or count) the new row.
            return True

        name = os.path.basename(fp)
        if row.get("state") not in TERMINAL_ROW_STATES and (
            new_state == "success" and not self._row_has_link(row)
        ):
            # Never trust a "Done" without a link: the batch output needs one.
            new_state = "failed"
            status_text = f"error: {NO_LINK_REASON}"

        if row.get("state") in TERMINAL_ROW_STATES:
            if row.get("state") == "failed" and new_state == "failed":
                reason = self._failure_reason(status_text)
                if reason != GENERIC_FAILURE_REASON and row.get("error") != reason:
                    had_generic_reason = row.get("error") == GENERIC_FAILURE_REASON
                    self._set_row_error(row, reason)
                    if had_generic_reason:
                        self.add_activity(f"Failed {name}: {reason}.", "error")
            return True

        with self.lock:
            self.upload_count += 1
        row["state"] = new_state
        row["prog"].set(1.0)
        if row.get("remove"):
            row["remove"].configure(state="normal")

        if new_state == "success":
            row["status"].configure(text="Uploaded")
            self._set_row_progress_color(row, "#34C759")
            self._set_row_error(row, "")
            self._set_row_retry_visible(row, False)
            self.add_activity(f"Uploaded {name}.", "success")
        elif new_state == "cancelled":
            row["status"].configure(text="Cancelled")
            self._set_row_progress_color(row, "#8E8E93")
            self._set_row_error(row, CANCELLED_REASON)
            self._set_row_retry_visible(row, True)
            self.add_activity(f"Cancelled {name}.", "warning")
        else:
            reason = self._failure_reason(status_text)
            row["status"].configure(text="Failed")
            self._set_row_progress_color(row, "#FF3B30")
            self._set_row_error(row, reason)
            self._set_row_retry_visible(row, True)
            self.add_activity(f"Failed {name}: {reason}.", "error")

        self._update_group_progress(fp)
        if self.upload_total > 0:
            self.overall_progress.set(self.upload_count / self.upload_total)
        return True

    def _create_row(
        self,
        fp,
        pil_image,
        group_widget,
        preview_requested=True,
        thumbnail_pending=False,
        refresh=True,
    ):
        """Create a UI row for a file with thumbnail, status, and progress bar.

        Args:
            fp: File path to the image
            pil_image: PIL Image object for thumbnail (or None)
            group_widget: CollapsibleGroupFrame to add the row to
        """
        group_widget.add_file(fp)
        row = ctk.CTkFrame(group_widget.content_frame)
        row.pack(fill="x", pady=1)
        drag_handle = ctk.CTkButton(
            row,
            text="::",
            width=24,
            height=24,
            fg_color="transparent",
            hover_color="#555555",
            text_color="gray",
        )
        drag_handle.pack(side="left", padx=(4, 2), pady=3)
        cover_var = tk.BooleanVar(value=False)
        cover_toggle = ctk.CTkCheckBox(
            row,
            text="Cover",
            variable=cover_var,
            command=lambda f=fp: self._set_cover_from_toggle(f),
            width=72,
            height=24,
            checkbox_width=16,
            checkbox_height=16,
            border_width=2,
            text_color="gray",
        )
        cover_toggle.pack(side="left", padx=(2, 4), pady=3)
        img_widget = None
        if pil_image:
            img_widget = ctk.CTkImage(
                light_image=pil_image, dark_image=pil_image, size=config.UI_THUMB_SIZE
            )
            image_label = ctk.CTkLabel(row, image=img_widget, text="")
            image_label.pack(side="left", padx=5)
            self.image_refs.add(img_widget)
        elif preview_requested:
            image_label = ctk.CTkLabel(
                row,
                text="Loading..." if thumbnail_pending else "No preview",
                width=78,
                text_color="gray",
            )
            image_label.pack(side="left", padx=5)
        else:
            image_label = None
        st = ctk.CTkLabel(row, text="Waiting", width=86, anchor="center")
        st.pack(side="left")
        text_frame = ctk.CTkFrame(row, fg_color="transparent")
        text_frame.pack(side="left", fill="x", expand=True, padx=5)
        filename_label = ctk.CTkLabel(
            text_frame,
            text=os.path.basename(fp),
            anchor="w",
            justify="left",
        )
        filename_label.pack(anchor="w", fill="x")
        error_label = ctk.CTkLabel(
            text_frame,
            text="",
            anchor="w",
            justify="left",
            text_color="#FF3B30",
        )

        def update_text_wrap(event):
            wraplength = max(160, event.width - 8)
            filename_label.configure(wraplength=wraplength)
            error_label.configure(wraplength=wraplength)

        text_frame.bind("<Configure>", update_text_wrap)

        row_actions = ctk.CTkFrame(row, fg_color="transparent", width=176, height=30)
        row_actions.pack(side="right", padx=(4, 5))
        row_actions.pack_propagate(False)
        retry_slot = ctk.CTkFrame(row_actions, fg_color="transparent", width=64, height=30)
        retry_slot.pack(side="right", padx=(4, 0))
        retry_slot.pack_propagate(False)
        btn_retry = ctk.CTkButton(
            retry_slot,
            text="Retry",
            width=58,
            height=24,
            command=lambda f=fp: self._retry_file(f),
            fg_color="#3B8ED0",
            hover_color="#1F6AA5",
            state="disabled",
        )
        pr = ctk.CTkProgressBar(row_actions, width=100)
        pr.set(0)
        pr.pack(side="right", padx=(0, 6), pady=8)
        with self.lock:
            self.file_widgets[fp] = {
                "row": row,
                "status": st,
                "prog": pr,
                "state": "pending",
                "group": group_widget,
                "image_ref": img_widget,  # Store reference for cleanup
                "thumbnail_label": image_label,
                "thumbnail_pending": thumbnail_pending,
                "text_frame": text_frame,
                "filename": filename_label,
                "error_label": error_label,
                "actions": row_actions,
                "retry_slot": retry_slot,
                "cover": cover_toggle,
                "cover_var": cover_var,
                "retry": btn_retry,
                "drag_handle": drag_handle,
                "error": "",
            }
            file_count = len(self.file_widgets)
            self.pending_filepaths.discard(fp)
        if refresh:
            self._apply_auto_covers_to_group(group_widget)
            self.lbl_eta.configure(text=f"Files: {file_count}")
            self._refresh_queue_state()

        pending_thumbnail = self.pending_thumbnails.pop(fp, None)
        if pending_thumbnail is not None:
            self._apply_thumbnail_result(None, fp, pending_thumbnail[0])

        def bind_row(w):
            w.bind("<Button-1>", lambda e, w=row, f=fp: self._on_row_drag_start(e, w, f))
            w.bind("<B1-Motion>", self._on_row_drag_motion)
            w.bind("<ButtonRelease-1>", self._on_row_drag_end)
            w.bind("<Button-3>", lambda e, f=fp: self._show_row_context(e, f))
            w.bind("<Button-2>", lambda e, f=fp: self._show_row_context(e, f))

        interactive_widgets = (row_actions, retry_slot, cover_toggle, btn_retry, pr)

        def bind_row_tree(w):
            if w in interactive_widgets:
                return
            bind_row(w)
            for child_widget in w.winfo_children():
                bind_row_tree(child_widget)

        bind_row_tree(row)

    def _set_row_error(self, row_data: Dict[str, Any], reason: str) -> None:
        reason = str(reason or "").strip()
        row_data["error"] = reason
        error_label = row_data.get("error_label")
        if not error_label:
            return

        if reason:
            error_label.configure(text=f"Reason: {reason}")
            if not error_label.winfo_ismapped():
                error_label.pack(anchor="w", fill="x")
        else:
            error_label.configure(text="")
            if error_label.winfo_ismapped():
                error_label.pack_forget()

    def _set_row_retry_visible(self, row_data: Dict[str, Any], visible: bool) -> None:
        btn_retry = row_data.get("retry")
        if not btn_retry:
            return

        if visible:
            btn_retry.configure(state="normal")
            if not btn_retry.winfo_ismapped():
                btn_retry.pack(fill="both", expand=True, pady=3)
        else:
            btn_retry.configure(state="disabled")
            if btn_retry.winfo_ismapped():
                btn_retry.pack_forget()

    def _set_row_progress_color(self, row_data: Dict[str, Any], color: Any) -> None:
        progress = row_data.get("prog")
        if not progress:
            return

        try:
            progress.configure(progress_color=color)
        except (tk.TclError, TypeError):
            fallback = color[-1] if isinstance(color, (list, tuple)) else color
            progress.configure(progress_color=fallback)

    @staticmethod
    def _reset_group_completion(group) -> None:
        """Forget a batch's finished upload, including its "(Completed)" header."""
        reset_completion = getattr(group, "reset_completion", None)
        if callable(reset_completion):
            reset_completion()
        else:
            group.is_completed = False
            group.completed_with_failures = False

    def _reset_row_for_retry(self, row_data: Dict[str, Any]) -> None:
        row_data["state"] = "pending"
        row_data.pop("upload_result", None)
        group = row_data.get("group")
        if group is not None:
            self._reset_group_completion(group)
        self._set_row_error(row_data, "")
        row_data["status"].configure(text="Retry")
        row_data["prog"].set(0)
        self._set_row_progress_color(row_data, ["#3B8ED0", "#1F6AA5"])
        self._set_row_retry_visible(row_data, False)

    def _upload_in_progress(self) -> bool:
        return bool(self.is_uploading or self._finalizing)

    def _forget_rows(self, filepaths) -> List[Dict[str, Any]]:
        """Drop rows from the queue model and return them.

        Terminal statuses of removed rows are ignored, so a row removed while
        it still belongs to the running upload no longer counts toward the
        upload total; otherwise the upload would never finish.
        """
        removed = []
        with self.lock:
            for fp in filepaths:
                row = self.file_widgets.pop(fp, None)
                if row is None:
                    continue
                removed.append(row)
                if self.is_uploading and row.get("state") in IN_FLIGHT_ROW_STATES:
                    self.upload_total = max(self.upload_count, self.upload_total - 1)
                img_ref = row.get("image_ref")
                if img_ref:
                    self.image_refs.discard(img_ref)
        return removed

    def _retry_file(self, filepath: str) -> None:
        if self._upload_in_progress():
            self.add_activity(
                "Wait for the current upload to finish before retrying one file.", "warning"
            )
            return
        if self._import_in_progress():
            self.add_activity("Wait for the import to finish before retrying.", "warning")
            return

        with self.lock:
            row_data = self.file_widgets.get(filepath)

        if not row_data:
            self.add_activity("That file is no longer in the queue.", "warning")
            return

        if row_data.get("state") not in ("failed", "cancelled"):
            self.add_activity(f"{os.path.basename(filepath)} is not failed.", "warning")
            return

        self._reset_row_for_retry(row_data)
        self.add_activity(f"Retrying {os.path.basename(filepath)}.")
        self.start_upload()

    def _copy_file_error(self, filepath: str) -> None:
        with self.lock:
            row_data = self.file_widgets.get(filepath)

        reason = str((row_data or {}).get("error", "") or "").strip()
        if not reason:
            self.add_activity(
                f"No error detail is available for {os.path.basename(filepath)}.", "warning"
            )
            return

        text = f"{os.path.basename(filepath)}: {reason}"
        try:
            pyperclip.copy(text)
            self.add_activity(f"Copied error for {os.path.basename(filepath)}.", "success")
        except (OSError, pyperclip.PyperclipException) as exc:
            logger.warning(f"Could not copy file error: {exc}")
            self.add_activity(f"Could not copy error for {os.path.basename(filepath)}.", "warning")

    def _friendly_row_status(self, status_text: str) -> str:
        text = str(status_text or "").strip()
        if not text:
            return "Waiting"

        normalized = text.lower()
        if normalized in {"queued", "queue"}:
            return "Queued"
        if "wait" in normalized:
            return "Waiting"
        if "prepar" in normalized:
            return "Preparing"
        if normalized == "uploaded":
            # The host has the file; its answer is still being read.
            return "Processing"
        if "upload" in normalized:
            return "Uploading"
        if "start" in normalized:
            return "Starting"
        if normalized == "done":
            return "Uploaded"
        if normalized == "failed" or normalized.startswith("error"):
            return "Failed"
        return text

    def _normalize_progress_value(self, value: Any) -> Optional[float]:
        raw_value = value
        if isinstance(value, dict):
            raw_value = value.get("percentage")
            if raw_value is None:
                raw_value = value.get("progress")
            if raw_value is None:
                bytes_done = value.get("bytes_transferred")
                total_bytes = value.get("total_bytes")
                try:
                    raw_value = (float(bytes_done) / float(total_bytes)) * 100.0
                except (TypeError, ValueError, ZeroDivisionError):
                    return None

        try:
            progress = float(raw_value)
        except (TypeError, ValueError):
            return None

        if progress > 1.0:
            progress /= 100.0
        return max(0.0, min(1.0, progress))

    def _update_group_progress(self, fp):
        with self.lock:
            if fp not in self.file_widgets:
                return
        try:
            with self.lock:
                group = self.file_widgets[fp]["group"]
            if not group.winfo_exists():
                return
            total = len(group.files)
            if total == 0:
                return
            done = 0
            failed = 0
            for f in group.files:
                with self.lock:
                    if f in self.file_widgets:
                        state = self.file_widgets[f]["state"]
                        if state in TERMINAL_ROW_STATES:
                            done += 1
                            if state != "success":
                                failed += 1
            group.prog.set(done / total)
            group.lbl_counts.configure(text=f"({done}/{total})")
            if done == total and not group.is_completed:
                if failed:
                    group.mark_complete()
                    group.completed_with_failures = True
                    self.log(
                        f"Warning: Output skipped for '{group.title}' because "
                        f"{failed} upload(s) failed."
                    )
                    self.add_activity(
                        f"Skipped output for {group.title}: {failed} upload(s) failed.",
                        "warning",
                    )
                    self.generate_failed_group_output(group, failed)
                elif self._group_has_complete_results(group):
                    group.mark_complete()
                    group.completed_with_failures = False
                    self.generate_group_output(group)
                else:
                    logger.debug(
                        f"Waiting for upload result URLs before completing group '{group.title}'."
                    )
        except Exception as e:
            logger.error(f"Group Update Error: {e}", exc_info=True)

    def _recheck_group_output(self, group) -> None:
        """Give a batch its output once removing rows left only successful uploads.

        A batch that finished with failures got only a FAILED report, and a
        batch whose Retry never started (preflight issue, or No at the posting
        confirmation) has no output at all. When the failed, cancelled or
        pending rows are removed and every remaining row uploaded, the batch
        produces its normal output. A batch that already has it keeps it.
        """
        if any(save.group is group and not save.report for save in self._pending_output_saves):
            self._retry_output_saves(group)
            return
        if not group.files:
            return
        has_normal_output = group.is_completed and not getattr(
            group, "completed_with_failures", False
        )
        if has_normal_output:
            return
        with self.lock:
            states = [self.file_widgets.get(fp, {}).get("state") for fp in group.files]
        if any(state != "success" for state in states):
            return
        outputs_before = len(self.copyable_output_files)
        self._reset_group_completion(group)
        self._update_group_progress(group.files[0])
        if len(self.copyable_output_files) > outputs_before or self._pending_output_saves:
            self._show_outputs_in_completion_summary()

    def _show_outputs_in_completion_summary(self) -> None:
        """Make output written after the upload finished reachable from the panel.

        Schedule for Later and Copy Output read the summary's output files, so
        the summary must list output a later re-check wrote. When no summary is
        shown (Start hid it before a Retry stopped), a new one is shown.
        """
        summary = self._build_completion_summary()
        if self.current_completion_summary:
            summary["copied_to_clipboard"] = self.current_completion_summary.get(
                "copied_to_clipboard", False
            )
            self.current_completion_summary.update(summary)
            summary = self.current_completion_summary
        self.lbl_eta.configure(text=summary["status_text"])
        self._set_completion_summary(summary)

    def finish_upload(self) -> None:
        if not self.is_uploading or self._finalizing:
            return
        # Stay "uploading" until _on_upload_complete so Start/Retry cannot
        # re-enter while galleries are finalized on the worker thread.
        self._finalizing = True
        self.lbl_eta.configure(text="Finalizing...")
        galleries = list(self.pix_galleries_to_finalize)
        generation = self._upload_generation

        def _fin():
            events = self._finalize_pixhost_galleries(galleries)
            self.after(0, lambda: self._after_upload_finalization(events, generation))

        threading.Thread(target=_fin, daemon=True).start()

    def _after_upload_finalization(self, events: List[Tuple[str, str]], generation: int) -> None:
        if generation == self._upload_generation:
            self._finish_pixhost_finalization(events)
        else:
            # The list was cleared meanwhile: report the galleries, complete nothing.
            self._report_activity_events(events)

    def _report_activity_events(self, events: List[Tuple[str, str]]) -> None:
        for message, level in events:
            self.add_activity(message, level)

    def _finalize_pixhost_galleries_in_background(self, galleries: List[Dict[str, Any]]) -> None:
        if not galleries:
            return

        def _fin():
            events = self._finalize_pixhost_galleries(galleries)
            self.after(0, lambda: self._report_activity_events(events))

        threading.Thread(target=_fin, daemon=True).start()

    @staticmethod
    def _finalize_pixhost_galleries(galleries: List[Dict[str, Any]]) -> List[Tuple[str, str]]:
        """Finalize registered Pixhost galleries (worker thread); returns activity lines."""
        finalization_events = []
        for gal in galleries:
            gallery_hash = str(gal.get("gallery_hash", "") or "")
            gallery_name = str(gal.get("gallery_name", "") or gallery_hash)
            try:
                ok = api.finalize_pixhost_gallery(
                    gal.get("gallery_upload_hash", ""),
                    gal.get("gallery_hash", ""),
                )
                if ok:
                    finalization_events.append(
                        (
                            f"Pixhost gallery finalized: {gallery_name} ({gallery_hash}).",
                            "success",
                        )
                    )
                else:
                    finalization_events.append(
                        (
                            f"Pixhost gallery finalization failed: {gallery_name} ({gallery_hash}).",
                            "error",
                        )
                    )
            except Exception as e:
                logger.error(f"Pixhost finalize error: {e}")
                finalization_events.append(
                    (
                        f"Pixhost gallery finalization error for {gallery_name} ({gallery_hash}): {e}",
                        "error",
                    )
                )
        return finalization_events

    def _on_upload_complete(self):
        self.is_uploading = False
        self._finalizing = False
        self._refresh_start_button_state()
        self._configure_stop_button(False)
        self.overall_progress.set(1.0)
        summary = self._build_completion_summary()
        self.overall_progress.configure(
            progress_color="#FFB340" if summary["save_error_count"] else "#34C759"
        )
        self.lbl_eta.configure(text=summary["status_text"])
        self.add_activity(
            summary["status_text"],
            (
                "warning"
                if summary["failed_count"]
                or summary["cancelled_count"]
                or summary["save_error_count"]
                else "success"
            ),
        )

        if self.var_auto_copy.get() and self.clipboard_buffer:
            summary["copied_to_clipboard"] = self._copy_completion_output_to_clipboard(summary)
            if summary["copied_to_clipboard"]:
                self.add_activity("Copied output to clipboard.", "success")

        if self.current_output_files:
            self.btn_open.configure(state="normal")

        self._set_completion_summary(summary)

    def _build_completion_summary(self) -> Dict[str, Any]:
        run_files = self.upload_run_files
        with self.lock:
            states = [
                data.get("state")
                for fp, data in self.file_widgets.items()
                if not run_files or fp in run_files
            ]

        uploaded_count = sum(1 for state in states if state == "success")
        failed_count = sum(1 for state in states if state == "failed")
        cancelled_count = sum(1 for state in states if state == "cancelled")
        total_count = len(states)
        output_files = list(self.current_output_files)
        generated_count = len(output_files)
        copyable_output_files = list(self.copyable_output_files)
        auto_copy_requested = bool(self.var_auto_copy.get())
        has_copy_text = bool(self.clipboard_buffer or copyable_output_files)

        if failed_count or cancelled_count:
            parts = [f"{uploaded_count} uploaded"]
            if failed_count:
                parts.append(f"{failed_count} failed")
            if cancelled_count:
                parts.append(f"{cancelled_count} cancelled")
            status_text = "Upload complete: " + ", ".join(parts) + "."
        else:
            file_label = "file" if uploaded_count == 1 else "files"
            status_text = f"Upload complete: {uploaded_count} {file_label} uploaded."

        save_errors = len(self._pending_output_saves)
        if save_errors:
            label = "batch" if save_errors == 1 else "batches"
            status_text += f" Files still need saving for {save_errors} {label}."

        return {
            "save_error_count": save_errors,
            "uploaded_count": uploaded_count,
            "failed_count": failed_count,
            "cancelled_count": cancelled_count,
            "total_count": total_count,
            "generated_count": generated_count,
            "output_files": output_files,
            "copyable_output_files": copyable_output_files,
            "auto_copy_requested": auto_copy_requested,
            "copied_to_clipboard": False,
            "has_copy_text": has_copy_text,
            "status_text": status_text,
        }

    def _completion_output_text(self, summary: Dict[str, Any]) -> str:
        if self.clipboard_buffer:
            return "\n\n".join(self.clipboard_buffer)

        chunks = []
        output_files = summary.get("copyable_output_files")
        if output_files is None:
            output_files = summary.get("output_files", [])

        for output_file in output_files:
            try:
                with open(output_file, "r", encoding="utf-8") as handle:
                    text = handle.read().strip()
                if text:
                    chunks.append(text)
            except OSError as exc:
                logger.warning(f"Could not read output file for clipboard copy: {exc}")
        return "\n\n".join(chunks)

    def _copy_completion_output_to_clipboard(self, summary: Dict[str, Any]) -> bool:
        text = self._completion_output_text(summary)
        if not text:
            return False

        try:
            pyperclip.copy(text)
            return True
        except (OSError, pyperclip.PyperclipException) as exc:
            logger.warning(f"Could not copy output to clipboard: {exc}")
            return False

    def _upload_result_map(self) -> Dict[str, Tuple[str, str]]:
        res_map = {}
        for fp, viewer_url, thumb_url in self.results:
            viewer_url = str(viewer_url or "").strip()
            thumb_url = str(thumb_url or "").strip()
            if viewer_url:
                res_map[fp] = (viewer_url, thumb_url)

        with self.lock:
            stored_results = {
                fp: data.get("upload_result")
                for fp, data in self.file_widgets.items()
                if isinstance(data, dict)
            }

        for fp, result in stored_results.items():
            if not result:
                continue
            try:
                viewer_url, thumb_url = result[:2]
            except (TypeError, ValueError):
                continue
            viewer_url = str(viewer_url or "").strip()
            thumb_url = str(thumb_url or "").strip()
            if viewer_url:
                res_map[fp] = (viewer_url, thumb_url)
        return res_map

    def _group_has_complete_results(self, group) -> bool:
        group_files = self._ordered_group_files_for_output(group)
        if not group_files:
            return False
        res_map = self._upload_result_map()
        return all(fp in res_map for fp in group_files)

    def stop_upload(self):
        self.cancel_event.set()
        if self.upload_manager is not None:
            self.upload_manager.cancel_batch()
        self.lbl_eta.configure(text="Stopping...")
        self.add_activity(
            "Stopping upload; queued and in-flight files are being cancelled.", "warning"
        )

    def generate_group_output(self, group):
        res_map = self._upload_result_map()
        group_results = []
        svc = config.normalize_service_id(self.settings.get("service", ""))
        group_files = self._ordered_group_files_for_output(group)

        if not group_files:
            self.log(f"Warning: Output skipped for '{group.title}' because the group has no files.")
            self.add_activity(f"Skipped output for {group.title}: no files in group.", "warning")
            return

        for fp in group_files:
            if fp in res_map:
                val = res_map[fp]
                viewer_url = val[0]
                thumb_url = val[1]
                direct_url = direct_image_url(svc, viewer_url, thumb_url)
                group_results.append((viewer_url, thumb_url, direct_url))

        if len(group_results) != len(group_files):
            self.log(
                f"Warning: Output skipped for '{group.title}' because "
                f"only {len(group_results)}/{len(group_files)} upload result(s) were usable."
            )
            self.add_activity(
                f"Skipped output for {group.title}: incomplete upload results.",
                "warning",
            )
            return

        gallery = self._gallery_for_group(group, svc, self.settings) or {}
        gal_id = str(gallery.get("id") or "")
        cover_url = group_results[0][1] if group_results else ""

        # Get thumbnail size for BBCode formatting
        thumb_size = "250"  # Default
        if svc == "imx.to":
            thumb_size = self.settings.get("imx_thumb", "180")
        elif svc == config.PIXHOST_SERVICE_ID:
            thumb_size = self.settings.get("pix_thumb", "200")
        elif svc == "turboimagehost":
            thumb_size = self.settings.get("turbo_thumb", "200")
        elif svc == "vipr.im":
            thumb_size = self.settings.get("vipr_thumb", "170x170")
            if "x" in str(thumb_size):
                thumb_size = str(thumb_size).split("x")[0]
        elif svc == "imagebam.com":
            thumb_size = self.settings.get("imagebam_thumb", "180")
        elif svc == "imgur.com":
            thumb_size = self.settings.get("imgur_thumb", self.settings.get("thumbnail_size", "m"))

        gal_link = str(gallery.get("url") or "")

        target_name = str(getattr(group, "selected_thread", "") or "").strip()
        try:
            saved_threads = object.__getattribute__(self, "saved_threads_data")
        except AttributeError:
            saved_threads = {}
        record = saved_threads.get(target_name, {}) if isinstance(saved_threads, dict) else {}
        thread_id = self._thread_id_from_vipergirls_record(record)
        batch_name = self._batch_display_name(group)
        gallery_name = str(gallery.get("name") or batch_name)

        ctx = {
            "gallery_link": gal_link,
            "gallery_name": gallery_name,
            "gallery_id": gal_id,
            "cover_url": cover_url,
            "cover_count": len(self._cover_files_for_group(group)),
            "thumb_size": thumb_size,
            "batch_name": batch_name,
            "folder_size": file_handler.format_file_collection_size(group_files),
            "image_count": len(group_results),
            "service": svc,
            "thread_name": target_name if target_name != "Do Not Post" else "",
            "thread_id": thread_id,
            "upload_date": datetime.now().strftime("%Y-%m-%d"),
        }
        template_name = self._output_template_for_group(group)
        text = self.template_mgr.apply(template_name, ctx, group_results)
        if not str(text or "").strip():
            self.log(
                f"Warning: Output skipped for '{group.title}' because template "
                f"'{template_name}' produced no text."
            )
            self.add_activity(
                f'Skipped output for {group.title}: template "{template_name}" produced no text.',
                "warning",
            )
            self._skip_poster_for_group(group, "empty output")
            return

        need_links_txt = bool(self.settings.get("save_links", False))
        if svc == "imx.to" and self.var_imx_links.get():
            need_links_txt = True
        elif svc == config.PIXHOST_SERVICE_ID and self.var_pix_links.get():
            need_links_txt = True
        elif svc == "turboimagehost" and self.var_turbo_links.get():
            need_links_txt = True
        elif svc == "vipr.im" and self.var_vipr_links.get():
            need_links_txt = True

        safe_title = file_handler.sanitize_filename(group.title) or "Batch"
        save = _OutputSave(
            group=group,
            run_files=self.current_output_files,
            directory=getattr(self, "output_dir", "Output"),
            history_directory=self.central_history_path,
            stem=f"{safe_title}_{datetime.now():%Y%m%d_%H%M}",
            text=text,
            links="\n".join(r[0] for r in group_results) if need_links_txt else "",
        )
        self._write_output_files(save)
        if not save.path:
            self._skip_poster_for_group(group, "output could not be saved")
            if group.selected_thread and group.selected_thread != "Do Not Post":
                self.add_activity(
                    f"Auto-post skipped for {group.title}. After saving, post it manually.",
                    "warning",
                )
            return

        # Only the first attempt can post. A failed history or links write
        # must never cause the same text to be submitted a second time.
        tgt_thread = group.selected_thread
        if tgt_thread and tgt_thread != "Do Not Post":
            if self._upload_in_progress():
                not_queued = self.auto_poster.queue_post(
                    group.batch_index,
                    text,
                    tgt_thread,
                    batch_name=self._batch_display_name(group),
                )
                if not_queued:
                    self.add_activity(
                        f'ViperGirls post for "{self._batch_display_name(group)}" '
                        f"was not queued: {not_queued}.",
                        "warning",
                    )
                else:
                    message, level = self._vipergirls_queue_activity(group, tgt_thread)
                    self.add_activity(message, level)
            else:
                # The poster runs only for an upload session; a post queued
                # now would wait unseen for the next one.
                self.add_activity(
                    f'Output for "{self._batch_display_name(group)}" was not posted to '
                    f'"{tgt_thread}": the upload had already finished. '
                    "Use Schedule Post or post it manually.",
                    "warning",
                )

    def _record_saved_output(self, save: _OutputSave) -> None:
        name = os.path.basename(save.path)
        if save.report:
            self.log(f"Saved failed batch report: {save.path}")
            self.add_activity(f"Saved failed batch report: {name}.", "warning")
        else:
            self.log(f"Saved: {save.path}")
            self.add_activity(f"Saved output: {name}.", "success")

        # Recovering an older run via the File menu must not include its
        # text in the current run's Copy Output or Schedule for Later actions.
        if save.run_files is not self.current_output_files:
            return
        self.current_output_files.append(save.path)
        self.btn_open.configure(state="normal")
        if save.report:
            return
        self.lbl_eta.configure(text=f"Saved: {name}")
        self.copyable_output_files.append(save.path)
        if self.var_auto_copy.get():
            self.clipboard_buffer.append(save.text)
            try:
                pyperclip.copy("\n\n".join(self.clipboard_buffer))
                copied = True
                self.add_activity("Copied output to clipboard.", "success")
            except (OSError, pyperclip.PyperclipException) as exc:
                copied = False
                logger.warning(f"Could not copy to clipboard: {exc}")
                self.add_activity("Could not copy output to clipboard.", "warning")
            if self.current_completion_summary:
                self.current_completion_summary["copied_to_clipboard"] = copied

    def _write_output_files(self, save: _OutputSave) -> None:
        """Write only missing files. A retry never re-renders, uploads or posts."""
        tail = "_FAILED.txt" if save.report else ".txt"
        part = "batch report" if save.report else "output"
        try:
            if not save.path:
                save.path = write_new_text_file(save.directory, save.stem, tail, save.text)
                name = os.path.basename(save.path)
                save.stem = name[: -len(tail)]
                self._record_saved_output(save)

            if save.history_directory:
                part = "history"
                write_new_text_file(save.history_directory, save.stem, tail, save.text)
                save.history_directory = ""
            if save.links:
                part = "links"
                links_name = write_new_text_file(
                    save.directory, save.stem, "_links.txt", save.links
                )
                save.links = ""
                self.add_activity(f"Saved links file: {os.path.basename(links_name)}.", "success")
        except (OSError, UnicodeError) as exc:
            if save not in self._pending_output_saves:
                self._pending_output_saves.append(save)
            if save.run_files is self.current_output_files and save.group in self.groups:
                save.group.lbl_counts.configure(text="(Save failed)", text_color="#FFB340")
            message = f"Error writing {part} for {save.group.title}: {exc}"
            self.log(message)
            self.add_activity(message, "error")
            return

        if save in self._pending_output_saves:
            self._pending_output_saves.remove(save)
            if (
                save.run_files is self.current_output_files
                and save.group in self.groups
                and save.group.is_completed
            ):
                save.group.mark_complete()
            self.add_activity(f"Saved remaining files for {save.group.title}.", "success")

    def _retry_output_saves(self, group=None) -> None:
        if self._upload_in_progress():
            self.add_activity("Wait for the upload to finish before retrying saves.", "warning")
            return
        if not self._pending_output_saves:
            self.add_activity("There are no failed saves to retry.")
            return
        for save in list(self._pending_output_saves):
            if group is None or save.group is group:
                self._write_output_files(save)
        if not self._pending_output_saves:
            self.overall_progress.configure(progress_color="#34C759")
        self._show_outputs_in_completion_summary()

    def _output_template_for_group(self, group) -> str:
        """The group's template, or the default when it was renamed or deleted."""
        selected = str(getattr(group, "selected_template", "") or "")
        get_all_keys = getattr(self.template_mgr, "get_all_keys", None)
        if not callable(get_all_keys):
            return selected
        names = list(get_all_keys())
        if selected in names:
            return selected

        fallback = self._default_template_name(names)
        update = getattr(group, "update_template_names", None)
        if callable(update):
            update(names, fallback)
        else:
            group.selected_template = fallback
        self.add_activity(
            f'Template "{selected}" for {self._batch_display_name(group)} no longer exists; '
            f'used "{fallback}" instead.',
            "warning",
        )
        return fallback

    def _skip_poster_for_group(self, group, reason: Optional[str] = None) -> None:
        """Tell the AutoPoster this group will never post so later batches proceed."""
        target = group.selected_thread
        if not target or target == "Do Not Post":
            return
        poster = self.auto_poster
        batch_index = group.batch_index
        if poster is None or not isinstance(batch_index, int):
            return
        if reason is None:
            with self.lock:
                states = [self.file_widgets.get(fp, {}).get("state") for fp in group.files]
            reason = "upload cancelled" if "cancelled" in states else "upload failed"
        poster.skip(batch_index, reason)

    def generate_failed_group_output(self, group, failed_count: Optional[int] = None):
        self._skip_poster_for_group(group)
        res_map = self._upload_result_map()
        group_files = self._ordered_group_files_for_output(group)
        svc = config.normalize_service_id(self.settings.get("service", ""))

        try:
            from modules.file_handler import sanitize_filename

            batch_name = self._batch_display_name(group)
            safe_title = sanitize_filename(group.title) or "Batch"
            now = datetime.now()
            ts = now.strftime("%Y%m%d_%H%M")
            out_dir = getattr(self, "output_dir", "Output")

            lines = [
                f"Batch: {batch_name}",
                "Status: FAILED",
                f"Service: {svc or 'Unknown'}",
                f"Generated: {now.strftime('%Y-%m-%d %H:%M:%S')}",
            ]
            if failed_count is not None:
                lines.append(f"Failed uploads: {failed_count}")
            lines.extend(["", "Files:"])

            for fp in group_files:
                with self.lock:
                    row_data = dict(self.file_widgets.get(fp, {}))
                state = str(row_data.get("state") or "pending").strip().lower()
                error = str(row_data.get("error") or "").strip()
                name = os.path.basename(fp)
                if state == "success":
                    lines.append(f"- {name}: Uploaded")
                    viewer_url, thumb_url = res_map.get(fp, ("", ""))
                    if viewer_url:
                        lines.append(f"  URL: {viewer_url}")
                    if thumb_url:
                        lines.append(f"  Thumb: {thumb_url}")
                elif state == "failed":
                    lines.append(f"- {name}: FAILED")
                    lines.append(f"  Reason: {error or 'Upload failed without more detail.'}")
                elif state == "cancelled":
                    lines.append(f"- {name}: CANCELLED")
                else:
                    lines.append(f"- {name}: {state.title() or 'Pending'}")
                lines.append(f"  Path: {fp}")

            text = "\n".join(lines) + "\n"
            self._write_output_files(
                _OutputSave(
                    group=group,
                    run_files=self.current_output_files,
                    directory=out_dir,
                    history_directory=getattr(self, "central_history_path", ""),
                    stem=f"{safe_title}_{ts}",
                    text=text,
                    report=True,
                )
            )
        except Exception as e:
            self.log(f"Error writing failed batch report: {e}")
            self.add_activity(f"Error writing failed batch report: {e}", "error")

    def open_output_folder(self):
        if self.current_output_files:
            folder = os.path.dirname(os.path.abspath(self.current_output_files[0]))
            try:
                if platform.system() == "Windows":
                    os.startfile(folder)
                else:
                    subprocess.run(["xdg-open", folder], check=False, shell=False)
                logger.info(f"Opened output folder: {folder}")
            except Exception as e:
                logger.error(f"Failed to open output folder: {e}")
                messagebox.showerror(
                    "Error", f"Could not open output folder:\n{folder}\n\nError: {str(e)}"
                )
        else:
            logger.warning("No output files available to open folder")
            message = "No output files have been generated yet."
            self.lbl_eta.configure(text=message)
            self.add_activity(message, "warning")

    def retry_failed(self) -> None:
        if self._upload_in_progress():
            self.add_activity(
                "Wait for the current upload to finish before retrying failed files.", "warning"
            )
            return
        if self._import_in_progress():
            self.add_activity("Wait for the import to finish before retrying.", "warning")
            return
        cnt = 0
        with self.lock:
            for w in self.file_widgets.values():
                if w["state"] in ("failed", "cancelled"):
                    self._reset_row_for_retry(w)
                    cnt += 1
        if cnt:
            self.add_activity(f"Retrying {cnt} failed file(s).")
            self.start_upload()
        else:
            self.add_activity("No failed files to retry.", "warning")

    def _confirm_discard_unsaved_output(self, action: str) -> bool:
        if not self._pending_output_saves:
            return True
        return messagebox.askyesno(
            "Unsaved Output",
            f"{action} and discard unsaved files?\n\n"
            "Choose No to keep them and use File > Retry Failed Saves.",
            default="no",
        )

    def clear_list(self) -> None:
        if not self._confirm_discard_unsaved_output("Clear the list"):
            return
        if self.is_uploading and not self._finalizing:
            # Cancel exactly as Stop does: the sidecar aborts the batch and the
            # auto-poster stops. finish_upload will never run for the cleared
            # rows, so finalize the registered Pixhost galleries here.
            self.stop_upload()
            self._finalize_pixhost_galleries_in_background(list(self.pix_galleries_to_finalize))
        self._upload_generation += 1
        self.pix_galleries_to_finalize = []
        self.cancel_event.set()
        self._clear_import_work()
        self.is_uploading = False
        self._finalizing = False
        self.upload_count = 0
        self.upload_total = 0
        self.group_counter = 0
        self.current_output_files = []
        self.copyable_output_files = []
        self._pending_output_saves.clear()
        self.clipboard_buffer = []
        self.upload_run_files = set()
        for grp in self.groups:
            grp.destroy()
        self.groups.clear()
        with self.lock:
            self.file_widgets.clear()
        self.selected_files.clear()
        self.selection_anchor = None
        self.image_refs.clear()
        self.overall_progress.set(0)
        self.lbl_eta.configure(text="Cleared.")
        self._configure_stop_button(False)
        self.btn_open.configure(state="disabled")
        self._set_import_checks([])
        self._set_upload_checks([])
        self._set_completion_summary(None)
        self._refresh_queue_state()
        self.add_activity("Cleared upload queue.")

    def _clear_import_work(self) -> None:
        with self.lock:
            self.import_epoch += 1
            self.active_import_ids.clear()
            self.pending_filepaths.clear()
            self.pending_ui_rows.clear()
            self.pending_thumbnails.clear()
        try:
            while True:
                self.ui_queue.get_nowait()
        except queue.Empty:
            pass

    def _cleanup_orphaned_images(self):
        """Periodically clean up image references that are no longer in use."""
        with self.lock:
            # Keep only image refs that are still in file_widgets
            active_refs = set()
            for widget_data in self.file_widgets.values():
                img_ref = widget_data.get("image_ref")
                if img_ref:
                    active_refs.add(img_ref)

            # Remove orphaned refs using set intersection (O(n) instead of O(n²))
            self.image_refs &= active_refs

        # Schedule next cleanup in 30 seconds
        self.after(config.UI_CLEANUP_INTERVAL_MS, self._cleanup_orphaned_images)
