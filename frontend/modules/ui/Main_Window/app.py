# SPDX-License-Identifier: MIT
# Copyright (c) 2025 conniecombs

"""Main application class assembled from focused Main_Window mixins."""

from .common import (  # noqa: F401
    DND_FILES,
    DragDropMixin,
    Image,
    ImageTk,
    TkinterDnD,
    ctk,
    config,
    logger,
    deque,
    os,
    queue,
    sys,
    tk,
    threading,
    time,
    ThreadPoolExecutor,
    UploadManager,
    SettingsManager,
    TemplateManager,
    CredentialsManager,
    AutoPoster,
    viper_client,
    viper_storage,
)
from .cover_helpers import CoverHelpersMixin
from .diagnostics import DiagnosticsMixin
from .file_queue import FileQueueMixin
from .gallery_actions import GalleryActionsMixin
from .layout import LayoutMixin
from .menu_actions import MenuActionsMixin
from .posting import PostingMixin
from .queue_events import QueueEventsMixin
from .runtime import RuntimeMixin
from .settings import SettingsMixin
from .upload_checks import UploadChecksMixin


class UploaderApp(
    MenuActionsMixin,
    GalleryActionsMixin,
    LayoutMixin,
    SettingsMixin,
    FileQueueMixin,
    UploadChecksMixin,
    CoverHelpersMixin,
    PostingMixin,
    QueueEventsMixin,
    RuntimeMixin,
    DiagnosticsMixin,
    ctk.CTk,
    TkinterDnD.DnDWrapper,
    DragDropMixin,
):
    def __init__(self) -> None:
        """Initialize the uploader application."""
        super().__init__()
        # Plain state first: every later step (and any Tk callback they
        # trigger, such as WM_DELETE_WINDOW) can rely on these attributes.
        self._init_runtime_state()
        self.TkdndVersion = TkinterDnD._require(self)
        self._init_window()
        self._init_variables()
        self._init_state()
        self._init_managers()
        self._init_ui()
        self._load_startup_file()

    def _init_window(self):
        """Initialize window properties (title, size, icon)."""
        self.title(f"Connie's Uploader {config.APP_VERSION}")
        self.geometry("1250x850")
        self.minsize(1050, 720)

        # Close hides to the tray when the tray icon is running; otherwise it
        # must shut down, or the process would linger invisibly.
        self.protocol("WM_DELETE_WINDOW", self._on_close_request)

        try:
            ico_path = config.resource_path("logo.ico")
            png_path = config.resource_path("logo.png")
            if os.path.exists(ico_path):
                try:
                    self.iconbitmap(ico_path)
                except Exception:
                    pass
            elif os.path.exists(png_path):
                self.iconphoto(True, ImageTk.PhotoImage(Image.open(png_path)))
        except Exception as e:
            logger.warning(f"Icon load warning: {e}")

    def _init_runtime_state(self) -> None:
        """Initialize plain-Python application state.

        No Tk variables, widgets, or threads are created here, so the test
        factory (``tests/app_factory.make_app``) calls this same method on an
        ``UploaderApp`` built with ``__new__``. Production and tests therefore
        share one set of defaults, and mixin code can read these attributes
        directly instead of probing ``self.__dict__``.
        """
        self._last_global_thread_limit_value = config.DEFAULT_THREAD_COUNT

        # Queues for thread communication
        self.progress_queue = queue.Queue(maxsize=1000)
        self.ui_queue = queue.Queue(maxsize=config.UI_QUEUE_MAXSIZE)
        self.result_queue = queue.Queue(maxsize=1000)
        self.cancel_event = threading.Event()
        self.lock = threading.Lock()

        # Background services, created in _init_variables / _init_managers.
        self.import_executor = None
        self.thumb_executor = None
        self.upload_manager = None
        self.auto_poster = None
        self.system_tray = None
        self.viper_scheduler = None

        # UI state
        self.file_widgets = {}
        self._dirty_groups = None
        self.saved_threads_data = {}
        self.groups = []
        self.import_epoch = 0
        self.import_counter = 0
        self.active_import_ids = set()
        self.pending_filepaths = set()
        self.pending_ui_rows = deque()
        self.pending_thumbnails = {}
        self.results = []
        self.activity_events = []
        self.activity_panel_user_hidden = False
        self.preflight_issues = []
        self.preflight_action_files = []
        self.preflight_action_file_issue_texts = []
        self.preflight_action_folders = []
        self.preflight_action_viper_targets = False
        self.preflight_detail_lines = []
        self.import_check_issues = []
        self.image_refs = set()  # Using set for O(1) add/remove operations
        self.clipboard_buffer = []
        self.upload_total = 0
        self.upload_count = 0
        self.is_uploading = False
        self._finalizing = False
        # Start, rollback and Clear List invalidate statuses and finalizers
        # that still belong to a previous upload.
        self._upload_generation = 0
        self.current_output_files = []
        self.copyable_output_files = []
        self._pending_output_saves = []
        # Files queued by the most recent Start; the completion summary counts
        # only these.
        self.upload_run_files = set()
        self.current_completion_summary = None
        self.pix_galleries_to_finalize = []
        self.output_dir = "Output"
        self._template_recovery_notice_shown = False

        # Batch/Group tracking
        self.group_counter = 0

        # Drag & Drop state
        self.drag_data = {"item": None, "type": None, "y_start": 0, "widget_start": None}
        self.selected_files = set()
        self.selection_anchor = None
        self.highlighted_row = None

        # Service-specific state
        self.vipr_galleries_map = {}
        self.selected_gallery_by_service = {}

    def _init_variables(self):
        """Initialize Tk variables and executors."""
        self.menu_thread_var = tk.IntVar(value=5)
        self.var_show_previews = tk.BooleanVar(value=True)
        self.var_separate_batches = tk.BooleanVar(value=False)
        self.var_appearance_mode = tk.StringVar(value="System")
        self.import_executor = ThreadPoolExecutor(max_workers=config.IMPORT_WORKERS)
        self.thumb_executor = ThreadPoolExecutor(max_workers=config.THUMBNAIL_WORKERS)

    def _init_state(self):
        """Initialize Tk-backed state (needs a live interpreter)."""
        self.context_menu = tk.Menu(self, tearoff=0)

    def _init_managers(self):
        """Initialize manager objects and background workers."""
        self.settings_mgr = SettingsManager()
        self.settings = self.settings_mgr.load()

        # Configure sidecar worker count before it's started
        from modules.sidecar import SidecarBridge

        worker_count = self.settings.get("global_worker_count", 8)
        SidecarBridge.set_worker_count(worker_count)

        self.template_mgr = TemplateManager()
        self.upload_manager = UploadManager(
            self.progress_queue, self.result_queue, self.cancel_event
        )

        self._load_credentials()
        # Central history directory
        self.central_history_path = os.path.join(
            os.path.expanduser("~"), ".conniesuploader", "history"
        )
        if not os.path.exists(self.central_history_path):
            os.makedirs(self.central_history_path)

        self.saved_threads_data = viper_storage.load_saved_threads()

        # Initialize AutoPoster
        # The provider keeps the poster current after credentials are changed.
        # Posts that will not be sent are reported in the activity panel.
        self.auto_poster = AutoPoster(
            lambda: self.creds,
            self.saved_threads_data,
            notify=self._queue_activity_from_worker,
        )

        # System Tray Integration
        from modules.ui.system_tray import SystemTrayManager

        self.system_tray = SystemTrayManager(self)
        self.system_tray.start()

        # Start Python-owned ViperGirls scheduled posting.
        self.scheduler_queue = queue.Queue()
        self.viper_scheduler = viper_client.ViperGirlsPostScheduler(
            lambda: self.creds,
            self.scheduler_queue,
        )
        self.viper_scheduler.start()
        self._process_scheduler_events()

    def _process_scheduler_events(self):
        try:
            while True:
                event = self.scheduler_queue.get_nowait()
                if event.get("type") == "scheduled_post_completed":
                    status = event.get("status")
                    msg = event.get("msg")
                    post_data = event.get("data", {})
                    thread_name = post_data.get("thread_name", "Unknown Thread")
                    if status == "posted":
                        self.add_activity(
                            f"Scheduled post to '{thread_name}' succeeded.", "success"
                        )
                    else:
                        self.add_activity(
                            f"Scheduled post to '{thread_name}' failed: {msg}", "error"
                        )
        except queue.Empty:
            pass
        self.after(1000, self._process_scheduler_events)

    def _init_ui(self):
        """Initialize user interface (menu, layout, drag-and-drop)."""
        self._create_menu()
        self._create_layout()
        self._apply_settings()
        self.bind_all("<Delete>", self._delete_selected_from_key)
        self.bind_all("<BackSpace>", self._delete_selected_from_key)
        self.bind_all("<c>", self._toggle_selected_cover_from_key)
        self.bind_all("<C>", self._toggle_selected_cover_from_key)
        self.after(250, self._show_template_recovery_notice)
        self.after(300, self._show_settings_recovery_notice)

        # Register drag-and-drop on main window
        self.drop_target_register(DND_FILES)
        self.dnd_bind("<<Drop>>", self.drop_files)
        self.bind("<Button-1>", self._clear_highlights, add="+")

        # CRITICAL FIX: Register drag-and-drop on scrollable containers with delay
        # CustomTkinter's scrollable frames use internal canvases that capture drop events
        # We need to register drop targets on these canvases after they're fully initialized
        # Using after() ensures the widget tree is complete before registration
        self.after(config.UI_DROP_TARGET_DELAY_MS, self._register_drop_targets)

    def _register_drop_targets(self):
        """
        Register drag-and-drop targets on scrollable frames.

        CustomTkinter scrollable frames use internal canvases that capture mouse events,
        including drag-and-drop. We need to explicitly register these canvases as drop
        targets and bind the drop handler to them.

        This method should be called with a delay (via after()) to ensure widgets are
        fully initialized before registration.
        """
        logger.info("Registering drop targets on scrollable containers...")

        # Force widget tree to update before registration
        self.update_idletasks()

        # Register drop target on the main file list container
        if hasattr(self.list_container, "_parent_canvas"):
            try:
                canvas = self.list_container._parent_canvas
                if canvas:
                    canvas.drop_target_register(DND_FILES)
                    canvas.dnd_bind("<<Drop>>", self.drop_files)
                    logger.info(f"✓ Registered drop target on list_container canvas: {canvas}")
                else:
                    logger.warning("list_container._parent_canvas is None")
            except Exception as e:
                logger.error(
                    f"✗ Could not register drop target on list_container: {e}", exc_info=True
                )
        else:
            logger.warning("list_container does not have _parent_canvas attribute")

        # Register drop target on the settings scrollable frame
        if hasattr(self.settings_frame_container, "_parent_canvas"):
            try:
                canvas = self.settings_frame_container._parent_canvas
                if canvas:
                    canvas.drop_target_register(DND_FILES)
                    canvas.dnd_bind("<<Drop>>", self.drop_files)
                    logger.info(
                        f"✓ Registered drop target on settings_frame_container canvas: {canvas}"
                    )
                else:
                    logger.warning("settings_frame_container._parent_canvas is None")
            except Exception as e:
                logger.error(
                    f"✗ Could not register drop target on settings_frame_container: {e}",
                    exc_info=True,
                )
        else:
            logger.warning("settings_frame_container does not have _parent_canvas attribute")

        logger.info("Drop target registration complete")

    def _load_startup_file(self):
        """Load file from command line argument if provided."""
        if len(sys.argv) > 1 and os.path.exists(sys.argv[1]):
            self.after(500, lambda: self._process_files([sys.argv[1]]))

        # Start UI update loop
        self.after(config.UI_UPDATE_INTERVAL_MS, self.update_ui_loop)

        # Start periodic image cleanup to prevent memory leaks
        self.after(config.UI_CLEANUP_INTERVAL_MS, self._cleanup_orphaned_images)

    def _on_close_request(self) -> None:
        """Hide to the system tray when it is available, else shut down."""
        if self.system_tray is not None and self.system_tray.is_available():
            self.withdraw()
            return
        self.graceful_shutdown()

    def _load_credentials(self):
        """Load credentials from system keyring using CredentialsManager."""
        self.creds = CredentialsManager.load_all_credentials()
        if hasattr(self, "lbl_host_readiness"):
            self._refresh_host_readiness()


if __name__ == "__main__":
    app = UploaderApp()
    app.mainloop()
