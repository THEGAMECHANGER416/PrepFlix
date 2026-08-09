"""
Validates the shipped application icon.

The .ico is assembled by hand in `tools/make_icon.py` because Qt can only save one image
per file. Hand-rolled binary formats fail silently - Windows just shows a blank icon - so
the directory structure is parsed back and checked here.
"""

from __future__ import annotations

import struct

import pytest

from prepflix.assets import icon_path

EXPECTED_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)

# Must match tools/make_icon.py; entries at or above this size are embedded PNGs.
PNG_FROM_SIZE = 256

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

_HEADER = struct.Struct("<HHH")
_ENTRY = struct.Struct("<BBBBHHII")


@pytest.fixture(scope="module")
def icon_bytes() -> bytes:
    path = icon_path()
    assert path is not None, "run tools/make_icon.py to generate the icon"
    return path.read_bytes()


@pytest.fixture(scope="module")
def entries(icon_bytes: bytes) -> list[tuple[int, int, int]]:
    """Parsed directory as (size, byte length, byte offset)."""
    reserved, kind, count = _HEADER.unpack_from(icon_bytes, 0)
    assert reserved == 0
    assert kind == 1, "type must be 1 for an icon, 2 would be a cursor"

    parsed = []
    for index in range(count):
        width, _, _, _, planes, bits, length, offset = _ENTRY.unpack_from(
            icon_bytes, _HEADER.size + index * _ENTRY.size
        )
        assert planes == 1
        assert bits == 32
        # A dimension of 256 is stored as 0, since the field is a single byte.
        parsed.append((width or 256, length, offset))
    return parsed


def test_every_expected_size_is_present(entries: list[tuple[int, int, int]]) -> None:
    assert tuple(size for size, _, _ in entries) == EXPECTED_SIZES


def test_each_image_lies_inside_the_file(
    entries: list[tuple[int, int, int]], icon_bytes: bytes
) -> None:
    for size, length, offset in entries:
        assert offset + length <= len(icon_bytes), f"{size}px entry runs past the end"


def test_images_do_not_overlap(entries: list[tuple[int, int, int]]) -> None:
    ordered = sorted((offset, length) for _, length, offset in entries)
    for (offset, length), (next_offset, _) in zip(ordered, ordered[1:], strict=False):
        assert offset + length <= next_offset


def test_dib_entries_are_the_size_their_header_implies(
    entries: list[tuple[int, int, int]],
) -> None:
    """Sizes below 256 are raw DIBs, whose length is fully determined by the dimensions."""
    for size, length, _ in entries:
        if size >= PNG_FROM_SIZE:
            continue
        mask_stride = ((size + 31) // 32) * 4
        expected = 40 + size * size * 4 + mask_stride * size
        assert length == expected, f"{size}px entry is {length} bytes, expected {expected}"


def test_the_largest_entry_is_an_embedded_png(
    entries: list[tuple[int, int, int]], icon_bytes: bytes
) -> None:
    """
    256px entries are PNG by convention, and some readers reject a DIB at that size and
    silently serve the next size down instead.
    """
    for size, length, offset in entries:
        if size < PNG_FROM_SIZE:
            continue
        assert icon_bytes[offset : offset + 8] == PNG_SIGNATURE, f"{size}px entry is not a PNG"
        assert length < size * size * 4, "a PNG entry should be smaller than raw pixels"


def test_qt_can_decode_every_size_back() -> None:
    """
    A structurally valid file that no image library accepts would still be useless.

    QImageReader is used rather than QIcon because decoding needs no QGuiApplication,
    which keeps this in the fast unit suite.
    """
    from PySide6.QtGui import QImageReader

    path = icon_path()
    assert path is not None

    reader = QImageReader(str(path))
    assert reader.imageCount() == len(EXPECTED_SIZES), reader.errorString()

    decoded = []
    for index in range(reader.imageCount()):
        assert reader.jumpToImage(index)
        image = reader.read()
        assert not image.isNull(), f"image {index}: {reader.errorString()}"
        assert image.width() == image.height()
        decoded.append(image.width())

    assert sorted(decoded) == sorted(EXPECTED_SIZES)
