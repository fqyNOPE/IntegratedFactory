"""Structure formation, invalidation, orientation, nesting and core-limit checks.

A core forms when it sits wholly in the two-tile frame of a closed 6..16 shell rectangle and its arrow side points into the interior. Run with:

    python verification/run.py structure"""

from verification.lib.checks import check, check_close, check_true

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"

SHELL_LARGE = PREFIX + "integrated-shell-large"

CORE = PREFIX + "factory-core"

ITEM_INPUT = PREFIX + "item-input-port"

ITEM_OUTPUT = PREFIX + "item-output-port"

LIQUID_INPUT = PREFIX + "liquid-input-port"

LIQUID_OUTPUT = PREFIX + "liquid-output-port"

BAND = 2

STATE_FIELDS = ("formed", "failReason", "boundsX", "boundsY", "boundsWidth", "boundsHeight")

PROBE_FIELDS = STATE_FIELDS + ("scanCount", "lastChange")

NONE = "NONE"

SIZE_OUT_OF_RANGE = "SIZE_OUT_OF_RANGE"

FRAME_GAP = "FRAME_GAP"

INTERIOR_BLOCK = "INTERIOR_BLOCK"

CORE_OFF_FRAME = "CORE_OFF_FRAME"

NOT_FACING_INSIDE = "NOT_FACING_INSIDE"

NESTED_FACTORY = "NESTED_FACTORY"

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
    """The inclusive bounds are 6x6..16x16; 5x5 and 17x17 do not form."""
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
    place_frame(fx, 20, 4, 17, 17)
    large = (20, 11)
    fx.place(large[0], large[1], CORE)
    fx.tick(1)
    state = core_state(fx, large)
    check("structure.above-max.formed", state["formed"], False)
    check("structure.above-max.reason", state["failReason"], SIZE_OUT_OF_RANGE)
    check("structure.above-max.bounds", bounds(state), (20, 4, 17, 17))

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
    place_frame(fx, 30, 30, 16, 16)
    maximum = (30, 32)
    fx.place(maximum[0], maximum[1], CORE)
    fx.tick(1)
    state = core_state(fx, maximum)
    check("structure.max-size.formed", state["formed"], True)
    check("structure.max-size.reason", state["failReason"], NONE)
    check("structure.max-size.bounds", bounds(state), (30, 30, 16, 16))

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

def test_invalidation_formed_read_box(fx):
    """A formed core scans for +-16 changes, never for +-17 or remote ones."""
    fx.reset(96, 96)
    # 16x16 frame x32..47, y32..47; core anchor (36,32) -> box x20..52, y16..48 (all on-map)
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

    # Inclusive +-16 boundary: a relevant frame-part change on all four sides
    # and at all four corners hits exactly once. An isolated shell cannot form
    # a replacement rectangle, so the original formed state must stay intact.
    hits = (
        (52, 32), (36, 48), (20, 32), (36, 16),
        (52, 48), (20, 16), (52, 16), (20, 48),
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
        (53, 32), (36, 49), (19, 32), (36, 15),
        (53, 48), (52, 49), (19, 16), (20, 15),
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
    fx.place(52, 32, SHELL)
    fx.place(36, 48, SHELL)
    fx.place(70, 70, SHELL)
    fx.tick(1)
    check("structure.invalidation.multi-change.place", scan_count(fx, anchor) - before, 1)
    check("structure.invalidation.multi-change.still-formed", core_probe(fx, anchor)["formed"], True)
    before = scan_count(fx, anchor)
    fx.remove(52, 32)
    fx.remove(36, 48)
    fx.remove(70, 70)
    fx.tick(1)
    check("structure.invalidation.multi-change.remove", scan_count(fx, anchor) - before, 1)
    check("structure.invalidation.multi-change.restored", core_state(fx, anchor)["formed"], True)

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
