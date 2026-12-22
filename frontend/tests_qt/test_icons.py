# SPDX-License-Identifier: MIT
"""Check the multi-resolution application icons using Qt's native decoders."""

from pathlib import Path
import runpy

from PySide6.QtCore import QSize
from PySide6.QtGui import QImageReader


def test_render_desktop_icons(tmp_path):
    root = Path(__file__).resolve().parents[2]
    renderer = runpy.run_path(str(root / "scripts/maintenance/render_icons.py"))
    renderer["main"](tmp_path)

    for name, sizes in (
        ("logo.png", [512]),
        ("logo.ico", [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]),
        ("logo.icns", [32, 64, 128, 256, 256, 512, 512, 1024]),
    ):
        reader = QImageReader(str(tmp_path / name))
        assert reader.imageCount() == len(sizes), reader.errorString()
        decoded = []
        for index in range(len(sizes)):
            if index:
                assert reader.jumpToImage(index)
            frame = reader.read()
            assert not frame.isNull(), reader.errorString()
            assert frame.size() == QSize(frame.width(), frame.width())
            assert frame.pixelColor(0, 0).alpha() == 0
            assert frame.pixelColor(frame.width() // 2, frame.height() // 2).alpha() == 255
            decoded.append(frame.width())
        assert sorted(decoded) == sizes
