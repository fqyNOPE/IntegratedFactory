"""Structure scanning and the formed state of an integrated factory (task #5).

A core is formed when it sits in the two-tile-thick frame of a closed shell
rectangle 8 to 16 tiles wide and high, with ports and shells allowed on the
frame and nothing but factories, ports or air in the interior. The game must
recompute the state on the tick after a tile change, not on a fixed timer, so
every case places blocks first, then calls ``fx.tick(1)`` and only then reads
the core state.

    python verification/run.py structure

Each case starts with ``fx.reset(...)``, so no case observes the world left by
an earlier one. A failing assertion names the core field it read.
"""

from verification.lib.checks import check, check_close

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
CORE = PREFIX + "factory-core"
ITEM_INPUT = PREFIX + "item-input-port"
ITEM_OUTPUT = PREFIX + "item-output-port"
LIQUID_INPUT = PREFIX + "liquid-input-port"
LIQUID_OUTPUT = PREFIX + "liquid-output-port"

# vanilla blocks for the AC-16 case: a powered factory that must stall, and a
# generator outside the frame that powers it while the structure is formed
PRESS = "multi-press"
GENERATOR = "power-source"

# the structure model in the spec: 2 thick, 8..16 inclusive
BAND = 2
MIN_SIZE = 8
MAX_SIZE = 16

# state fields FactoryCore.FactoryCoreBuild exposes, read through the fixture
STATE_FIELDS = ("formed", "failReason", "boundsX", "boundsY", "boundsWidth", "boundsHeight")

NONE = "NONE"
SIZE_OUT_OF_RANGE = "SIZE_OUT_OF_RANGE"
FRAME_GAP = "FRAME_GAP"
MULTIPLE_CORES = "MULTIPLE_CORES"
INTERIOR_BLOCK = "INTERIOR_BLOCK"
CORE_OFF_FRAME = "CORE_OFF_FRAME"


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
    """7x7 and 17x17 frames do not form even with the core in the band."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 7, 7)
    small = (4, 7)
    fx.place(small[0], small[1], CORE)
    fx.tick(1)
    state = core_state(fx, small)
    check("structure.7x7.formed", state["formed"], False)
    check("structure.7x7.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.7x7.bounds", bounds(state), (4, 4, 7, 7))

    fx.reset(48, 48)
    place_frame(fx, 20, 4, 17, 17)
    large = (20, 11)
    fx.place(large[0], large[1], CORE)
    fx.tick(1)
    state = core_state(fx, large)
    check("structure.17x17.formed", state["formed"], False)
    check("structure.17x17.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.17x17.bounds", bounds(state), (20, 4, 17, 17))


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


def test_second_core_fails_then_recovers(fx):
    """Two cores fail together; removing the extra one restores the structure."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    first = (4, 7)
    fx.place(first[0], first[1], CORE)
    fx.tick(1)
    check("structure.second-core.formed-before", core_state(fx, first)["formed"], True)

    # the second core sits in the interior, touching the first core's band column
    second = (6, 7)
    fx.place(second[0], second[1], CORE)
    fx.tick(1)
    first_state = core_state(fx, first)
    second_state = core_state(fx, second)
    check("structure.second-core.first-formed", first_state["formed"], False)
    check("structure.second-core.first-reason", first_state["failReason"], MULTIPLE_CORES)
    check("structure.second-core.second-formed", second_state["formed"], False)
    check("structure.second-core.second-reason", second_state["failReason"], MULTIPLE_CORES)

    fx.remove(second[0], second[1])
    fx.tick(1)
    recovered = core_state(fx, first)
    check("structure.second-core.recovered", recovered["formed"], True)
    check("structure.second-core.recovered-reason", recovered["failReason"], NONE)
    check("structure.second-core.recovered-bounds", bounds(recovered), (4, 4, 8, 8))


def test_second_core_stalls_factory(fx):
    """AC-16: a second core stops the interior factory; removing it restores both.

    A 10x10 frame leaves a 6x6 interior, which fits a 3x3 press and a 2x2
    second core without overlap. The press is powered through the core (the
    generator sits outside the frame), so ``power.status`` is the observable
    that separates "structure works" from "structure is down".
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
    check("structure.second-core-stall.formed-before", core_state(fx, first)["formed"], True)

    # the graph update runs on later frames; the press must work before the test
    # can claim a second core stalls it
    fx.tick(5)
    check("structure.second-core-stall.press-joined",
          power(fx, press)["graph"], power(fx, first)["graph"])
    check("structure.second-core-stall.press-powered", power(fx, press)["status"] > 0, True)

    fx.place(second[0], second[1], CORE)
    fx.tick(1)
    check("structure.second-core-stall.first-formed", core_state(fx, first)["formed"], False)
    check("structure.second-core-stall.first-reason", core_state(fx, first)["failReason"], MULTIPLE_CORES)
    check("structure.second-core-stall.second-formed", core_state(fx, second)["formed"], False)
    check("structure.second-core-stall.second-reason", core_state(fx, second)["failReason"], MULTIPLE_CORES)

    # the whole structure is down, so the press loses the core's graph and power
    fx.tick(5)
    check("structure.second-core-stall.press-graph-split",
          power(fx, press)["graph"] != power(fx, first)["graph"], True)
    check_close("structure.second-core-stall.press-stalled", power(fx, press)["status"], 0.0)

    fx.remove(second[0], second[1])
    fx.tick(1)
    check("structure.second-core-stall.recovered", core_state(fx, first)["formed"], True)
    check("structure.second-core-stall.recovered-reason", core_state(fx, first)["failReason"], NONE)

    fx.tick(5)
    check("structure.second-core-stall.press-rejoined",
          power(fx, press)["graph"], power(fx, first)["graph"])
    check("structure.second-core-stall.press-restored", power(fx, press)["status"] > 0, True)


def power(fx, anchor):
    """Returns the ``power`` snapshot of the building at ``anchor``."""
    return fx.building(anchor[0], anchor[1])["power"]
