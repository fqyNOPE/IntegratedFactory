"""Structure scanning, the formed state and team isolation of an integrated factory (tasks #5, #30, #36).

A core is formed when it sits in the two-tile-thick frame of a closed shell
rectangle 8 to 16 tiles wide and high, with ports and shells allowed on the
frame and nothing but factories, ports or air in the interior. The game must
recompute the state on the tick after a tile change, not on a fixed timer, so
every case places blocks first, then calls ``fx.tick(1)`` and only then reads
the core state.

    python verification/run.py structure

Each case starts with ``fx.reset(...)``, so no case observes the world left by
an earlier one. A failing assertion names the core field it read.

The team cases keep the same 8x8 structure and change one target building's
``team`` field in place: no tile is removed or placed, so the core does not
rescan and the routing code sees the new owner on its very next tick. Every
direction is first observed on the same team, then with the target on ``crux``
while the core stays on ``sharded``, then again after switching back.
"""

from verification.lib.checks import check, check_close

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
    recovered = core_state(fx, first)
    check("structure.second-core-stall.recovered-reason", recovered["failReason"], NONE)
    check("structure.second-core-stall.recovered-bounds", bounds(recovered), (4, 4, 10, 10))

    fx.tick(5)
    check("structure.second-core-stall.press-rejoined",
          power(fx, press)["graph"], power(fx, first)["graph"])
    check("structure.second-core-stall.press-restored", power(fx, press)["status"] > 0, True)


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

    # A port on the shared band belongs to both rectangles: both cores collect
    # one copper from the very same port on the next tick.
    shared = (8, 10)
    fx.place(shared[0], shared[1], ITEM_INPUT)
    fx.tick(1)
    check("structure.shared-port.top-still-formed", core_state(fx, top)["formed"], True)
    check("structure.shared-port.bottom-still-formed", core_state(fx, bottom)["formed"], True)
    fx.set(shared[0], shared[1], items={"copper": 2})
    fx.tick(1)
    check("structure.shared-port.top-received",
          fx.building(top[0], top[1])["items"].get("copper", 0), 1)
    check("structure.shared-port.bottom-received",
          fx.building(bottom[0], bottom[1])["items"].get("copper", 0), 1)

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
    fx.place(left[0], left[1], CORE)
    fx.place(right[0], right[1], CORE)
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
    fx.set(shared[0], shared[1], items={"copper": 2})
    fx.tick(1)
    check("structure.shared-horizontal.port-left-received",
          fx.building(left[0], left[1])["items"].get("copper", 0), 1)
    check("structure.shared-horizontal.port-right-received",
          fx.building(right[0], right[1])["items"].get("copper", 0), 1)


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
    """Two cores in one closed rectangle both fail with MULTIPLE_CORES until one is removed."""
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
    for label, anchor in (("first", first), ("second", second)):
        state = core_state(fx, anchor)
        check(f"structure.multi-core.{label}-formed", state["formed"], False)
        check(f"structure.multi-core.{label}-reason", state["failReason"], MULTIPLE_CORES)
        check(f"structure.multi-core.{label}-bounds", bounds(state), (4, 4, 10, 10))

    fx.remove(second[0], second[1])
    fx.tick(1)
    state = core_state(fx, first)
    check("structure.multi-core.recovered-formed", state["formed"], True)
    check("structure.multi-core.recovered-reason", state["failReason"], NONE)
    check("structure.multi-core.recovered-bounds", bounds(state), (4, 4, 10, 10))


def test_two_band_cores_in_one_rectangle(fx):
    """Both cores sitting fully in one rectangle's band still invalidate the rectangle."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 8, 8)
    lower = (6, 4)   # footprint x6..7, y4..5: the whole 2x2 lies in the bottom band
    upper = (6, 10)  # footprint x6..7, y10..11: the whole 2x2 lies in the top band
    fx.place(lower[0], lower[1], CORE)
    fx.tick(1)
    state = core_state(fx, lower)
    check("structure.two-band-cores.single-formed", state["formed"], True)
    check("structure.two-band-cores.single-reason", state["failReason"], NONE)
    check("structure.two-band-cores.single-bounds", bounds(state), (4, 4, 8, 8))

    fx.place(upper[0], upper[1], CORE)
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
    """A core with only one tile inside a rectangle still makes that rectangle multi-core."""
    fx.reset(48, 48)
    place_frame(fx, 4, 4, 10, 10)
    first = (4, 7)
    partial = (13, 6)  # its left column lies in the 10x10 right band, its right column outside
    fx.place(first[0], first[1], CORE)
    fx.tick(1)
    check("structure.partial-core.single-formed", core_state(fx, first)["formed"], True)

    fx.place(partial[0], partial[1], CORE)
    fx.tick(1)
    for label, anchor in (("first", first), ("partial", partial)):
        state = core_state(fx, anchor)
        check(f"structure.partial-core.{label}-formed", state["formed"], False)
        check(f"structure.partial-core.{label}-reason", state["failReason"], MULTIPLE_CORES)
    check("structure.partial-core.first-bounds", bounds(core_state(fx, first)), (4, 4, 10, 10))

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
    """A neighbouring rectangle with two cores does not invalidate a valid shared-frame factory."""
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
        check(f"structure.shared-isolation.bottom-{label}-reason", state["failReason"], MULTIPLE_CORES)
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
# its per-kind capacity. These stock levels are exactly at that gate, so one
# move (one item or five liquid) must happen on the same-team tick and none
# while the port belongs to the enemy team.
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

    # same-team control: one item moves in one tick
    fx.set(*TEAM_ITEM_INPUT, items={COPPER: 10})
    fx.tick(1)
    check("structure.team.item-input.same-team-out", _item(fx.building(*TEAM_ITEM_INPUT), COPPER), 9)
    check("structure.team.item-input.same-team-in", _item(fx.building(*TEAM_CORE), COPPER), 1)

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
    check("structure.team.item-input.restored-out", _item(fx.building(*TEAM_ITEM_INPUT), COPPER), 9)
    check("structure.team.item-input.restored-in", _item(fx.building(*TEAM_CORE), COPPER), 1)


def test_team_core_to_item_factory(fx):
    """The core cannot feed an enemy item factory; switching back restores the feed."""
    _place_team_structure(fx, factories=((TEAM_ITEM_DEMAND, ITEM_DEMAND),))
    check("structure.team.item-demand.base-team", fx.building(*TEAM_ITEM_DEMAND)["team"], TEAM)

    fx.set(*TEAM_CORE, items={COPPER: 10})
    fx.set(*TEAM_ITEM_DEMAND, items={COPPER: 0})
    fx.tick(1)
    check_close("structure.team.item-demand.same-team-power", power(fx, TEAM_ITEM_DEMAND)["status"], 0.0)
    check("structure.team.item-demand.same-team-out", _item(fx.building(*TEAM_CORE), COPPER), 9)
    check("structure.team.item-demand.same-team-in", _item(fx.building(*TEAM_ITEM_DEMAND), COPPER), 1)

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
    check("structure.team.item-demand.restored-out", _item(fx.building(*TEAM_CORE), COPPER), 9)
    check("structure.team.item-demand.restored-in", _item(fx.building(*TEAM_ITEM_DEMAND), COPPER), 1)


def test_team_item_factory_to_core(fx):
    """An enemy item factory's stock cannot be collected by the core; switching back restores it."""
    _place_team_structure(fx, factories=((TEAM_ITEM_SUPPLY, ITEM_SUPPLY),))
    check("structure.team.item-supply.base-team", fx.building(*TEAM_ITEM_SUPPLY)["team"], TEAM)

    fx.set(*TEAM_ITEM_SUPPLY, items={GRAPHITE: 10})
    fx.set(*TEAM_CORE, items={GRAPHITE: 0})
    fx.tick(1)
    check("structure.team.item-supply.same-team-out", _item(fx.building(*TEAM_ITEM_SUPPLY), GRAPHITE), 9)
    check("structure.team.item-supply.same-team-in", _item(fx.building(*TEAM_CORE), GRAPHITE), 1)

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
    check("structure.team.item-supply.restored-out", _item(fx.building(*TEAM_ITEM_SUPPLY), GRAPHITE), 9)
    check("structure.team.item-supply.restored-in", _item(fx.building(*TEAM_CORE), GRAPHITE), 1)


def test_team_core_to_item_output(fx):
    """The core cannot fill an enemy item output port; switching back restores the route."""
    _place_team_structure(fx, ports=(((5, 0), ITEM_OUTPUT),))
    check("structure.team.item-output.base-team", fx.building(*TEAM_ITEM_OUTPUT)["team"], TEAM)

    fx.set(*TEAM_CORE, items={COPPER: ITEM_OUTPUT_STOCK})
    fx.tick(1)
    check("structure.team.item-output.same-team-out", _item(fx.building(*TEAM_CORE), COPPER), ITEM_OUTPUT_STOCK - 1)
    check("structure.team.item-output.same-team-in", _item(fx.building(*TEAM_ITEM_OUTPUT), COPPER), 1)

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
    check("structure.team.item-output.restored-out", _item(fx.building(*TEAM_CORE), COPPER), ITEM_OUTPUT_STOCK - 1)
    check("structure.team.item-output.restored-in", _item(fx.building(*TEAM_ITEM_OUTPUT), COPPER), 1)


def test_team_liquid_input_to_core(fx):
    """An enemy liquid input port cannot hand its liquid to the core; switching back restores it."""
    _place_team_structure(fx, ports=(((2, 0), LIQUID_INPUT),))
    check("structure.team.liquid-input.base-team", fx.building(*TEAM_LIQUID_INPUT)["team"], TEAM)

    fx.set(*TEAM_LIQUID_INPUT, liquids={WATER: 20})
    fx.tick(1)
    check_close("structure.team.liquid-input.same-team-out", _fluid(fx.building(*TEAM_LIQUID_INPUT), WATER), 15.0)
    check_close("structure.team.liquid-input.same-team-in", _fluid(fx.building(*TEAM_CORE), WATER), 5.0)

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
    check_close("structure.team.liquid-input.restored-out", _fluid(fx.building(*TEAM_LIQUID_INPUT), WATER), 15.0)
    check_close("structure.team.liquid-input.restored-in", _fluid(fx.building(*TEAM_CORE), WATER), 5.0)


def test_team_core_to_liquid_factory(fx):
    """The core cannot feed an enemy liquid factory; switching back restores the feed."""
    _place_team_structure(fx, factories=((TEAM_LIQUID_FACTORY, LIQUID_FACTORY),))
    check("structure.team.liquid-demand.base-team", fx.building(*TEAM_LIQUID_FACTORY)["team"], TEAM)

    fx.set(*TEAM_CORE, liquids={WATER: 20})
    fx.set(*TEAM_LIQUID_FACTORY, liquids={WATER: 0})
    fx.tick(1)
    check_close("structure.team.liquid-demand.same-team-power", power(fx, TEAM_LIQUID_FACTORY)["status"], 0.0)
    check_close("structure.team.liquid-demand.same-team-out", _fluid(fx.building(*TEAM_CORE), WATER), 15.0)
    check_close("structure.team.liquid-demand.same-team-in", _fluid(fx.building(*TEAM_LIQUID_FACTORY), WATER), 5.0)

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
    check_close("structure.team.liquid-demand.restored-out", _fluid(fx.building(*TEAM_CORE), WATER), 15.0)
    check_close("structure.team.liquid-demand.restored-in", _fluid(fx.building(*TEAM_LIQUID_FACTORY), WATER), 5.0)


def test_team_liquid_factory_to_core(fx):
    """An enemy liquid factory's stock cannot be collected by the core; switching back restores it."""
    _place_team_structure(fx, factories=((TEAM_LIQUID_FACTORY, LIQUID_FACTORY),))
    check("structure.team.liquid-supply.base-team", fx.building(*TEAM_LIQUID_FACTORY)["team"], TEAM)

    fx.set(*TEAM_LIQUID_FACTORY, liquids={OZONE: 10})
    fx.set(*TEAM_CORE, liquids={OZONE: 0})
    fx.tick(1)
    check_close("structure.team.liquid-supply.same-team-out", _fluid(fx.building(*TEAM_LIQUID_FACTORY), OZONE), 5.0)
    check_close("structure.team.liquid-supply.same-team-in", _fluid(fx.building(*TEAM_CORE), OZONE), 5.0)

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
    check_close("structure.team.liquid-supply.restored-out", _fluid(fx.building(*TEAM_LIQUID_FACTORY), OZONE), 5.0)
    check_close("structure.team.liquid-supply.restored-in", _fluid(fx.building(*TEAM_CORE), OZONE), 5.0)


def test_team_core_to_liquid_output(fx):
    """The core cannot fill an enemy liquid output port; switching back restores the route."""
    _place_team_structure(fx, ports=(((5, 0), LIQUID_OUTPUT),))
    fx.config(TEAM_LIQUID_OUTPUT[0], TEAM_LIQUID_OUTPUT[1], WATER, kind="liquid")
    check("structure.team.liquid-output.base-team", fx.building(*TEAM_LIQUID_OUTPUT)["team"], TEAM)

    fx.set(*TEAM_CORE, liquids={WATER: LIQUID_OUTPUT_STOCK})
    fx.tick(1)
    check_close("structure.team.liquid-output.same-team-out", _fluid(fx.building(*TEAM_CORE), WATER),
                LIQUID_OUTPUT_STOCK - 5.0)
    check_close("structure.team.liquid-output.same-team-in", _fluid(fx.building(*TEAM_LIQUID_OUTPUT), WATER), 5.0)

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
                LIQUID_OUTPUT_STOCK - 5.0)
    check_close("structure.team.liquid-output.restored-in", _fluid(fx.building(*TEAM_LIQUID_OUTPUT), WATER), 5.0)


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
