"""Opt-in live check: create one IMX gallery with two synthetic images.

Run with the repository venv and --live. Loads the required IMX upload credentials
and API key from the OS keyring. Leaves the gallery for inspection; never deletes it.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import sys
import threading
import time


def verification_images(output, stamp):
    """Draw numbered images locally without requiring a display server."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter

    # Qt's offscreen plugin lacks system fonts on Windows. The native plugin
    # can draw to an image without showing a window.
    platform = "windows" if sys.platform == "win32" else "offscreen"
    app = QGuiApplication.instance() or QGuiApplication(
        ["smoke_imx_gallery", "-platform", platform]
    )
    font = app.font()
    font.setPixelSize(16)
    files = []
    for index in (1, 2):
        path = output / f"imx-verification-{stamp}-{index}.png"
        canvas = QImage(480, 240, QImage.Format_RGB32)
        canvas.fill(QColor(28, 54, 80))
        with QPainter(canvas) as painter:
            painter.setFont(font)
            painter.setPen(Qt.white)
            painter.drawText(
                32,
                90,
                416,
                150,
                Qt.AlignLeft | Qt.AlignTop,
                f"ConniesUploader gallery verification\nImage {index} of 2\n{stamp} UTC",
            )
        if not canvas.save(str(path)):
            raise OSError(f"Cannot write verification image: {path}")
        files.append(str(path))
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Authorize uploading two synthetic images to IMX",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required: this creates a real gallery on your IMX account")

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frontend"))
    import keyring
    from modules.upload_manager import UploadManager
    from modules.imx_api import require_upload_credentials

    creds = {
        "imx_api": keyring.get_password("ImageUploader:imx_api_key", "api"),
        "imx_user": keyring.get_password("ImageUploader:imx_username", "user"),
        "imx_pass": keyring.get_password("ImageUploader:imx_password", "pass"),
    }
    require_upload_credentials(creds)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    class Group:
        title = f"ConniesUploader verification {stamp}"
        gallery_id = ""
        gallery_service = ""

    group = Group()
    group.files = verification_images(output, stamp)

    progress, results = queue.Queue(), queue.Queue()
    manager = UploadManager(progress, results, threading.Event())
    records, errors = [], []
    completed = Counter()
    try:
        manager.start_batch(
            {group: group.files},
            {
                "service": "imx.to",
                "auto_gallery": True,
                "threads": 1,
                "imx_cover_count": 1,
            },
            creds,
        )
        deadline = time.monotonic() + 180
        while (
            len(records) < 2 or set(completed) != set(group.files)
        ) and time.monotonic() < deadline:
            try:
                path, url, thumbnail = results.get(timeout=0.5)
                records.append({"file": Path(path).name, "url": url, "thumbnail": thumbnail})
            except queue.Empty:
                pass
            while not progress.empty():
                kind, path, data = progress.get_nowait()
                if kind == "status":
                    if data == "Done":
                        completed[path] += 1
                    elif data == "Failed" or str(data).lower().startswith("error"):
                        errors.append(str(data))
            if errors:
                break
        report = {
            "gallery_name": group.title,
            "gallery_id": group.gallery_id,
            "gallery_url": getattr(group, "gallery_url", ""),
            "images": records,
            "completion_events": {Path(path).name: count for path, count in completed.items()},
            "errors": errors,
        }
        (output / f"imx-verification-{stamp}.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        print(json.dumps(report, indent=2), flush=True)
        if (
            errors
            or len(records) != 2
            or not all(item["url"] for item in records)
            or not group.gallery_id
            or completed != Counter(group.files)
        ):
            raise SystemExit(
                "Live verification incomplete. Inspect the report/account before retrying."
            )
    finally:
        manager.shutdown()
        manager.bridge.shutdown()


if __name__ == "__main__":
    main()
