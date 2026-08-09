"""
Generates the PrepFlix application icon.

The mark is a play triangle with a clean diagonal slice taken out of it - a video, with a
cut made in it. Everything is drawn with QPainter rather than shipped as opaque binary art,
so the logo has readable source and can be re-tuned by editing numbers here.

Small sizes drop the slice. At 16px the gap would be under a pixel wide and would read as a
rendering artefact rather than a deliberate cut, so those sizes render a solid triangle.

    uv run python tools/make_icon.py

Writes `src/prepflix/resources/prepflix.ico` (multi-resolution) and a PNG preview.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QTransform,
)

# All geometry is authored on a 1024x1024 canvas and scaled down per size.
CANVAS = 1024.0

BACKGROUND_TOP = QColor("#5c9bff")
BACKGROUND_BOTTOM = QColor("#2350c9")
MARK = QColor("#ffffff")

CORNER_RADIUS = 0.225
TRIANGLE = ((362.0, 262.0), (362.0, 762.0), (748.0, 512.0))
TRIANGLE_ROUNDING = 46.0

# Angled through the middle rather than near the apex: a cut that clips the point leaves a
# thin sliver and reads as damage, whereas this leaves two substantial, deliberate pieces.
CUT_ANGLE_DEG = -30.0
CUT_WIDTH = 62.0
CUT_CENTRE = (470.0, 512.0)

# Below this pixel size the slice is thinner than a pixel, so it is omitted.
DETAIL_THRESHOLD = 32

ICON_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)

# At and above this size, entries are embedded PNGs rather than DIBs. This is the standard
# convention and cuts the file from ~365KB to ~118KB; some icon readers also refuse a
# 256x256 DIB entry and quietly serve the next size down instead.
PNG_FROM_SIZE = 256


def build_triangle() -> QPainterPath:
    """The play mark, with its corners rounded by stroking and uniting the outline."""
    path = QPainterPath(QPointF(*TRIANGLE[0]))
    for point in TRIANGLE[1:]:
        path.lineTo(QPointF(*point))
    path.closeSubpath()

    stroker = QPainterPathStroker()
    stroker.setWidth(TRIANGLE_ROUNDING)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    return path.united(stroker.createStroke(path))


def build_cut() -> QPainterPath:
    """A wide rotated band; subtracting it from the mark is what makes the slice."""
    band = QPainterPath()
    band.addRect(QRectF(-CANVAS, -CUT_WIDTH / 2, CANVAS * 3, CUT_WIDTH))

    transform = QTransform()
    transform.translate(*CUT_CENTRE)
    transform.rotate(CUT_ANGLE_DEG)
    return transform.map(band)


def render(size: int) -> QImage:
    """Draw the icon at one pixel size."""
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / CANVAS, size / CANVAS)

    gradient = QLinearGradient(0.0, 0.0, CANVAS * 0.45, CANVAS)
    gradient.setColorAt(0.0, BACKGROUND_TOP)
    gradient.setColorAt(1.0, BACKGROUND_BOTTOM)

    backdrop = QPainterPath()
    radius = CANVAS * CORNER_RADIUS
    backdrop.addRoundedRect(QRectF(0.0, 0.0, CANVAS, CANVAS), radius, radius)
    painter.fillPath(backdrop, gradient)

    mark = build_triangle()
    if size >= DETAIL_THRESHOLD:
        mark = mark.subtracted(build_cut())
    painter.fillPath(mark, MARK)
    painter.end()

    return image


def _png_entry(image: QImage) -> bytes:
    """One icon image as an embedded PNG, the conventional encoding for 256px entries."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(buffer.data())


def _dib_entry(image: QImage) -> bytes:
    """
    One icon image as a bottom-up 32-bit DIB.

    Used for every size below 256, where DIB has the widest compatibility.
    """
    size = image.width()
    header = struct.pack(
        "<IiiHHIIiiII",
        40,          # biSize
        size,        # biWidth
        size * 2,    # biHeight - doubled because the AND mask counts too
        1,           # biPlanes
        32,          # biBitCount
        0,           # biCompression (BI_RGB)
        0,           # biSizeImage
        0, 0, 0, 0,  # resolution and palette fields, unused for 32-bit
    )

    # Qt stores Format_ARGB32 as 0xAARRGGBB, which on little-endian is already B,G,R,A.
    stride = image.bytesPerLine()
    pixels = bytes(image.constBits())
    rows = [pixels[y * stride : y * stride + size * 4] for y in range(size)]

    # The AND mask is unused because the alpha channel carries transparency, but the
    # format still requires it, padded to a 4-byte boundary per row.
    mask_stride = ((size + 31) // 32) * 4
    mask = b"\x00" * (mask_stride * size)

    return header + b"".join(reversed(rows)) + mask


def write_ico(images: list[QImage], destination: Path) -> None:
    """Assemble a multi-resolution .ico. Qt can only save one image per file, so do it here."""
    entries = [
        _png_entry(image) if image.width() >= PNG_FROM_SIZE else _dib_entry(image)
        for image in images
    ]

    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = len(header) + 16 * len(entries)

    directory = b""
    for image, entry in zip(images, entries, strict=True):
        size = image.width()
        # A dimension of 256 is encoded as 0, which is why the byte is masked.
        directory += struct.pack(
            "<BBBBHHII", size & 0xFF, size & 0xFF, 0, 0, 1, 32, len(entry), offset
        )
        offset += len(entry)

    destination.write_bytes(header + directory + b"".join(entries))


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    resources = root / "src" / "prepflix" / "resources"
    resources.mkdir(parents=True, exist_ok=True)

    images = [render(size) for size in ICON_SIZES]

    ico = resources / "prepflix.ico"
    write_ico(images, ico)
    print(f"wrote {ico} ({ico.stat().st_size // 1024} KB, {len(ICON_SIZES)} sizes)")

    preview = resources / "prepflix.png"
    render(512).save(str(preview))
    print(f"wrote {preview}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
