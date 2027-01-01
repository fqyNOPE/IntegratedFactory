"""Structure scanning, the formed state and team isolation of an integrated factory (tasks #5, #30, #36).

A core is formed when it sits with its whole 2x2 footprint in the
two-tile-thick frame of a closed shell rectangle 6 to 26 tiles wide and high,
with ports and shells allowed on the frame and nothing but factories, ports or
air in the interior, and its four-way arrow side points into that interior.
Several cores may share one band or one space; only facing candidates own a
space, and multiple owners of one space all fail. The game must recompute the
state on the tick after a tile or live-rotation change, not on a fixed timer,
so every case places blocks first, then calls ``fx.tick(1)`` and only then
reads the core state.

    python verification/run.py structure

Each case starts with ``fx.reset(...)``, so no case observes the world left by
an earlier one. A failing assertion names the core field it read.

The team cases keep the same 8x8 structure and change one target building's
``team`` field in place: no tile is removed or placed, so the core does not
rescan and the routing code sees the new owner on its very next tick. Every
direction is first observed on the same team, then with the target on ``crux``
while the core stays on ``sharded``, then again after switching back.
"""

from verification.lib.checks import check, check_close, check_true

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
SHELL_LARGE = PREFIX + "integrated-shell-large"
CORE = PREFIX + "factory-core"
ITEM_INPUT = PREFIX + "item-input-port"
ITEM_OUTPUT = PREFIX + "item-output-port"
LIQUID_INPUT = PREFIX + "liquid-input-port"
LIQUID_OUTPUT = PREFIX + "liquid-output-port"

# vanilla blocks for the AC-16 case: a powered factory that must stall, and a
# generator outside the frame that powers it while the structure is formed
PRESS = "multi-press"
GENERATOR = "power-source"

# the structure model: 2 thick, 6..26 inclusive
BAND = 2
MIN_SIZE = 6
MAX_SIZE = 26

# state fields FactoryCore.FactoryCoreBuild exposes, read through the fixture
STATE_FIELDS = ("formed", "failReason", "boundsX", "boundsY", "boundsWidth", "boundsHeight")

# Runtime-only probe fields: scanCount counts actual scanStructure() calls and
# lastChange records the world.tileChanges of the last scan (never of a remote change).
PROBE_FIELDS = STATE_FIELDS + ("scanCount", "lastChange")

NONE = "NONE"
SIZE_OUT_OF_RANGE = "SIZE_OUT_OF_RANGE"
FRAME_GAP = "FRAME_GAP"
MULTIPLE_CORES = "MULTIPLE_CORES"
INTERIOR_BLOCK = "INTERIOR_BLOCK"
CORE_OFF_FRAME = "CORE_OFF_FRAME"
NOT_FACING_INSIDE = "NOT_FACING_INSIDE"
AMBIGUOUS_SPACE = "AMBIGUOUS_SPACE"
NESTED_FACTORY = "NESTED_FACTORY"

# Mindustry's four-way rotation: 0 east, 1 north, 2 west, 3 south.
EAST = 0
NORTH = 1
WEST = 2
SOUTH = 3


def frame_cells(x, y, width, height):
    """Yields the ``(x, y)`` tiles of the two-tile-thick frame of a rectangle."""
    for dx in range(width):
        for dy in range(height):
            if dx < BAND or dy < BAND or dx >= width - BAND or dy >= height - BAND:
                yield x + dx, y + dy


def place_frame(fx, x, y, width, height, ports=(), interior_shells=()):
    """Fills the frame with shells, then overwrites cells with ports/shells."""
    for cell in frame_cells(x, y, width, height):
        fx.place(cell[0], cell[1], SHELL)
    for (dx, dy), name in ports:
        fx.place(x + dx, y + dy, name)
    for dx, dy in interior_shells:
        fx.place(x + dx, y + dy, SHELL)


def core_state(fx, anchor):
    """Reads the six structure-state fields of the core at ``anchor``."""
    fields = fx.building(anchor[0], anchor[1], fields=STATE_FIELDS)["fields"]
    return fields


def core_probe(fx, anchor):
    """Reads structure state plus the scan count and lastChange probe fields."""
    return fx.building(anchor[0], anchor[1], fields=PROBE_FIELDS)["fields"]


def scan_count(fx, anchor):
    """Number of actual scanStructure() calls on the core at ``anchor``."""
    return fx.building(anchor[0], anchor[1], fields=("scanCount",))["fields"]["scanCount"]


def bounds(state):
    return (state["boundsX"], state["boundsY"], state["boundsWidth"], state["boundsHeight"])


def test_formed_8x8(fx):
    """8x8 with a two-tile frame and the core in the band is formed."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8, ports=(
        ((2, 0), ITEM_INPUT),
        ((3, 0), ITEM_OUTPUT),
        ((4, 0), LIQUID_INPUT),
        ((5, 0), LIQUID_OUTPUT),
    ))

    # the core is anchored on its lower-left tile and fully inside the left band
    anchor = (4, 7)
    fx.place(anchor[0], anchor[1], CORE)

    # the scan is driven by world.tileChanges, so nothing is known before a tick
    check("structure.8x8.not-scanned-before-tick", core_state(fx, anchor)["formed"], False)

    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.8x8.formed", state["formed"], True)
    check("structure.8x8.reason", state["failReason"], NONE)
    check("structure.8x8.bounds", bounds(state), (4, 4, 8, 8))

    # an unrelated tick must not change the state
    fx.tick(5)
    check("structure.8x8.stable", core_state(fx, anchor)["formed"], True)


def test_removed_frame_cell_fails(fx):
    """Removing one shell from the band makes the same structure invalid."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    anchor = (4, 7)
    fx.place(anchor[0], anchor[1], CORE)
    fx.tick(1)
    check("structure.removed-cell.formed-first", core_state(fx, anchor)["formed"], True)

    # (4, 4) is an outer corner of the band; the remaining frame keeps the bbox at 8x8
    fx.remove(4, 4)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.removed-cell.formed", state["formed"], False)
    check("structure.removed-cell.reason", state["failReason"], FRAME_GAP)
    check("structure.removed-cell.bounds", bounds(state), (4, 4, 8, 8))


def test_size_out_of_range(fx):
    """The inclusive bounds are 6x6..26x26; 5x5 and 27x27 do not form."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 5, 5)
    small = (4, 7)
    fx.place(small[0], small[1], CORE)
    fx.tick(1)
    state = core_state(fx, small)
    check("structure.below-min.formed", state["formed"], False)
    check("structure.below-min.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.below-min.bounds", bounds(state), (4, 4, 5, 5))

    fx.reset(48, 48)
    place_frame(fx, 20, 4, 27, 27)
    large = (20, 11)
    fx.place(large[0], large[1], CORE)
    fx.tick(1)
    state = core_state(fx, large)
    check("structure.above-max.formed", state["formed"], False)
    check("structure.above-max.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.above-max.bounds", bounds(state), (20, 4, 27, 27))

    fx.reset(96, 96)
    place_frame(fx, 30, 30, 6, 6)
    minimum = (30, 32)
    fx.place(minimum[0], minimum[1], CORE)
    fx.tick(1)
    state = core_state(fx, minimum)
    check("structure.min-size.formed", state["formed"], True)
    check("structure.min-size.reason", state["failReason"], NONE)
    check("structure.min-size.bounds", bounds(state), (30, 30, 6, 6))

    fx.reset(96, 96)
    place_frame(fx, 30, 30, 26, 26)
    maximum = (30, 32)
    fx.place(maximum[0], maximum[1], CORE)
    fx.tick(1)
    state = core_state(fx, maximum)
    check("structure.max-size.formed", state["formed"], True)
    check("structure.max-size.reason", state["failReason"], NONE)
    check("structure.max-size.bounds", bounds(state), (30, 30, 26, 26))


def test_core_off_the_band(fx):
    """A core in the interior, or straddling the band, is not in the frame."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    # interior of an 8x8 is x/y 6..9; this core has an air gap to the band
    detached = (7, 7)
    fx.place(detached[0], detached[1], CORE)
    fx.tick(1)
    state = core_state(fx, detached)
    check("structure.core-interior.formed", state["formed"], False)
    check("structure.core-interior.reason", state["failReason"], CORE_OFF_FRAME)

    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    # touches the left band at column 5 but reaches the interior at column 6
    straddling = (5, 7)
    fx.place(straddling[0], straddling[1], CORE)
    fx.tick(1)
    state = core_state(fx, straddling)
    check("structure.core-straddling.formed", state["formed"], False)
    check("structure.core-straddling.reason", state["failReason"], CORE_OFF_FRAME)
    check("structure.core-straddling.bounds", bounds(state), (4, 4, 8, 8))


def test_interior_shell_fails(fx):
    """A shell in the interior space invalidates an otherwise closed frame."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8, interior_shells=((3, 3),))
    anchor = (4, 7)
    fx.place(anchor[0], anchor[1], CORE)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.interior-shell.formed", state["formed"], False)
    check("structure.interior-shell.reason", state["failReason"], INTERIOR_BLOCK)
    check("structure.interior-shell.bounds", bounds(state), (4, 4, 8, 8))


def test_interior_second_core_does_not_stall_factory(fx):
    """A core placed in the interior is not a band member and cannot conflict.

    A 10x10 frame leaves a 6x6 interior, which fits a 3x3 press and a 2x2
    second core without overlap. The interior core is not on the band, so it
    reports CORE_OFF_FRAME and the first core keeps forming; the press stays
    powered through the core.
    """
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 10, 10)
    first = (4, 7)
    press = (9, 8)
    second = (6, 10)
    fx.place(first[0], first[1], CORE)
    fx.place(press[0], press[1], PRESS)
    fx.place(3, 7, GENERATOR)

    fx.tick(1)
    check("structure.second-core-interior.formed-before", core_state(fx, first)["formed"], True)

    # the graph update runs on later frames; the press must work before the test
    # adds an interior core that must not disturb it
    fx.tick(5)
    check("structure.second-core-interior.press-joined-before",
          power(fx, press)["graph"], power(fx, first)["graph"])
    check("structure.second-core-interior.press-powered-before", power(fx, press)["status"] > 0, True)

    fx.place(second[0], second[1], CORE)
    fx.tick(1)
    check("structure.second-core-interior.first-formed", core_state(fx, first)["formed"], True)
    check("structure.second-core-interior.first-reason", core_state(fx, first)["failReason"], NONE)
    check("structure.second-core-interior.second-formed", core_state(fx, second)["formed"], False)
    check("structure.second-core-interior.second-reason",
          core_state(fx, second)["failReason"], CORE_OFF_FRAME)

    # the first core is still the sole manager, so the press keeps its power
    fx.tick(5)
    check("structure.second-core-interior.press-joined",
          power(fx, press)["graph"], power(fx, first)["graph"])
    check("structure.second-core-interior.press-powered", power(fx, press)["status"] > 0, True)

    fx.remove(second[0], second[1])
    fx.tick(1)
    check("structure.second-core-interior.recovered", core_state(fx, first)["formed"], True)
    recovered = core_state(fx, first)
    check("structure.second-core-interior.recovered-reason", recovered["failReason"], NONE)
    check("structure.second-core-interior.recovered-bounds", bounds(recovered), (4, 4, 10, 10))

    fx.tick(5)
    check("structure.second-core-interior.press-rejoined",
          power(fx, press)["graph"], power(fx, first)["graph"])
    check("structure.second-core-interior.press-restored", power(fx, press)["status"] > 0, True)


def power(fx, anchor):
    """Returns the ``power`` snapshot of the building at ``anchor``."""
    return fx.building(anchor[0], anchor[1])["power"]


# ---------------------------------------------------------------------------
# Core-owned rectangles, shared frames and the 2x2 shell (task #36)
#
# A candidate rectangle belongs to the core it is scanned for. Adjacent legal
# rectangles may share any frame cells, including a 2x2 shell and ports: the
# shared cells keep belonging to both rectangles, and each core reports the
# bounds of its own rectangle.
# ---------------------------------------------------------------------------


def test_shared_frame_vertical(fx):
    """Two stacked 8x8 factories share the middle two-tile band."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    place_frame(fx, 4, 10, 8, 8)
    top = (4, 7)
    bottom = (4, 13)
    fx.place(top[0], top[1], CORE)
    fx.place(bottom[0], bottom[1], CORE)
    fx.tick(1)

    top_state = core_state(fx, top)
    bottom_state = core_state(fx, bottom)
    check("structure.shared-vertical.top-formed", top_state["formed"], True)
    check("structure.shared-vertical.top-reason", top_state["failReason"], NONE)
    check("structure.shared-vertical.top-bounds", bounds(top_state), (4, 4, 8, 8))
    check("structure.shared-vertical.bottom-formed", bottom_state["formed"], True)
    check("structure.shared-vertical.bottom-reason", bottom_state["failReason"], NONE)
    check("structure.shared-vertical.bottom-bounds", bounds(bottom_state), (4, 10, 8, 8))

    # A port on the shared band belongs to both rectangles: under #48 batching
    # each core takes its full 49-item input ceiling from the very same port
    # in one tick, and the two remaining items wait in the port.
    shared = (8, 10)
    fx.place(shared[0], shared[1], ITEM_INPUT)
    fx.tick(1)
    check("structure.shared-port.top-still-formed", core_state(fx, top)["formed"], True)
    check("structure.shared-port.bottom-still-formed", core_state(fx, bottom)["formed"], True)
    fx.set(shared[0], shared[1], items={"copper": 100})
    fx.tick(1)
    check("structure.shared-port.top-received",
          fx.building(top[0], top[1])["items"].get("copper", 0), 49)
    check("structure.shared-port.bottom-received",
          fx.building(bottom[0], bottom[1])["items"].get("copper", 0), 49)
    check("structure.shared-port.leftover",
          fx.building(shared[0], shared[1])["items"].get("copper", 0), 2)

    # One missing tile of the shared band breaks both rectangles on the next scan.
    fx.remove(6, 10)
    fx.tick(1)
    top_state = core_state(fx, top)
    bottom_state = core_state(fx, bottom)
    check("structure.shared-vertical.removed-top-formed", top_state["formed"], False)
    check("structure.shared-vertical.removed-top-reason", top_state["failReason"], FRAME_GAP)
    check("structure.shared-vertical.removed-bottom-formed", bottom_state["formed"], False)
    check("structure.shared-vertical.removed-bottom-reason", bottom_state["failReason"], FRAME_GAP)

    # Putting the shared tile back restores both on the very next tick, each to
    # its own bounds rather than to the bounding box of the connected mass.
    fx.place(6, 10, SHELL)
    fx.tick(1)
    top_state = core_state(fx, top)
    bottom_state = core_state(fx, bottom)
    check("structure.shared-vertical.restored-top-formed", top_state["formed"], True)
    check("structure.shared-vertical.restored-top-reason", top_state["failReason"], NONE)
    check("structure.shared-vertical.restored-top-bounds", bounds(top_state), (4, 4, 8, 8))
    check("structure.shared-vertical.restored-bottom-formed", bottom_state["formed"], True)
    check("structure.shared-vertical.restored-bottom-reason", bottom_state["failReason"], NONE)
    check("structure.shared-vertical.restored-bottom-bounds", bounds(bottom_state), (4, 10, 8, 8))


def test_shared_frame_horizontal(fx):
    """Two side-by-side 8x8 factories share a vertical band and a port."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    place_frame(fx, 10, 4, 8, 8)
    left = (4, 7)
    right = (14, 4)
    fx.place(left[0], left[1], CORE, rotation=EAST)
    # the right core sits in the bottom band, so its arrow must point north
    fx.place(right[0], right[1], CORE, rotation=NORTH)
    fx.tick(1)

    left_state = core_state(fx, left)
    right_state = core_state(fx, right)
    check("structure.shared-horizontal.left-formed", left_state["formed"], True)
    check("structure.shared-horizontal.left-reason", left_state["failReason"], NONE)
    check("structure.shared-horizontal.left-bounds", bounds(left_state), (4, 4, 8, 8))
    check("structure.shared-horizontal.right-formed", right_state["formed"], True)
    check("structure.shared-horizontal.right-reason", right_state["failReason"], NONE)
    check("structure.shared-horizontal.right-bounds", bounds(right_state), (10, 4, 8, 8))

    shared = (10, 8)
    fx.place(shared[0], shared[1], ITEM_INPUT)
    fx.tick(1)
    check("structure.shared-horizontal.port-left-formed", core_state(fx, left)["formed"], True)
    check("structure.shared-horizontal.port-right-formed", core_state(fx, right)["formed"], True)
    fx.set(shared[0], shared[1], items={"copper": 100})
    fx.tick(1)
    check("structure.shared-horizontal.port-left-received",
          fx.building(left[0], left[1])["items"].get("copper", 0), 49)
    check("structure.shared-horizontal.port-right-received",
          fx.building(right[0], right[1])["items"].get("copper", 0), 49)
    check("structure.shared-horizontal.port-leftover",
          fx.building(shared[0], shared[1])["items"].get("copper", 0), 2)


def test_shared_2x2_shell(fx):
    """A 2x2 shell can fill four tiles of the band shared by two factories."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    place_frame(fx, 4, 10, 8, 8)
    fx.place(6, 10, SHELL_LARGE)
    top = (4, 7)
    bottom = (4, 13)
    fx.place(top[0], top[1], CORE)
    fx.place(bottom[0], bottom[1], CORE)
    fx.tick(1)

    top_state = core_state(fx, top)
    bottom_state = core_state(fx, bottom)
    check("structure.shared-2x2.top-formed", top_state["formed"], True)
    check("structure.shared-2x2.top-reason", top_state["failReason"], NONE)
    check("structure.shared-2x2.top-bounds", bounds(top_state), (4, 4, 8, 8))
    check("structure.shared-2x2.bottom-formed", bottom_state["formed"], True)
    check("structure.shared-2x2.bottom-reason", bottom_state["failReason"], NONE)
    check("structure.shared-2x2.bottom-bounds", bounds(bottom_state), (4, 10, 8, 8))


def test_2x2_shell_on_border_forms(fx):
    """Replacing a band corner with a 2x2 shell still forms the factory."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    fx.place(4, 10, SHELL_LARGE)
    fx.place(10, 10, SHELL_LARGE)
    anchor = (4, 7)
    fx.place(anchor[0], anchor[1], CORE)
    fx.tick(1)

    state = core_state(fx, anchor)
    check("structure.2x2-border.formed", state["formed"], True)
    check("structure.2x2-border.reason", state["failReason"], NONE)
    check("structure.2x2-border.bounds", bounds(state), (4, 4, 8, 8))


def test_2x2_shell_interior_blocks(fx):
    """If any one of a 2x2 shell's four tiles lies in the interior, the rectangle fails."""
    # Each anchor puts exactly one of the four tiles in the 8x8 interior while
    # the other three stay in the band, covering all four interior corners.
    anchors = (
        ("top-left", (5, 5)),
        ("top-right", (9, 5)),
        ("bottom-left", (5, 9)),
        ("bottom-right", (9, 9)),
    )
    for label, shell in anchors:
        fx.reset(48, 48)
        place_frame(fx, 4, 4, 8, 8)
        fx.place(shell[0], shell[1], SHELL_LARGE)
        anchor = (4, 7)
        fx.place(anchor[0], anchor[1], CORE)
        fx.tick(1)
        state = core_state(fx, anchor)
        check(f"structure.2x2-interior-{label}.formed", state["formed"], False)
        check(f"structure.2x2-interior-{label}.reason", state["failReason"], INTERIOR_BLOCK)
        check(f"structure.2x2-interior-{label}.bounds", bounds(state), (4, 4, 8, 8))


def test_2x2_shell_insulates_power(fx):
    """An outside beam node cannot shoot power through a 2x2 shell into the interior."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    fx.place(4, 7, CORE)
    fx.place(8, 7, PRESS)
    # This 2x2 shell covers the two top-band tiles the beam from (8, 3) crosses.
    fx.place(7, 4, SHELL_LARGE)
    fx.place(8, 3, "beam-node")
    fx.place(8, 2, GENERATOR)
    fx.tick(1)
    state = core_state(fx, (4, 7))
    check("structure.2x2-power.formed", state["formed"], True)
    check("structure.2x2-power.reason", state["failReason"], NONE)
    check("structure.2x2-power.bounds", bounds(state), (4, 4, 8, 8))
    fx.tick(5)

    press = power(fx, (8, 7))
    core = power(fx, (4, 7))
    beam = power(fx, (8, 3))
    check_close("structure.2x2-power.press-status", press["status"], 0.0)
    check("structure.2x2-power.press-on-core", press["graph"], core["graph"])
    check("structure.2x2-power.beam-separate", press["graph"] != beam["graph"], True)


def test_multiple_cores_in_one_rectangle(fx):
    """An interior core is not a band member and does not conflict with the manager."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 10, 10)
    first = (4, 7)
    second = (6, 10)  # fully inside the 6x6 interior of the 10x10 rectangle
    fx.place(first[0], first[1], CORE)
    fx.tick(1)
    state = core_state(fx, first)
    check("structure.multi-core.single-formed", state["formed"], True)
    check("structure.multi-core.single-bounds", bounds(state), (4, 4, 10, 10))

    fx.place(second[0], second[1], CORE)
    fx.tick(1)
    first_state = core_state(fx, first)
    check("structure.multi-core.first-formed", first_state["formed"], True)
    check("structure.multi-core.first-reason", first_state["failReason"], NONE)
    check("structure.multi-core.first-bounds", bounds(first_state), (4, 4, 10, 10))
    second_state = core_state(fx, second)
    check("structure.multi-core.second-formed", second_state["formed"], False)
    check("structure.multi-core.second-reason", second_state["failReason"], CORE_OFF_FRAME)
    check("structure.multi-core.second-bounds", bounds(second_state), (4, 4, 10, 10))

    fx.remove(second[0], second[1])
    fx.tick(1)
    state = core_state(fx, first)
    check("structure.multi-core.recovered-formed", state["formed"], True)
    check("structure.multi-core.recovered-reason", state["failReason"], NONE)
    check("structure.multi-core.recovered-bounds", bounds(state), (4, 4, 10, 10))


def test_two_band_cores_in_one_rectangle(fx):
    """Two cores in one band both facing the same interior invalidate the rectangle."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    lower = (6, 4)   # footprint x6..7, y4..5: the whole 2x2 lies in the bottom band
    upper = (6, 10)  # footprint x6..7, y10..11: the whole 2x2 lies in the top band
    fx.place(lower[0], lower[1], CORE, rotation=NORTH)
    fx.tick(1)
    state = core_state(fx, lower)
    check("structure.two-band-cores.single-formed", state["formed"], True)
    check("structure.two-band-cores.single-reason", state["failReason"], NONE)
    check("structure.two-band-cores.single-bounds", bounds(state), (4, 4, 8, 8))

    fx.place(upper[0], upper[1], CORE, rotation=SOUTH)
    fx.tick(1)
    for label, anchor in (("lower", lower), ("upper", upper)):
        state = core_state(fx, anchor)
        check(f"structure.two-band-cores.{label}-formed", state["formed"], False)
        check(f"structure.two-band-cores.{label}-reason", state["failReason"], MULTIPLE_CORES)
        check(f"structure.two-band-cores.{label}-bounds", bounds(state), (4, 4, 8, 8))

    fx.remove(lower[0], lower[1])
    # removing that core also cleared the four bottom-band cells it occupied
    for x in (6, 7):
        for y in (4, 5):
            fx.place(x, y, SHELL)
    fx.tick(1)
    state = core_state(fx, upper)
    check("structure.two-band-cores.recovered-formed", state["formed"], True)
    check("structure.two-band-cores.recovered-reason", state["failReason"], NONE)
    check("structure.two-band-cores.recovered-bounds", bounds(state), (4, 4, 8, 8))


def test_partially_overlapping_core_counts(fx):
    """A core crossing the band boundary is not a band member, so it cannot manage or conflict."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 10, 10)
    first = (4, 7)
    partial = (13, 6)  # its left column lies in the 10x10 right band, its right column outside
    fx.place(first[0], first[1], CORE)
    fx.tick(1)
    check("structure.partial-core.single-formed", core_state(fx, first)["formed"], True)

    fx.place(partial[0], partial[1], CORE)
    fx.tick(1)
    check("structure.partial-core.first-formed", core_state(fx, first)["formed"], True)
    check("structure.partial-core.first-reason", core_state(fx, first)["failReason"], NONE)
    check("structure.partial-core.first-bounds", bounds(core_state(fx, first)), (4, 4, 10, 10))
    check("structure.partial-core.partial-formed", core_state(fx, partial)["formed"], False)
    check("structure.partial-core.partial-reason",
          core_state(fx, partial)["failReason"], FRAME_GAP)

    fx.remove(partial[0], partial[1])
    # removing that core also vacated the two right-band tiles it had replaced
    fx.place(13, 6, SHELL)
    fx.place(13, 7, SHELL)
    fx.tick(1)
    state = core_state(fx, first)
    check("structure.partial-core.recovered-formed", state["formed"], True)
    check("structure.partial-core.recovered-reason", state["failReason"], NONE)
    check("structure.partial-core.recovered-bounds", bounds(state), (4, 4, 10, 10))


def test_shared_rectangle_isolated_from_other_multi_core(fx):
    """Interior cores in a neighbouring rectangle do not invalidate a shared-frame factory."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    place_frame(fx, 4, 10, 8, 8)
    top = (4, 7)
    bottom_first = (6, 12)   # both bottom cores sit fully inside the bottom interior
    bottom_second = (8, 14)
    fx.place(top[0], top[1], CORE)
    fx.place(bottom_first[0], bottom_first[1], CORE)
    fx.place(bottom_second[0], bottom_second[1], CORE)
    fx.tick(1)

    top_state = core_state(fx, top)
    check("structure.shared-isolation.top-formed", top_state["formed"], True)
    check("structure.shared-isolation.top-reason", top_state["failReason"], NONE)
    check("structure.shared-isolation.top-bounds", bounds(top_state), (4, 4, 8, 8))
    for label, anchor in (("first", bottom_first), ("second", bottom_second)):
        state = core_state(fx, anchor)
        check(f"structure.shared-isolation.bottom-{label}-formed", state["formed"], False)
        check(f"structure.shared-isolation.bottom-{label}-reason", state["failReason"], CORE_OFF_FRAME)
        check(f"structure.shared-isolation.bottom-{label}-bounds", bounds(state), (4, 10, 8, 8))


# ---------------------------------------------------------------------------
# Team isolation (task #30)
#
# Coordinates are those of the 8x8 structure above. The factories sit in the
# 4x4 interior and never touch the core, so the only path between them is the
# core cache. No generator and no liquid source is placed: the fixtures seed
# inventories directly, so a factory that is not powered neither consumes nor
# produces and every observed value is one routing move.
# ---------------------------------------------------------------------------

TEAM = "sharded"
ENEMY = "crux"

ITEM_DEMAND = "surge-smelter"   # 3x3, consumes copper/lead/titanium/silicon
ITEM_SUPPLY = "graphite-press"  # 2x2, produces graphite from coal
LIQUID_FACTORY = "electrolyzer" # 3x3, consumes water, produces ozone/hydrogen
# task #35: the core only hands a kind to an output port while it holds half of
# its per-kind capacity. These stock levels are exactly at that gate, so under
# #48 batching a full port room (20 items or 50 liquid) moves on the same-team
# tick and nothing moves while the port belongs to the enemy team.
ITEM_OUTPUT_STOCK = 50
LIQUID_OUTPUT_STOCK = 100

COPPER = "copper"
GRAPHITE = "graphite"
WATER = "water"
OZONE = "ozone"

TEAM_CORE = (4, 7)
# ports on the top band: columns 6 and 9, row 4
TEAM_ITEM_INPUT = (6, 4)
TEAM_ITEM_OUTPUT = (9, 4)
TEAM_LIQUID_INPUT = (6, 4)
TEAM_LIQUID_OUTPUT = (9, 4)
# factories in the interior, none adjacent to the core
TEAM_ITEM_DEMAND = (8, 8)
TEAM_ITEM_SUPPLY = (7, 7)
TEAM_LIQUID_FACTORY = (8, 7)


def _place_team_structure(fx, ports=(), factories=()):
    """Places the 8x8 frame, the core, the given ports and interior factories, then scans once."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8, ports=ports)
    fx.place(TEAM_CORE[0], TEAM_CORE[1], CORE)
    for anchor, name in factories:
        fx.place(anchor[0], anchor[1], name)
    fx.tick(1)
    check("structure.team.formed", core_state(fx, TEAM_CORE)["formed"], True)


def _switch_team(fx, anchor, team):
    """Changes the building's team in place; the tile is not removed or rebuilt."""
    fx.set(anchor[0], anchor[1], fields={"team": team})


def _item(build, name):
    return build["items"].get(name, 0)


def _fluid(build, name):
    return build["liquids"].get(name, 0)


def test_team_item_input_to_core(fx):
    """An enemy item input port cannot hand its stock to the core; switching back restores it."""
    _place_team_structure(fx, ports=(((2, 0), ITEM_INPUT),))
    check("structure.team.item-input.base-team", fx.building(*TEAM_ITEM_INPUT)["team"], TEAM)

    # same-team control: under #48 the port's whole 10-item stock moves in one tick
    fx.set(*TEAM_ITEM_INPUT, items={COPPER: 10})
    fx.tick(1)
    check("structure.team.item-input.same-team-out", _item(fx.building(*TEAM_ITEM_INPUT), COPPER), 0)
    check("structure.team.item-input.same-team-in", _item(fx.building(*TEAM_CORE), COPPER), 10)

    # switch the port alone to the enemy team without rebuilding it
    fx.set(*TEAM_ITEM_INPUT, items={COPPER: 10})
    fx.set(*TEAM_CORE, items={COPPER: 0})
    _switch_team(fx, TEAM_ITEM_INPUT, ENEMY)
    check("structure.team.item-input.enemy-team", fx.building(*TEAM_ITEM_INPUT)["team"], ENEMY)
    fx.tick(1)
    check("structure.team.item-input.enemy-still-formed", core_state(fx, TEAM_CORE)["formed"], True)
    check("structure.team.item-input.enemy-move", _item(fx.building(*TEAM_ITEM_INPUT), COPPER), 10)
    check("structure.team.item-input.enemy-core", _item(fx.building(*TEAM_CORE), COPPER), 0)

    # switch back: the very next routing tick moves again
    _switch_team(fx, TEAM_ITEM_INPUT, TEAM)
    fx.tick(1)
    check("structure.team.item-input.restored-out", _item(fx.building(*TEAM_ITEM_INPUT), COPPER), 0)
    check("structure.team.item-input.restored-in", _item(fx.building(*TEAM_CORE), COPPER), 10)


def test_team_core_to_item_factory(fx):
    """The core cannot feed an enemy item factory; switching back restores the feed."""
    _place_team_structure(fx, factories=((TEAM_ITEM_DEMAND, ITEM_DEMAND),))
    check("structure.team.item-demand.base-team", fx.building(*TEAM_ITEM_DEMAND)["team"], TEAM)

    fx.set(*TEAM_CORE, items={COPPER: 10})
    fx.set(*TEAM_ITEM_DEMAND, items={COPPER: 0})
    fx.tick(1)
    check_close("structure.team.item-demand.same-team-power", power(fx, TEAM_ITEM_DEMAND)["status"], 0.0)
    check("structure.team.item-demand.same-team-out", _item(fx.building(*TEAM_CORE), COPPER), 0)
    check("structure.team.item-demand.same-team-in", _item(fx.building(*TEAM_ITEM_DEMAND), COPPER), 10)

    fx.set(*TEAM_CORE, items={COPPER: 10})
    fx.set(*TEAM_ITEM_DEMAND, items={COPPER: 0})
    _switch_team(fx, TEAM_ITEM_DEMAND, ENEMY)
    check("structure.team.item-demand.enemy-team", fx.building(*TEAM_ITEM_DEMAND)["team"], ENEMY)
    fx.tick(1)
    check("structure.team.item-demand.enemy-still-formed", core_state(fx, TEAM_CORE)["formed"], True)
    check("structure.team.item-demand.enemy-supply", _item(fx.building(*TEAM_CORE), COPPER), 10)
    check("structure.team.item-demand.enemy-factory", _item(fx.building(*TEAM_ITEM_DEMAND), COPPER), 0)

    _switch_team(fx, TEAM_ITEM_DEMAND, TEAM)
    fx.tick(1)
    check("structure.team.item-demand.restored-out", _item(fx.building(*TEAM_CORE), COPPER), 0)
    check("structure.team.item-demand.restored-in", _item(fx.building(*TEAM_ITEM_DEMAND), COPPER), 10)


def test_team_item_factory_to_core(fx):
    """An enemy item factory's stock cannot be collected by the core; switching back restores it."""
    _place_team_structure(fx, factories=((TEAM_ITEM_SUPPLY, ITEM_SUPPLY),))
    check("structure.team.item-supply.base-team", fx.building(*TEAM_ITEM_SUPPLY)["team"], TEAM)

    fx.set(*TEAM_ITEM_SUPPLY, items={GRAPHITE: 10})
    fx.set(*TEAM_CORE, items={GRAPHITE: 0})
    fx.tick(1)
    check("structure.team.item-supply.same-team-out", _item(fx.building(*TEAM_ITEM_SUPPLY), GRAPHITE), 0)
    check("structure.team.item-supply.same-team-in", _item(fx.building(*TEAM_CORE), GRAPHITE), 10)

    fx.set(*TEAM_ITEM_SUPPLY, items={GRAPHITE: 10})
    fx.set(*TEAM_CORE, items={GRAPHITE: 0})
    _switch_team(fx, TEAM_ITEM_SUPPLY, ENEMY)
    check("structure.team.item-supply.enemy-team", fx.building(*TEAM_ITEM_SUPPLY)["team"], ENEMY)
    fx.tick(1)
    check("structure.team.item-supply.enemy-still-formed", core_state(fx, TEAM_CORE)["formed"], True)
    check("structure.team.item-supply.enemy-factory", _item(fx.building(*TEAM_ITEM_SUPPLY), GRAPHITE), 10)
    check("structure.team.item-supply.enemy-core", _item(fx.building(*TEAM_CORE), GRAPHITE), 0)

    _switch_team(fx, TEAM_ITEM_SUPPLY, TEAM)
    fx.tick(1)
    check("structure.team.item-supply.restored-out", _item(fx.building(*TEAM_ITEM_SUPPLY), GRAPHITE), 0)
    check("structure.team.item-supply.restored-in", _item(fx.building(*TEAM_CORE), GRAPHITE), 10)


def test_team_core_to_item_output(fx):
    """The core cannot fill an enemy item output port; switching back restores the route."""
    _place_team_structure(fx, ports=(((5, 0), ITEM_OUTPUT),))
    check("structure.team.item-output.base-team", fx.building(*TEAM_ITEM_OUTPUT)["team"], TEAM)

    fx.set(*TEAM_CORE, items={COPPER: ITEM_OUTPUT_STOCK})
    fx.tick(1)
    check("structure.team.item-output.same-team-out", _item(fx.building(*TEAM_CORE), COPPER), ITEM_OUTPUT_STOCK - 20)
    check("structure.team.item-output.same-team-in", _item(fx.building(*TEAM_ITEM_OUTPUT), COPPER), 20)

    fx.set(*TEAM_CORE, items={COPPER: ITEM_OUTPUT_STOCK})
    fx.set(*TEAM_ITEM_OUTPUT, items={COPPER: 0})
    _switch_team(fx, TEAM_ITEM_OUTPUT, ENEMY)
    check("structure.team.item-output.enemy-team", fx.building(*TEAM_ITEM_OUTPUT)["team"], ENEMY)
    fx.tick(1)
    check("structure.team.item-output.enemy-still-formed", core_state(fx, TEAM_CORE)["formed"], True)
    check("structure.team.item-output.enemy-core", _item(fx.building(*TEAM_CORE), COPPER), ITEM_OUTPUT_STOCK)
    check("structure.team.item-output.enemy-port", _item(fx.building(*TEAM_ITEM_OUTPUT), COPPER), 0)

    _switch_team(fx, TEAM_ITEM_OUTPUT, TEAM)
    fx.tick(1)
    check("structure.team.item-output.restored-out", _item(fx.building(*TEAM_CORE), COPPER), ITEM_OUTPUT_STOCK - 20)
    check("structure.team.item-output.restored-in", _item(fx.building(*TEAM_ITEM_OUTPUT), COPPER), 20)


def test_team_liquid_input_to_core(fx):
    """An enemy liquid input port cannot hand its liquid to the core; switching back restores it."""
    _place_team_structure(fx, ports=(((2, 0), LIQUID_INPUT),))
    check("structure.team.liquid-input.base-team", fx.building(*TEAM_LIQUID_INPUT)["team"], TEAM)

    fx.set(*TEAM_LIQUID_INPUT, liquids={WATER: 20})
    fx.tick(1)
    check_close("structure.team.liquid-input.same-team-out", _fluid(fx.building(*TEAM_LIQUID_INPUT), WATER), 0.0)
    check_close("structure.team.liquid-input.same-team-in", _fluid(fx.building(*TEAM_CORE), WATER), 20.0)

    fx.set(*TEAM_LIQUID_INPUT, liquids={WATER: 20})
    fx.set(*TEAM_CORE, liquids={WATER: 0})
    _switch_team(fx, TEAM_LIQUID_INPUT, ENEMY)
    check("structure.team.liquid-input.enemy-team", fx.building(*TEAM_LIQUID_INPUT)["team"], ENEMY)
    fx.tick(1)
    check("structure.team.liquid-input.enemy-still-formed", core_state(fx, TEAM_CORE)["formed"], True)
    check_close("structure.team.liquid-input.enemy-move", _fluid(fx.building(*TEAM_LIQUID_INPUT), WATER), 20.0)
    check_close("structure.team.liquid-input.enemy-core", _fluid(fx.building(*TEAM_CORE), WATER), 0.0)

    _switch_team(fx, TEAM_LIQUID_INPUT, TEAM)
    fx.tick(1)
    check_close("structure.team.liquid-input.restored-out", _fluid(fx.building(*TEAM_LIQUID_INPUT), WATER), 0.0)
    check_close("structure.team.liquid-input.restored-in", _fluid(fx.building(*TEAM_CORE), WATER), 20.0)


def test_team_core_to_liquid_factory(fx):
    """The core cannot feed an enemy liquid factory; switching back restores the feed."""
    _place_team_structure(fx, factories=((TEAM_LIQUID_FACTORY, LIQUID_FACTORY),))
    check("structure.team.liquid-demand.base-team", fx.building(*TEAM_LIQUID_FACTORY)["team"], TEAM)

    fx.set(*TEAM_CORE, liquids={WATER: 20})
    fx.set(*TEAM_LIQUID_FACTORY, liquids={WATER: 0})
    fx.tick(1)
    check_close("structure.team.liquid-demand.same-team-power", power(fx, TEAM_LIQUID_FACTORY)["status"], 0.0)
    check_close("structure.team.liquid-demand.same-team-out", _fluid(fx.building(*TEAM_CORE), WATER), 0.0)
    check_close("structure.team.liquid-demand.same-team-in", _fluid(fx.building(*TEAM_LIQUID_FACTORY), WATER), 20.0)

    fx.set(*TEAM_CORE, liquids={WATER: 20})
    fx.set(*TEAM_LIQUID_FACTORY, liquids={WATER: 0})
    _switch_team(fx, TEAM_LIQUID_FACTORY, ENEMY)
    check("structure.team.liquid-demand.enemy-team", fx.building(*TEAM_LIQUID_FACTORY)["team"], ENEMY)
    fx.tick(1)
    check("structure.team.liquid-demand.enemy-still-formed", core_state(fx, TEAM_CORE)["formed"], True)
    check_close("structure.team.liquid-demand.enemy-supply", _fluid(fx.building(*TEAM_CORE), WATER), 20.0)
    check_close("structure.team.liquid-demand.enemy-factory", _fluid(fx.building(*TEAM_LIQUID_FACTORY), WATER), 0.0)

    _switch_team(fx, TEAM_LIQUID_FACTORY, TEAM)
    fx.tick(1)
    check_close("structure.team.liquid-demand.restored-out", _fluid(fx.building(*TEAM_CORE), WATER), 0.0)
    check_close("structure.team.liquid-demand.restored-in", _fluid(fx.building(*TEAM_LIQUID_FACTORY), WATER), 20.0)


def test_team_liquid_factory_to_core(fx):
    """An enemy liquid factory's stock cannot be collected by the core; switching back restores it."""
    _place_team_structure(fx, factories=((TEAM_LIQUID_FACTORY, LIQUID_FACTORY),))
    check("structure.team.liquid-supply.base-team", fx.building(*TEAM_LIQUID_FACTORY)["team"], TEAM)

    fx.set(*TEAM_LIQUID_FACTORY, liquids={OZONE: 10})
    fx.set(*TEAM_CORE, liquids={OZONE: 0})
    fx.tick(1)
    check_close("structure.team.liquid-supply.same-team-out", _fluid(fx.building(*TEAM_LIQUID_FACTORY), OZONE), 0.0)
    check_close("structure.team.liquid-supply.same-team-in", _fluid(fx.building(*TEAM_CORE), OZONE), 10.0)

    fx.set(*TEAM_LIQUID_FACTORY, liquids={OZONE: 10})
    fx.set(*TEAM_CORE, liquids={OZONE: 0})
    _switch_team(fx, TEAM_LIQUID_FACTORY, ENEMY)
    check("structure.team.liquid-supply.enemy-team", fx.building(*TEAM_LIQUID_FACTORY)["team"], ENEMY)
    fx.tick(1)
    check("structure.team.liquid-supply.enemy-still-formed", core_state(fx, TEAM_CORE)["formed"], True)
    check_close("structure.team.liquid-supply.enemy-factory", _fluid(fx.building(*TEAM_LIQUID_FACTORY), OZONE), 10.0)
    check_close("structure.team.liquid-supply.enemy-core", _fluid(fx.building(*TEAM_CORE), OZONE), 0.0)

    _switch_team(fx, TEAM_LIQUID_FACTORY, TEAM)
    fx.tick(1)
    check_close("structure.team.liquid-supply.restored-out", _fluid(fx.building(*TEAM_LIQUID_FACTORY), OZONE), 0.0)
    check_close("structure.team.liquid-supply.restored-in", _fluid(fx.building(*TEAM_CORE), OZONE), 10.0)


def test_team_core_to_liquid_output(fx):
    """The core cannot fill an enemy liquid output port; switching back restores the route."""
    _place_team_structure(fx, ports=(((5, 0), LIQUID_OUTPUT),))
    fx.config(TEAM_LIQUID_OUTPUT[0], TEAM_LIQUID_OUTPUT[1], WATER, kind="liquid")
    check("structure.team.liquid-output.base-team", fx.building(*TEAM_LIQUID_OUTPUT)["team"], TEAM)

    fx.set(*TEAM_CORE, liquids={WATER: LIQUID_OUTPUT_STOCK})
    fx.tick(1)
    check_close("structure.team.liquid-output.same-team-out", _fluid(fx.building(*TEAM_CORE), WATER),
                LIQUID_OUTPUT_STOCK - 50.0)
    check_close("structure.team.liquid-output.same-team-in", _fluid(fx.building(*TEAM_LIQUID_OUTPUT), WATER), 50.0)

    fx.set(*TEAM_CORE, liquids={WATER: LIQUID_OUTPUT_STOCK})
    fx.set(*TEAM_LIQUID_OUTPUT, liquids={WATER: 0})
    _switch_team(fx, TEAM_LIQUID_OUTPUT, ENEMY)
    check("structure.team.liquid-output.enemy-team", fx.building(*TEAM_LIQUID_OUTPUT)["team"], ENEMY)
    fx.tick(1)
    check("structure.team.liquid-output.enemy-still-formed", core_state(fx, TEAM_CORE)["formed"], True)
    check_close("structure.team.liquid-output.enemy-core", _fluid(fx.building(*TEAM_CORE), WATER),
                float(LIQUID_OUTPUT_STOCK))
    check_close("structure.team.liquid-output.enemy-port", _fluid(fx.building(*TEAM_LIQUID_OUTPUT), WATER), 0.0)

    _switch_team(fx, TEAM_LIQUID_OUTPUT, TEAM)
    fx.tick(1)
    check_close("structure.team.liquid-output.restored-out", _fluid(fx.building(*TEAM_CORE), WATER),
                LIQUID_OUTPUT_STOCK - 50.0)
    check_close("structure.team.liquid-output.restored-in", _fluid(fx.building(*TEAM_LIQUID_OUTPUT), WATER), 50.0)


def test_team_power_isolation_preserved(fx):
    """The existing insulation rule stays: an outside beam node still cannot power the interior."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    fx.place(TEAM_CORE[0], TEAM_CORE[1], CORE)
    fx.place(8, 7, "multi-press")
    fx.place(8, 3, "beam-node")
    fx.place(8, 2, "power-source")
    fx.tick(1)
    check("structure.team.power-isolation.formed", core_state(fx, TEAM_CORE)["formed"], True)
    fx.tick(5)

    press = power(fx, (8, 7))
    core = power(fx, TEAM_CORE)
    beam = power(fx, (8, 3))
    check_close("structure.team.power-isolation.press-status", press["status"], 0.0)
    check("structure.team.power-isolation.press-on-core", press["graph"], core["graph"])
    check("structure.team.power-isolation.beam-separate", press["graph"] != beam["graph"], True)


# ---------------------------------------------------------------------------
# Local invalidation (tasks #39 and #43)
#
# A formed core depends on its +-maxSize read box; an unformed core also covers the
# connected frame-part bounding box plus an adjacent ring reported by its last
# scan. A core also rescans on a first scan or after a global reload.
# scanCount counts the real scanStructure() calls; lastChange only follows
# world.tileChanges when a scan actually happened.
#
# Task #43 narrows the trigger from "a tile at this position changed" to "a
# change this scan actually reads": a shell/core/port change, or a change to a
# building with an item, liquid or power module. A plain copper wall has none of
# those, so placing or removing one must not rescan even inside a dependency box.
# The boundary hits below therefore use isolated frame-part shells (relevant,
# but unable to replace the existing formed rectangle). The copper-wall tests
# further down assert the new "irrelevant placement is free" contract.
# ---------------------------------------------------------------------------


def test_invalidation_formed_read_box(fx):
    """A formed core scans for +-26 changes, never for +-27 or remote ones."""
    fx.reset(96, 96)
    # 16x16 frame x32..47, y32..47; core anchor (36,32) -> box x10..62, y6..58 (all on-map)
    place_frame(fx, 32, 32, 16, 16)
    anchor = (36, 32)
    # the anchor sits in the bottom band; its arrow must point north into the interior
    fx.place(anchor[0], anchor[1], CORE, rotation=NORTH)
    fx.tick(1)

    state = core_probe(fx, anchor)
    check("structure.invalidation.formed", state["formed"], True)
    check("structure.invalidation.bounds", bounds(state), (32, 32, 16, 16))
    check("structure.invalidation.first-scan", state["scanCount"], 1)
    check("structure.invalidation.first-last-change", state["lastChange"] != -2, True)

    # A stable tick neither scans nor changes lastChange.
    before = core_probe(fx, anchor)
    fx.tick(2)
    state = core_probe(fx, anchor)
    check("structure.invalidation.stable.no-scan", state["scanCount"], before["scanCount"])
    check("structure.invalidation.stable.last-change", state["lastChange"], before["lastChange"])

    # Remote change far outside the box: neither scanCount nor lastChange follows.
    before = core_probe(fx, anchor)
    fx.place(82, 82, "copper-wall")
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.remote.place.no-scan", state["scanCount"], before["scanCount"])
    check("structure.invalidation.remote.place.last-change", state["lastChange"], before["lastChange"])
    check("structure.invalidation.remote.place.still-formed", state["formed"], True)
    fx.remove(82, 82)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.remote.remove.no-scan", state["scanCount"], before["scanCount"])
    check("structure.invalidation.remote.remove.last-change", state["lastChange"], before["lastChange"])

    # Inclusive +-26 boundary: a relevant frame-part change on all four sides
    # and at all four corners hits exactly once. An isolated shell cannot form
    # a replacement rectangle, so the original formed state must stay intact.
    hits = (
        (62, 32), (36, 58), (10, 32), (36, 6),
        (62, 58), (10, 6), (62, 6), (10, 58),
    )
    for x, y in hits:
        before = scan_count(fx, anchor)
        fx.place(x, y, SHELL)
        fx.tick(1)
        check(f"structure.invalidation.hit-{x}-{y}.place", scan_count(fx, anchor) - before, 1)
        check(f"structure.invalidation.hit-{x}-{y}.formed", core_state(fx, anchor)["formed"], True)
        check(f"structure.invalidation.hit-{x}-{y}.bounds", bounds(core_state(fx, anchor)), (32, 32, 16, 16))
        before = scan_count(fx, anchor)
        fx.remove(x, y)
        fx.tick(1)
        check(f"structure.invalidation.hit-{x}-{y}.remove", scan_count(fx, anchor) - before, 1)
        check(f"structure.invalidation.hit-{x}-{y}.restored", core_state(fx, anchor)["formed"], True)

    # One tile past the boundary on every side and at the corners: no scan.
    misses = (
        (63, 32), (36, 59), (9, 32), (36, 5),
        (63, 58), (62, 59), (9, 6), (10, 5),
    )
    for x, y in misses:
        before = core_probe(fx, anchor)
        fx.place(x, y, SHELL)
        fx.tick(1)
        state = core_probe(fx, anchor)
        check(f"structure.invalidation.miss-{x}-{y}.place", state["scanCount"], before["scanCount"])
        check(f"structure.invalidation.miss-{x}-{y}.last-change", state["lastChange"], before["lastChange"])
        fx.remove(x, y)
        fx.tick(1)
        state = core_probe(fx, anchor)
        check(f"structure.invalidation.miss-{x}-{y}.remove", state["scanCount"], before["scanCount"])

    # Several changes in one tick merge into one scan, even when a remote change is mixed in.
    before = scan_count(fx, anchor)
    fx.place(62, 32, SHELL)
    fx.place(36, 58, SHELL)
    fx.place(70, 70, SHELL)
    fx.tick(1)
    check("structure.invalidation.multi-change.place", scan_count(fx, anchor) - before, 1)
    check("structure.invalidation.multi-change.still-formed", core_probe(fx, anchor)["formed"], True)
    before = scan_count(fx, anchor)
    fx.remove(62, 32)
    fx.remove(36, 58)
    fx.remove(70, 70)
    fx.tick(1)
    check("structure.invalidation.multi-change.remove", scan_count(fx, anchor) - before, 1)
    check("structure.invalidation.multi-change.restored", core_state(fx, anchor)["formed"], True)


def test_invalidation_unformed_and_new_core(fx):
    """An unformed core ignores remote changes, rescans in-box, and a new core scans first."""
    fx.reset(48, 48)
    anchor = (4, 4)
    fx.place(anchor[0], anchor[1], CORE)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.unformed.first-scan", state["scanCount"], 1)
    check("structure.invalidation.unformed.not-formed", state["formed"], False)
    check("structure.invalidation.unformed.reason", state["failReason"], CORE_OFF_FRAME)

    # Remote wall (45,45) is outside the bare core's box x0..20, y0..20.
    before = core_probe(fx, anchor)
    fx.place(45, 45, "copper-wall")
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.unformed.remote.no-scan", state["scanCount"], before["scanCount"])
    check("structure.invalidation.unformed.remote.last-change", state["lastChange"], before["lastChange"])
    fx.remove(45, 45)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.unformed.remote.remove-no-scan", state["scanCount"], before["scanCount"])
    check("structure.invalidation.unformed.remote.remove-last-change", state["lastChange"], before["lastChange"])

    # An in-box shell at (2,2) is the only changed tile for this core and does not attach it.
    before = scan_count(fx, anchor)
    fx.place(2, 2, SHELL)
    fx.tick(1)
    check("structure.invalidation.unformed.in-box.scan", scan_count(fx, anchor) - before, 1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.unformed.in-box.still-unformed", state["formed"], False)
    check("structure.invalidation.unformed.in-box.reason", state["failReason"], CORE_OFF_FRAME)
    before = scan_count(fx, anchor)
    fx.remove(2, 2)
    fx.tick(1)
    check("structure.invalidation.unformed.in-box.remove-scan", scan_count(fx, anchor) - before, 1)

    # Add the rest of an 8x8 frame around the existing core in one tick: one scan forms it.
    before = scan_count(fx, anchor)
    for x, y in frame_cells(4, 2, 8, 8):
        if 4 <= x <= 5 and 4 <= y <= 5:
            continue  # the existing core's 2x2 footprint
        fx.place(x, y, SHELL)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.unformed.recover-scan", state["scanCount"] - before, 1)
    check("structure.invalidation.unformed.recovered", state["formed"], True)
    check("structure.invalidation.unformed.recovered-reason", state["failReason"], NONE)
    check("structure.invalidation.unformed.recovered-bounds", bounds(state), (4, 2, 8, 8))

    # A different map size is a world load: a freshly placed core still scans on its first tick.
    fx.reset(64, 48)
    fresh = (30, 20)
    fx.place(fresh[0], fresh[1], CORE)
    fx.tick(1)
    state = core_probe(fx, fresh)
    check("structure.invalidation.map-size.new-core-first-scan", state["scanCount"], 1)
    check("structure.invalidation.map-size.new-core-state", state["failReason"], CORE_OFF_FRAME)


def test_invalidation_shared_read_boxes(fx):
    """Two side-by-side cores each invalidate independently; a shared tile hits both once."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    place_frame(fx, 10, 4, 8, 8)
    left, right = (4, 7), (14, 4)
    fx.place(left[0], left[1], CORE, rotation=EAST)
    fx.place(right[0], right[1], CORE, rotation=NORTH)
    fx.tick(1)
    for label, anchor in (("left", left), ("right", right)):
        state = core_probe(fx, anchor)
        check(f"structure.invalidation.shared.{label}-formed", state["formed"], True)
        check(f"structure.invalidation.shared.{label}-first-scan", state["scanCount"], 1)

    def counts():
        return scan_count(fx, left), scan_count(fx, right)

    # Shared tile (10,8) lies in both boxes: placing a port scans both exactly once.
    before = counts()
    fx.place(10, 8, ITEM_INPUT)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.place-left", after[0] - before[0], 1)
    check("structure.invalidation.shared.place-right", after[1] - before[1], 1)
    check("structure.invalidation.shared.place-left-formed", core_probe(fx, left)["formed"], True)
    check("structure.invalidation.shared.place-right-formed", core_probe(fx, right)["formed"], True)

    # Breaking the shared band invalidates both rectangles in one scan each.
    before = counts()
    fx.remove(10, 8)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.remove-left", after[0] - before[0], 1)
    check("structure.invalidation.shared.remove-right", after[1] - before[1], 1)
    for label, anchor in (("left", left), ("right", right)):
        state = core_probe(fx, anchor)
        check(f"structure.invalidation.shared.{label}-broken", state["formed"], False)
        check(f"structure.invalidation.shared.{label}-broken-reason", state["failReason"], FRAME_GAP)

    # Restoring the shared shell brings both back, each with its own bounds.
    before = counts()
    fx.place(10, 8, SHELL)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.restore-left", after[0] - before[0], 1)
    check("structure.invalidation.shared.restore-right", after[1] - before[1], 1)
    check("structure.invalidation.shared.restore-left-bounds", bounds(core_probe(fx, left)), (4, 4, 8, 8))
    check("structure.invalidation.shared.restore-right-bounds", bounds(core_probe(fx, right)), (10, 4, 8, 8))

    # Right-only relevant tile (35,10): an isolated shell inside right's
    # x0..40,y0..30 box, outside left's x0..30,y0..33 box.
    before = counts()
    fx.place(35, 10, SHELL)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.right-only.place-left", after[0] - before[0], 0)
    check("structure.invalidation.shared.right-only.place-right", after[1] - before[1], 1)
    check("structure.invalidation.shared.right-only.place-formed", core_state(fx, right)["formed"], True)
    before = counts()
    fx.remove(35, 10)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.right-only.remove-left", after[0] - before[0], 0)
    check("structure.invalidation.shared.right-only.remove-right", after[1] - before[1], 1)

    # Left-only relevant tile (10,32): an isolated shell inside left's box
    # y0..33, outside right's y0..30.
    before = counts()
    fx.place(10, 32, SHELL)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.left-only.place-left", after[0] - before[0], 1)
    check("structure.invalidation.shared.left-only.place-right", after[1] - before[1], 0)
    check("structure.invalidation.shared.left-only.place-formed", core_state(fx, left)["formed"], True)
    before = counts()
    fx.remove(10, 32)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.left-only.remove-left", after[0] - before[0], 1)
    check("structure.invalidation.shared.left-only.remove-right", after[1] - before[1], 0)

    # Far outside both boxes: neither rescans.
    before = counts()
    fx.place(35, 35, SHELL)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.remote-left", after[0], before[0])
    check("structure.invalidation.shared.remote-right", after[1], before[1])
    fx.remove(35, 35)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.remote-remove-left", after[0], before[0])
    check("structure.invalidation.shared.remote-remove-right", after[1], before[1])

    # Same tick: shared hit + right-only hit + remote change -> one scan per hit core.
    before = counts()
    fx.place(10, 8, ITEM_INPUT)
    fx.place(35, 10, SHELL)
    fx.place(35, 35, SHELL)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.multi-left", after[0] - before[0], 1)
    check("structure.invalidation.shared.multi-right", after[1] - before[1], 1)
    check("structure.invalidation.shared.multi-left-formed", core_probe(fx, left)["formed"], True)
    check("structure.invalidation.shared.multi-right-formed", core_probe(fx, right)["formed"], True)

    # Task #43: copper walls carry no geometry, power or logistics capability.
    # Placing/removing them anywhere, including in both read boxes, scans neither.
    before = counts()
    walls = ((8, 8), (14, 8), (20, 10), (25, 15), (40, 40))
    for x, y in walls:
        fx.place(x, y, "copper-wall")
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.irrelevant-place-left", after[0], before[0])
    check("structure.invalidation.shared.irrelevant-place-right", after[1], before[1])
    for label, anchor in (("left", left), ("right", right)):
        state = core_probe(fx, anchor)
        check(f"structure.invalidation.shared.irrelevant-place-{label}-formed", state["formed"], True)
        check(f"structure.invalidation.shared.irrelevant-place-{label}-reason", state["failReason"], NONE)
    for x, y in walls:
        fx.remove(x, y)
    fx.tick(1)
    after = counts()
    check("structure.invalidation.shared.irrelevant-remove-left", after[0], before[0])
    check("structure.invalidation.shared.irrelevant-remove-right", after[1], before[1])


def test_invalidation_unformed_fallback_range(fx):
    """An unformed core tracks fallback's connected range plus one ring, then shrinks it.

    The core sits at (30,30) and a connected shell bar reaches x60, 30 tiles
    from the anchor (beyond the +-26 candidate box). The old scan's BFS reads
    that whole bar and reports SIZE_OUT_OF_RANGE with its bounding box, so a
    change in the far part of the bar or on its adjacent edge must still scan.
    """
    fx.reset(80, 80)
    anchor = (30, 30)
    for x in range(32, 61):
        fx.place(x, 30, SHELL)
    fx.place(anchor[0], anchor[1], CORE)
    fx.tick(1)

    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.initial-scan", state["scanCount"], 1)
    check("structure.invalidation.fallback.initial-not-formed", state["formed"], False)
    check("structure.invalidation.fallback.initial-reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.invalidation.fallback.initial-bounds", bounds(state), (30, 30, 31, 2))

    # Unrelated relevant change outside the expanded dependency (which reaches x61): no scan.
    before = core_probe(fx, anchor)
    fx.place(70, 70, SHELL)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.remote.no-scan", state["scanCount"], before["scanCount"])
    check("structure.invalidation.fallback.remote.last-change", state["lastChange"], before["lastChange"])
    check("structure.invalidation.fallback.remote.bounds-unchanged", bounds(state), (30, 30, 31, 2))
    fx.remove(70, 70)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.remote.remove-no-scan", state["scanCount"], before["scanCount"])

    # Adjacent tile x61 is outside +-26 (max x56) but on the BFS bounding box's next ring.
    before = core_probe(fx, anchor)
    fx.place(61, 30, SHELL)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.adjacent-ring.scan", state["scanCount"] - before["scanCount"], 1)
    check("structure.invalidation.fallback.adjacent-ring.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.invalidation.fallback.adjacent-ring.bounds", bounds(state), (30, 30, 32, 2))
    before = core_probe(fx, anchor)
    fx.remove(61, 30)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.adjacent-ring.remove-scan", state["scanCount"] - before["scanCount"], 1)
    check("structure.invalidation.fallback.adjacent-ring.remove-bounds", bounds(state), (30, 30, 31, 2))

    # Remove a far connected shell at x58 (outside +-26): fallback's component now
    # ends at x57, so the result and the dependency both shrink.
    before = core_probe(fx, anchor)
    fx.remove(58, 30)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.connected-far.scan", state["scanCount"] - before["scanCount"], 1)
    check("structure.invalidation.fallback.connected-far.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.invalidation.fallback.connected-far.bounds", bounds(state), (30, 30, 28, 2))

    # The new dependency reaches x58 (bbox max 57 plus its adjacent ring). x59 is
    # now outside, so removing that disconnected shell must not scan.
    before = core_probe(fx, anchor)
    fx.remove(59, 30)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.shrunk.outside-no-scan", state["scanCount"] - before["scanCount"], 0)
    check("structure.invalidation.fallback.shrunk.outside-last-change", state["lastChange"], before["lastChange"])
    check("structure.invalidation.fallback.shrunk.outside-bounds", bounds(state), (30, 30, 28, 2))

    # x58 is inside the shrunk dependency (and adjacent to the connected bar): scan.
    before = core_probe(fx, anchor)
    fx.place(58, 30, SHELL)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.shrunk.inside-scan", state["scanCount"] - before["scanCount"], 1)
    check("structure.invalidation.fallback.shrunk.inside-reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.invalidation.fallback.shrunk.inside-bounds", bounds(state), (30, 30, 29, 2))

    # Remove the bar and build a closed 8x8 frame around the same core in one tick.
    before = core_probe(fx, anchor)
    for x in list(range(32, 59)) + [60]:
        fx.remove(x, 30)
    for x, y in frame_cells(30, 28, 8, 8):
        if 30 <= x <= 31 and 30 <= y <= 31:
            continue  # the existing core's 2x2 footprint
        fx.place(x, y, SHELL)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.recover-scan-once", state["scanCount"] - before["scanCount"], 1)
    check("structure.invalidation.fallback.recovered", state["formed"], True)
    check("structure.invalidation.fallback.recovered-reason", state["failReason"], NONE)
    check("structure.invalidation.fallback.recovered-bounds", bounds(state), (30, 28, 8, 8))

    # Once formed the dependency is just +-26 again: a relevant frame-part
    # change at x57 no longer triggers a scan.
    before = core_probe(fx, anchor)
    fx.place(57, 30, SHELL)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.invalidation.fallback.formed-scope.no-scan", state["scanCount"] - before["scanCount"], 0)
    check("structure.invalidation.fallback.formed-scope.last-change", state["lastChange"], before["lastChange"])
    check("structure.invalidation.fallback.formed-scope.still-formed", state["formed"], True)


# ---------------------------------------------------------------------------
# Multi-controller invalidation and shared component evaluation (task #43)
#
# The two layouts are the ones measured in #41. A copper wall has no frame
# role, no power module and no item/liquid module, so placing or removing one
# must not refresh any controller. Real frame-part changes still refresh every
# affected controller on the next tick; the connected component BFS/topology
# is evaluated once, not once per controller, and the per-controller results
# are still all correct.
# ---------------------------------------------------------------------------

COMPONENT_PROBE_FIELDS = ("scanCount", "componentScans", "componentBfsVisits")
SHARED_X0 = 16
SHARED_Y0 = 32
WALL_REPS = 10


def component_probe(fx, anchor):
    """Reads scanCount and the runtime-only shared component work counters."""
    return fx.building(anchor[0], anchor[1], fields=COMPONENT_PROBE_FIELDS)["fields"]


def band_size(width, height):
    return width * height - max(0, width - 4) * max(0, height - 4)


def build_shared_row(fx, count):
    """#41's legal shared-band row: N adjacent 8x8 rectangles sharing two columns."""
    anchors = []
    for i in range(count):
        place_frame(fx, SHARED_X0 + 6 * i, SHARED_Y0, 8, 8)
    for i in range(count):
        anchor = (SHARED_X0 + 6 * i + 2, SHARED_Y0)
        # every core sits in its rectangle's bottom band and faces north into it
        fx.place(anchor[0], anchor[1], CORE, rotation=NORTH)
        anchors.append(anchor)
    return anchors


def shared_trigger(count):
    """The interior cell used by #41: inside the middle controller's rectangle."""
    return SHARED_X0 + (2 + 6 * (count - 1) + 2) // 2, SHARED_Y0 + 2


def oversized_width(count):
    return max(27, 8 + 6 * count)


def build_oversized(fx, count):
    """#41's closed oversized frame with N controllers on its top band."""
    width = oversized_width(count)
    for dx in range(width):
        for dy in range(8):
            if dx < BAND or dy < BAND or dx >= width - BAND or dy >= 8 - BAND:
                fx.place(SHARED_X0 + dx, SHARED_Y0 + dy, SHELL)
    anchors = []
    for i in range(count):
        anchor = (SHARED_X0 + 2 + 6 * i, SHARED_Y0)
        fx.place(anchor[0], anchor[1], CORE)
        anchors.append(anchor)
    return anchors, width


def test_invalidation_shared_groups_ignore_irrelevant_wall(fx):
    """#41 shared legal frames (N=1,2,4,6): wall churn never rescans any controller."""
    for count in (1, 2, 4, 6):
        fx.reset(96, 64)
        anchors = build_shared_row(fx, count)
        fx.tick(2)
        for i, anchor in enumerate(anchors):
            state = core_probe(fx, anchor)
            check(f"structure.shared-group.{count}.{i}.formed", state["formed"], True)
            check(f"structure.shared-group.{count}.{i}.reason", state["failReason"], NONE)
            check(f"structure.shared-group.{count}.{i}.bounds", bounds(state),
                  (SHARED_X0 + 6 * i, SHARED_Y0, 8, 8))
            check(f"structure.shared-group.{count}.{i}.first-scan", state["scanCount"], 1)

        tx, ty = shared_trigger(count)
        for rep in range(WALL_REPS):
            before = [core_probe(fx, anchor) for anchor in anchors]
            fx.place(tx, ty, "copper-wall")
            fx.tick(1)
            for i, anchor in enumerate(anchors):
                state = core_probe(fx, anchor)
                check(f"structure.shared-group.{count}.rep{rep}.{i}.place-scan",
                      state["scanCount"], before[i]["scanCount"])
                check(f"structure.shared-group.{count}.rep{rep}.{i}.place-last-change",
                      state["lastChange"], before[i]["lastChange"])
                check(f"structure.shared-group.{count}.rep{rep}.{i}.place-formed", state["formed"], True)
                check(f"structure.shared-group.{count}.rep{rep}.{i}.place-reason", state["failReason"], NONE)
                check(f"structure.shared-group.{count}.rep{rep}.{i}.place-bounds", bounds(state),
                      (SHARED_X0 + 6 * i, SHARED_Y0, 8, 8))

            before = [core_probe(fx, anchor) for anchor in anchors]
            fx.remove(tx, ty)
            fx.tick(1)
            for i, anchor in enumerate(anchors):
                state = core_probe(fx, anchor)
                check(f"structure.shared-group.{count}.rep{rep}.{i}.remove-scan",
                      state["scanCount"], before[i]["scanCount"])
                check(f"structure.shared-group.{count}.rep{rep}.{i}.remove-formed", state["formed"], True)
                check(f"structure.shared-group.{count}.rep{rep}.{i}.remove-reason", state["failReason"], NONE)


def test_invalidation_oversized_components_ignore_irrelevant_wall(fx):
    """#41 oversized frames (N=1..32): an interior wall never triggers a rescan."""
    for count in (1, 2, 4, 8, 16, 32):
        fx.reset(256, 64)
        anchors, width = build_oversized(fx, count)
        fx.tick(2)
        expected_bounds = (SHARED_X0, SHARED_Y0, width, 8)
        for i, anchor in enumerate(anchors):
            state = core_probe(fx, anchor)
            check(f"structure.oversized-wall.{count}.{i}.formed", state["formed"], False)
            check(f"structure.oversized-wall.{count}.{i}.reason", state["failReason"], SIZE_OUT_OF_RANGE)
            check(f"structure.oversized-wall.{count}.{i}.bounds", bounds(state), expected_bounds)
            check(f"structure.oversized-wall.{count}.{i}.first-scan", state["scanCount"], 1)

        tx, ty = SHARED_X0 + width - 4, SHARED_Y0 + 4
        for rep in range(WALL_REPS):
            before = [component_probe(fx, anchor) for anchor in anchors]
            fx.place(tx, ty, "copper-wall")
            fx.tick(1)
            for i, anchor in enumerate(anchors):
                state = core_probe(fx, anchor)
                probe = component_probe(fx, anchor)
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.place-scan",
                      state["scanCount"], before[i]["scanCount"])
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.place-component-scan",
                      probe["componentScans"], before[i]["componentScans"])
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.place-bfs-visits",
                      probe["componentBfsVisits"], before[i]["componentBfsVisits"])
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.place-formed", state["formed"], False)
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.place-reason",
                      state["failReason"], SIZE_OUT_OF_RANGE)
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.place-bounds",
                      bounds(state), expected_bounds)

            before = [component_probe(fx, anchor) for anchor in anchors]
            fx.remove(tx, ty)
            fx.tick(1)
            for i, anchor in enumerate(anchors):
                state = core_probe(fx, anchor)
                probe = component_probe(fx, anchor)
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.remove-scan",
                      state["scanCount"], before[i]["scanCount"])
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.remove-component-scan",
                      probe["componentScans"], before[i]["componentScans"])
                check(f"structure.oversized-wall.{count}.rep{rep}.{i}.remove-bfs-visits",
                      probe["componentBfsVisits"], before[i]["componentBfsVisits"])


def test_invalidation_oversized_component_shared_search(fx):
    """A real far frame change refreshes every controller but runs one component search."""
    for count in (1, 2, 4, 8, 16, 32):
        fx.reset(256, 64)
        anchors, width = build_oversized(fx, count)
        fx.tick(2)
        for i, anchor in enumerate(anchors):
            state = core_probe(fx, anchor)
            check(f"structure.component-shared.{count}.{i}.formed", state["formed"], False)
            check(f"structure.component-shared.{count}.{i}.reason",
                  state["failReason"], SIZE_OUT_OF_RANGE)
            check(f"structure.component-shared.{count}.{i}.bounds", bounds(state),
                  (SHARED_X0, SHARED_Y0, width, 8))

        before = [component_probe(fx, anchor) for anchor in anchors]
        far = (SHARED_X0 + width, SHARED_Y0)
        fx.place(far[0], far[1], SHELL)
        fx.tick(1)
        after = [component_probe(fx, anchor) for anchor in anchors]
        for i, anchor in enumerate(anchors):
            check(f"structure.component-shared.{count}.{i}.add-scan",
                  after[i]["scanCount"] - before[i]["scanCount"], 1)
            state = core_probe(fx, anchor)
            check(f"structure.component-shared.{count}.{i}.add-formed", state["formed"], False)
            check(f"structure.component-shared.{count}.{i}.add-reason",
                  state["failReason"], SIZE_OUT_OF_RANGE)
            check(f"structure.component-shared.{count}.{i}.add-bounds", bounds(state),
                  (SHARED_X0, SHARED_Y0, width + 1, 8))
        shared_scans = sum(after[i]["componentScans"] - before[i]["componentScans"]
                           for i in range(count))
        check(f"structure.component-shared.{count}.add-component-evaluations", shared_scans, 1)
        bfs_visits = sum(after[i]["componentBfsVisits"] - before[i]["componentBfsVisits"]
                         for i in range(count))
        check(f"structure.component-shared.{count}.add-bfs-visits", bfs_visits,
              band_size(width, 8) + 1)
        if count > 1:
            check(f"structure.component-shared.{count}.add-not-per-controller",
                  bfs_visits < count * (band_size(width, 8) + 1), True)

        before = after
        fx.remove(far[0], far[1])
        fx.tick(1)
        after = [component_probe(fx, anchor) for anchor in anchors]
        for i, anchor in enumerate(anchors):
            check(f"structure.component-shared.{count}.{i}.remove-scan",
                  after[i]["scanCount"] - before[i]["scanCount"], 1)
            state = core_probe(fx, anchor)
            check(f"structure.component-shared.{count}.{i}.remove-formed", state["formed"], False)
            check(f"structure.component-shared.{count}.{i}.remove-reason",
                  state["failReason"], SIZE_OUT_OF_RANGE)
            check(f"structure.component-shared.{count}.{i}.remove-bounds", bounds(state),
                  (SHARED_X0, SHARED_Y0, width, 8))
        shared_scans = sum(after[i]["componentScans"] - before[i]["componentScans"]
                           for i in range(count))
        check(f"structure.component-shared.{count}.remove-component-evaluations", shared_scans, 1)
        bfs_visits = sum(after[i]["componentBfsVisits"] - before[i]["componentBfsVisits"]
                         for i in range(count))
        check(f"structure.component-shared.{count}.remove-bfs-visits", bfs_visits,
              band_size(width, 8))


def test_invalidation_membership_refresh(fx):
    """Real interior power/logistics changes refresh members and routes on the next tick."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    anchor = (4, 7)
    press = (8, 7)
    fx.place(anchor[0], anchor[1], CORE)
    fx.place(3, 7, GENERATOR)
    fx.tick(2)
    check("structure.membership.initial-formed", core_state(fx, anchor)["formed"], True)
    initial = fx.building(anchor[0], anchor[1],
                          fields=("powerInside", "routingInterior"))["fields"]
    check("structure.membership.initial-power-empty", list(initial["powerInside"]), [])
    check("structure.membership.initial-routing-empty", list(initial["routingInterior"]), [])

    # A powered factory inside changes neither the frame nor the rectangle bounds,
    # but it must join both the power member list and the routing interior on the
    # very next tick, and its power graph must be the core's graph.
    fx.place(press[0], press[1], PRESS)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.membership.add-formed", state["formed"], True)
    check("structure.membership.add-bounds", bounds(state), (4, 4, 8, 8))
    members = fx.building(anchor[0], anchor[1],
                          fields=("powerInside", "routingInterior"))["fields"]
    check("structure.membership.add-power-member", "tile:8,7" in members["powerInside"], True)
    check("structure.membership.add-routing-member", "tile:8,7" in members["routingInterior"], True)
    check("structure.membership.add-power-joined",
          power(fx, press)["graph"], power(fx, anchor)["graph"])

    fx.remove(press[0], press[1])
    fx.tick(1)
    members = fx.building(anchor[0], anchor[1],
                          fields=("powerInside", "routingInterior"))["fields"]
    check("structure.membership.remove-power-member", "tile:8,7" in members["powerInside"], False)
    check("structure.membership.remove-routing-member",
          "tile:8,7" in members["routingInterior"], False)

    # Swapping the port type at the same frame cell changes no geometry at all,
    # yet the route lists must follow the new capability on the next tick.
    port = (8, 4)
    fx.place(port[0], port[1], ITEM_INPUT)
    fx.tick(1)
    lists = fx.building(anchor[0], anchor[1],
                        fields=("itemInputs", "itemOutputs", "liquidInputs", "liquidOutputs"))["fields"]
    check("structure.membership.port-item-input", "tile:8,4" in lists["itemInputs"], True)

    fx.place(port[0], port[1], ITEM_OUTPUT)
    fx.tick(1)
    check("structure.membership.port-swap-formed", core_state(fx, anchor)["formed"], True)
    lists = fx.building(anchor[0], anchor[1],
                        fields=("itemInputs", "itemOutputs", "liquidInputs", "liquidOutputs"))["fields"]
    check("structure.membership.port-item-input-gone", "tile:8,4" in lists["itemInputs"], False)
    check("structure.membership.port-item-output", "tile:8,4" in lists["itemOutputs"], True)

    fx.place(port[0], port[1], LIQUID_INPUT)
    fx.tick(1)
    lists = fx.building(anchor[0], anchor[1],
                        fields=("itemInputs", "itemOutputs", "liquidInputs", "liquidOutputs"))["fields"]
    check("structure.membership.port-item-output-gone", "tile:8,4" in lists["itemOutputs"], False)
    check("structure.membership.port-liquid-input", "tile:8,4" in lists["liquidInputs"], True)

    fx.remove(port[0], port[1])
    fx.tick(1)
    lists = fx.building(anchor[0], anchor[1],
                        fields=("itemInputs", "itemOutputs", "liquidInputs", "liquidOutputs"))["fields"]
    check("structure.membership.port-removed", "tile:8,4" in lists["liquidInputs"], False)
    check("structure.membership.port-removed-formed", core_state(fx, anchor)["failReason"], FRAME_GAP)


# ---------------------------------------------------------------------------
# Multiblock footprint invalidation (review follow-up to task #43)
#
# A multiblock placement changes every footprint cell, but upstream only fires
# TileChangeEvent for the anchor after the final assignment; the other cells
# only saw the temporary pass-1 air reset. A 2x2 shell/core placed just outside
# an unformed component's old dependency ring, with its far footprint cell on
# that ring, must still invalidate the controller on the next tick.
# ---------------------------------------------------------------------------

DEPENDENCY_FIELDS = ("dependencyMinX", "dependencyMinY", "dependencyMaxX", "dependencyMaxY")


def dependency_of(fx, anchor):
    return fx.building(anchor[0], anchor[1], fields=DEPENDENCY_FIELDS)["fields"]


def test_invalidation_large_shell_left_footprint(fx):
    """2x2 shell anchored at L-2, with only its L-1 footprint cell in the old left ring."""
    fx.reset(64, 64)
    anchor = (40, 30)
    fx.place(anchor[0], anchor[1], CORE)
    for x in range(14, 40):
        fx.place(x, 30, SHELL)
    fx.tick(2)

    state = core_probe(fx, anchor)
    check("structure.footprint.left-shell.initial-formed", state["formed"], False)
    check("structure.footprint.left-shell.initial-reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.footprint.left-shell.initial-bounds", bounds(state), (14, 30, 28, 2))
    dependency = dependency_of(fx, anchor)
    check("structure.footprint.left-shell.old-dependency-min-x", dependency["dependencyMinX"], 13)

    # The anchor (12,30) is outside the old +-26 box and dependency; its footprint
    # cell (13,30)/(13,31) is on the old left ring that connects to x14.
    fx.place(12, 30, SHELL_LARGE)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.footprint.left-shell.formed", state["formed"], False)
    check("structure.footprint.left-shell.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.footprint.left-shell.bounds", bounds(state), (12, 30, 30, 2))


def test_invalidation_large_shell_bottom_footprint(fx):
    """2x2 shell anchored at B-2, with only its B-1 footprint cell in the old y ring."""
    fx.reset(64, 64)
    anchor = (40, 50)
    fx.place(anchor[0], anchor[1], CORE)
    for y in range(20, 50):
        fx.place(40, y, SHELL)
    fx.tick(2)

    state = core_probe(fx, anchor)
    check("structure.footprint.bottom-shell.initial-formed", state["formed"], False)
    check("structure.footprint.bottom-shell.initial-reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.footprint.bottom-shell.initial-bounds", bounds(state), (40, 20, 2, 32))
    dependency = dependency_of(fx, anchor)
    check("structure.footprint.bottom-shell.old-dependency-min-y", dependency["dependencyMinY"], 19)

    # The anchor (40,18) is outside the old dependency; its footprint cell
    # (40,19)/(41,19) is on the old bottom ring and touches the bar at y20.
    fx.place(40, 18, SHELL_LARGE)
    fx.tick(1)
    state = core_probe(fx, anchor)
    check("structure.footprint.bottom-shell.formed", state["formed"], False)
    check("structure.footprint.bottom-shell.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.footprint.bottom-shell.bounds", bounds(state), (40, 18, 2, 34))


def test_invalidation_large_core_left_footprint(fx):
    """Placing a 2x2 controller at L-2 refreshes the existing controller through its L-1 footprint cell."""
    fx.reset(64, 64)
    anchor = (40, 30)
    new_core = (12, 30)
    fx.place(anchor[0], anchor[1], CORE)
    for x in range(14, 40):
        fx.place(x, 30, SHELL)
    fx.tick(2)

    state = core_probe(fx, anchor)
    check("structure.footprint.left-core.initial-formed", state["formed"], False)
    check("structure.footprint.left-core.initial-reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.footprint.left-core.initial-bounds", bounds(state), (14, 30, 28, 2))
    dependency = dependency_of(fx, anchor)
    check("structure.footprint.left-core.old-dependency-min-x", dependency["dependencyMinX"], 13)

    fx.place(new_core[0], new_core[1], CORE)
    fx.tick(1)
    for label, point in (("existing", anchor), ("new", new_core)):
        state = core_probe(fx, point)
        check(f"structure.footprint.left-core.{label}-formed", state["formed"], False)
        check(f"structure.footprint.left-core.{label}-reason", state["failReason"], SIZE_OUT_OF_RANGE)
        check(f"structure.footprint.left-core.{label}-bounds", bounds(state), (12, 30, 30, 2))


# ---------------------------------------------------------------------------
# Per-map FactoryCore limit (task #47)
#
# Raw fx.place above is deliberately direct Tile.setBlock setup for the older
# structure cases; it does not represent a player placement. The cases below
# use Build.validPlace and Build.beginPlace (then the real ConstructBlock
# completion) so the same validation the game runs decides every accepted or
# rejected placement.
# ---------------------------------------------------------------------------

CORE_LIMIT = 8


def cores_at(fx, anchors):
    """Anchors on this map that currently hold an actual FactoryCore building."""
    present = []
    for x, y in anchors:
        raw = fx.read(x, y)
        if raw["block"] == CORE and raw["hasBuilding"]:
            present.append((x, y))
    return present


def normal_place_core(fx, anchor, team="sharded", finish=True):
    """Returns Build.validPlace and the actual Build.beginPlace result for a core."""
    valid = fx.can_place(anchor[0], anchor[1], CORE, team=team)
    result = fx.begin_place(anchor[0], anchor[1], CORE, team=team, finish=finish)
    return valid, result


def place_frame_except_core(fx, x, y, width, height, anchor, size=2):
    """Raw frame setup that leaves the core footprint empty for normal placement."""
    for cx, cy in frame_cells(x, y, width, height):
        if anchor[0] <= cx < anchor[0] + size and anchor[1] <= cy < anchor[1] + size:
            continue
        fx.place(cx, cy, SHELL)


def test_core_limit_first_eight_then_reject(fx):
    """Eight normal placements succeed and keep their state; a ninth is not placed."""
    fx.reset(96, 64)
    place_frame_except_core(fx, 4, 4, 8, 8, (4, 7))
    anchors = [(4, 7)] + [(20 + 4 * i, 8) for i in range(CORE_LIMIT - 1)]

    for index, anchor in enumerate(anchors):
        valid, result = normal_place_core(fx, anchor)
        check(f"core-limit.sequence.{index}.valid", valid, True)
        check(f"core-limit.sequence.{index}.started", result["started"], True)
        check(f"core-limit.sequence.{index}.finished", result.get("finished"), True)
        check(f"core-limit.sequence.{index}.tile-block", fx.read(*anchor)["block"], CORE)
        check(f"core-limit.sequence.{index}.actual-count", len(cores_at(fx, anchors)), index + 1)

    fx.tick(2)
    first = anchors[0]
    check("core-limit.sequence.first-formed", core_state(fx, first)["formed"], True)
    check("core-limit.sequence.first-bounds", bounds(core_state(fx, first)), (4, 4, 8, 8))
    fx.set(first[0], first[1], items={"copper": 50}, liquids={"water": 120})

    states_before = {anchor: core_state(fx, anchor) for anchor in anchors}
    first_before = fx.building(first[0], first[1])
    for anchor in anchors[1:]:
        check(f"core-limit.sequence.unformed.{anchor[0]}-{anchor[1]}.formed",
              states_before[anchor]["formed"], False)
        check(f"core-limit.sequence.unformed.{anchor[0]}-{anchor[1]}.reason",
              states_before[anchor]["failReason"], CORE_OFF_FRAME)

    extra = (60, 8)
    valid, result = normal_place_core(fx, extra)
    check("core-limit.sequence.ninth-valid", valid, False)
    check("core-limit.sequence.ninth-started", result["started"], False)
    check("core-limit.sequence.ninth-not-finished", result.get("finished", False), False)
    check("core-limit.sequence.ninth-tile-air", fx.read(*extra)["block"], "air")
    check("core-limit.sequence.count-after-reject", len(cores_at(fx, anchors)), CORE_LIMIT)
    check("core-limit.sequence.extra-not-core", len(cores_at(fx, [extra])), 0)
    for anchor in anchors:
        check(f"core-limit.sequence.kept.{anchor[0]}-{anchor[1]}", fx.read(*anchor)["block"], CORE)
        check(f"core-limit.sequence.state.{anchor[0]}-{anchor[1]}", core_state(fx, anchor), states_before[anchor])
    first_after = fx.building(first[0], first[1])
    check("core-limit.sequence.first-items-kept", first_after["items"], first_before["items"])
    check("core-limit.sequence.first-liquids-kept", first_after["liquids"], first_before["liquids"])

    # The limit belongs to FactoryCore only: other blocks can still be placed
    # normally while the map already has eight cores.
    wall = (70, 10)
    check("core-limit.sequence.non-core-wall-valid", fx.can_place(*wall, "copper-wall"), True)
    wall_result = fx.begin_place(*wall, "copper-wall", finish=True)
    check("core-limit.sequence.non-core-wall-started", wall_result["started"], True)
    check("core-limit.sequence.non-core-wall-finished", wall_result.get("finished"), True)
    check("core-limit.sequence.non-core-wall-block", fx.read(*wall)["block"], "copper-wall")
    shell = (74, 10)
    check("core-limit.sequence.non-core-shell-valid", fx.can_place(*shell, SHELL), True)
    shell_result = fx.begin_place(*shell, SHELL, finish=True)
    check("core-limit.sequence.non-core-shell-started", shell_result["started"], True)
    check("core-limit.sequence.non-core-shell-finished", shell_result.get("finished"), True)
    check("core-limit.sequence.non-core-shell-block", fx.read(*shell)["block"], SHELL)
    check("core-limit.sequence.non-core-keeps-count", len(cores_at(fx, anchors)), CORE_LIMIT)


def test_core_limit_remove_frees_slot(fx):
    """Removing actual cores frees slots immediately, at the same or a new position."""
    fx.reset(96, 64)
    anchors = [(8 + 4 * i, 8) for i in range(CORE_LIMIT)]
    for index, anchor in enumerate(anchors):
        valid, result = normal_place_core(fx, anchor)
        check(f"core-limit.remove.fill.{index}.valid", valid, True)
        check(f"core-limit.remove.fill.{index}.finished", result.get("finished"), True)
    check("core-limit.remove.at-limit", len(cores_at(fx, anchors)), CORE_LIMIT)

    removed = anchors[3]
    fx.remove(*removed)
    fx.tick(1)
    check("core-limit.remove.first-removed", fx.read(*removed)["block"], "air")
    check("core-limit.remove.count-after-remove", len(cores_at(fx, anchors)), CORE_LIMIT - 1)
    valid, result = normal_place_core(fx, removed)
    check("core-limit.remove.same-position-valid", valid, True)
    check("core-limit.remove.same-position-started", result["started"], True)
    check("core-limit.remove.same-position-finished", result.get("finished"), True)
    check("core-limit.remove.restored-count", len(cores_at(fx, anchors)), CORE_LIMIT)

    extra = (60, 8)
    valid, result = normal_place_core(fx, extra)
    check("core-limit.remove.restored-ninth-valid", valid, False)
    check("core-limit.remove.restored-ninth-started", result["started"], False)
    check("core-limit.remove.restored-ninth-count", len(cores_at(fx, anchors)), CORE_LIMIT)

    other = anchors[0]
    fx.remove(*other)
    fx.tick(1)
    check("core-limit.remove.second-removed", fx.read(*other)["block"], "air")
    check("core-limit.remove.count-after-second-remove", len(cores_at(fx, anchors)), CORE_LIMIT - 1)
    replacement = (64, 12)
    valid, result = normal_place_core(fx, replacement)
    check("core-limit.remove.new-position-valid", valid, True)
    check("core-limit.remove.new-position-finished", result.get("finished"), True)
    check("core-limit.remove.new-position-count", len(cores_at(fx, anchors + [replacement])), CORE_LIMIT)
    check("core-limit.remove.new-position-ninth-valid", fx.can_place(*extra, CORE), False)


def test_core_limit_cross_team_unformed_and_footprint(fx):
    """All teams share one limit; unformed cores count once per 2x2 building."""
    fx.reset(112, 64)
    anchors = [(16 + 4 * i, 10) for i in range(CORE_LIMIT)]
    teams = ("sharded", "blue")
    for index, anchor in enumerate(anchors):
        team = teams[index % len(teams)]
        valid, result = normal_place_core(fx, anchor, team=team)
        check(f"core-limit.teams.{index}.valid", valid, True)
        check(f"core-limit.teams.{index}.started", result["started"], True)
        check(f"core-limit.teams.{index}.finished", result.get("finished"), True)
        check(f"core-limit.teams.{index}.team", result["team"], team)
        for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            raw = fx.read(anchor[0] + dx, anchor[1] + dy)
            check(f"core-limit.teams.{index}.footprint-{dx}-{dy}-block", raw["block"], CORE)
            check(f"core-limit.teams.{index}.footprint-{dx}-{dy}-same-building",
                  (raw["centerX"], raw["centerY"]), anchor)
        check(f"core-limit.teams.{index}.count", len(cores_at(fx, anchors)), index + 1)

    fx.tick(2)
    for index, anchor in enumerate(anchors):
        state = core_state(fx, anchor)
        check(f"core-limit.teams.{index}.unformed", state["formed"], False)
        check(f"core-limit.teams.{index}.unformed-reason", state["failReason"], CORE_OFF_FRAME)

    for team, extra in (("sharded", (70, 10)), ("blue", (76, 10))):
        valid = fx.can_place(extra[0], extra[1], CORE, team=team)
        result = fx.begin_place(extra[0], extra[1], CORE, team=team, finish=True)
        check(f"core-limit.teams.ninth.{team}.valid", valid, False)
        check(f"core-limit.teams.ninth.{team}.started", result["started"], False)
        check(f"core-limit.teams.ninth.{team}.tile-air", fx.read(*extra)["block"], "air")
    check("core-limit.teams.total", len(cores_at(fx, anchors)), CORE_LIMIT)


def test_core_limit_batch_reservations(fx):
    """A batch can start at most eight constructions; completing all leaves eight actual cores."""
    fx.reset(128, 64)
    anchors = [(8 + 6 * i, 10) for i in range(CORE_LIMIT + 2)]
    pending = []
    for index, anchor in enumerate(anchors):
        valid, result = normal_place_core(fx, anchor, finish=False)
        if index < CORE_LIMIT:
            check(f"core-limit.batch.{index}.valid", valid, True)
            check(f"core-limit.batch.{index}.started", result["started"], True)
            raw = fx.read(*anchor)
            check(f"core-limit.batch.{index}.pending-building", raw["hasBuilding"], True)
            check(f"core-limit.batch.{index}.not-an-actual-core", raw["block"] != CORE, True)
            pending.append(anchor)
        else:
            check(f"core-limit.batch.{index}.over-limit-valid", valid, False)
            check(f"core-limit.batch.{index}.over-limit-started", result["started"], False)
            check(f"core-limit.batch.{index}.over-limit-air", fx.read(*anchor)["block"], "air")

    check("core-limit.batch.no-actual-core-yet", len(cores_at(fx, anchors)), 0)
    check("core-limit.batch.reservations-full", len(pending), CORE_LIMIT)
    blocked = (96, 12)
    check("core-limit.batch.reservation-blocks-next", fx.can_place(*blocked, CORE), False)
    blocked_result = fx.begin_place(*blocked, CORE, finish=True)
    check("core-limit.batch.reservation-blocks-start", blocked_result["started"], False)

    # The reservations are read from the live ConstructBlocks, not an extra
    # saved counter. The game's own save fields must still identify them after
    # a map switch and reload.
    fx.save("core-limit-batch")
    fx.reset(48, 48)
    check("core-limit.batch.saved-map-reset-valid", fx.can_place(12, 12, CORE), True)
    fx.load("core-limit-batch")
    for index, anchor in enumerate(pending):
        raw = fx.read(*anchor)
        check(f"core-limit.batch.reload.{index}.still-pending", raw["hasBuilding"], True)
        check(f"core-limit.batch.reload.{index}.not-an-actual-core", raw["block"] != CORE, True)
    check("core-limit.batch.reload-reservation-blocks-next", fx.can_place(*blocked, CORE), False)

    for index, anchor in enumerate(pending):
        result = fx.finish_place(*anchor, CORE)
        check(f"core-limit.batch.{index}.finish", result.get("finished"), True)
        check(f"core-limit.batch.{index}.actual-core", fx.read(*anchor)["block"], CORE)
    check("core-limit.batch.final-actual-count", len(cores_at(fx, anchors)), CORE_LIMIT)
    check("core-limit.batch.after-finish-valid", fx.can_place(*blocked, CORE), False)
    blocked_result = fx.begin_place(*blocked, CORE, finish=True)
    check("core-limit.batch.after-finish-started", blocked_result["started"], False)
    check("core-limit.batch.final-count", len(cores_at(fx, anchors)), CORE_LIMIT)


def test_core_limit_legacy_over_limit_and_reload(fx):
    """Raw/legacy maps keep all cores above eight; reload reflects the actual map, not a counter."""
    fx.reset(112, 64)
    place_frame(fx, 4, 4, 8, 8)
    formed = (4, 7)
    anchors = [formed] + [(16 + 4 * i, 8) for i in range(8)]
    for anchor in anchors:
        fx.place(anchor[0], anchor[1], CORE)
    fx.tick(2)
    check("core-limit.legacy.initial-count", len(cores_at(fx, anchors)), 9)
    check("core-limit.legacy.initial-formed", core_state(fx, formed)["formed"], True)
    check("core-limit.legacy.initial-bounds", bounds(core_state(fx, formed)), (4, 4, 8, 8))
    fx.set(formed[0], formed[1], items={"copper": 42}, liquids={"water": 80})
    formed_before = fx.building(formed[0], formed[1])

    extra = (60, 12)
    valid, result = normal_place_core(fx, extra)
    check("core-limit.legacy.tenth-valid", valid, False)
    check("core-limit.legacy.tenth-started", result["started"], False)
    check("core-limit.legacy.after-reject-count", len(cores_at(fx, anchors)), 9)

    fx.save("core-limit-legacy")
    fx.reset(48, 48)
    fresh = (12, 12)
    check("core-limit.legacy.fresh-map-valid", fx.can_place(*fresh, CORE), True)
    fresh_result = fx.begin_place(*fresh, CORE, finish=True)
    check("core-limit.legacy.fresh-map-finished", fresh_result.get("finished"), True)
    check("core-limit.legacy.fresh-map-count", len(cores_at(fx, [fresh])), 1)
    check("core-limit.legacy.fresh-map-does-not-see-old-core", len(cores_at(fx, [anchors[0]])), 0)

    fx.load("core-limit-legacy")
    fx.tick(2)
    check("core-limit.legacy.reload-keeps-nine", len(cores_at(fx, anchors)), 9)
    check("core-limit.legacy.reload-formed", core_state(fx, formed)["formed"], True)
    check("core-limit.legacy.reload-bounds", bounds(core_state(fx, formed)), (4, 4, 8, 8))
    formed_after = fx.building(formed[0], formed[1])
    check("core-limit.legacy.reload-items-kept", formed_after["items"], formed_before["items"])
    check("core-limit.legacy.reload-liquids-kept", formed_after["liquids"], formed_before["liquids"])
    valid, result = normal_place_core(fx, extra)
    check("core-limit.legacy.reload-tenth-valid", valid, False)
    check("core-limit.legacy.reload-tenth-started", result["started"], False)
    check("core-limit.legacy.reload-tenth-count", len(cores_at(fx, anchors)), 9)

    for anchor in (anchors[1], anchors[2]):
        fx.remove(*anchor)
    fx.tick(1)
    check("core-limit.legacy.after-two-removed", len(cores_at(fx, anchors)), 7)
    valid, result = normal_place_core(fx, extra)
    check("core-limit.legacy.seventh-slot-valid", valid, True)
    check("core-limit.legacy.seventh-slot-finished", result.get("finished"), True)
    check("core-limit.legacy.seventh-slot-count", len(cores_at(fx, anchors + [extra])), CORE_LIMIT)
    check("core-limit.legacy.after-refill-ninth-valid", fx.can_place(64, 16, CORE), False)
    check("core-limit.legacy.formed-core-survived", core_state(fx, formed)["formed"], True)


def test_core_limit_reset_counts_only_current_map(fx):
    """Resetting onto another blank map starts from zero actual cores."""
    fx.reset(80, 64)
    old_anchors = [(8 + 4 * i, 8) for i in range(CORE_LIMIT)]
    for index, anchor in enumerate(old_anchors):
        valid, result = normal_place_core(fx, anchor)
        check(f"core-limit.reset.fill.{index}.valid", valid, True)
        check(f"core-limit.reset.fill.{index}.finished", result.get("finished"), True)
    check("core-limit.reset.old-map-full", len(cores_at(fx, old_anchors)), CORE_LIMIT)
    check("core-limit.reset.old-map-ninth-rejected", fx.can_place(60, 8, CORE), False)

    fx.reset(48, 48)
    check("core-limit.reset.old-buildings-gone", len(cores_at(fx, old_anchors[:1])), 0)
    for index in range(2):
        anchor = (8 + 4 * index, 8)
        valid, result = normal_place_core(fx, anchor)
        check(f"core-limit.reset.new-map.{index}.valid", valid, True)
        check(f"core-limit.reset.new-map.{index}.finished", result.get("finished"), True)
    check("core-limit.reset.new-map-count", len(cores_at(fx, [(8, 8), (12, 8)])), 2)

    fx.reset(64, 32)
    check("core-limit.reset.second-switch-old-gone", len(cores_at(fx, [(8, 8), (12, 8)])), 0)
    check("core-limit.reset.second-switch-valid", fx.can_place(16, 8, CORE), True)


# ---------------------------------------------------------------------------
# Four-way orientation, spatial ownership and in-place rotation (task #64)
# ---------------------------------------------------------------------------


def test_orientation_requires_arrow_inside(fx):
    """Only the core whose two arrow-side tiles both lie in the interior may form."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    anchor = (4, 7)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.orientation.left-formed", state["formed"], True)
    check("structure.orientation.left-reason", state["failReason"], NONE)
    check("structure.orientation.left-bounds", bounds(state), (4, 4, 8, 8))

    for rotation in (WEST, NORTH, SOUTH):
        fx.rotate(anchor[0], anchor[1], rotation)
        fx.tick(1)
        state = core_state(fx, anchor)
        check(f"structure.orientation.left-{rotation}-formed", state["formed"], False)
        check(f"structure.orientation.left-{rotation}-reason",
              state["failReason"], NOT_FACING_INSIDE)
        check(f"structure.orientation.left-{rotation}-bounds", bounds(state), (4, 4, 8, 8))

    fx.rotate(anchor[0], anchor[1], EAST)
    fx.tick(1)
    check("structure.orientation.left-restored", core_state(fx, anchor)["formed"], True)

    # A bottom-band core faces the interior only when its arrow points north.
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    bottom = (6, 4)
    fx.place(bottom[0], bottom[1], CORE, rotation=EAST)
    fx.tick(1)
    check("structure.orientation.bottom-east-not-formed",
          core_state(fx, bottom)["formed"], False)
    check("structure.orientation.bottom-east-reason",
          core_state(fx, bottom)["failReason"], NOT_FACING_INSIDE)
    fx.rotate(bottom[0], bottom[1], NORTH)
    fx.tick(1)
    state = core_state(fx, bottom)
    check("structure.orientation.bottom-north-formed", state["formed"], True)
    check("structure.orientation.bottom-north-reason", state["failReason"], NONE)
    check("structure.orientation.bottom-north-bounds", bounds(state), (4, 4, 8, 8))
    for rotation in (WEST, SOUTH):
        fx.rotate(bottom[0], bottom[1], rotation)
        fx.tick(1)
        check(f"structure.orientation.bottom-{rotation}-reason",
              core_state(fx, bottom)["failReason"], NOT_FACING_INSIDE)

    # A corner core can never have both arrow-side tiles in the interior.
    for rotation in (EAST, NORTH, WEST, SOUTH):
        fx.reset(48, 48)
        place_frame(fx, 4, 4, 8, 8)
        fx.place(4, 4, CORE, rotation=rotation)
        fx.tick(1)
        state = core_state(fx, (4, 4))
        check(f"structure.orientation.corner-{rotation}-formed", state["formed"], False)
        check(f"structure.orientation.corner-{rotation}-reason",
              state["failReason"], NOT_FACING_INSIDE)

    # A rotated core placed through the normal player path still places and forms.
    fx.reset(48, 48)
    place_frame_except_core(fx, 4, 4, 8, 8, (6, 4))
    check("structure.orientation.placement-valid", fx.can_place(6, 4, CORE, rotation=NORTH), True)
    placed = fx.begin_place(6, 4, CORE, rotation=NORTH, finish=True)
    check("structure.orientation.placement-started", placed["started"], True)
    check("structure.orientation.placement-finished", placed.get("finished"), True)
    fx.tick(1)
    check("structure.orientation.placement-formed", core_state(fx, (6, 4))["formed"], True)


def test_partial_arrow_side_still_fails(fx):
    """A core fully in the band fails when only one arrow-side tile is interior."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    edge = (5, 10)  # full 2x2 in the top band; facing south reaches (5,9) band and (6,9) interior
    fx.place(edge[0], edge[1], CORE, rotation=SOUTH)
    fx.tick(1)
    state = core_state(fx, edge)
    check("structure.orientation.partial-edge-formed", state["formed"], False)
    check("structure.orientation.partial-edge-reason",
          state["failReason"], NOT_FACING_INSIDE)
    check("structure.orientation.partial-edge-bounds", bounds(state), (4, 4, 8, 8))


def test_band_core_rotation_conflicts(fx):
    """Two cores facing the same space conflict; rotating or removing one changes the owner."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    lower = (6, 4)
    upper = (6, 10)
    fx.place(lower[0], lower[1], CORE, rotation=NORTH)
    fx.tick(1)
    state = core_state(fx, lower)
    check("structure.rotation-conflict.single-formed", state["formed"], True)
    check("structure.rotation-conflict.single-reason", state["failReason"], NONE)
    check("structure.rotation-conflict.single-bounds", bounds(state), (4, 4, 8, 8))

    fx.place(upper[0], upper[1], CORE, rotation=SOUTH)
    fx.tick(1)
    for label, anchor in (("lower", lower), ("upper", upper)):
        state = core_state(fx, anchor)
        check(f"structure.rotation-conflict.{label}-formed", state["formed"], False)
        check(f"structure.rotation-conflict.{label}-reason", state["failReason"], MULTIPLE_CORES)
        check(f"structure.rotation-conflict.{label}-bounds", bounds(state), (4, 4, 8, 8))

    # Rotating the upper core along its band removes it from the space's owners.
    fx.rotate(upper[0], upper[1], EAST)
    fx.tick(1)
    state = core_state(fx, lower)
    check("structure.rotation-conflict.lower-after-upper-turn-formed", state["formed"], True)
    check("structure.rotation-conflict.lower-after-upper-turn-reason", state["failReason"], NONE)
    check("structure.rotation-conflict.lower-after-upper-turn-bounds", bounds(state), (4, 4, 8, 8))
    state = core_state(fx, upper)
    check("structure.rotation-conflict.upper-turn-formed", state["formed"], False)
    check("structure.rotation-conflict.upper-turn-reason",
          state["failReason"], NOT_FACING_INSIDE)

    # Turning it back makes both fail again on the normal check.
    fx.rotate(upper[0], upper[1], SOUTH)
    fx.tick(1)
    for label, anchor in (("lower", lower), ("upper", upper)):
        state = core_state(fx, anchor)
        check(f"structure.rotation-conflict.{label}-again-formed", state["formed"], False)
        check(f"structure.rotation-conflict.{label}-again-reason",
              state["failReason"], MULTIPLE_CORES)

    # Rotating the lower core away leaves the upper one as the sole manager.
    fx.rotate(lower[0], lower[1], WEST)
    fx.tick(1)
    state = core_state(fx, lower)
    check("structure.rotation-conflict.lower-turn-formed", state["formed"], False)
    check("structure.rotation-conflict.lower-turn-reason",
          state["failReason"], NOT_FACING_INSIDE)
    state = core_state(fx, upper)
    check("structure.rotation-conflict.upper-after-lower-turn-formed", state["formed"], True)
    check("structure.rotation-conflict.upper-after-lower-turn-reason", state["failReason"], NONE)
    check("structure.rotation-conflict.upper-after-lower-turn-bounds",
          bounds(state), (4, 4, 8, 8))

    fx.rotate(lower[0], lower[1], NORTH)
    fx.tick(1)
    for label, anchor in (("lower", lower), ("upper", upper)):
        state = core_state(fx, anchor)
        check(f"structure.rotation-conflict.{label}-both-again-formed", state["formed"], False)
        check(f"structure.rotation-conflict.{label}-both-again-reason",
              state["failReason"], MULTIPLE_CORES)

    # Removing one core (and restoring the band cells it occupied) leaves the other forming.
    fx.remove(upper[0], upper[1])
    for dx in range(2):
        for dy in range(2):
            fx.place(upper[0] + dx, upper[1] + dy, SHELL)
    fx.tick(1)
    state = core_state(fx, lower)
    check("structure.rotation-conflict.removed-formed", state["formed"], True)
    check("structure.rotation-conflict.removed-reason", state["failReason"], NONE)
    check("structure.rotation-conflict.removed-bounds", bounds(state), (4, 4, 8, 8))


def test_shared_ring_orientation_isolation(fx):
    """Two spaces sharing a band keep their own bounds, power and inventory when one core turns."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    place_frame(fx, 4, 10, 8, 8)
    top = (4, 7)
    bottom = (4, 13)
    top_press = (8, 7)
    bottom_press = (8, 13)
    fx.place(top[0], top[1], CORE, rotation=EAST)
    fx.place(bottom[0], bottom[1], CORE, rotation=EAST)
    fx.place(top_press[0], top_press[1], PRESS)
    fx.place(bottom_press[0], bottom_press[1], PRESS)
    fx.place(3, 7, GENERATOR)
    fx.place(3, 13, GENERATOR)
    fx.tick(1)

    top_state = core_state(fx, top)
    bottom_state = core_state(fx, bottom)
    check("structure.ring-isolation.top-formed", top_state["formed"], True)
    check("structure.ring-isolation.top-reason", top_state["failReason"], NONE)
    check("structure.ring-isolation.top-bounds", bounds(top_state), (4, 4, 8, 8))
    check("structure.ring-isolation.bottom-formed", bottom_state["formed"], True)
    check("structure.ring-isolation.bottom-reason", bottom_state["failReason"], NONE)
    check("structure.ring-isolation.bottom-bounds", bounds(bottom_state), (4, 10, 8, 8))

    fx.tick(5)
    check("structure.ring-isolation.top-press-graph",
          power(fx, top_press)["graph"], power(fx, top)["graph"])
    check("structure.ring-isolation.bottom-press-graph",
          power(fx, bottom_press)["graph"], power(fx, bottom)["graph"])
    check("structure.ring-isolation.top-press-separate",
          power(fx, top_press)["graph"] != power(fx, bottom)["graph"], True)
    check("structure.ring-isolation.bottom-press-separate",
          power(fx, bottom_press)["graph"] != power(fx, top)["graph"], True)
    check("structure.ring-isolation.top-press-powered", power(fx, top_press)["status"] > 0, True)
    check("structure.ring-isolation.bottom-press-powered",
          power(fx, bottom_press)["status"] > 0, True)

    # Each ring has its own item input port on a band cell it does not share.
    top_port = (8, 4)
    bottom_port = (8, 16)
    fx.place(top_port[0], top_port[1], ITEM_INPUT)
    fx.place(bottom_port[0], bottom_port[1], ITEM_INPUT)
    fx.tick(1)
    fx.set(top_port[0], top_port[1], items={"copper": 10})
    fx.set(bottom_port[0], bottom_port[1], items={"lead": 10})
    fx.tick(1)
    top_items = fx.building(top[0], top[1])["items"]
    bottom_items = fx.building(bottom[0], bottom[1])["items"]
    check("structure.ring-isolation.top-keeps-copper", top_items.get("copper", 0), 10)
    check("structure.ring-isolation.top-has-no-lead", top_items.get("lead", 0), 0)
    check("structure.ring-isolation.bottom-keeps-lead", bottom_items.get("lead", 0), 10)
    check("structure.ring-isolation.bottom-has-no-copper", bottom_items.get("copper", 0), 0)

    # Turning the top core out invalidates only its own space; the bottom keeps
    # its bounds, power and routing.
    fx.rotate(top[0], top[1], WEST)
    fx.tick(1)
    top_state = core_state(fx, top)
    bottom_state = core_state(fx, bottom)
    check("structure.ring-isolation.top-turned-formed", top_state["formed"], False)
    check("structure.ring-isolation.top-turned-reason",
          top_state["failReason"], NOT_FACING_INSIDE)
    check("structure.ring-isolation.bottom-still-formed", bottom_state["formed"], True)
    check("structure.ring-isolation.bottom-still-reason", bottom_state["failReason"], NONE)
    check("structure.ring-isolation.bottom-still-bounds", bounds(bottom_state), (4, 10, 8, 8))
    fx.tick(5)
    check("structure.ring-isolation.bottom-still-powered",
          power(fx, bottom_press)["status"] > 0, True)
    check("structure.ring-isolation.bottom-still-graph",
          power(fx, bottom_press)["graph"], power(fx, bottom)["graph"])

    fx.rotate(top[0], top[1], EAST)
    fx.tick(1)
    top_state = core_state(fx, top)
    bottom_state = core_state(fx, bottom)
    check("structure.ring-isolation.top-restored-formed", top_state["formed"], True)
    check("structure.ring-isolation.top-restored-bounds", bounds(top_state), (4, 4, 8, 8))
    check("structure.ring-isolation.bottom-restored-formed", bottom_state["formed"], True)
    check("structure.ring-isolation.bottom-restored-bounds", bounds(bottom_state), (4, 10, 8, 8))


def test_ambiguous_space_decision_is_world_free(fx):
    """The candidate decision rejects a core facing two rings and excludes it from ownership."""
    ring_a = [4, 4, 8, 8]
    ring_b = [4, 4, 10, 10]

    ambiguous = fx.decide_structure([{
        "legalCount": 2,
        "preferredLegal": ring_a,
        "facing": [ring_a, ring_b],
    }])[0]
    check("structure.decision.ambiguous-decided", ambiguous["decided"], True)
    check("structure.decision.ambiguous-formed", ambiguous["formed"], False)
    check("structure.decision.ambiguous-reason", ambiguous["failReason"], AMBIGUOUS_SPACE)

    # The ambiguous core is not a manager, so it does not make the only manager conflict.
    results = fx.decide_structure([
        {"legalCount": 2, "preferredLegal": ring_a, "facing": [ring_a, ring_b]},
        {"legalCount": 1, "preferredLegal": ring_a, "facing": [ring_a]},
    ])
    check("structure.decision.ambiguous-excluded-reason",
          results[0]["failReason"], AMBIGUOUS_SPACE)
    check("structure.decision.other-manager-formed", results[1]["formed"], True)
    check("structure.decision.other-manager-reason", results[1]["failReason"], NONE)
    check("structure.decision.other-manager-bounds",
          [results[1]["x"], results[1]["y"], results[1]["width"], results[1]["height"]], ring_a)

    # Two cores facing one space are both rejected.
    results = fx.decide_structure([
        {"legalCount": 1, "preferredLegal": ring_a, "facing": [ring_a]},
        {"legalCount": 1, "preferredLegal": ring_a, "facing": [ring_a]},
    ])
    for index in range(2):
        check(f"structure.decision.two-managers-{index}-formed", results[index]["formed"], False)
        check(f"structure.decision.two-managers-{index}-reason",
              results[index]["failReason"], MULTIPLE_CORES)
        check(f"structure.decision.two-managers-{index}-bounds",
              [results[index]["x"], results[index]["y"],
               results[index]["width"], results[index]["height"]], ring_a)

    # A single manager forms, and a legal ring with no facing direction is not facing inside.
    single = fx.decide_structure([
        {"legalCount": 1, "preferredLegal": ring_a, "facing": [ring_a]},
    ])[0]
    check("structure.decision.single-formed", single["formed"], True)
    check("structure.decision.single-reason", single["failReason"], NONE)
    not_facing = fx.decide_structure([
        {"legalCount": 2, "preferredLegal": ring_b, "facing": []},
    ])[0]
    check("structure.decision.not-facing-formed", not_facing["formed"], False)
    check("structure.decision.not-facing-reason", not_facing["failReason"], NOT_FACING_INSIDE)
    check("structure.decision.not-facing-bounds",
          [not_facing["x"], not_facing["y"], not_facing["width"], not_facing["height"]], ring_b)


# ---------------------------------------------------------------------------
# No formed factory inside another formed factory (#65)
#
# An inner factory's two-tile band must be built from ports and cores here:
# integrated shells in the outer interior remain an INTERIOR_BLOCK, so a shell
# band would test the older rule instead of the new nesting ownership rule.
# ---------------------------------------------------------------------------


def place_port_factory(fx, x, y, size, anchor, rotation=EAST):
    """Builds a factory whose two-tile band uses ports, then places its core."""
    for cell in frame_cells(x, y, size, size):
        fx.place(cell[0], cell[1], ITEM_INPUT)
    fx.place(anchor[0], anchor[1], CORE, rotation=rotation)


def place_nested_outer(fx, x=4, y=4, size=16, anchor=(4, 7), rotation=EAST):
    """Builds a shell-band outer factory around an already placed inner one."""
    place_frame(fx, x, y, size, size)
    fx.place(anchor[0], anchor[1], CORE, rotation=rotation)


def test_nested_outer_built_after_inner(fx):
    """A later outer factory fails NESTED_FACTORY while the inner one keeps forming."""
    fx.reset(48, 48)
    place_port_factory(fx, 8, 8, 8, (8, 11))
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    check("structure.nested-inner-first.inner-formed", inner["formed"], True)
    check("structure.nested-inner-first.inner-reason", inner["failReason"], NONE)
    check("structure.nested-inner-first.inner-bounds", bounds(inner), (8, 8, 8, 8))

    place_nested_outer(fx)
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-inner-first.inner-still-formed", inner["formed"], True)
    check("structure.nested-inner-first.inner-still-reason", inner["failReason"], NONE)
    check("structure.nested-inner-first.outer-formed", outer["formed"], False)
    check("structure.nested-inner-first.outer-reason", outer["failReason"], NESTED_FACTORY)
    check("structure.nested-inner-first.outer-bounds", bounds(outer), (4, 4, 16, 16))


def test_nested_inner_built_after_outer(fx):
    """A formed outer fails on its next scan after a complete inner factory is built."""
    fx.reset(48, 48)
    place_nested_outer(fx)
    fx.tick(1)
    outer = core_state(fx, (4, 7))
    check("structure.nested-outer-first.outer-formed", outer["formed"], True)
    check("structure.nested-outer-first.outer-reason", outer["failReason"], NONE)

    place_port_factory(fx, 8, 8, 8, (8, 11))
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-outer-first.inner-formed", inner["formed"], True)
    check("structure.nested-outer-first.inner-reason", inner["failReason"], NONE)
    check("structure.nested-outer-first.inner-bounds", bounds(inner), (8, 8, 8, 8))
    check("structure.nested-outer-first.outer-formed-after", outer["formed"], False)
    check("structure.nested-outer-first.outer-reason-after", outer["failReason"], NESTED_FACTORY)
    check("structure.nested-outer-first.outer-bounds", bounds(outer), (4, 4, 16, 16))


def test_nested_recovery_remove_rotate_reform(fx):
    """Rotating or removing the inner factory restores the outer on the next normal scan."""
    fx.reset(48, 48)
    place_port_factory(fx, 8, 8, 8, (8, 11))
    place_nested_outer(fx)
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-recovery.initial-inner-formed", inner["formed"], True)
    check("structure.nested-recovery.initial-outer-reason", outer["failReason"], NESTED_FACTORY)

    fx.rotate(8, 11, WEST)
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-recovery.rotated-inner-formed", inner["formed"], False)
    check("structure.nested-recovery.rotated-inner-reason", inner["failReason"], NOT_FACING_INSIDE)
    check("structure.nested-recovery.rotated-outer-formed", outer["formed"], True)
    check("structure.nested-recovery.rotated-outer-reason", outer["failReason"], NONE)
    check("structure.nested-recovery.rotated-outer-bounds", bounds(outer), (4, 4, 16, 16))

    fx.rotate(8, 11, EAST)
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-recovery.reformed-inner-formed", inner["formed"], True)
    check("structure.nested-recovery.reformed-outer-reason", outer["failReason"], NESTED_FACTORY)

    fx.remove(8, 11)
    fx.tick(1)
    outer = core_state(fx, (4, 7))
    check("structure.nested-recovery.removed-inner-core-gone", fx.read(8, 11)["block"], "air")
    check("structure.nested-recovery.removed-outer-formed", outer["formed"], True)
    check("structure.nested-recovery.removed-outer-reason", outer["failReason"], NONE)

    fx.place(8, 11, CORE, rotation=EAST)
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-recovery.rebuilt-inner-formed", inner["formed"], True)
    check("structure.nested-recovery.rebuilt-outer-reason", outer["failReason"], NESTED_FACTORY)


def test_nested_unformed_inner_does_not_trigger(fx):
    """Broken, undersized, misoriented or multiply-owned inner factories do not nest."""
    fx.reset(48, 48)
    place_port_factory(fx, 8, 8, 8, (8, 11))
    place_nested_outer(fx)
    fx.tick(1)
    check("structure.nested-unformed.initial-outer-reason",
          core_state(fx, (4, 7))["failReason"], NESTED_FACTORY)

    fx.remove(15, 15)
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-unformed.gap-inner-formed", inner["formed"], False)
    check("structure.nested-unformed.gap-inner-failed", inner["failReason"] != NONE, True)
    check("structure.nested-unformed.gap-outer-formed", outer["formed"], True)
    check("structure.nested-unformed.gap-outer-reason", outer["failReason"], NONE)
    fx.place(15, 15, ITEM_INPUT)
    fx.tick(1)
    check("structure.nested-unformed.gap-restored-outer-reason",
          core_state(fx, (4, 7))["failReason"], NESTED_FACTORY)

    fx.reset(48, 48)
    place_nested_outer(fx)
    place_port_factory(fx, 8, 8, 5, (8, 10))
    fx.tick(1)
    inner = core_state(fx, (8, 10))
    outer = core_state(fx, (4, 7))
    check("structure.nested-unformed.size-inner-formed", inner["formed"], False)
    check("structure.nested-unformed.size-inner-reason", inner["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.nested-unformed.size-outer-formed", outer["formed"], True)
    check("structure.nested-unformed.size-outer-reason", outer["failReason"], NONE)

    fx.reset(48, 48)
    place_port_factory(fx, 8, 8, 8, (8, 11))
    place_nested_outer(fx)
    fx.tick(1)
    fx.rotate(8, 11, WEST)
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-unformed.facing-inner-reason",
          inner["failReason"], NOT_FACING_INSIDE)
    check("structure.nested-unformed.facing-outer-reason", outer["failReason"], NONE)

    fx.reset(48, 48)
    place_port_factory(fx, 8, 8, 8, (8, 11))
    place_nested_outer(fx)
    fx.tick(1)
    fx.place(14, 10, CORE, rotation=WEST)
    fx.tick(1)
    first = core_state(fx, (8, 11))
    second = core_state(fx, (14, 10))
    outer = core_state(fx, (4, 7))
    check("structure.nested-unformed.managers-first-formed", first["formed"], False)
    check("structure.nested-unformed.managers-first-reason", first["failReason"], MULTIPLE_CORES)
    check("structure.nested-unformed.managers-second-formed", second["formed"], False)
    check("structure.nested-unformed.managers-second-reason", second["failReason"], MULTIPLE_CORES)
    check("structure.nested-unformed.managers-outer-formed", outer["formed"], True)
    check("structure.nested-unformed.managers-outer-reason", outer["failReason"], NONE)
    fx.remove(14, 10)
    for x in (14, 15):
        for y in (10, 11):
            fx.place(x, y, ITEM_INPUT)
    fx.tick(1)
    check("structure.nested-unformed.managers-restored-inner-formed",
          core_state(fx, (8, 11))["formed"], True)
    check("structure.nested-unformed.managers-restored-outer-reason",
          core_state(fx, (4, 7))["failReason"], NESTED_FACTORY)

    fx.reset(48, 48)
    place_port_factory(fx, 8, 8, 8, (8, 11))
    place_nested_outer(fx)
    fx.tick(1)
    fx.place(6, 6, SHELL)
    fx.tick(1)
    inner = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 7))
    check("structure.nested-unformed.interior-shell-inner-formed", inner["formed"], True)
    check("structure.nested-unformed.interior-shell-outer-formed", outer["formed"], False)
    check("structure.nested-unformed.interior-shell-outer-reason",
          outer["failReason"], INTERIOR_BLOCK)


def test_nested_shared_and_adjacent_factories_form(fx):
    """Adjacent rectangles and rectangles sharing a band or a port are not nested."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    place_frame(fx, 12, 4, 8, 8)
    fx.place(4, 7, CORE, rotation=EAST)
    fx.place(14, 4, CORE, rotation=NORTH)
    fx.tick(1)
    left = core_state(fx, (4, 7))
    right = core_state(fx, (14, 4))
    check("structure.nested-adjacent.left-formed", left["formed"], True)
    check("structure.nested-adjacent.left-reason", left["failReason"], NONE)
    check("structure.nested-adjacent.left-bounds", bounds(left), (4, 4, 8, 8))
    check("structure.nested-adjacent.right-formed", right["formed"], True)
    check("structure.nested-adjacent.right-reason", right["failReason"], NONE)
    check("structure.nested-adjacent.right-bounds", bounds(right), (12, 4, 8, 8))

    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    place_frame(fx, 10, 4, 8, 8)
    fx.place(4, 7, CORE, rotation=EAST)
    fx.place(14, 4, CORE, rotation=NORTH)
    fx.place(10, 8, ITEM_INPUT)
    fx.tick(1)
    left = core_state(fx, (4, 7))
    right = core_state(fx, (14, 4))
    check("structure.nested-shared-band.left-formed", left["formed"], True)
    check("structure.nested-shared-band.left-reason", left["failReason"], NONE)
    check("structure.nested-shared-band.right-formed", right["formed"], True)
    check("structure.nested-shared-band.right-reason", right["failReason"], NONE)
    check("structure.nested-shared-band.left-bounds", bounds(left), (4, 4, 8, 8))
    check("structure.nested-shared-band.right-bounds", bounds(right), (10, 4, 8, 8))


def test_nested_same_component_ring(fx):
    """An inner factory touching the outer band is nested even in one frame component."""
    fx.reset(48, 48)
    place_nested_outer(fx, 4, 4, 18, (20, 6), WEST)
    place_port_factory(fx, 6, 8, 8, (6, 10), EAST)
    fx.tick(1)
    inner = core_state(fx, (6, 10))
    outer = core_state(fx, (20, 6))
    check("structure.nested-same-component.inner-formed", inner["formed"], True)
    check("structure.nested-same-component.inner-reason", inner["failReason"], NONE)
    check("structure.nested-same-component.inner-bounds", bounds(inner), (6, 8, 8, 8))
    check("structure.nested-same-component.outer-formed", outer["formed"], False)
    check("structure.nested-same-component.outer-reason", outer["failReason"], NESTED_FACTORY)
    check("structure.nested-same-component.outer-bounds", bounds(outer), (4, 4, 18, 18))


def test_nested_multilayer_outer_contains_deepest(fx):
    """The outer fails for a formed deepest factory even when the middle is unformed."""
    fx.reset(64, 64)
    place_nested_outer(fx, 4, 4, 26, (4, 10))
    place_port_factory(fx, 8, 8, 12, (8, 11))
    place_port_factory(fx, 11, 11, 6, (11, 13))
    fx.tick(1)
    deepest = core_state(fx, (11, 13))
    middle = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 10))
    check("structure.nested-chain.deepest-formed", deepest["formed"], True)
    check("structure.nested-chain.deepest-reason", deepest["failReason"], NONE)
    check("structure.nested-chain.deepest-bounds", bounds(deepest), (11, 11, 6, 6))
    check("structure.nested-chain.middle-formed", middle["formed"], False)
    check("structure.nested-chain.middle-reason", middle["failReason"], NESTED_FACTORY)
    check("structure.nested-chain.outer-formed", outer["formed"], False)
    check("structure.nested-chain.outer-reason", outer["failReason"], NESTED_FACTORY)
    check("structure.nested-chain.outer-bounds", bounds(outer), (4, 4, 26, 26))

    fx.reset(64, 64)
    place_nested_outer(fx, 4, 4, 26, (4, 10))
    place_port_factory(fx, 8, 8, 12, (8, 11))
    place_port_factory(fx, 11, 11, 6, (11, 13))
    fx.remove(19, 19)
    fx.tick(1)
    deepest = core_state(fx, (11, 13))
    middle = core_state(fx, (8, 11))
    outer = core_state(fx, (4, 10))
    check("structure.nested-broken-middle.deepest-formed", deepest["formed"], True)
    check("structure.nested-broken-middle.middle-formed", middle["formed"], False)
    check("structure.nested-broken-middle.middle-failed", middle["failReason"] != NONE, True)
    check("structure.nested-broken-middle.outer-formed", outer["formed"], False)
    check("structure.nested-broken-middle.outer-reason", outer["failReason"], NESTED_FACTORY)


# ---------------------------------------------------------------------------
# Structure scan performance baseline and runtime probe bridge (task #67)
#
# The work counters are a snapshot of the latest component scan:
# geometryCandidatesChecked is the total of the three tier counters
# facingGeometryChecked, otherLegalGeometryChecked and failureGeometryChecked;
# prefixCellsBuilt counts world tiles read to build the per-member local prefix windows,
# ringObjectsCreated counts Ring objects made when candidate facts are adapted
# to the public Ring form (collecting candidates itself allocates none),
# nestingTilesRead counts interior tiles read by the nesting check and
# crossComponentScans counts ordinary scans started on other components by that
# nesting check. The core that led the shared component scan carries the
# totals; the other members of that component carry zero. The existing
# scanCount/componentScans/componentBfsVisits stay cumulative.
#
# Every scenario fixes the 128x128 map, placement, one warm-up scan and three
# place/remove repetitions; an isolated shell inside the core's dependency box
# triggers a scan without changing the structure being measured.
# ---------------------------------------------------------------------------

PROBE_BRIDGE_FIELDS = (
    "scanCount", "componentScans", "componentBfsVisits",
    "geometryCandidatesChecked", "prefixCellsBuilt",
    "ringObjectsCreated", "nestingTilesRead", "crossComponentScans",
    "facingGeometryChecked", "otherLegalGeometryChecked", "failureGeometryChecked",
    "workspacePrefixCapacity",
)
PROBE_WORK_FIELDS = (
    "geometryCandidatesChecked", "prefixCellsBuilt",
    "ringObjectsCreated", "nestingTilesRead", "crossComponentScans",
    "facingGeometryChecked", "otherLegalGeometryChecked", "failureGeometryChecked",
)
PROBE_MAP_SIZE = 128
PROBE_REPEATS = 3


def structure_probe(fx, anchor):
    """Reads the five work counters and the three existing counters through the bridge."""
    return fx.structure_probe(anchor[0], anchor[1])


def _assert_fields(label, actual, expected):
    for field, value in expected.items():
        check(f"{label}.{field}", actual[field], value)


def _assert_work(label, probe, expected_work):
    _assert_fields(label, {field: probe[field] for field in PROBE_WORK_FIELDS}, expected_work)


def _assert_split_leader(label, probes, totals):
    """One component leader carries the totals; its shared component member carries zero."""
    leaders = [index for index, probe in enumerate(probes)
               if probe["geometryCandidatesChecked"] > 0]
    check(f"{label}.one-leader", len(leaders), 1)
    leader = probes[leaders[0]]
    follower = probes[1 - leaders[0]]
    _assert_fields(f"{label}.leader", leader, totals)
    for field in PROBE_WORK_FIELDS:
        check(f"{label}.follower.{field}", follower[field], 0)


def _repeat_single(fx, label, anchor, expected_work, trigger, bfs_per_scan):
    """Triggers place/remove scans and asserts the single core's snapshot stays fixed."""
    before = structure_probe(fx, anchor)
    for rep in range(PROBE_REPEATS):
        for action in ("place", "remove"):
            if action == "place":
                fx.place(trigger[0], trigger[1], SHELL)
            else:
                fx.remove(trigger[0], trigger[1])
            fx.tick(1)
            after = structure_probe(fx, anchor)
            _assert_work(f"{label}.{action}.rep{rep}", after, expected_work)
            check(f"{label}.{action}.rep{rep}.scan-count",
                  after["scanCount"] - before["scanCount"], 1)
            check(f"{label}.{action}.rep{rep}.component-scans",
                  after["componentScans"] - before["componentScans"], 1)
            check(f"{label}.{action}.rep{rep}.bfs-visits",
                  after["componentBfsVisits"] - before["componentBfsVisits"], bfs_per_scan)
            before = after


def _repeat_split_component(fx, label, anchors, trigger, totals, bfs_total):
    """Repeats one shared-component scan where only the leader carries the work totals."""
    before = [structure_probe(fx, anchor) for anchor in anchors]
    for rep in range(PROBE_REPEATS):
        for action in ("place", "remove"):
            if action == "place":
                fx.place(trigger[0], trigger[1], SHELL)
            else:
                fx.remove(trigger[0], trigger[1])
            fx.tick(1)
            after = [structure_probe(fx, anchor) for anchor in anchors]
            for index in range(len(anchors)):
                check(f"{label}.{action}.rep{rep}.{index}.scan-count",
                      after[index]["scanCount"] - before[index]["scanCount"], 1)
            check(f"{label}.{action}.rep{rep}.component-scans",
                  sum(probe["componentScans"] for probe in after)
                  - sum(probe["componentScans"] for probe in before), 1)
            check(f"{label}.{action}.rep{rep}.bfs-visits",
                  sum(probe["componentBfsVisits"] for probe in after)
                  - sum(probe["componentBfsVisits"] for probe in before), bfs_total)
            _assert_split_leader(f"{label}.{action}.rep{rep}", after, totals)
            before = after


def _repeat_components(fx, label, cores, trigger, component_scans_delta, bfs_delta):
    """Repeats scans of separate components, checking each core's fixed work snapshot."""
    anchors = [anchor for anchor, _ in cores]
    before = [structure_probe(fx, anchor) for anchor in anchors]
    for rep in range(PROBE_REPEATS):
        for action in ("place", "remove"):
            if action == "place":
                fx.place(trigger[0], trigger[1], SHELL)
            else:
                fx.remove(trigger[0], trigger[1])
            fx.tick(1)
            after = [structure_probe(fx, anchor) for anchor in anchors]
            for index, (_, expected_work) in enumerate(cores):
                _assert_work(f"{label}.{action}.rep{rep}.{index}", after[index], expected_work)
                check(f"{label}.{action}.rep{rep}.{index}.scan-count",
                      after[index]["scanCount"] - before[index]["scanCount"], 1)
            check(f"{label}.{action}.rep{rep}.component-scans",
                  sum(probe["componentScans"] for probe in after)
                  - sum(probe["componentScans"] for probe in before), component_scans_delta)
            check(f"{label}.{action}.rep{rep}.bfs-visits",
                  sum(probe["componentBfsVisits"] for probe in after)
                  - sum(probe["componentBfsVisits"] for probe in before), bfs_delta)
            before = after


def test_structure_probe_single_core_baseline(fx):
    """A far-from-edge 8x8 facing core checks only its 4,851 tier-1 candidates."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    anchor = (60, 63)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    check("structure.probe.single.formed", core_state(fx, anchor)["formed"], True)

    expected_work = {
        "geometryCandidatesChecked": 4851,
        "prefixCellsBuilt": 2704,
        "ringObjectsCreated": 2,
        "nestingTilesRead": 16,
        "crossComponentScans": 0,
        "facingGeometryChecked": 4851,
        "otherLegalGeometryChecked": 0,
        "failureGeometryChecked": 0,
    }
    probe = structure_probe(fx, anchor)
    _assert_fields("structure.probe.single.warmup", probe, {
        "scanCount": 1,
        "componentScans": 1,
        "componentBfsVisits": 48,
        **expected_work,
    })
    _assert_ring_budget("structure.probe.single", [probe], 1)
    _repeat_single(fx, "structure.probe.single", anchor, expected_work, (75, 75), 48)


def test_structure_probe_ignores_unrelated_change(fx):
    """An unrelated copper wall adds no structure work and the bridge itself is read-only."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    anchor = (60, 63)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    before = structure_probe(fx, anchor)
    check("structure.probe.unrelated.formed", core_state(fx, anchor)["formed"], True)
    _assert_fields("structure.probe.unrelated.bridge-read", structure_probe(fx, anchor), before)

    fx.place(75, 75, "copper-wall")
    fx.tick(1)
    _assert_fields("structure.probe.unrelated.place", structure_probe(fx, anchor), before)
    fx.remove(75, 75)
    fx.tick(1)
    _assert_fields("structure.probe.unrelated.remove", structure_probe(fx, anchor), before)


def test_structure_probe_shared_band_two_cores(fx):
    """Two shared-band facing cores run one scan with two 4,851-position facing domains."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 48, 8, 8)
    place_frame(fx, 60, 54, 8, 8)
    top = (60, 51)
    bottom = (60, 57)
    fx.place(top[0], top[1], CORE, rotation=EAST)
    fx.place(bottom[0], bottom[1], CORE, rotation=EAST)
    fx.tick(1)
    check("structure.probe.shared-band.top-formed", core_state(fx, top)["formed"], True)
    check("structure.probe.shared-band.bottom-formed", core_state(fx, bottom)["formed"], True)

    totals = {
        "geometryCandidatesChecked": 9702,
        "prefixCellsBuilt": 5408,
        "ringObjectsCreated": 4,
        "nestingTilesRead": 32,
        "crossComponentScans": 0,
        "facingGeometryChecked": 9702,
        "otherLegalGeometryChecked": 0,
        "failureGeometryChecked": 0,
    }
    probes = [structure_probe(fx, top), structure_probe(fx, bottom)]
    for index, probe in enumerate(probes):
        check(f"structure.probe.shared-band.{index}.scan-count", probe["scanCount"], 1)
    check("structure.probe.shared-band.component-scans",
          sum(probe["componentScans"] for probe in probes), 1)
    check("structure.probe.shared-band.bfs-visits",
          sum(probe["componentBfsVisits"] for probe in probes), 80)
    _assert_ring_budget("structure.probe.shared-band", probes, 2)
    _assert_split_leader("structure.probe.shared-band", probes, totals)
    _repeat_split_component(fx, "structure.probe.shared-band", (top, bottom), (75, 54), totals, 80)


def test_structure_probe_same_space_conflict(fx):
    """Two facing cores still pay two facing domains and report no nesting work."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    lower = (62, 60)
    upper = (62, 66)
    fx.place(lower[0], lower[1], CORE, rotation=NORTH)
    fx.place(upper[0], upper[1], CORE, rotation=SOUTH)
    fx.tick(1)
    for label, anchor in (("lower", lower), ("upper", upper)):
        state = core_state(fx, anchor)
        check(f"structure.probe.conflict.{label}-formed", state["formed"], False)
        check(f"structure.probe.conflict.{label}-reason", state["failReason"], MULTIPLE_CORES)

    totals = {
        "geometryCandidatesChecked": 9702,
        "prefixCellsBuilt": 5408,
        "ringObjectsCreated": 4,
        "nestingTilesRead": 0,
        "crossComponentScans": 0,
        "facingGeometryChecked": 9702,
        "otherLegalGeometryChecked": 0,
        "failureGeometryChecked": 0,
    }
    probes = [structure_probe(fx, lower), structure_probe(fx, upper)]
    for index, probe in enumerate(probes):
        check(f"structure.probe.conflict.{index}.scan-count", probe["scanCount"], 1)
    check("structure.probe.conflict.component-scans",
          sum(probe["componentScans"] for probe in probes), 1)
    check("structure.probe.conflict.bfs-visits",
          sum(probe["componentBfsVisits"] for probe in probes), 48)
    _assert_ring_budget("structure.probe.conflict", probes, 2)
    _assert_split_leader("structure.probe.conflict", probes, totals)
    _repeat_split_component(fx, "structure.probe.conflict", (lower, upper), (75, 63), totals, 48)


def test_structure_probe_nested_factory(fx):
    """The outer core reads its interior until the formed inner core and scans its component."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_nested_outer(fx, 52, 52, 16, (52, 55), EAST)
    place_port_factory(fx, 56, 56, 8, (56, 59), EAST)
    fx.tick(1)
    outer_state = core_state(fx, (52, 55))
    inner_state = core_state(fx, (56, 59))
    check("structure.probe.nested.outer-formed", outer_state["formed"], False)
    check("structure.probe.nested.outer-reason", outer_state["failReason"], NESTED_FACTORY)
    check("structure.probe.nested.inner-formed", inner_state["formed"], True)

    outer_work = {
        "geometryCandidatesChecked": 4851,
        "prefixCellsBuilt": 2704,
        "ringObjectsCreated": 2,
        "nestingTilesRead": 63,
        "crossComponentScans": 1,
        "facingGeometryChecked": 4851,
        "otherLegalGeometryChecked": 0,
        "failureGeometryChecked": 0,
    }
    inner_work = {
        "geometryCandidatesChecked": 4851,
        "prefixCellsBuilt": 2704,
        "ringObjectsCreated": 2,
        "nestingTilesRead": 16,
        "crossComponentScans": 0,
        "facingGeometryChecked": 4851,
        "otherLegalGeometryChecked": 0,
        "failureGeometryChecked": 0,
    }
    outer_probe = structure_probe(fx, (52, 55))
    inner_probe = structure_probe(fx, (56, 59))
    _assert_fields("structure.probe.nested.outer", outer_probe, {
        "scanCount": 1, "componentScans": 1, "componentBfsVisits": 112, **outer_work,
    })
    _assert_fields("structure.probe.nested.inner", inner_probe, {
        "scanCount": 1, "componentScans": 1, "componentBfsVisits": 48, **inner_work,
    })
    _assert_ring_budget("structure.probe.nested", [outer_probe, inner_probe], 2)
    _repeat_components(fx, "structure.probe.nested",
                       (((52, 55), outer_work), ((56, 59), inner_work)), (75, 70), 2, 160)


def test_structure_probe_broken_inner_outer_forms(fx):
    """A broken inner factory is scanned fully but does not nest; the outer stays formed."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_nested_outer(fx, 52, 52, 16, (52, 55), EAST)
    place_port_factory(fx, 56, 56, 8, (56, 59), EAST)
    fx.remove(63, 63)
    fx.tick(1)
    outer_state = core_state(fx, (52, 55))
    inner_state = core_state(fx, (56, 59))
    check("structure.probe.broken-inner.outer-formed", outer_state["formed"], True)
    check("structure.probe.broken-inner.outer-reason", outer_state["failReason"], NONE)
    check("structure.probe.broken-inner.inner-formed", inner_state["formed"], False)
    check("structure.probe.broken-inner.inner-reason", inner_state["failReason"], CORE_OFF_FRAME)

    outer_work = {
        "geometryCandidatesChecked": 4851,
        "prefixCellsBuilt": 2704,
        "ringObjectsCreated": 2,
        "nestingTilesRead": 144,
        "crossComponentScans": 1,
        "facingGeometryChecked": 4851,
        "otherLegalGeometryChecked": 0,
        "failureGeometryChecked": 0,
    }
    inner_work = {
        "geometryCandidatesChecked": 123921,
        "prefixCellsBuilt": 2704,
        "ringObjectsCreated": 0,
        "nestingTilesRead": 0,
        "crossComponentScans": 0,
        "facingGeometryChecked": 4851,
        "otherLegalGeometryChecked": 19845,
        "failureGeometryChecked": 99225,
    }
    outer_probe = structure_probe(fx, (52, 55))
    inner_probe = structure_probe(fx, (56, 59))
    _assert_fields("structure.probe.broken-inner.outer", outer_probe, {
        "scanCount": 1, "componentScans": 1, "componentBfsVisits": 112, **outer_work,
    })
    _assert_fields("structure.probe.broken-inner.inner", inner_probe, {
        "scanCount": 1, "componentScans": 1, "componentBfsVisits": 47, **inner_work,
    })
    _assert_ring_budget("structure.probe.broken-inner", [outer_probe, inner_probe], 2)
    _repeat_components(fx, "structure.probe.broken-inner",
                       (((52, 55), outer_work), ((56, 59), inner_work)), (75, 70), 2, 159)


def test_structure_probe_no_legal_ring_component(fx):
    """A bare core runs all three tiers but builds no Ring and reads no nesting tiles."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    anchor = (60, 60)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    check("structure.probe.no-ring.formed", core_state(fx, anchor)["formed"], False)

    expected_work = {
        "geometryCandidatesChecked": 123921,
        "prefixCellsBuilt": 2704,
        "ringObjectsCreated": 0,
        "nestingTilesRead": 0,
        "crossComponentScans": 0,
        "facingGeometryChecked": 4851,
        "otherLegalGeometryChecked": 19845,
        "failureGeometryChecked": 99225,
    }
    probe = structure_probe(fx, anchor)
    _assert_fields("structure.probe.no-ring.warmup", probe, {
        "scanCount": 1,
        "componentScans": 1,
        "componentBfsVisits": 4,
        **expected_work,
    })
    _assert_ring_budget("structure.probe.no-ring", [probe], 1)
    _repeat_single(fx, "structure.probe.no-ring", anchor, expected_work, (75, 75), 4)


# ---------------------------------------------------------------------------
# Tiered structure evaluation (task #68)
#
# Tier 1 checks only the fixed-rotation positions that can face inside, tier 2
# checks the other core-in-band positions only when no facing ring exists, and
# tier 3 runs the old complete failure search only when there is no legal ring.
# The reference path is the old complete evaluation, exposed read-only through
# the test bridge for field-by-field comparison.
# ---------------------------------------------------------------------------


def _tile_in_map(left, bottom, width, height, map_w, map_h):
    return left >= 0 and bottom >= 0 and left + width <= map_w and bottom + height <= map_h


def _facing_domain_positions(core_x, core_y, map_w, map_h, rotation, core_size=2):
    """The tier-1 facing domain for a rotation, clipped to the map."""
    positions = set()
    for w in range(MIN_SIZE, MAX_SIZE + 1):
        for h in range(MIN_SIZE, MAX_SIZE + 1):
            if rotation in (EAST, WEST):
                left = core_x if rotation == EAST else core_x + core_size - w
                for bottom in range(core_y + core_size + BAND - h, core_y - BAND + 1):
                    if _tile_in_map(left, bottom, w, h, map_w, map_h):
                        positions.add((left, bottom, w, h))
            else:
                bottom = core_y if rotation == NORTH else core_y + core_size - h
                for left in range(core_x + core_size + BAND - w, core_x - BAND + 1):
                    if _tile_in_map(left, bottom, w, h, map_w, map_h):
                        positions.add((left, bottom, w, h))
    return positions


def _core_in_band_positions(core_x, core_y, map_w, map_h, core_size=2):
    """All unique 6..26 rectangles whose band contains the whole core."""
    positions = set()
    for w in range(MIN_SIZE, MAX_SIZE + 1):
        for h in range(MIN_SIZE, MAX_SIZE + 1):
            for left in (core_x, core_x + core_size - w):
                for bottom in range(core_y + core_size - h, core_y + 1):
                    if _tile_in_map(left, bottom, w, h, map_w, map_h):
                        positions.add((left, bottom, w, h))
            for bottom in (core_y, core_y + core_size - h):
                for left in range(core_x + core_size - w, core_x + 1):
                    if _tile_in_map(left, bottom, w, h, map_w, map_h):
                        positions.add((left, bottom, w, h))
    return positions


def _tier_expected(core_x, core_y, map_w, map_h, rotation):
    """Returns the tier-1 count and the tier-2 count for the given rotation."""
    facing = _facing_domain_positions(core_x, core_y, map_w, map_h, rotation)
    in_band = _core_in_band_positions(core_x, core_y, map_w, map_h)
    return len(facing), len(in_band - facing)


def _assert_facing_candidate_fields(label, production, reference):
    """Compares the facing facts the tier-1 branch actually decides from."""
    for field in ("facingCount", "firstFacing", "secondFacing", "preferredFacing"):
        check(f"{label}.{field}", production[field], reference[field])
    check(f"{label}.legal-count-is-facing-subset", production["legalCount"], production["facingCount"])


def _assert_legal_candidate_fields(label, production, reference):
    """Compares all legal/facing fields when no facing ring exists."""
    for field in ("legalCount", "facingCount", "preferredLegal", "preferredFacing",
                  "firstFacing", "secondFacing"):
        check(f"{label}.{field}", production[field], reference[field])


def _assert_failure_candidate_fields(label, production, reference):
    """Compares the complete old failure fields when no legal ring exists."""
    for field in ("hasFailure", "failureReason", "failureX", "failureY",
                  "failureWidth", "failureHeight", "failureScore"):
        check(f"{label}.{field}", production[field], reference[field])


def _assert_split_counters(label, probes, expected):
    leaders = [probe for probe in probes if probe["geometryCandidatesChecked"] > 0]
    check(f"{label}.one-leader", len(leaders), 1)
    check(f"{label}.leader", leaders[0]["geometryCandidatesChecked"],
          expected["geometryCandidatesChecked"])
    for field, value in expected.items():
        check(f"{label}.leader.{field}", leaders[0][field], value)
    for probe in probes:
        if probe["geometryCandidatesChecked"] == 0:
            for field in expected:
                check(f"{label}.follower.{field}", probe[field], 0)


def test_structure_tiered_facing_core(fx):
    """A normal facing core checks only its 4,851-position facing domain."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    anchor = (60, 63)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    check("structure.tiered.facing.formed", core_state(fx, anchor)["formed"], True)

    facing, _ = _tier_expected(anchor[0], anchor[1], PROBE_MAP_SIZE, PROBE_MAP_SIZE, EAST)
    check("structure.tiered.facing.domain-size", facing, 4851)
    probe = structure_probe(fx, anchor)
    check("structure.tiered.facing.count", probe["facingGeometryChecked"], 4851)
    check("structure.tiered.facing.other", probe["otherLegalGeometryChecked"], 0)
    check("structure.tiered.facing.failure", probe["failureGeometryChecked"], 0)
    check("structure.tiered.facing.total", probe["geometryCandidatesChecked"], 4851)
    check("structure.tiered.facing.rings", probe["ringObjectsCreated"], 2)

    reference = fx.structure_reference(anchor[0], anchor[1])
    production = fx.structure_production(anchor[0], anchor[1])
    check("structure.tiered.facing.reference-count", reference["facingCount"], 1)
    check("structure.tiered.facing.first-ring", reference["firstFacing"], [60, 60, 8, 8])
    _assert_facing_candidate_fields("structure.tiered.facing.compare", production, reference)


def test_structure_tiered_not_facing_legal_ring(fx):
    """No facing ring still scans the other 19,845 positions and reports NOT_FACING_INSIDE."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    anchor = (60, 63)
    fx.place(anchor[0], anchor[1], CORE, rotation=WEST)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.tiered.other.formed", state["formed"], False)
    check("structure.tiered.other.reason", state["failReason"], NOT_FACING_INSIDE)
    check("structure.tiered.other.bounds", bounds(state), (60, 60, 8, 8))

    facing, other = _tier_expected(anchor[0], anchor[1], PROBE_MAP_SIZE, PROBE_MAP_SIZE, WEST)
    check("structure.tiered.other.facing-domain", facing, 4851)
    check("structure.tiered.other.expected-other", other, 19845)
    probe = structure_probe(fx, anchor)
    check("structure.tiered.other.facing", probe["facingGeometryChecked"], 4851)
    check("structure.tiered.other.other-count", probe["otherLegalGeometryChecked"], 19845)
    check("structure.tiered.other.failure", probe["failureGeometryChecked"], 0)
    check("structure.tiered.other.total", probe["geometryCandidatesChecked"], 24696)

    reference = fx.structure_reference(anchor[0], anchor[1])
    production = fx.structure_production(anchor[0], anchor[1])
    check("structure.tiered.other.reference-facing", reference["facingCount"], 0)
    check("structure.tiered.other.reference-legal", reference["legalCount"] > 0, True)
    check("structure.tiered.other.reference-preferred", reference["preferredLegal"], [60, 60, 8, 8])
    _assert_legal_candidate_fields("structure.tiered.other.compare", production, reference)


def test_structure_tiered_no_legal_ring(fx):
    """A bare core runs tier 3 and keeps every old failure field."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    anchor = (60, 60)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.tiered.no-legal.formed", state["formed"], False)
    check("structure.tiered.no-legal.reason", state["failReason"], CORE_OFF_FRAME)

    probe = structure_probe(fx, anchor)
    check("structure.tiered.no-legal.facing", probe["facingGeometryChecked"], 4851)
    check("structure.tiered.no-legal.other", probe["otherLegalGeometryChecked"], 19845)
    check("structure.tiered.no-legal.failure", probe["failureGeometryChecked"], 99225)
    check("structure.tiered.no-legal.total", probe["geometryCandidatesChecked"], 123921)
    check("structure.tiered.no-legal.rings", probe["ringObjectsCreated"], 0)

    reference = fx.structure_reference(anchor[0], anchor[1])
    production = fx.structure_production(anchor[0], anchor[1])
    check("structure.tiered.no-legal.reference-legal", reference["legalCount"], 0)
    check("structure.tiered.no-legal.reference-facing", reference["facingCount"], 0)
    check("structure.tiered.no-legal.reference-has-failure", reference["hasFailure"], True)
    _assert_legal_candidate_fields("structure.tiered.no-legal.compare", production, reference)
    _assert_failure_candidate_fields("structure.tiered.no-legal.failure-compare", production, reference)


def test_structure_tiered_shared_band(fx):
    """Two shared-band facing cores each pay only tier 1 in one component scan."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 48, 8, 8)
    place_frame(fx, 60, 54, 8, 8)
    top = (60, 51)
    bottom = (60, 57)
    fx.place(top[0], top[1], CORE, rotation=EAST)
    fx.place(bottom[0], bottom[1], CORE, rotation=EAST)
    fx.tick(1)
    check("structure.tiered.shared.top-formed", core_state(fx, top)["formed"], True)
    check("structure.tiered.shared.bottom-formed", core_state(fx, bottom)["formed"], True)

    probes = [structure_probe(fx, top), structure_probe(fx, bottom)]
    _assert_split_counters("structure.tiered.shared", probes, {
        "geometryCandidatesChecked": 9702,
        "facingGeometryChecked": 9702,
        "otherLegalGeometryChecked": 0,
        "failureGeometryChecked": 0,
        "ringObjectsCreated": 4,
    })
    for label, core in (("top", top), ("bottom", bottom)):
        reference = fx.structure_reference(core[0], core[1])
        production = fx.structure_production(core[0], core[1])
        check(f"structure.tiered.shared.{label}-reference", reference["facingCount"], 1)
        check(f"structure.tiered.shared.{label}-ring", reference["firstFacing"], [60, 48 if label == "top" else 54, 8, 8])
        _assert_facing_candidate_fields(f"structure.tiered.shared.{label}-compare",
                                        production, reference)


def test_structure_tiered_two_managers(fx):
    """Two facing cores owning one space both fail MULTIPLE_CORES after tier 1 only."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    lower = (62, 60)
    upper = (62, 66)
    fx.place(lower[0], lower[1], CORE, rotation=NORTH)
    fx.place(upper[0], upper[1], CORE, rotation=SOUTH)
    fx.tick(1)
    for label, core in (("lower", lower), ("upper", upper)):
        state = core_state(fx, core)
        check(f"structure.tiered.managers.{label}-formed", state["formed"], False)
        check(f"structure.tiered.managers.{label}-reason", state["failReason"], MULTIPLE_CORES)

    probes = [structure_probe(fx, lower), structure_probe(fx, upper)]
    _assert_split_counters("structure.tiered.managers", probes, {
        "geometryCandidatesChecked": 9702,
        "facingGeometryChecked": 9702,
        "otherLegalGeometryChecked": 0,
        "failureGeometryChecked": 0,
        "ringObjectsCreated": 4,
    })
    for label, core in (("lower", lower), ("upper", upper)):
        reference = fx.structure_reference(core[0], core[1])
        production = fx.structure_production(core[0], core[1])
        check(f"structure.tiered.managers.{label}-reference", reference["facingCount"], 1)
        _assert_facing_candidate_fields(f"structure.tiered.managers.{label}-compare",
                                        production, reference)


def test_structure_tiered_nested(fx):
    """Outer and inner facing cores each stop at tier 1, and nesting still decides."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_nested_outer(fx, 52, 52, 16, (52, 55), EAST)
    place_port_factory(fx, 56, 56, 8, (56, 59), EAST)
    fx.tick(1)
    outer = core_state(fx, (52, 55))
    inner = core_state(fx, (56, 59))
    check("structure.tiered.nested.outer-formed", outer["formed"], False)
    check("structure.tiered.nested.outer-reason", outer["failReason"], NESTED_FACTORY)
    check("structure.tiered.nested.inner-formed", inner["formed"], True)
    for label, anchor in (("outer", (52, 55)), ("inner", (56, 59))):
        probe = structure_probe(fx, anchor)
        check(f"structure.tiered.nested.{label}.facing", probe["facingGeometryChecked"], 4851)
        check(f"structure.tiered.nested.{label}.other", probe["otherLegalGeometryChecked"], 0)
        check(f"structure.tiered.nested.{label}.failure", probe["failureGeometryChecked"], 0)
        check(f"structure.tiered.nested.{label}.total", probe["geometryCandidatesChecked"], 4851)
        reference = fx.structure_reference(anchor[0], anchor[1])
        production = fx.structure_production(anchor[0], anchor[1])
        check(f"structure.tiered.nested.{label}-reference", reference["facingCount"], 1)
        _assert_facing_candidate_fields(f"structure.tiered.nested.{label}-compare",
                                        production, reference)


def test_structure_tiered_rotation(fx):
    """Rotating the same core switches tiers without touching the earlier decision rules."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    anchor = (60, 63)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    check("structure.tiered.rotation.east-formed", core_state(fx, anchor)["formed"], True)
    for label, rotation in (("west", WEST), ("north", NORTH), ("south", SOUTH)):
        fx.rotate(anchor[0], anchor[1], rotation)
        fx.tick(1)
        state = core_state(fx, anchor)
        check(f"structure.tiered.rotation.{label}-formed", state["formed"], False)
        check(f"structure.tiered.rotation.{label}-reason", state["failReason"], NOT_FACING_INSIDE)
        facing, other = _tier_expected(anchor[0], anchor[1], PROBE_MAP_SIZE, PROBE_MAP_SIZE, rotation)
        probe = structure_probe(fx, anchor)
        check(f"structure.tiered.rotation.{label}-facing", probe["facingGeometryChecked"], facing)
        check(f"structure.tiered.rotation.{label}-other", probe["otherLegalGeometryChecked"], other)
        check(f"structure.tiered.rotation.{label}-failure", probe["failureGeometryChecked"], 0)
        reference = fx.structure_reference(anchor[0], anchor[1])
        production = fx.structure_production(anchor[0], anchor[1])
        _assert_legal_candidate_fields(f"structure.tiered.rotation.{label}-compare",
                                       production, reference)
    fx.rotate(anchor[0], anchor[1], EAST)
    fx.tick(1)
    check("structure.tiered.rotation.restored-formed", core_state(fx, anchor)["formed"], True)
    probe = structure_probe(fx, anchor)
    check("structure.tiered.rotation.restored-facing", probe["facingGeometryChecked"], 4851)
    check("structure.tiered.rotation.restored-other", probe["otherLegalGeometryChecked"], 0)
    check("structure.tiered.rotation.restored-failure", probe["failureGeometryChecked"], 0)


def test_structure_tiered_map_edge(fx):
    """A core-facing ring against the map edge clips the domain without changing the result."""
    fx.reset(48, 48)
    place_frame(fx, 0, 0, 8, 8)
    anchor = (0, 3)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.tiered.edge.formed", state["formed"], True)
    check("structure.tiered.edge.bounds", bounds(state), (0, 0, 8, 8))

    facing, _ = _tier_expected(anchor[0], anchor[1], 48, 48, EAST)
    check("structure.tiered.edge.domain-size", facing, 861)
    probe = structure_probe(fx, anchor)
    check("structure.tiered.edge.facing", probe["facingGeometryChecked"], 861)
    check("structure.tiered.edge.other", probe["otherLegalGeometryChecked"], 0)
    check("structure.tiered.edge.failure", probe["failureGeometryChecked"], 0)
    check("structure.tiered.edge.total", probe["geometryCandidatesChecked"], 861)
    check("structure.tiered.edge.prefix-cells", probe["prefixCellsBuilt"], 27 * 30)
    check("structure.tiered.edge.prefix-capacity", probe["workspacePrefixCapacity"], 28 * 31)
    reference = fx.structure_reference(anchor[0], anchor[1])
    production = fx.structure_production(anchor[0], anchor[1])
    check("structure.tiered.edge.reference-facing", reference["facingCount"], 1)
    check("structure.tiered.edge.reference-first", reference["firstFacing"], [0, 0, 8, 8])
    _assert_facing_candidate_fields("structure.tiered.edge.compare", production, reference)


def test_structure_tiered_reference_is_read_only(fx):
    """The reference and production snapshot paths write no cache and no counter."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    anchor = (60, 63)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)

    before = structure_probe(fx, anchor)
    check("structure.tiered.readonly.before-scan-count", before["scanCount"], 0)
    check("structure.tiered.readonly.before-formed", core_state(fx, anchor)["formed"], False)
    reference = fx.structure_reference(anchor[0], anchor[1])
    production = fx.structure_production(anchor[0], anchor[1])
    check("structure.tiered.readonly.reference-facing", reference["facingCount"], 1)
    check("structure.tiered.readonly.production-facing", production["facingCount"], 1)
    check("structure.tiered.readonly.still-unscanned", structure_probe(fx, anchor), before)
    check("structure.tiered.readonly.still-not-formed", core_state(fx, anchor)["formed"], False)

    fx.tick(1)
    after = structure_probe(fx, anchor)
    check("structure.tiered.readonly.scan-count", after["scanCount"], 1)
    check("structure.tiered.readonly.scan-facing", after["facingGeometryChecked"], 4851)
    check("structure.tiered.readonly.formed", core_state(fx, anchor)["formed"], True)
    fx.structure_reference(anchor[0], anchor[1])
    fx.structure_production(anchor[0], anchor[1])
    check("structure.tiered.readonly.counters-unchanged", structure_probe(fx, anchor), after)
    check("structure.tiered.readonly.state-unchanged", core_state(fx, anchor)["formed"], True)


# ---------------------------------------------------------------------------
# Per-member local prefix windows (task #69)
#
# One connected component can span much more than one candidate window. The
# eight cores below are joined by a long L-shaped shell chain on a 256x256 map;
# the old union prefix would read 247x173 world cells, while every member only
# needs its own 52x52 window. The prefix work is therefore bounded by member
# count times 2,704, and no idle core keeps a component-span-sized prefix array.
# ---------------------------------------------------------------------------


def _long_chain_anchors():
    return [(x, 59) for x in (40, 65, 90, 115, 140, 165, 190, 215)]


def place_long_chain(fx):
    """Connects eight cores with one L-shaped chain spanning nearly the map."""
    fx.reset(256, 256)
    for x in range(20, 221):
        fx.place(x, 60, SHELL)
    for y in range(61, 181):
        fx.place(220, y, SHELL)
    anchors = _long_chain_anchors()
    for anchor in anchors:
        fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    return anchors


def test_structure_probe_long_chain_local_prefix_budget(fx):
    """One long-chain component scan stays within eight 52x52 local prefix windows."""
    anchors = place_long_chain(fx)
    fx.tick(1)

    for index, anchor in enumerate(anchors):
        state = core_state(fx, anchor)
        check(f"structure.local-prefix.chain.{index}.formed", state["formed"], False)
        check(f"structure.local-prefix.chain.{index}.reason", state["failReason"], SIZE_OUT_OF_RANGE)
        check(f"structure.local-prefix.chain.{index}.bounds", bounds(state), (20, 59, 201, 122))

    probes = [structure_probe(fx, anchor) for anchor in anchors]
    member_count = len(anchors)
    local_window_cells = 52 * 52
    local_prefix_capacity = 53 * 53
    budget = member_count * local_window_cells

    for index, probe in enumerate(probes):
        check(f"structure.local-prefix.chain.{index}.scan-count", probe["scanCount"], 1)
    check("structure.local-prefix.chain.component-scans",
          sum(probe["componentScans"] for probe in probes), 1)
    check("structure.local-prefix.chain.bfs-visits",
          sum(probe["componentBfsVisits"] for probe in probes), 337)

    totals = {
        "geometryCandidatesChecked": member_count * (4851 + 19845 + 99225),
        "prefixCellsBuilt": budget,
        "ringObjectsCreated": 0,
        "nestingTilesRead": 0,
        "crossComponentScans": 0,
        "facingGeometryChecked": member_count * 4851,
        "otherLegalGeometryChecked": member_count * 19845,
        "failureGeometryChecked": member_count * 99225,
    }
    _assert_split_leader("structure.local-prefix.chain", probes, totals)
    leaders = [probe for probe in probes if probe["geometryCandidatesChecked"] > 0]
    leader = leaders[0]
    check("structure.local-prefix.chain.prefix-at-most",
          leader["prefixCellsBuilt"] <= budget, True)
    check("structure.local-prefix.chain.prefix-cells",
          leader["prefixCellsBuilt"], member_count * local_window_cells)
    check("structure.local-prefix.chain.workspace-max-capacity",
          max(probe["workspacePrefixCapacity"] for probe in probes),
          local_prefix_capacity)
    _assert_ring_budget("structure.local-prefix.chain", probes, member_count)

    for index, anchor in enumerate(anchors):
        reference = fx.structure_reference(anchor[0], anchor[1])
        production = fx.structure_production(anchor[0], anchor[1])
        _assert_legal_candidate_fields(f"structure.local-prefix.chain.{index}.candidates",
                                       production, reference)
        _assert_failure_candidate_fields(f"structure.local-prefix.chain.{index}.failure",
                                         production, reference)


# ---------------------------------------------------------------------------
# Candidate collection allocation behavior (task #70)
#
# The collector keeps ring bounds in primitive fields, so adding a better legal
# or facing candidate never allocates a Ring. Ring objects are made only when
# an outcome enters the public decision adapter or a test snapshot.
# ---------------------------------------------------------------------------


def _assert_ring_budget(label, probes, members):
    total = sum(probe["ringObjectsCreated"] for probe in probes)
    check(f"{label}.ring-budget", total <= 2 * members, True)


def _collector_entries(count, mode):
    """Builds candidates in strictly improving order so every one is preferred."""
    entries = []
    for index in range(count):
        size = MAX_SIZE - index
        entries.append({
            "x": 4 + index,
            "y": 10 + index,
            "width": size,
            "height": size,
            "mode": mode,
        })
    return entries


def test_structure_candidate_collection_allocations(fx):
    """Adding many better legal or facing candidates creates no growing Ring count."""
    small_count, large_count = 2, 12
    first = [4, 10, 26, 26]
    second = [5, 11, 25, 25]

    for mode in ("legal", "facing", "facing-domain", "other-legal"):
        small = fx.collect_candidates(_collector_entries(small_count, mode))
        large = fx.collect_candidates(_collector_entries(large_count, mode))
        check(f"structure.collector.{mode}.small-legal", small["legalCount"], small_count)
        check(f"structure.collector.{mode}.large-legal", large["legalCount"], large_count)
        check(f"structure.collector.{mode}.no-growth",
              large["ringsCreated"], small["ringsCreated"])

        last_x = 4 + large_count - 1
        last_y = 10 + large_count - 1
        last_size = MAX_SIZE - (large_count - 1)
        last = [last_x, last_y, last_size, last_size]
        if mode in ("legal", "facing", "other-legal"):
            check(f"structure.collector.{mode}.preferred-legal",
                  large["preferredLegal"], last)
        else:
            check(f"structure.collector.{mode}.no-preferred-legal",
                  large["preferredLegal"], None)

        if mode in ("facing", "facing-domain"):
            check(f"structure.collector.{mode}.facing-count",
                  large["facingCount"], large_count)
            check(f"structure.collector.{mode}.first-facing", large["firstFacing"], first)
            check(f"structure.collector.{mode}.second-facing", large["secondFacing"], second)
            check(f"structure.collector.{mode}.preferred-facing",
                  large["preferredFacing"], last)
        else:
            check(f"structure.collector.{mode}.no-facing-count",
                  large["facingCount"], 0)
            check(f"structure.collector.{mode}.no-first-facing",
                  large["firstFacing"], None)
            check(f"structure.collector.{mode}.no-second-facing",
                  large["secondFacing"], None)
            check(f"structure.collector.{mode}.no-preferred-facing",
                  large["preferredFacing"], None)


def place_shared_band_legal_rings(fx):
    """Two overlapping 8x8 frames share a band; one core is legal in both."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    place_frame(fx, 66, 60, 8, 8)
    anchor = (66, 63)
    return anchor


def test_structure_multiple_legal_rings_not_facing(fx):
    """A core legal in two rings but facing neither keeps NOT_FACING_INSIDE and its bounds."""
    anchor = place_shared_band_legal_rings(fx)
    fx.place(anchor[0], anchor[1], CORE, rotation=NORTH)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.multi-legal.not-facing-formed", state["formed"], False)
    check("structure.multi-legal.not-facing-reason", state["failReason"], NOT_FACING_INSIDE)
    check("structure.multi-legal.not-facing-bounds", bounds(state), (60, 60, 8, 8))

    probe = structure_probe(fx, anchor)
    _assert_ring_budget("structure.multi-legal.not-facing", [probe], 1)
    reference = fx.structure_reference(anchor[0], anchor[1])
    production = fx.structure_production(anchor[0], anchor[1])
    check("structure.multi-legal.not-facing.reference-legal", reference["legalCount"], 2)
    check("structure.multi-legal.not-facing.reference-facing", reference["facingCount"], 0)
    check("structure.multi-legal.not-facing.reference-preferred",
          reference["preferredLegal"], [60, 60, 8, 8])
    _assert_legal_candidate_fields("structure.multi-legal.not-facing.compare",
                                   production, reference)


def test_structure_multiple_legal_rings_one_facing(fx):
    """A core legal in two rings and facing one still owns only the facing ring."""
    anchor = place_shared_band_legal_rings(fx)
    fx.place(anchor[0], anchor[1], CORE, rotation=EAST)
    fx.tick(1)
    state = core_state(fx, anchor)
    check("structure.multi-legal.one-facing-formed", state["formed"], True)
    check("structure.multi-legal.one-facing-reason", state["failReason"], NONE)
    check("structure.multi-legal.one-facing-bounds", bounds(state), (66, 60, 8, 8))

    probe = structure_probe(fx, anchor)
    _assert_ring_budget("structure.multi-legal.one-facing", [probe], 1)
    reference = fx.structure_reference(anchor[0], anchor[1])
    production = fx.structure_production(anchor[0], anchor[1])
    check("structure.multi-legal.one-facing.reference-legal", reference["legalCount"], 2)
    check("structure.multi-legal.one-facing.reference-facing", reference["facingCount"], 1)
    check("structure.multi-legal.one-facing.reference-first",
          reference["firstFacing"], [66, 60, 8, 8])
    _assert_facing_candidate_fields("structure.multi-legal.one-facing.compare",
                                    production, reference)


# ---------------------------------------------------------------------------
# Independent acceptance for the structure evaluation optimization (task #71)
#
# The production algorithm is already complete and green; this block adds no
# red state. It re-checks the roadmap's count bounds against the saved
# 7389c14 baseline (99,225 geometry checks, 3,481 union prefix cells, three
# Rings and 16 nesting tiles for a single 8x8 core) and compares the complete
# observable result (formed, failReason, bounds and dependency box) of every
# required semantic scenario with a literal snapshot produced by the baseline
# commit + the same scenario builders. Ownership is observed through which
# formed core owns which bounds; the world-free decision interface is
# compared with its exact baseline result.
# ---------------------------------------------------------------------------


def _acceptance_state(formed, reason, bounds_value, dependency):
    x, y, width, height = bounds_value
    min_x, min_y, max_x, max_y = dependency
    return {
        "formed": formed,
        "failReason": reason,
        "boundsX": x,
        "boundsY": y,
        "boundsWidth": width,
        "boundsHeight": height,
        "dependencyMinX": min_x,
        "dependencyMinY": min_y,
        "dependencyMaxX": max_x,
        "dependencyMaxY": max_y,
    }


ACCEPTANCE_STATE_FIELDS = (
    "formed", "failReason", "boundsX", "boundsY", "boundsWidth", "boundsHeight",
    "dependencyMinX", "dependencyMinY", "dependencyMaxX", "dependencyMaxY",
)

ACCEPTANCE_BASELINE_STATES = {
    "facing": {
        "core": _acceptance_state(True, NONE, (60, 60, 8, 8), (34, 37, 86, 89)),
    },
    "not_facing": {
        "core": _acceptance_state(False, NOT_FACING_INSIDE, (60, 60, 8, 8), (34, 37, 86, 89)),
    },
    "no_legal": {
        "core": _acceptance_state(False, CORE_OFF_FRAME, (60, 60, 2, 2), (34, 34, 86, 86)),
    },
    "shared_band_ports": {
        "top": _acceptance_state(True, NONE, (60, 48, 8, 8), (34, 25, 86, 77)),
        "bottom": _acceptance_state(True, NONE, (60, 54, 8, 8), (34, 31, 86, 83)),
    },
    "shell_2x2": {
        "core": _acceptance_state(True, NONE, (60, 60, 8, 8), (34, 37, 86, 89)),
    },
    "two_managers": {
        "lower": _acceptance_state(False, MULTIPLE_CORES, (60, 60, 8, 8), (36, 34, 88, 86)),
        "upper": _acceptance_state(False, MULTIPLE_CORES, (60, 60, 8, 8), (36, 40, 88, 92)),
    },
    "rotation": {
        "east": {"core": _acceptance_state(True, NONE, (60, 60, 8, 8), (34, 37, 86, 89))},
        "west": {"core": _acceptance_state(False, NOT_FACING_INSIDE, (60, 60, 8, 8), (34, 37, 86, 89))},
        "restored": {"core": _acceptance_state(True, NONE, (60, 60, 8, 8), (34, 37, 86, 89))},
    },
    "nested_cross": {
        "inner": _acceptance_state(True, NONE, (8, 8, 8, 8), (0, 0, 34, 37)),
        "outer": _acceptance_state(False, NESTED_FACTORY, (4, 4, 16, 16), (0, 0, 30, 33)),
    },
    "nested_same_component": {
        "inner": _acceptance_state(True, NONE, (6, 8, 8, 8), (0, 0, 32, 36)),
        "outer": _acceptance_state(False, NESTED_FACTORY, (4, 4, 18, 18), (0, 0, 46, 32)),
    },
    "multilayer": {
        "outer": _acceptance_state(False, NESTED_FACTORY, (4, 4, 26, 26), (0, 0, 30, 36)),
        "middle": _acceptance_state(False, NESTED_FACTORY, (8, 8, 12, 12), (0, 0, 34, 37)),
        "deepest": _acceptance_state(True, NONE, (11, 11, 6, 6), (0, 0, 37, 39)),
    },
    "broken_middle": {
        "outer": _acceptance_state(False, NESTED_FACTORY, (4, 4, 26, 26), (0, 0, 30, 36)),
        "middle": _acceptance_state(False, CORE_OFF_FRAME, (4, 4, 26, 26), (0, 0, 34, 37)),
        "deepest": _acceptance_state(True, NONE, (11, 11, 6, 6), (0, 0, 37, 39)),
    },
    "map_edge": {
        "core": _acceptance_state(True, NONE, (0, 0, 8, 8), (0, 0, 26, 29)),
    },
    "map_scale": {
        "48": {"core": _acceptance_state(True, NONE, (20, 20, 8, 8), (0, 0, 46, 47))},
        "128": {"core": _acceptance_state(True, NONE, (60, 60, 8, 8), (34, 37, 86, 89))},
        "256": {"core": _acceptance_state(True, NONE, (124, 124, 8, 8), (98, 101, 150, 153))},
    },
    "reload_formed": {
        "before": {"core": _acceptance_state(True, NONE, (4, 4, 8, 8), (0, 0, 30, 33))},
        "after": {"core": _acceptance_state(True, NONE, (4, 4, 8, 8), (0, 0, 30, 33))},
    },
    "reload_nested": {
        "before": {
            "inner": _acceptance_state(True, NONE, (8, 8, 8, 8), (0, 0, 34, 37)),
            "outer": _acceptance_state(False, NESTED_FACTORY, (4, 4, 16, 16), (0, 0, 30, 33)),
        },
        "after": {
            "inner": _acceptance_state(True, NONE, (8, 8, 8, 8), (0, 0, 34, 37)),
            "outer": _acceptance_state(False, NESTED_FACTORY, (4, 4, 16, 16), (0, 0, 30, 33)),
        },
    },
}


def _acceptance_snapshot(fx, anchors):
    snapshot = {}
    for label, anchor in anchors:
        snapshot[label] = fx.building(
            anchor[0], anchor[1], fields=ACCEPTANCE_STATE_FIELDS)["fields"]
    return snapshot


def _assert_acceptance_state(label, actual, expected):
    for field in ACCEPTANCE_STATE_FIELDS:
        check(f"{label}.{field}", actual[field], expected[field])


def _assert_acceptance_snapshot(label, actual, expected):
    for member, state in expected.items():
        _assert_acceptance_state(f"{label}.{member}", actual[member], state)


def test_structure_acceptance_facing_core(fx):
    """A normal facing core keeps its 7389c14 result while staying in tier 1."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    fx.place(60, 63, CORE, rotation=EAST)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("core", (60, 63))])
    _assert_acceptance_snapshot("structure.acceptance.facing", state,
                                ACCEPTANCE_BASELINE_STATES["facing"])

    probe = structure_probe(fx, (60, 63))
    check_true("structure.acceptance.facing.facing-at-most",
               probe["facingGeometryChecked"] <= 4851)
    check("structure.acceptance.facing.other", probe["otherLegalGeometryChecked"], 0)
    check("structure.acceptance.facing.failure", probe["failureGeometryChecked"], 0)
    check_true("structure.acceptance.facing.total-at-most",
               probe["geometryCandidatesChecked"] <= 4851)
    check_true("structure.acceptance.facing.below-baseline-99225",
               probe["geometryCandidatesChecked"] < 99225)
    check_true("structure.acceptance.facing.prefix-at-most",
               probe["prefixCellsBuilt"] <= 2704)
    _assert_ring_budget("structure.acceptance.facing", [probe], 1)
    reference = fx.structure_reference(60, 63)
    production = fx.structure_production(60, 63)
    check("structure.acceptance.facing.reference-facing", reference["facingCount"], 1)
    _assert_facing_candidate_fields("structure.acceptance.facing.compare",
                                    production, reference)


def test_structure_acceptance_not_facing_legal_ring(fx):
    """A legal but not facing ring stays within the 24,696 budget and skips tier 3."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    fx.place(60, 63, CORE, rotation=WEST)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("core", (60, 63))])
    _assert_acceptance_snapshot("structure.acceptance.not-facing", state,
                                ACCEPTANCE_BASELINE_STATES["not_facing"])

    probe = structure_probe(fx, (60, 63))
    check_true("structure.acceptance.not-facing.facing-at-most",
               probe["facingGeometryChecked"] <= 4851)
    check_true("structure.acceptance.not-facing.other-positive",
               probe["otherLegalGeometryChecked"] > 0)
    check_true("structure.acceptance.not-facing.total-at-most",
               probe["geometryCandidatesChecked"] <= 24696)
    check_true("structure.acceptance.not-facing.other-at-most-19845",
               probe["otherLegalGeometryChecked"] <= 19845)
    check("structure.acceptance.not-facing.failure", probe["failureGeometryChecked"], 0)
    check_true("structure.acceptance.not-facing.prefix-at-most",
               probe["prefixCellsBuilt"] <= 2704)
    _assert_ring_budget("structure.acceptance.not-facing", [probe], 1)
    reference = fx.structure_reference(60, 63)
    production = fx.structure_production(60, 63)
    check("structure.acceptance.not-facing.reference-facing", reference["facingCount"], 0)
    check_true("structure.acceptance.not-facing.reference-legal", reference["legalCount"] > 0)
    _assert_legal_candidate_fields("structure.acceptance.not-facing.compare",
                                   production, reference)


def test_structure_acceptance_no_legal_ring(fx):
    """Only a component without any legal ring pays the complete failure search."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    fx.place(60, 60, CORE, rotation=EAST)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("core", (60, 60))])
    _assert_acceptance_snapshot("structure.acceptance.no-legal", state,
                                ACCEPTANCE_BASELINE_STATES["no_legal"])

    probe = structure_probe(fx, (60, 60))
    check_true("structure.acceptance.no-legal.facing-at-most",
               probe["facingGeometryChecked"] <= 4851)
    check_true("structure.acceptance.no-legal.other-at-most-19845",
               probe["otherLegalGeometryChecked"] <= 19845)
    check_true("structure.acceptance.no-legal.failure-positive",
               probe["failureGeometryChecked"] > 0)
    check("structure.acceptance.no-legal.failure-old-search",
          probe["failureGeometryChecked"], 99225)
    check("structure.acceptance.no-legal.total", probe["geometryCandidatesChecked"], 123921)
    check("structure.acceptance.no-legal.rings", probe["ringObjectsCreated"], 0)
    check_true("structure.acceptance.no-legal.failure-was-reached",
               probe["geometryCandidatesChecked"] > 24696)
    reference = fx.structure_reference(60, 60)
    production = fx.structure_production(60, 60)
    check("structure.acceptance.no-legal.reference-legal", reference["legalCount"], 0)
    check("structure.acceptance.no-legal.reference-failure", reference["hasFailure"], True)
    _assert_legal_candidate_fields("structure.acceptance.no-legal.compare",
                                   production, reference)
    _assert_failure_candidate_fields("structure.acceptance.no-legal.failure-compare",
                                     production, reference)


def test_structure_acceptance_shared_band_ports_and_2x2_shell(fx):
    """Shared bands with ports and 2x2 shells keep both baseline results at tier 1."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 48, 8, 8)
    place_frame(fx, 60, 54, 8, 8)
    fx.place(62, 54, ITEM_INPUT)
    fx.place(63, 54, ITEM_OUTPUT)
    fx.place(64, 54, LIQUID_INPUT)
    fx.place(65, 54, LIQUID_OUTPUT)
    fx.place(60, 51, CORE, rotation=EAST)
    fx.place(60, 57, CORE, rotation=EAST)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("top", (60, 51)), ("bottom", (60, 57))])
    _assert_acceptance_snapshot("structure.acceptance.shared-band", state,
                                ACCEPTANCE_BASELINE_STATES["shared_band_ports"])
    top, bottom = (structure_probe(fx, (60, 51)), structure_probe(fx, (60, 57)))
    probes = [top, bottom]
    check_true("structure.acceptance.shared-band.facing-at-most",
               sum(p["facingGeometryChecked"] for p in probes) <= 2 * 4851)
    check("structure.acceptance.shared-band.other",
          sum(p["otherLegalGeometryChecked"] for p in probes), 0)
    check("structure.acceptance.shared-band.failure",
          sum(p["failureGeometryChecked"] for p in probes), 0)
    check_true("structure.acceptance.shared-band.prefix-at-most",
               sum(p["prefixCellsBuilt"] for p in probes) <= 2 * 2704)
    _assert_ring_budget("structure.acceptance.shared-band", probes, 2)
    for label, anchor in (("top", (60, 51)), ("bottom", (60, 57))):
        reference = fx.structure_reference(anchor[0], anchor[1])
        production = fx.structure_production(anchor[0], anchor[1])
        check(f"structure.acceptance.shared-band.{label}.reference-facing",
              reference["facingCount"], 1)
        _assert_facing_candidate_fields(f"structure.acceptance.shared-band.{label}.compare",
                                        production, reference)

    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    fx.place(60, 60, SHELL_LARGE)
    fx.place(66, 60, SHELL_LARGE)
    fx.place(60, 63, CORE, rotation=EAST)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("core", (60, 63))])
    _assert_acceptance_snapshot("structure.acceptance.2x2-shell", state,
                                ACCEPTANCE_BASELINE_STATES["shell_2x2"])
    probe = structure_probe(fx, (60, 63))
    check_true("structure.acceptance.2x2-shell.facing-at-most",
               probe["facingGeometryChecked"] <= 4851)
    check("structure.acceptance.2x2-shell.other", probe["otherLegalGeometryChecked"], 0)
    check("structure.acceptance.2x2-shell.failure", probe["failureGeometryChecked"], 0)
    check_true("structure.acceptance.2x2-shell.prefix-at-most",
               probe["prefixCellsBuilt"] <= 2704)
    _assert_ring_budget("structure.acceptance.2x2-shell", [probe], 1)
    reference = fx.structure_reference(60, 63)
    production = fx.structure_production(60, 63)
    _assert_facing_candidate_fields("structure.acceptance.2x2-shell.compare",
                                    production, reference)


def test_structure_acceptance_two_managers_and_decisions(fx):
    """Double ownership keeps MULTIPLE_CORES and the world-free interface keeps its results."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    fx.place(62, 60, CORE, rotation=NORTH)
    fx.place(62, 66, CORE, rotation=SOUTH)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("lower", (62, 60)), ("upper", (62, 66))])
    _assert_acceptance_snapshot("structure.acceptance.two-managers", state,
                                ACCEPTANCE_BASELINE_STATES["two_managers"])
    probes = [structure_probe(fx, (62, 60)), structure_probe(fx, (62, 66))]
    check_true("structure.acceptance.two-managers.facing-at-most",
               sum(p["facingGeometryChecked"] for p in probes) <= 2 * 4851)
    check("structure.acceptance.two-managers.other",
          sum(p["otherLegalGeometryChecked"] for p in probes), 0)
    check("structure.acceptance.two-managers.failure",
          sum(p["failureGeometryChecked"] for p in probes), 0)
    _assert_ring_budget("structure.acceptance.two-managers", probes, 2)
    for label, anchor in (("lower", (62, 60)), ("upper", (62, 66))):
        reference = fx.structure_reference(anchor[0], anchor[1])
        production = fx.structure_production(anchor[0], anchor[1])
        check(f"structure.acceptance.two-managers.{label}.reference-facing",
              reference["facingCount"], 1)
        _assert_facing_candidate_fields(f"structure.acceptance.two-managers.{label}.compare",
                                        production, reference)

    ring_a = [4, 4, 8, 8]
    ring_b = [4, 4, 10, 10]
    ambiguous = fx.decide_structure([{
        "legalCount": 2, "preferredLegal": ring_a, "facing": [ring_a, ring_b],
    }])[0]
    check("structure.acceptance.decision.ambiguous", ambiguous, {
        "decided": True, "formed": False, "failReason": AMBIGUOUS_SPACE,
        "x": 4, "y": 4, "width": 8, "height": 8,
    })
    pair = fx.decide_structure([
        {"legalCount": 2, "preferredLegal": ring_a, "facing": [ring_a, ring_b]},
        {"legalCount": 1, "preferredLegal": ring_a, "facing": [ring_a]},
    ])
    check("structure.acceptance.decision.ambiguous-manager", pair, [
        {"decided": True, "formed": False, "failReason": AMBIGUOUS_SPACE,
         "x": 4, "y": 4, "width": 8, "height": 8},
        {"decided": True, "formed": True, "failReason": NONE,
         "x": 4, "y": 4, "width": 8, "height": 8},
    ])
    managers = fx.decide_structure([
        {"legalCount": 1, "preferredLegal": ring_a, "facing": [ring_a]},
        {"legalCount": 1, "preferredLegal": ring_a, "facing": [ring_a]},
    ])
    check("structure.acceptance.decision.two-managers", managers, [
        {"decided": True, "formed": False, "failReason": MULTIPLE_CORES,
         "x": 4, "y": 4, "width": 8, "height": 8},
        {"decided": True, "formed": False, "failReason": MULTIPLE_CORES,
         "x": 4, "y": 4, "width": 8, "height": 8},
    ])
    not_facing = fx.decide_structure([
        {"legalCount": 2, "preferredLegal": ring_b, "facing": []},
    ])[0]
    check("structure.acceptance.decision.not-facing", not_facing, {
        "decided": True, "formed": False, "failReason": NOT_FACING_INSIDE,
        "x": 4, "y": 4, "width": 10, "height": 10,
    })


def test_structure_acceptance_in_place_rotation(fx):
    """Rotating in place switches the tier while bounds and dependency stay fixed."""
    fx.reset(PROBE_MAP_SIZE, PROBE_MAP_SIZE)
    place_frame(fx, 60, 60, 8, 8)
    fx.place(60, 63, CORE, rotation=EAST)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("core", (60, 63))])
    _assert_acceptance_state("structure.acceptance.rotation.east",
                             state["core"], ACCEPTANCE_BASELINE_STATES["rotation"]["east"]["core"])
    probe = structure_probe(fx, (60, 63))
    check_true("structure.acceptance.rotation.east.facing-at-most",
               probe["facingGeometryChecked"] <= 4851)
    check("structure.acceptance.rotation.east.other", probe["otherLegalGeometryChecked"], 0)
    check("structure.acceptance.rotation.east.failure", probe["failureGeometryChecked"], 0)
    _assert_ring_budget("structure.acceptance.rotation.east", [probe], 1)

    for label, rotation in (("west", WEST),):
        fx.rotate(60, 63, rotation)
        fx.tick(1)
        state = _acceptance_snapshot(fx, [("core", (60, 63))])
        _assert_acceptance_state(f"structure.acceptance.rotation.{label}",
                                 state["core"], ACCEPTANCE_BASELINE_STATES["rotation"][label]["core"])
        probe = structure_probe(fx, (60, 63))
        check_true(f"structure.acceptance.rotation.{label}.facing-at-most",
                   probe["facingGeometryChecked"] <= 4851)
        check_true(f"structure.acceptance.rotation.{label}.other-positive",
                   probe["otherLegalGeometryChecked"] > 0)
        check("structure.acceptance.rotation.west.failure", probe["failureGeometryChecked"], 0)
        check_true("structure.acceptance.rotation.west.total-at-most-24696",
                   probe["geometryCandidatesChecked"] <= 24696)
        _assert_ring_budget(f"structure.acceptance.rotation.{label}", [probe], 1)

    fx.rotate(60, 63, EAST)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("core", (60, 63))])
    _assert_acceptance_state("structure.acceptance.rotation.restored",
                             state["core"], ACCEPTANCE_BASELINE_STATES["rotation"]["restored"]["core"])
    probe = structure_probe(fx, (60, 63))
    check_true("structure.acceptance.rotation.restored.facing-at-most",
               probe["facingGeometryChecked"] <= 4851)
    check("structure.acceptance.rotation.restored.other", probe["otherLegalGeometryChecked"], 0)
    check("structure.acceptance.rotation.restored.failure", probe["failureGeometryChecked"], 0)
    _assert_ring_budget("structure.acceptance.rotation.restored", [probe], 1)


def test_structure_acceptance_nesting_and_broken_middle(fx):
    """Cross/same component, multilayer and broken-middle nesting match baseline fields."""
    fx.reset(48, 48)
    place_port_factory(fx, 8, 8, 8, (8, 11))
    place_nested_outer(fx, 4, 4, 16, (4, 7))
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("inner", (8, 11)), ("outer", (4, 7))])
    _assert_acceptance_snapshot("structure.acceptance.nested-cross", state,
                                ACCEPTANCE_BASELINE_STATES["nested_cross"])
    probes = [structure_probe(fx, (8, 11)), structure_probe(fx, (4, 7))]
    check_true("structure.acceptance.nested-cross.facing-at-most",
               sum(p["facingGeometryChecked"] for p in probes) <= 2 * 4851)
    check("structure.acceptance.nested-cross.other",
          sum(p["otherLegalGeometryChecked"] for p in probes), 0)
    check("structure.acceptance.nested-cross.failure",
          sum(p["failureGeometryChecked"] for p in probes), 0)
    _assert_ring_budget("structure.acceptance.nested-cross", probes, 2)
    for label, anchor in (("inner", (8, 11)), ("outer", (4, 7))):
        reference = fx.structure_reference(anchor[0], anchor[1])
        production = fx.structure_production(anchor[0], anchor[1])
        _assert_facing_candidate_fields(f"structure.acceptance.nested-cross.{label}.compare",
                                        production, reference)

    fx.reset(48, 48)
    place_nested_outer(fx, 4, 4, 18, (20, 6), WEST)
    place_port_factory(fx, 6, 8, 8, (6, 10))
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("inner", (6, 10)), ("outer", (20, 6))])
    _assert_acceptance_snapshot("structure.acceptance.nested-same", state,
                                ACCEPTANCE_BASELINE_STATES["nested_same_component"])
    probes = [structure_probe(fx, (6, 10)), structure_probe(fx, (20, 6))]
    check_true("structure.acceptance.nested-same.facing-at-most",
               sum(p["facingGeometryChecked"] for p in probes) <= 2 * 4851)
    check("structure.acceptance.nested-same.other",
          sum(p["otherLegalGeometryChecked"] for p in probes), 0)
    check("structure.acceptance.nested-same.failure",
          sum(p["failureGeometryChecked"] for p in probes), 0)
    check_true("structure.acceptance.nested-same.prefix-at-most",
               sum(p["prefixCellsBuilt"] for p in probes) <= 2 * 2704)
    _assert_ring_budget("structure.acceptance.nested-same", probes, 2)

    fx.reset(64, 64)
    place_nested_outer(fx, 4, 4, 26, (4, 10))
    place_port_factory(fx, 8, 8, 12, (8, 11))
    place_port_factory(fx, 11, 11, 6, (11, 13))
    fx.tick(1)
    anchors = [("outer", (4, 10)), ("middle", (8, 11)), ("deepest", (11, 13))]
    state = _acceptance_snapshot(fx, anchors)
    _assert_acceptance_snapshot("structure.acceptance.multilayer", state,
                                ACCEPTANCE_BASELINE_STATES["multilayer"])
    probes = [structure_probe(fx, anchor) for _, anchor in anchors]
    check_true("structure.acceptance.multilayer.facing-at-most",
               sum(p["facingGeometryChecked"] for p in probes) <= 3 * 4851)
    check("structure.acceptance.multilayer.other",
          sum(p["otherLegalGeometryChecked"] for p in probes), 0)
    check("structure.acceptance.multilayer.failure",
          sum(p["failureGeometryChecked"] for p in probes), 0)
    _assert_ring_budget("structure.acceptance.multilayer", probes, 3)

    fx.reset(64, 64)
    place_nested_outer(fx, 4, 4, 26, (4, 10))
    place_port_factory(fx, 8, 8, 12, (8, 11))
    place_port_factory(fx, 11, 11, 6, (11, 13))
    fx.remove(19, 19)
    fx.tick(1)
    state = _acceptance_snapshot(fx, anchors)
    _assert_acceptance_snapshot("structure.acceptance.broken-middle", state,
                                ACCEPTANCE_BASELINE_STATES["broken_middle"])
    probes = [structure_probe(fx, anchor) for _, anchor in anchors]
    outer_probe, middle_probe, deepest_probe = probes
    check_true("structure.acceptance.broken-middle.middle-failure-positive",
               middle_probe["failureGeometryChecked"] > 0)
    check("structure.acceptance.broken-middle.outer-other",
          outer_probe["otherLegalGeometryChecked"], 0)
    check("structure.acceptance.broken-middle.outer-failure",
          outer_probe["failureGeometryChecked"], 0)
    check("structure.acceptance.broken-middle.deepest-other",
          deepest_probe["otherLegalGeometryChecked"], 0)
    check("structure.acceptance.broken-middle.deepest-failure",
          deepest_probe["failureGeometryChecked"], 0)
    _assert_ring_budget("structure.acceptance.broken-middle", probes, 3)
    reference = fx.structure_reference(8, 11)
    production = fx.structure_production(8, 11)
    _assert_legal_candidate_fields("structure.acceptance.broken-middle.middle-legal",
                                   production, reference)
    _assert_failure_candidate_fields("structure.acceptance.broken-middle.middle-failure",
                                     production, reference)


def test_structure_acceptance_map_edge_and_scale(fx):
    """Edge clipping and three map sizes keep baseline fields and tier-1 work."""
    fx.reset(48, 48)
    place_frame(fx, 0, 0, 8, 8)
    fx.place(0, 3, CORE, rotation=EAST)
    fx.tick(1)
    state = _acceptance_snapshot(fx, [("core", (0, 3))])
    _assert_acceptance_snapshot("structure.acceptance.map-edge", state,
                                ACCEPTANCE_BASELINE_STATES["map_edge"])
    probe = structure_probe(fx, (0, 3))
    check_true("structure.acceptance.map-edge.facing-at-most",
               probe["facingGeometryChecked"] <= 4851)
    check("structure.acceptance.map-edge.other", probe["otherLegalGeometryChecked"], 0)
    check("structure.acceptance.map-edge.failure", probe["failureGeometryChecked"], 0)
    check_true("structure.acceptance.map-edge.prefix-at-most",
               probe["prefixCellsBuilt"] <= 2704)
    _assert_ring_budget("structure.acceptance.map-edge", [probe], 1)
    reference = fx.structure_reference(0, 3)
    production = fx.structure_production(0, 3)
    _assert_facing_candidate_fields("structure.acceptance.map-edge.compare",
                                    production, reference)

    for label, width, height, x, y in (
        ("48", 48, 48, 20, 20), ("128", 128, 128, 60, 60), ("256", 256, 256, 124, 124),
    ):
        fx.reset(width, height)
        place_frame(fx, x, y, 8, 8)
        fx.place(x, y + 3, CORE, rotation=EAST)
        fx.tick(1)
        state = _acceptance_snapshot(fx, [("core", (x, y + 3))])
        _assert_acceptance_snapshot(f"structure.acceptance.map-scale.{label}", state,
                                    ACCEPTANCE_BASELINE_STATES["map_scale"][label])
        probe = structure_probe(fx, (x, y + 3))
        check_true(f"structure.acceptance.map-scale.{label}.facing-at-most",
                   probe["facingGeometryChecked"] <= 4851)
        check(f"structure.acceptance.map-scale.{label}.other",
              probe["otherLegalGeometryChecked"], 0)
        check(f"structure.acceptance.map-scale.{label}.failure",
              probe["failureGeometryChecked"], 0)
        check_true(f"structure.acceptance.map-scale.{label}.prefix-at-most",
                   probe["prefixCellsBuilt"] <= 2704)
        _assert_ring_budget(f"structure.acceptance.map-scale.{label}", [probe], 1)


def test_structure_acceptance_reload_fields(fx):
    """Save/load keeps formed, bounds, dependency and ownership on both layouts."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8, ports=(((2, 0), ITEM_INPUT), ((3, 0), LIQUID_INPUT)))
    fx.place(4, 7, CORE, rotation=EAST)
    fx.tick(2)
    before = _acceptance_snapshot(fx, [("core", (4, 7))])
    _assert_acceptance_snapshot("structure.acceptance.reload-formed.before", before,
                                ACCEPTANCE_BASELINE_STATES["reload_formed"]["before"])
    fx.save("task71-acceptance-formed")
    fx.load("task71-acceptance-formed")
    fx.tick(2)
    after = _acceptance_snapshot(fx, [("core", (4, 7))])
    _assert_acceptance_snapshot("structure.acceptance.reload-formed.after", after,
                                ACCEPTANCE_BASELINE_STATES["reload_formed"]["after"])
    probe = structure_probe(fx, (4, 7))
    check_true("structure.acceptance.reload-formed.facing-at-most",
               probe["facingGeometryChecked"] <= 4851)
    check("structure.acceptance.reload-formed.other", probe["otherLegalGeometryChecked"], 0)
    check("structure.acceptance.reload-formed.failure", probe["failureGeometryChecked"], 0)
    _assert_ring_budget("structure.acceptance.reload-formed", [probe], 1)

    fx.reset(48, 48)
    place_port_factory(fx, 8, 8, 8, (8, 11))
    place_nested_outer(fx, 4, 4, 16, (4, 7))
    fx.tick(2)
    anchors = [("inner", (8, 11)), ("outer", (4, 7))]
    before = _acceptance_snapshot(fx, anchors)
    _assert_acceptance_snapshot("structure.acceptance.reload-nested.before", before,
                                ACCEPTANCE_BASELINE_STATES["reload_nested"]["before"])
    fx.save("task71-acceptance-nested")
    fx.load("task71-acceptance-nested")
    fx.tick(2)
    after = _acceptance_snapshot(fx, anchors)
    _assert_acceptance_snapshot("structure.acceptance.reload-nested.after", after,
                                ACCEPTANCE_BASELINE_STATES["reload_nested"]["after"])
    probes = [structure_probe(fx, anchor) for _, anchor in anchors]
    check_true("structure.acceptance.reload-nested.facing-at-most",
               sum(p["facingGeometryChecked"] for p in probes) <= 2 * 4851)
    check("structure.acceptance.reload-nested.other",
          sum(p["otherLegalGeometryChecked"] for p in probes), 0)
    check("structure.acceptance.reload-nested.failure",
          sum(p["failureGeometryChecked"] for p in probes), 0)
    _assert_ring_budget("structure.acceptance.reload-nested", probes, 2)


def test_structure_acceptance_long_chain_prefix(fx):
    """The eight-core long chain stays within eight local 52x52 prefix windows."""
    anchors = place_long_chain(fx)
    fx.tick(1)
    probes = [structure_probe(fx, anchor) for anchor in anchors]
    leaders = [probe for probe in probes if probe["geometryCandidatesChecked"] > 0]
    check("structure.acceptance.long-chain.one-leader", len(leaders), 1)
    leader = leaders[0]
    check_true("structure.acceptance.long-chain.prefix-at-most-8x2704",
               leader["prefixCellsBuilt"] <= 8 * 2704)
    check_true("structure.acceptance.long-chain.prefix-below-old-42731",
               leader["prefixCellsBuilt"] < 42731)
    check_true("structure.acceptance.long-chain.prefix-capacity-at-most-2809",
               max(probe["workspacePrefixCapacity"] for probe in probes) <= 2809)
    check("structure.acceptance.long-chain.component-scans",
          sum(probe["componentScans"] for probe in probes), 1)
    check_true("structure.acceptance.long-chain.facing-at-most",
               leader["facingGeometryChecked"] <= 8 * 4851)
    check_true("structure.acceptance.long-chain.other-at-most",
               leader["otherLegalGeometryChecked"] <= 8 * 19845)
    check_true("structure.acceptance.long-chain.failure-at-most",
               leader["failureGeometryChecked"] <= 8 * 99225)
    _assert_ring_budget("structure.acceptance.long-chain", probes, 8)
    for index, anchor in enumerate(anchors):
        state = core_state(fx, anchor)
        check(f"structure.acceptance.long-chain.{index}.formed", state["formed"], False)
        check(f"structure.acceptance.long-chain.{index}.reason",
              state["failReason"], SIZE_OUT_OF_RANGE)
        check(f"structure.acceptance.long-chain.{index}.bounds",
              bounds(state), (20, 59, 201, 122))
