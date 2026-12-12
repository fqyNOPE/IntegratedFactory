"""Minimal PNG reader used by the client probe runner.

The runner must validate the screenshots the game writes without adding a
Python dependency: ``verification/run.py`` is started with whatever ``python``
is on PATH, so the checks here only use the standard library. Only what the
checks need is decoded: the pixel dimensions and the number of distinct
colours. The colour count is the blank-frame threshold of
``mindustry-verify/references/visual.md``: a window that is not in front still
produces a structurally valid PNG, but the whole frame is one colour.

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


def read(path):
    """Returns ``(width, height, colours)`` for one PNG file."""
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

    colours = set()
    previous = bytearray(stride)
    position = 0
    for _ in range(height):
        kind = raw[position]
        position += 1
        line = bytearray(raw[position:position + stride])
        position += stride
        _unfilter(kind, line, previous, channels)
        previous = line
        for x in range(width):
            start = x * channels
            colours.add(bytes(line[start:start + channels]))

    return width, height, len(colours)
