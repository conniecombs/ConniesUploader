# SPDX-License-Identifier: MIT
"""Exercise the shipping Tk queue without starting accounts, workers or posting."""

import sys
from io import BytesIO
from itertools import islice
from types import SimpleNamespace

import customtkinter as ctk
from PIL import Image

from modules import config
from modules.ui.Main_Window.app import UploaderApp
from modules.widgets import ScrollableFrame


def gui_limits():
    """Reserve headroom instead of running Tk into a fatal native window error."""
    if sys.platform != "win32":
        return {}
    import ctypes
    import winreg

    # GetCurrentProcess() is the pointer-sized pseudo handle -1. The default
    # ctypes int conversion can give a zero resource count on 64-bit Windows.
    resources = ctypes.windll.user32.GetGuiResources
    resources.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    resources.restype = ctypes.c_uint32
    key = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Windows"
    limits = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as registry:
        for index, name in enumerate(("GDI", "USER")):
            try:
                quota = winreg.QueryValueEx(registry, name + "ProcessHandleQuota")[0]
            except FileNotFoundError:
                quota = 10_000
            count = resources(-1, index)
            if not count:
                raise RuntimeError(f"Cannot measure {name} objects")
            limits[name] = (count, quota)
    return limits


class TkBench:
    def __init__(self):
        # Build just the queue pane. UploaderApp.__init__ would also start the
        # real upload manager, credentials, tray and forum scheduler.
        app = self.app = UploaderApp.__new__(UploaderApp)
        ctk.CTk.__init__(app)
        app._init_runtime_state()
        app.overrideredirect(True)
        app.geometry("1000x650+30000+30000")
        app.settings = {}
        app.template_mgr = SimpleNamespace(get_all_keys=lambda: ["BBCode"])
        app.lbl_eta = ctk.CTkLabel(app, text="")
        app.overall_progress = ctk.CTkProgressBar(app)
        app.list_container = ScrollableFrame(app, width=600)
        app.list_container.pack(fill="both", expand=True)
        self.outputs = []
        app.generate_group_output = self.outputs.append
        self.errors = []
        app.report_callback_exception = lambda kind, error, tb: self.errors.append(error)
        app.bind("<<Probe>>", lambda event: self.probe())
        self.pump()

    def pump(self):
        self.app.update()
        if self.errors:
            raise self.errors[0]

    def send_probe(self, callback):
        self.probe = callback
        self.app.event_generate("<<Probe>>", when="tail")

    def begin_import(self, groups, previews):
        app = self.app
        self.previews = previews
        for title, paths in groups.items():
            group = app._create_group(title, refresh=False)
            app._enqueue_rows_for_group(paths, group, True, app.import_epoch)

    def import_tick(self):
        app = self.app
        for epoch, path, _, _ in islice(app.pending_ui_rows, config.UI_QUEUE_BATCH_SIZE):
            with Image.open(BytesIO(self.previews[path])) as image:
                app.ui_queue.put_nowait(("thumbnail", epoch, path, image.copy()))
        app._process_ui_queue()
        return not app.pending_ui_rows

    def loaded(self):
        return len(self.app.file_widgets)

    def first_visible(self):
        first = next(iter(self.app.file_widgets.values()))
        return first["thumbnail_label"].winfo_viewable() and first["image_ref"] is not None

    def start(self):
        app = self.app
        app.upload_total = self.loaded()
        for path, row in app.file_widgets.items():
            app._queue_batch(row["group"]).queue(path)
            row["state"] = "queued"
            row["status"].configure(text="Queued")

    def replay(self, events):
        app = self.app
        for kind, path, value in events:
            if kind == "result":
                app.result_queue.put_nowait((path, *value))
            else:
                app.progress_queue.put_nowait((kind, path, value, app._upload_generation))
        app._process_result_queue()
        app._process_progress_queue()

    def batches(self):
        app = self.app
        if self.outputs != app.groups or len(app.image_refs) != self.loaded():
            raise AssertionError("Missing Tk thumbnails or incorrect output callbacks")
        return [app._queue_batch(group) for group in app.groups]

    def close(self):
        self.app.destroy()
