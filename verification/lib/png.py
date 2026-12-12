"""Minimal PNG reader used by the client probe runner.

The runner must validate the screenshots the game writes without adding a
Python dependency: ``verification/run.py`` is started with whatever ``python``
is on PATH, so the checks here only use the standard library. Only what the
checks need is decoded: the pixel dimensions, the number of distinct colours
and, for the before/after comparisons, the pixels of a region. The colour count
is the blank-frame threshold of ``mindustry-verify/references/visual.md``: a
window that is not in front still produces a structurally valid PNG, but the
whole frame is one colour.

Supported: 8-bit greyscale, RGB, greyscale+alpha and RGBA, non-interlaced,
which covers ``PixmapIO.writePng`` (RGBA) and most other encoders.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

SIGNATURE = b"\x89PNG\r\n\x1a\n"
# colour type -> channels per pixel
CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}


class PngError(RuntimeError):
    """The file is not a PNG this reader can decode."""


def _chunks(data):
    position = len(SIGNATURE)
    while position + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        position += 8
        body = data[position:position + length]
        position += length + 4  # skip the CRC
        yield kind, body
        if kind == b"IEND":
            return


def _unfilter(kind, line, previous, bpp):
    if kind == 0:
        return
    if kind == 1:
        for index in range(bpp, len(line)):
            line[index] = (line[index] + line[index - bpp]) & 0xFF
    elif kind == 2:
        for index in range(len(line)):
            line[index] = (line[index] + previous[index]) & 0xFF
    elif kind == 3:
        for index in range(len(line)):
            left = line[index - bpp] if index >= bpp else 0
            line[index] = (line[index] + ((left + previous[index]) >> 1)) & 0xFF
    elif kind == 4:
        for index in range(len(line)):
            left = line[index - bpp] if index >= bpp else 0
            up = previous[index]
            upper_left = previous[index - bpp] if index >= bpp else 0
            estimate = left + up - upper_left
            pa = abs(estimate - left)
            pb = abs(estimate - up)
            pc = abs(estimate - upper_left)
            if pa <= pb and pa <= pc:
                predictor = left
            elif pb <= pc:
                predictor = up
            else:
                predictor = upper_left
            line[index] = (line[index] + predictor) & 0xFF
    else:
        raise PngError(f"unsupported PNG filter {kind}")


class Image:
    """The decoded pixels of one PNG, first row (top of the picture) first.

    ``pixel(x, y)`` returns an ``(r, g, b)`` tuple whatever the source colour
    type is, so the region checks do not care whether the encoder wrote RGB,
    RGBA or greyscale.
    """

    def __init__(self, path, width, height, channels, data):
        self.path = Path(path)
        self.width = width
        self.height = height
        self.channels = channels
        self.data = data

    def pixel(self, x, y):
        offset = (y * self.width + x) * self.channels
        if self.channels in (1, 2):
            value = self.data[offset]
            return value, value, value
        return self.data[offset], self.data[offset + 1], self.data[offset + 2]

    def colours(self):
        """Returns the set of distinct pixel byte strings, the blank-frame threshold."""
        stride = self.channels
        return {bytes(self.data[offset:offset + stride]) for offset in range(0, len(self.data), stride)}

    def contains(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height


def load(path):
    """Decodes one PNG into an :class:`Image`."""
    path = Path(path)
    data = path.read_bytes()
    if not data.startswith(SIGNATURE):
        raise PngError(f"{path} does not start with the PNG signature")

    header = None
    payload = bytearray()
    for kind, body in _chunks(data):
        if kind == b"IHDR":
            header = body
        elif kind == b"IDAT":
            payload += body
    if header is None:
        raise PngError(f"{path} has no IHDR chunk")
    if len(header) < 13:
        raise PngError(f"{path} has a truncated IHDR chunk")

    width, height, depth, colour_type, _, _, interlace = struct.unpack(">IIBBBBB", header[:13])
    if width == 0 or height == 0:
        raise PngError(f"{path} has a zero pixel dimension: {width}x{height}")
    if depth != 8 or interlace != 0:
        raise PngError(f"{path} is {depth}-bit with interlace {interlace}; only 8-bit non-interlaced is supported")
    channels = CHANNELS.get(colour_type)
    if channels is None:
        raise PngError(f"{path} uses unsupported PNG colour type {colour_type}")
    if not payload:
        raise PngError(f"{path} has no IDAT data")

    try:
        raw = zlib.decompress(bytes(payload))
    except zlib.error as error:
        raise PngError(f"{path} has invalid image data: {error}") from None

    stride = width * channels
    if len(raw) < height * (stride + 1):
        raise PngError(f"{path} image data is shorter than {width}x{height} pixels")

    pixels = bytearray(width * height * channels)
    previous = bytearray(stride)
    position = 0
    for row in range(height):
        kind = raw[position]
        position += 1
        line = bytearray(raw[position:position + stride])
        position += stride
        _unfilter(kind, line, previous, channels)
        previous = line
        start = row * stride
        pixels[start:start + stride] = line

    return Image(path, width, height, channels, pixels)


def read(path):
    """Returns ``(width, height, colours)`` for one PNG file."""
    image = load(path)
    return image.width, image.height, len(image.colours())


def region_difference(first, second, rect, threshold=12):
    """Compares two images inside one ``(x, y, width, height)`` rectangle.

    Both images must have the same size. A pixel counts as different when the
    sum of the absolute red, green and blue differences exceeds ``threshold``,
    which ignores the one-step noise of an unchanged sprite while keeping a
    low-alpha glow visible.

    Returns ``(differences, (min_x, min_y, max_x, max_y))`` where the rectangle
    is the bounding box of the differing pixels in absolute image coordinates,
    or ``None`` when nothing differs.
    """
    if (first.width, first.height) != (second.width, second.height):
        raise PngError(
            f"{first.path} and {second.path} have different sizes: "
            f"{first.width}x{first.height} vs {second.width}x{second.height}"
        )

    x, y, width, height = rect
    min_x = min_y = None
    max_x = max_y = -1
    differences = 0
    for row in range(max(y, 0), min(y + height, first.height)):
        for column in range(max(x, 0), min(x + width, first.width)):
            left = first.pixel(column, row)
            right = second.pixel(column, row)
            if abs(left[0] - right[0]) + abs(left[1] - right[1]) + abs(left[2] - right[2]) > threshold:
                differences += 1
                if min_x is None or column < min_x:
                    min_x = column
                if min_y is None or row < min_y:
                    min_y = row
                if column > max_x:
                    max_x = column
                if row > max_y:
                    max_y = row
    if differences == 0:
        return 0, None
    return differences, (min_x, min_y, max_x, max_y)
