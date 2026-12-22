# SPDX-License-Identifier: MIT
"""Compile the editable SVG into the desktop icon assets used by package_app.py."""

from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ASSETS = Path(__file__).resolve().parents[2] / "packaging"


def render(svg, size):
    image = QImage(size, size, QImage.Format_RGBA8888)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        svg.render(painter)
    return Image.frombytes("RGBA", (size, size), bytes(image.constBits()))


def main():
    svg = QSvgRenderer(str(ASSETS / "logo.svg"))
    if not svg.isValid():
        raise ValueError("Invalid logo.svg")
    sizes = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
    icons = {n: render(svg, n) for n in (*sizes, 512, 1024)}
    icons[512].save(ASSETS / "logo.png")
    icons[256].save(
        ASSETS / "logo.ico",
        sizes=[(n, n) for n in sizes],
        append_images=[icons[n] for n in sizes[:-1]],
    )
    icons[1024].save(ASSETS / "logo.icns", append_images=list(icons.values()))


if __name__ == "__main__":
    main()
