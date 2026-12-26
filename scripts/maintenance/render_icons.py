# SPDX-License-Identifier: MIT
"""Compile the editable SVG into the desktop icon assets used by package_app.py."""

from pathlib import Path
import struct

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).resolve().parents[2] / "packaging"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
# macOS has distinct entries for standard and Retina icons at the same pixel size.
ICNS_SIZES = {
    b"ic07": 128,
    b"ic08": 256,
    b"ic09": 512,
    b"ic10": 1024,
    b"ic11": 32,
    b"ic12": 64,
    b"ic13": 256,
    b"ic14": 512,
}


def render_png(svg, size):
    image = QImage(size, size, QImage.Format_RGBA8888)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        svg.render(painter)
    buffer = QBuffer()
    if not buffer.open(QIODevice.WriteOnly) or not image.save(buffer, "PNG"):
        raise OSError(f"Could not encode the {size}px icon")
    return bytes(buffer.data())


def windows_icon(frames):
    """Write an ICO directory followed by one transparent PNG per size."""
    entry = struct.Struct("<BBBBHHII")
    header = struct.pack("<HHH", 0, 1, len(ICO_SIZES))
    offset = len(header) + entry.size * len(ICO_SIZES)
    directory = bytearray(header)
    for size in ICO_SIZES:
        width = 0 if size == 256 else size
        length = len(frames[size])
        directory.extend(entry.pack(width, width, 0, 0, 1, 32, length, offset))
        offset += length
    return bytes(directory) + b"".join(frames[size] for size in ICO_SIZES)


def mac_icon(frames):
    """ICNS uses big-endian lengths which include the eight-byte chunk header."""

    def header(tag, payload):
        return struct.pack(">4sI", tag, len(payload) + 8)

    entries = [(header(tag, frames[size]), frames[size]) for tag, size in ICNS_SIZES.items()]
    toc = b"".join(key for key, _ in entries)
    body = header(b"TOC ", toc) + toc + b"".join(key + data for key, data in entries)
    return header(b"icns", body) + body


def main(output=ASSETS):
    svg = QSvgRenderer(str(ASSETS / "logo.svg"))
    if not svg.isValid():
        raise ValueError("Invalid logo.svg")
    sizes = sorted(set(ICO_SIZES).union(ICNS_SIZES.values()))
    frames = {size: render_png(svg, size) for size in sizes}
    (output / "logo.png").write_bytes(frames[512])
    (output / "logo.ico").write_bytes(windows_icon(frames))
    (output / "logo.icns").write_bytes(mac_icon(frames))


if __name__ == "__main__":
    main()
