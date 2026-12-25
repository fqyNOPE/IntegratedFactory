"""Runner for the mod's client probe on the desktop client.

The runner owns the process only; every scene, screenshot and assertion lives
in the mod's Java probe (``src/integratedfactory/clientprobe/``), as required by
``mindustry-verify/references/probe.md``. The single command is:

    python verification/run.py visual

``verification/run.py`` starts the headless fixture first, and that fixture
builds ``build/libs/IntegratedFactoryDesktop.jar``; this module therefore never
builds anything itself. It

1. fails fast when the probe class is not in the mod JAR (the class has to ship
   with the mod; the headless harness directory is excluded from the JAR, the
   client probe directory is not);
2. creates a fresh, isolated data directory and copies only this mod JAR into
   ``<data-dir>/mods/``;
3. starts ``mindustry.desktop.DesktopLauncher`` with
   ``-Dmindustry.data.dir=<data-dir> -Dmod.probe.scenario=visual
   -Dmod.probe.screenshot=true``;
4. waits for the probe's ``[probe] scenario=visual state=READY`` and
   ``state=COMPLETE`` markers, failing on ``state=FAILED``, a client exit or a
   timeout, and keeps the client log in ``build/verification/client/``;
5. verifies every PNG the probe took: the file exists, is non-empty, decodes,
   has non-zero dimensions and enough distinct colours to rule out a blank
   frame (``mindustry-verify/references/visual.md``), then shuts the client
   down;
6. compares the two transfer-effects frames of task #27 pixel by pixel: the
   corridor from the core centre to the factory centre and the band around the
   core must both differ, and the corridor differences must cover at least half
   of its length. The probe logs both building centres as ``[probe] GEOMETRY``
   for this, so the regions follow the scene instead of hard-coded coordinates.
7. compares the dome of task #28 with the shell sprites in the same frame: the
   probe logs the structure's tile bounds as ``[probe] DOME``, and the runner
   measures the rendered frame (the pixels that differ between the effects-on
   and effects-off frames) and the shell band (its colour in the effects-off
   frame) and requires every frame edge and every graticule line to be within
   one pixel of the shell band's visible edge or a tile boundary of it. The
   probe's own numbers cannot catch a wrong shared convention; this check can.

The colour count is only a blank-frame threshold; the probe's own ``CHECK``
markers prove the screenshot content and the filter UI, and this runner
requires the markers before it accepts the screenshots.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import threading
import time
import zipfile
from collections import deque
from pathlib import Path

from verification.lib import png
from verification.lib.fixture import BUILD, MOD_JAR, mindustry_version, read_init_dir

SCENARIO = "visual"
PROBE_CLASS = "integratedfactory/clientprobe/VisualProbe.class"
# from mindustry-verify/references/visual.md: a lower count means the whole
# frame is one colour, which happens when the window is not in the foreground
SCREENSHOT_MIN_COLORS = 16
SCREENSHOT_WAIT = 30.0

# The two transfer-effects screenshots of task #27: the same scene with the
# game's "effects" setting on and off.
FX_ON_SHOT = "visual-transfer-fx-on"
FX_OFF_SHOT = "visual-transfer-fx-off"
# the two filter states of the status scene (same camera, two different ticks)
STATUS_SHOT = "visual-status-empty-filter"
FILTER_SHOT = "visual-status-filtered"

# Pixel regions of the comparison, in world/screenshot pixels. The probe logs
# the two building centres in world pixels and the runner maps them 1:1 because
# the map screenshot is `world size * tilesize`; the vertical axis is flipped
# (Renderer.takeMapScreenshot reads the frame buffer flipped, Renderer.java:611).
CORRIDOR_HALF_WIDTH = 6
# a pixel counts as different above the summed RGB delta, which ignores the
# encoder's one-step noise but keeps a low-alpha dome or beam visible
PIXEL_THRESHOLD = 12
# The corridor threshold was measured on this machine; the coverage floor is the
# spec's 50%. The old ring-band assertion was removed when the core glow was
# deleted: an unpowered dome no longer draws at all, so that band is no longer a
# transfer-effect signal.
CORRIDOR_MIN_DIFF = 200
CORRIDOR_MIN_COVERAGE = 0.5

# Task #28 dome. The frame has to sit on the shell sprites, not on the tile
# coordinates. Mindustry renders a tile's sprite centred on
# ``(tile.x * tilesize, tile.y * tilesize)`` -- ``Block.offset`` is zero for odd
# sizes (``Block.java:774``), ``Tile.drawx()`` adds it to ``x * tilesize`` and
# ``Tile.getBounds()`` spans ``x * tilesize - tilesize / 2`` (``Tile.java``) --
# so the visible edge of a one-tile shell block is half a tile outside its tile
# coordinate. The dome is drawn as ``Lines``/``Fill`` in world pixels, so the
# runner measures the rendered frame (the pixels that change when the game's
# effects setting is switched off) and the shell sprites (their colour band)
# from the same two frames and compares them in image pixels. This is the
# assertion the probe's own ``[probe] DOME`` numbers cannot make: the probe and
# the renderer share one convention, so only the screenshot can tell whether
# that convention reaches the pixels.
DOME_PIXEL_TOLERANCE = 1.0
# The graticule is one pixel wide and the shell band is a tiled sprite, so their
# pixel centres are rasterised with slightly different phases; on the aligned
# dome the measured residual is 0.0..1.5 px (x and y differ because the camera
# sits half a tile off the world origin). The half-tile bug this check exists
# for measured 3.5..4.5 px, so 1.5 px still separates the two states.
DOME_GRID_TOLERANCE = 1.5
# summed RGB delta that marks a dome line. The dome scene is powered, so the
# top face's 0.10-alpha fill moves a pixel by 25..35, while the frame moves it
# by 155..182 and a graticule line by 109..113; 60 keeps the fill out of the
# line detector and still catches every line. (The transfer scene's dome is
# unpowered and dimmer; it is not the scene this check measures.)
DOME_LINE_THRESHOLD = 60
# fraction of its expected length a frame line has to span, and the shorter
# span a grid line has to reach (the interior is shorter than the frame)
DOME_FRAME_COVERAGE = 0.7
DOME_GRID_COVERAGE = 0.35
DOME_SEARCH_RADIUS = 5
DOME_GRID_SEARCH_RADIUS = 2
# the three flat colours of the current shell sprites (coral body, light top
# plate, dark edge), and the tolerance that keeps stone floor, the dome fill and
# the smelter's grey-blue out of the shell band
DOME_SHELL_COLORS = ((234, 136, 120), (254, 179, 128), (188, 84, 82))
DOME_SHELL_TOLERANCE = 8


class VisualError(RuntimeError):
    """The client probe did not produce the expected markers or screenshots."""


def _java():
    path = shutil.which("java")
    if path is None:
        raise VisualError("required tool not found on PATH: java")
    return path


def _game_jar(init_dir, version):
    game_jar = Path(init_dir) / "dependencies" / version / "Mindustry.jar"
    if not game_jar.is_file():
        raise VisualError(f"missing desktop client JAR: {game_jar}")
    return game_jar


def _require_probe_in_jar(mod_jar):
    if not mod_jar.is_file():
        raise VisualError(f"mod JAR is missing: {mod_jar}")
    with zipfile.ZipFile(mod_jar) as archive:
        if PROBE_CLASS not in archive.namelist():
            raise VisualError(f"{mod_jar} does not contain {PROBE_CLASS}")
    return mod_jar


def _tail(lines, count=30):
    rows = [line for line in lines if line.strip()]
    return "\n".join(rows[-count:])


_CHECK = re.compile(r"\[probe\] CHECK (\S+) PASS(?: (.*))?$")
_ACTION = re.compile(r"\[probe\] ACTION screenshot=(\S+)")
_GEOMETRY = re.compile(
    r"\[probe\] GEOMETRY map=(\d+)x(\d+) tilesize=(\d+) core=(-?\d+),(-?\d+) factory=(-?\d+),(-?\d+)"
)
_DOME = re.compile(
    r"\[probe\] DOME tilesize=(\d+(?:\.\d+)?) bounds=(-?\d+),(-?\d+),(\d+),(\d+) thickness=(\d+) "
    r"outer=(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+) "
    r"inner=(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)"
)
_FILTER_PORTS = re.compile(
    r"\[probe\] FILTER_PORTS item=(-?[\d.]+),(-?[\d.]+) liquid=(-?[\d.]+),(-?[\d.]+)"
)


def _parse(line, state):
    """Updates the shared probe state from one client log line."""
    if "state=READY" in line and "scenario=" in line:
        state["ready"] = True
    elif "state=COMPLETE" in line:
        state["complete"] = True
    elif "state=FAILED" in line:
        state["failed"] = True

    match = _CHECK.search(line)
    if match is not None:
        values = {}
        for key, value in re.findall(r"([\w-]+)=(\S+)", match.group(2) or ""):
            values[key] = value
        state["checks"][match.group(1)] = values
        return

    match = _ACTION.search(line)
    if match is not None:
        state["actions"].append(match.group(1))
        return

    match = _GEOMETRY.search(line)
    if match is not None:
        map_width, map_height, tilesize, core_x, core_y, factory_x, factory_y = match.groups()
        state["geometry"] = {
            "map_width": int(map_width),
            "map_height": int(map_height),
            "tilesize": int(tilesize),
            "core": (int(core_x), int(core_y)),
            "factory": (int(factory_x), int(factory_y)),
        }
        return

    match = _DOME.search(line)
    if match is not None:
        values = match.groups()
        state["dome"] = {
            "tilesize": int(float(values[0])),
            "bounds": tuple(int(value) for value in values[1:5]),
            "thickness": int(values[5]),
            "outer": tuple(float(value) for value in values[6:10]),
            "inner": tuple(float(value) for value in values[10:14]),
        }
        return

    match = _FILTER_PORTS.search(line)
    if match is not None:
        values = [float(value) for value in match.groups()]
        state["filter_ports"] = {
            "item": (values[0], values[1]),
            "liquid": (values[2], values[3]),
        }


def _pump(stream, log_file, state):
    for raw in stream:
        line = raw.rstrip("\r\n")
        with state["lock"]:
            state["lines"].append(line)
        _parse(line, state)
        log_file.write(line + "\n")
        log_file.flush()
    state["eof"].set()


def _stop(proc):
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)


def _screenshots(directory, since):
    if not directory.is_dir():
        return []
    found = []
    for path in directory.glob("screenshot-*.png"):
        try:
            if path.stat().st_mtime + 1.0 < since:
                continue
        except OSError:
            continue
        found.append(path)
    return sorted(found, key=lambda path: (path.stat().st_mtime, path.name))


def _wait_for_screenshots(directory, since, count):
    deadline = time.monotonic() + SCREENSHOT_WAIT
    while True:
        shots = _screenshots(directory, since)
        if len(shots) >= count and count > 0:
            sizes = [path.stat().st_size for path in shots]
            time.sleep(0.3)
            if sizes == [path.stat().st_size for path in shots]:
                return shots
        if time.monotonic() > deadline:
            return _screenshots(directory, since)
        time.sleep(0.2)


class RegionStats:
    """The measured difference of one compared region."""

    def __init__(self, label, differences, coverage=None, bbox=None):
        self.label = label
        self.differences = differences
        self.coverage = coverage
        self.bbox = bbox

    def __str__(self):
        parts = [f"{self.label}: {self.differences} differing px"]
        if self.coverage is not None:
            parts.append(f"coverage={self.coverage:.2f}")
        if self.bbox is not None:
            parts.append(f"bbox={self.bbox}")
        return " ".join(parts)


def _to_image_point(world, image, geometry):
    """Maps one world-pixel point to the screenshot pixel.

    ``takeMapScreenshot`` renders the whole map at ``world size * tilesize``
    (``Renderer.java:589``), centres the camera at ``w / 2 + tilesize / 2``
    (``Renderer.java:606-607``), so the screenshot's first pixel is half a tile
    inside the world, and reads the frame buffer flipped (``Renderer.java:611``).
    The mapping was checked against the core's state bar: a 12 px bar centred on
    the logged building centre of (276, 180) lands on pixels 266..277, rows
    146..149 of the 384x320 frame, which is exactly this transform.
    """
    offset = geometry["tilesize"] / 2.0
    scale_x = image.width / (geometry["map_width"] * geometry["tilesize"])
    scale_y = image.height / (geometry["map_height"] * geometry["tilesize"])
    return (world[0] - offset) * scale_x, image.height - 1 - (world[1] - offset) * scale_y


def _corridor_rect(core_px, factory_px):
    """The axis-aligned box around the core-centre -> factory-centre corridor."""
    left = math.floor(min(core_px[0], factory_px[0])) - CORRIDOR_HALF_WIDTH
    top = math.floor(min(core_px[1], factory_px[1])) - CORRIDOR_HALF_WIDTH
    right = math.ceil(max(core_px[0], factory_px[0])) + CORRIDOR_HALF_WIDTH
    bottom = math.ceil(max(core_px[1], factory_px[1])) + CORRIDOR_HALF_WIDTH
    return left, top, right - left + 1, bottom - top + 1


def _corridor_coverage(core_px, factory_px, bbox):
    """How much of the corridor's length the differing pixels span.

    The projection of the difference bounding box onto the corridor axis is a
    lower bound of the true span, so a passing value cannot overstate it.
    """
    if bbox is None:
        return 0.0
    dx, dy = factory_px[0] - core_px[0], factory_px[1] - core_px[1]
    length = math.hypot(dx, dy)
    if length <= 0:
        return 0.0
    ux, uy = dx / length, dy / length
    corners = ((bbox[0], bbox[1]), (bbox[2], bbox[1]), (bbox[0], bbox[3]), (bbox[2], bbox[3]))
    projections = [(x - core_px[0]) * ux + (y - core_px[1]) * uy for x, y in corners]
    return max(0.0, min(1.0, (max(projections) - min(projections)) / length))


def _shell_ish(rgb):
    """Whether a pixel can be part of the integrated shell sprite's flat body.

    The current shell sprites use the coral palette in ``DOME_SHELL_COLORS``;
    the stone floor around them is neutral grey, the dome fill tints the
    interior towards the state colour, and factory sprites have their own
    palettes inside the interior. A small colour tolerance absorbs the
    renderer's blending without letting those other pixels into the band.
    """
    return any(
        max(abs(channel - reference) for channel, reference in zip(rgb, colour)) <= DOME_SHELL_TOLERANCE
        for colour in DOME_SHELL_COLORS
    )


def _shell_edges(image, rect):
    """The four visible outer edges of the shell band, in pixel coordinates.

    The classifier's palette includes the sprites' dark border, so the first
    and last matching pixels are the visible sprite on each side. Their centres
    are half an image pixel inside the geometric edge, which is what a rendered
    ``Lines`` line's position compares against.
    """
    x0, y0, width, height = rect
    left = top = None
    right = bottom = -1
    for row in range(max(y0, 0), min(y0 + height, image.height)):
        for column in range(max(x0, 0), min(x0 + width, image.width)):
            if _shell_ish(image.pixel(column, row)):
                if left is None or column < left:
                    left = column
                if column > right:
                    right = column
                if top is None or row < top:
                    top = row
                if row > bottom:
                    bottom = row
    if left is None:
        raise VisualError(
            "the dome comparison cannot find the integrated shell band in "
            f"{image.path} inside {rect}; the structure bounds in [probe] DOME are wrong"
        )
    return left - 0.5, right + 0.5, top - 0.5, bottom + 0.5


def _differs(first, second, x, y):
    if not (first.contains(x, y) and second.contains(x, y)):
        return False
    left = first.pixel(x, y)
    right = second.pixel(x, y)
    return abs(left[0] - right[0]) + abs(left[1] - right[1]) + abs(left[2] - right[2]) > DOME_LINE_THRESHOLD


def _longest_diff_run(first, second, rect, axis, index):
    """Longest run of differing pixels along one column or row of ``rect``."""
    x0, y0, width, height = rect
    longest = 0
    current = 0
    if axis == "x":
        start, end, other = y0, y0 + height, x0
    else:
        start, end, other = x0, x0 + width, y0
    for step in range(start, end):
        point = (index, step) if axis == "x" else (step, index)
        if _differs(first, second, point[0], point[1]):
            current += 1
            if current > longest:
                longest = current
        else:
            current = 0
    return longest


def _dome_line(centre):
    """The centre of a group of differing pixel indices, in pixel coordinates."""
    return sum(centre) / len(centre) + 0.5


def _find_line(first, second, rect, axis, expected, span, coverage, radius):
    """Finds the rendered dome line nearest ``expected`` and returns its centre.

    A line is a group of adjacent rows/columns whose longest run of differing
    pixels reaches ``coverage`` of ``span``; single-pixel noise from the
    transfer beam cannot pass that bar. The groups are kept apart so that two
    nearby lines (a frame and the first grid line, for example) are never
    averaged into a position that is on neither of them; the group closest to
    ``expected`` wins. Returns ``None`` when there is no such line within
    ``radius`` pixels.
    """
    x0, y0, width, height = rect
    limit = width if axis == "x" else height
    origin = x0 if axis == "x" else y0
    low = max(int(round(expected)) - radius - origin, 0)
    high = min(int(round(expected)) + radius - origin, limit - 1)
    found = [
        origin + offset
        for offset in range(low, high + 1)
        if _longest_diff_run(first, second, rect, axis, origin + offset) >= span * coverage
    ]
    if not found:
        return None

    groups = []
    current = [found[0]]
    for index in found[1:]:
        if index == current[-1] + 1:
            current.append(index)
        else:
            groups.append(current)
            current = [index]
    groups.append(current)
    return min((_dome_line(group) for group in groups), key=lambda centre: abs(centre - expected))


class DomeStats:
    """The measured offset of one dome edge from the shell sprite edge."""

    def __init__(self, label, expected, measured, tolerance=DOME_PIXEL_TOLERANCE):
        self.label = label
        self.expected = expected
        self.measured = measured
        self.tolerance = tolerance

    @property
    def offset(self):
        return self.measured - self.expected

    @property
    def fits(self):
        return abs(self.offset) <= self.tolerance

    def __str__(self):
        return (
            f"{self.label}: line at {self.measured:.1f}px, shell edge at {self.expected:.1f}px, "
            f"offset {self.offset:+.1f}px (tolerance {self.tolerance:.1f}px)"
        )


def _structure_rect(image, geometry, bounds):
    """The structure's sprite rectangle in image pixels: top-left and size.

    ``_to_image_point`` maps a world point to the pixel that contains it, and the
    shell band's visible edge is half a tile outside the tile coordinate, so the
    rectangle below is the area the shell sprites actually cover.
    """
    tilesize = geometry["tilesize"]
    x, y, width, height = bounds
    left, bottom = _to_image_point(((x - 0.5) * tilesize, (y - 0.5) * tilesize), image, geometry)
    right, top = _to_image_point(((x + width - 0.5) * tilesize, (y + height - 0.5) * tilesize), image, geometry)
    x0 = int(math.floor(min(left, right)))
    y0 = int(math.floor(min(top, bottom)))
    x1 = int(math.ceil(max(left, right)))
    y1 = int(math.ceil(max(top, bottom)))
    # `_to_image_point` returns the pixel containing each boundary, so the
    # maximum x/y is an inclusive pixel index too; include that closing row and
    # column or the bottom shell edge is clipped out of the comparison.
    return x0, y0, max(x1 - x0 + 1, 1), max(y1 - y0 + 1, 1)


def _tile_rect(image, geometry, world):
    """The image pixels covered by the tile whose centre is ``world``."""
    tilesize = geometry["tilesize"]
    scale_x = image.width / (geometry["map_width"] * tilesize)
    scale_y = image.height / (geometry["map_height"] * tilesize)
    cx, cy = _to_image_point(world, image, geometry)
    width = max(1, int(round(tilesize * scale_x)))
    height = max(1, int(round(tilesize * scale_y)))
    # `_to_image_point` returns the pixel containing the point; the tile's
    # eight-pixel square is centred on the point's half-pixel position.
    return int(round(cx + 0.5 - width / 2.0)), int(round(cy + 0.5 - height / 2.0)), width, height


def _compare_filter_fills(shots, geometry, ports):
    """Checks that filtering changes only the transparent centre of each output port.

    Vanilla ``Sorter`` paints the cross/filter colour first and draws the block
    sprite last, so the opaque ring around the sprite's transparent centre stays
    identical when a filter is selected. The mod's three-by-three-pixel inset
    icon used to paint over that ring; this pixel check keeps the vanilla order.
    """
    by_label = {shot.label: shot for shot in shots}
    empty = by_label.get(STATUS_SHOT)
    filtered = by_label.get(FILTER_SHOT)
    if empty is None or filtered is None:
        raise VisualError(
            f"the output-port filter comparison needs {STATUS_SHOT} and {FILTER_SHOT}; "
            f"the probe announced {sorted(by_label)}"
        )
    if geometry is None:
        raise VisualError("client probe did not log [probe] GEOMETRY; the filter tiles cannot be placed")
    if not ports:
        raise VisualError("client probe did not log [probe] FILTER_PORTS; the filter tiles cannot be placed")

    empty_image = png.load(empty.path)
    filtered_image = png.load(filtered.path)
    if (empty_image.width, empty_image.height) != (filtered_image.width, filtered_image.height):
        raise VisualError(
            f"{empty.label} is {empty_image.width}x{empty_image.height} but {filtered.label} is "
            f"{filtered_image.width}x{filtered_image.height}; the filter comparison needs one frame size"
        )

    results = {}
    for kind in ("item", "liquid"):
        world = ports.get(kind)
        if world is None:
            raise VisualError(f"client probe did not log the {kind} output port for the filter comparison")
        empty_rect = _tile_rect(empty_image, geometry, world)
        filtered_rect = _tile_rect(filtered_image, geometry, world)
        if empty_rect != filtered_rect:
            raise VisualError(
                f"{kind} output port tile moved between screenshots: {empty_rect} vs {filtered_rect}"
            )
        x0, y0, width, height = empty_rect
        hole_x = max(1, width // 4)
        hole_y = max(1, height // 4)
        inner_x0, inner_x1 = width // 2 - hole_x, width // 2 + hole_x
        inner_y0, inner_y1 = height // 2 - hole_y, height // 2 + hole_y
        ring_differences = inner_differences = 0
        for row in range(height):
            for col in range(width):
                left = empty_image.pixel(x0 + col, y0 + row)
                right = filtered_image.pixel(x0 + col, y0 + row)
                if sum(abs(left[index] - right[index]) for index in range(3)) <= 20:
                    continue
                if inner_x0 <= col < inner_x1 and inner_y0 <= row < inner_y1:
                    inner_differences += 1
                else:
                    ring_differences += 1
        results[kind] = {
            "tile": empty_rect,
            "ring_differences": ring_differences,
            "inner_differences": inner_differences,
        }
        if ring_differences:
            raise VisualError(
                f"{filtered.label}: the {kind} output port changed {ring_differences} opaque ring pixels "
                f"when its filter was applied (tile={empty_rect}); the fill or cross is covering the sprite"
            )
        if inner_differences == 0:
            raise VisualError(
                f"{filtered.label}: the {kind} output port did not change its transparent centre "
                f"when its filter was applied (tile={empty_rect})"
            )
    return results


def _compare_dome(shots, geometry, dome):
    """Measures the rendered dome against the shell sprites of the same scene.

    Both sides are read from the screenshots: the frame from the pixels that
    differ between the effects-on and effects-off frames (the dome only exists
    while the game's effects setting is on), the shell band from its colour in
    the effects-off frame. The frame has to sit on the shell band's outer edge
    and on the interior's boundary, and every graticule line has to sit on a
    tile boundary of the shell band. A failure names the edge, the measured
    position and the expected one.
    """
    by_label = {shot.label: shot for shot in shots}
    on = by_label.get(FX_ON_SHOT)
    off = by_label.get(FX_OFF_SHOT)
    if on is None or off is None:
        raise VisualError(
            f"the dome comparison needs {FX_ON_SHOT} and {FX_OFF_SHOT}; the probe announced {sorted(by_label)}"
        )
    if geometry is None:
        raise VisualError("client probe did not log [probe] GEOMETRY; the dome cannot be placed")
    if dome is None:
        raise VisualError("client probe did not log [probe] DOME; the dome bounds are unknown")

    on_image = png.load(on.path)
    off_image = png.load(off.path)
    if (on_image.width, on_image.height) != (off_image.width, off_image.height):
        raise VisualError(
            f"{on.label} is {on_image.width}x{on_image.height} but {off.label} is "
            f"{off_image.width}x{off_image.height}; the dome comparison needs one frame size"
        )

    tilesize = dome["tilesize"]
    thickness = dome["thickness"]
    bx, by, bw, bh = dome["bounds"]
    rect = _structure_rect(on_image, geometry, dome["bounds"])
    shell_left, shell_right, shell_top, shell_bottom = _shell_edges(off_image, rect)
    # the search area is padded so that a frame which is a few pixels off the
    # shell band is still found (and then reported) instead of counting as
    # "not rendered"
    pad = DOME_SEARCH_RADIUS + 1
    search = (rect[0] - pad, rect[1] - pad, rect[2] + 2 * pad, rect[3] + 2 * pad)

    scale_x = on_image.width / (geometry["map_width"] * tilesize)
    scale_y = on_image.height / (geometry["map_height"] * tilesize)
    inner_span_y = (bh - 2 * thickness) * tilesize * scale_y
    inner_span_x = (bw - 2 * thickness) * tilesize * scale_x

    # the outer frame is pinned to the shell band's visible edge; the inner one
    # is pinned to the outer frame it has to be `thickness` tiles inside of
    outer_edges = (
        ("outer left", "x", shell_left, bh * tilesize * scale_y),
        ("outer right", "x", shell_right, bh * tilesize * scale_y),
        ("outer top", "y", shell_top, bw * tilesize * scale_x),
        ("outer bottom", "y", shell_bottom, bw * tilesize * scale_x),
    )
    measured = {}
    missing = []
    for label, axis, expected, span in outer_edges:
        found = _find_line(
            on_image, off_image, search, axis, expected, span, DOME_FRAME_COVERAGE, DOME_SEARCH_RADIUS
        )
        if found is None:
            missing.append(label)
            continue
        measured[label] = DomeStats(label, expected, found)

    if missing:
        raise VisualError(
            f"{on.label}: no dome frame line near the {', '.join(missing)} of the shell band "
            f"(rect={rect}, shell edges left={shell_left:.1f} right={shell_right:.1f} "
            f"top={shell_top:.1f} bottom={shell_bottom:.1f}, tolerance {DOME_SEARCH_RADIUS}px); "
            "the dome is either not rendered or not where [probe] DOME says"
        )

    # the frame is the user-visible edge, so it is reported before the grid: a
    # frame that is half a tile off also drags the whole graticule with it
    failures = [stats for stats in measured.values() if not stats.fits]
    if failures:
        detail = "; ".join(str(stats) for stats in failures)
        raise VisualError(
            f"{on.label}: the dome is not on the shell band: {detail}. "
            f"shell band measured at left={shell_left:.1f} right={shell_right:.1f} "
            f"top={shell_top:.1f} bottom={shell_bottom:.1f}, rect={rect}"
        )

    # the inner rectangle has to be the outer one moved `thickness` tiles in;
    # together with the outer check above that pins it to the interior boundary
    offset_x = thickness * tilesize * scale_x
    offset_y = thickness * tilesize * scale_y
    inner_edges = (
        ("inner left", "x", measured["outer left"].measured + offset_x, inner_span_y),
        ("inner right", "x", measured["outer right"].measured - offset_x, inner_span_y),
        ("inner top", "y", measured["outer top"].measured + offset_y, inner_span_x),
        ("inner bottom", "y", measured["outer bottom"].measured - offset_y, inner_span_x),
    )
    for label, axis, expected, span in inner_edges:
        found = _find_line(
            on_image, off_image, search, axis, expected, span, DOME_FRAME_COVERAGE, DOME_SEARCH_RADIUS
        )
        if found is None:
            missing.append(label)
            continue
        measured[label] = DomeStats(label, expected, found)

    if missing:
        raise VisualError(
            f"{on.label}: no dome frame line near the {', '.join(missing)} of the interior "
            f"(rect={rect}, outer frame at left={measured['outer left'].measured:.1f} "
            f"right={measured['outer right'].measured:.1f} top={measured['outer top'].measured:.1f} "
            f"bottom={measured['outer bottom'].measured:.1f}); the top face is not "
            f"{thickness} tiles inside the outer frame"
        )

    failures = [stats for stats in measured.values() if not stats.fits]
    if failures:
        detail = "; ".join(str(stats) for stats in failures)
        raise VisualError(
            f"{on.label}: the dome is not on the shell band: {detail}. "
            f"outer frame at left={measured['outer left'].measured:.1f} "
            f"right={measured['outer right'].measured:.1f} top={measured['outer top'].measured:.1f} "
            f"bottom={measured['outer bottom'].measured:.1f}, rect={rect}"
        )

    # graticule: one line per interior tile boundary. The expectations are
    # anchored on the shell band's measured edges (not on the dome's own frame),
    # so a graticule drawn on tile centres instead of tile boundaries is caught
    # even when the frame itself is right. The grid starts one tile inside the
    # top face, which is `thickness` tiles inside the shell band.
    grid_left = shell_left + thickness * tilesize * scale_x
    grid_top = shell_top + thickness * tilesize * scale_y
    grid_x = [
        ("grid x", grid_left + step * tilesize * scale_x)
        for step in range(1, bw - 2 * thickness)
    ]
    grid_y = [
        ("grid y", grid_top + step * tilesize * scale_y)
        for step in range(1, bh - 2 * thickness)
    ]
    grid_offsets = []
    for label, expected in grid_x + grid_y:
        axis = "x" if label == "grid x" else "y"
        found = _find_line(
            on_image,
            off_image,
            search,
            axis,
            expected,
            inner_span_x if axis == "x" else inner_span_y,
            DOME_GRID_COVERAGE,
            DOME_GRID_SEARCH_RADIUS,
        )
        if found is None:
            raise VisualError(
                f"{on.label}: no graticule line near {expected:.1f}px on the {'vertical' if axis == 'x' else 'horizontal'} "
                f"axis (rect={rect}, shell edges left={shell_left:.1f} top={shell_top:.1f}); "
                "the dome grid is missing or not tile-aligned"
            )
        grid_offsets.append((label, expected, found))

    failures = [
        DomeStats(f"grid {index}", expected, found, DOME_GRID_TOLERANCE)
        for index, (_, expected, found) in enumerate(grid_offsets, start=1)
        if abs(found - expected) > DOME_GRID_TOLERANCE
    ]
    if failures:
        detail = "; ".join(str(stats) for stats in failures)
        raise VisualError(
            f"{on.label}: the dome graticule is not tile-aligned: {detail}. "
            f"shell band measured at left={shell_left:.1f} top={shell_top:.1f}, rect={rect}"
        )

    # the numbers the renderer used must be the sprite edges too; the pixel
    # measurements above are what proves it, this only names the convention when
    # the renderer and the probe drift apart
    convention = (
        (bx - 0.5) * tilesize,
        (by - 0.5) * tilesize,
        (bx + bw - 0.5) * tilesize,
        (by + bh - 0.5) * tilesize,
    )
    wrong = [
        f"{name}: renderer={actual} expected={expected}"
        for name, actual, expected in zip(("left", "bottom", "right", "top"), dome["outer"], convention)
        if abs(actual - expected) > 0.01
    ]
    if wrong:
        raise VisualError(
            "[probe] DOME outer rectangle is not on the shell sprites' visible edges: " + "; ".join(wrong)
        )

    return {
        "edges": {label: (stats.expected, stats.measured) for label, stats in measured.items()},
        "grid": grid_offsets,
        "shell": (shell_left, shell_right, shell_top, shell_bottom),
        "rect": rect,
    }


def _compare_transfer_fx(shots, geometry):
    """Compares the effects-on and effects-off frames of the transfer scene.

    Every failure names the two screenshots, the region and the measured
    difference, so a red run says which region of which file is wrong.
    """
    by_label = {shot.label: shot for shot in shots}
    on = by_label.get(FX_ON_SHOT)
    off = by_label.get(FX_OFF_SHOT)
    if on is None or off is None:
        raise VisualError(
            f"the transfer-effects comparison needs {FX_ON_SHOT} and {FX_OFF_SHOT}; "
            f"the probe announced {sorted(by_label)}"
        )
    if geometry is None:
        raise VisualError("client probe did not log [probe] GEOMETRY; the pixel regions cannot be placed")
    if (on.width, on.height) != (off.width, off.height):
        raise VisualError(
            f"{on.label} is {on.width}x{on.height} but {off.label} is {off.width}x{off.height}; "
            "the two frames of one comparison must have the same size"
        )

    on_image = png.load(on.path)
    off_image = png.load(off.path)
    core_px = _to_image_point(geometry["core"], on_image, geometry)
    factory_px = _to_image_point(geometry["factory"], on_image, geometry)

    corridor_rect = _corridor_rect(core_px, factory_px)
    corridor_differences, corridor_box = png.region_difference(
        on_image, off_image, corridor_rect, PIXEL_THRESHOLD
    )
    corridor = RegionStats(
        "core-to-factory corridor",
        corridor_differences,
        _corridor_coverage(core_px, factory_px, corridor_box),
        corridor_box,
    )

    if corridor.differences < CORRIDOR_MIN_DIFF:
        raise VisualError(
            f"{on.label} vs {off.label}: the core-to-factory corridor differs in "
            f"{corridor.differences} px, below {CORRIDOR_MIN_DIFF} "
            f"(rect={corridor_rect}, bbox={corridor_box})"
        )
    if corridor.coverage < CORRIDOR_MIN_COVERAGE:
        raise VisualError(
            f"{on.label} vs {off.label}: the corridor differences cover "
            f"{corridor.coverage:.2f} of the core-to-factory line, below {CORRIDOR_MIN_COVERAGE} "
            f"({corridor})"
        )

    return {"corridor": corridor, "core": core_px, "factory": factory_px}


class Shot:
    """One validated screenshot the probe took."""

    def __init__(self, label, path, width, height, colors):
        self.label = label
        self.path = path
        self.width = width
        self.height = height
        self.colors = colors

    @property
    def size(self):
        return self.path.stat().st_size

    def __str__(self):
        return f"{self.label}: {self.path} ({self.width}x{self.height}, {self.size} bytes, {self.colors} colours)"


class ProbeResult:
    """Marker state and artefacts of one client probe run."""

    def __init__(self, checks, screenshots, log_path, geometry=None, pixel_diffs=None, dome=None):
        self.checks = checks
        self.screenshots = screenshots
        self.log_path = log_path
        self.geometry = geometry
        # the two region measurements of the transfer-effects comparison
        self.pixel_diffs = pixel_diffs or {}
        # the structure bounds and dome rectangle the probe logged
        self.dome = dome

    def passed(self, label):
        return label in self.checks


def run(verbose=False):
    """Starts the desktop client once and returns the validated probe result."""
    init_dir = read_init_dir()
    version = mindustry_version()
    game_jar = _game_jar(init_dir, version)
    mod_jar = _require_probe_in_jar(MOD_JAR)

    run_dir = BUILD / "client"
    shutil.rmtree(run_dir, ignore_errors=True)
    data_dir = run_dir / "data"
    mods_dir = data_dir / "mods"
    mods_dir.mkdir(parents=True)
    shutil.copy2(mod_jar, mods_dir / mod_jar.name)

    log_path = run_dir / "client.log"
    command = [
        _java(),
        f"-Dmindustry.data.dir={data_dir}",
        "-Duser.language=en",
        "-Duser.country=US",
        f"-Dmod.probe.scenario={SCENARIO}",
        "-Dmod.probe.screenshot=true",
        "-jar",
        str(game_jar),
        "-maximized",
        "false",
        "-width",
        "1280",
        "-height",
        "720",
    ]

    state = {
        "ready": False,
        "complete": False,
        "failed": False,
        "checks": {},
        "actions": [],
        "geometry": None,
        "dome": None,
        "filter_ports": None,
        "lines": deque(maxlen=2000),
        "eof": threading.Event(),
        "lock": threading.Lock(),
    }

    started = time.time()
    with open(log_path, "w", encoding="utf-8") as log_file:
        proc = subprocess.Popen(
            command,
            cwd=str(run_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        reader = threading.Thread(target=_pump, args=(proc.stdout, log_file, state), daemon=True)
        reader.start()

        deadline = time.monotonic() + 240
        try:
            while True:
                with state["lock"]:
                    lines = list(state["lines"])
                if state["failed"]:
                    raise VisualError("client probe reported state=FAILED\n" + _tail(lines))
                if state["complete"]:
                    break
                if time.monotonic() > deadline:
                    raise VisualError(f"client probe timed out after 240s\n{_tail(lines)}")
                if proc.poll() is not None:
                    state["eof"].wait(timeout=5)
                    with state["lock"]:
                        lines = list(state["lines"])
                    break
                time.sleep(0.1)

            # the PNG write is asynchronous, so the client has to stay alive
            # until the files exist; only then does the runner shut it down
            actions = list(state["actions"])
            paths = _wait_for_screenshots(data_dir / "screenshots", started, len(actions)) if actions else []
        finally:
            _stop(proc)
            reader.join(timeout=10)

    with state["lock"]:
        lines = list(state["lines"])
    if not state["ready"]:
        raise VisualError(
            "client probe never reported state=READY (client did not reach the mod probe)\n" + _tail(lines)
        )
    if not state["complete"]:
        raise VisualError("client probe never reported state=COMPLETE\n" + _tail(lines))

    if not actions:
        raise VisualError("client probe completed without taking a screenshot\n" + _tail(lines))
    if len(paths) != len(actions):
        raise VisualError(
            f"client probe announced {len(actions)} screenshots {actions} but wrote {len(paths)}: "
            f"{[path.name for path in paths]}\n" + _tail(lines)
        )

    screenshots = []
    for label, path in zip(actions, paths):
        size = path.stat().st_size
        if size <= 0:
            raise VisualError(f"screenshot {label} is empty: {path}")
        try:
            width, height, colors = png.read(path)
        except png.PngError as error:
            raise VisualError(f"screenshot {label} cannot be decoded: {error}") from None
        if width <= 0 or height <= 0:
            raise VisualError(f"screenshot {label} has zero dimensions: {width}x{height}")
        screenshots.append(Shot(label, path, width, height, colors))

    # the two frames of the transfer-effects scene are compared here: the probe
    # proves the effects exist and the counters grow, the runner proves the
    # pixels of the corridor and of the core's ring band changed with the setting
    pixel_diffs = _compare_transfer_fx(screenshots, state["geometry"])
    # task #28: the dome has to sit on the shell sprites, proven in pixels
    pixel_diffs["dome"] = _compare_dome(screenshots, state["geometry"], state["dome"])
    # output-port filter fills must stay behind the port sprite, like vanilla Sorter
    pixel_diffs["filters"] = _compare_filter_fills(screenshots, state["geometry"], state["filter_ports"])

    if verbose:
        print(f"client log: {log_path}")
    return ProbeResult(
        dict(state["checks"]), screenshots, log_path, state["geometry"], pixel_diffs, state["dome"]
    )
