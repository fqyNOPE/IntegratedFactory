"""Power graph join and leave of an integrated factory (task #6).

A formed structure must put every powered factory inside it on the core's power
graph, so external power reaching the core also reaches those factories. When
the shell is broken the same factories must leave the core's graph and lose
their power, without leaving a dangling connection behind.

The structure is the 8x8 layout of ``structure.py``: a two-tile-thick shell
frame, the 2x2 core in the left band and a vanilla ``multi-press`` in the
interior. The press is deliberately placed one tile away from the core, so the
vanilla proximity rule cannot connect them; only the core's override of
``getPowerConnections`` can. External power is a vanilla ``solar-panel`` placed
directly against the core from outside the frame, which keeps the frame intact.

    python verification/run.py power

must exit 0 and print ``PASS power_join`` and ``PASS power_leave`` lines, plus
the replacement case's checks. One further case keeps external laser power out
of the structure: a beam node outside the frame must not reach the interior
press.

Each case starts with ``fx.reset(...)``, so it never observes the world left by
another case.
"""

from verification.lib.checks import check, check_close

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
CORE = PREFIX + "factory-core"

# vanilla blocks: the interior factory must consume power, the generator must
# not be a PowerNode (a node would laser-link to the press and bypass the core)
PRESS = "multi-press"
GENERATOR = "solar-panel"
# external power that must not reach the press directly. A beam node fires a
# straight laser that stops on the shell's insulated tiles, which is the same
# Building.isInsulated() predicate PowerNode.insulated() raycasts for; the fixture
# cannot trigger a power node's placed() auto-link (tile.setBlock skips placed(),
# only player construction calls it), so the beam is the observable laser path
BEAM_NODE = "beam-node"
POWER_SOURCE = "power-source"

# above the press: the beam points down through two shell tiles before the press
BEAM_ANCHOR = (8, 3)
BEAM_SOURCE_ANCHOR = (8, 2)

# 8x8 structure with a two-tile-thick frame, the same layout as structure.py
BAND = 2
ORIGIN = (4, 4)
SIZE = 8
# 2x2 core, anchored on its lower-left tile inside the left band
CORE_ANCHOR = (4, 7)
# 3x3 press, anchored on its center tile: it occupies 7..9 x 6..8, one tile of
# air away from the core, and stays inside the 4x4 interior
PRESS_ANCHOR = (8, 7)
# outside the frame and adjacent to the core's lower-left tile
GENERATOR_ANCHOR = (3, 7)

STATE_FIELDS = ("formed",)


def place_structure(fx):
    """Builds the formed structure, the interior press and the external power."""
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(PRESS_ANCHOR[0], PRESS_ANCHOR[1], PRESS)
    fx.place(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1], GENERATOR)


def place_frame(fx):
    """Builds the shell frame."""
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)


def core_state(fx):
    """Ticks once so the core rescans, then returns its state fields."""
    fx.tick(1)
    return fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1], fields=STATE_FIELDS)["fields"]


def power(fx, anchor):
    """Returns the ``power`` snapshot of the building at ``anchor``."""
    return fx.building(anchor[0], anchor[1])["power"]


def test_power_join(fx):
    """A formed structure puts the interior press on the core's power graph."""
    fx.reset(48, 48)
    place_structure(fx)

    state = core_state(fx)
    check("power_join.formed", state["formed"], True)

    # the graph updater runs on later frames, not inside the scan
    fx.tick(5)
    press = power(fx, PRESS_ANCHOR)
    core = power(fx, CORE_ANCHOR)
    check("power_join.graph", press["graph"], core["graph"])
    # the case's own PASS line names the observed contract
    check("power_join", press["status"] > 0, True)


def test_power_core_neutral(fx):
    """The core counts as a power block but neither produces nor consumes power.

    It has to count as one so a vanilla power node may laser-link to it
    (``PowerNode.getPotentialLinks`` only accepts ``outputsPower``,
    ``consumesPower`` or ``PowerNode`` itself, v160.8
    ``core/src/mindustry/world/blocks/power/PowerNode.java:224-225``). This case
    keeps the other half of that rule observable: with a generator against the
    core the interior press really runs, the core's own ``power.status`` stays
    zero, and without the generator the press stops.
    """
    fx.reset(48, 48)
    place_structure(fx)
    check("power_core.formed", core_state(fx)["formed"], True)

    fx.tick(5)
    check("power_core.joined", power(fx, PRESS_ANCHOR)["graph"], power(fx, CORE_ANCHOR)["graph"])
    check("power_core.press-powered", power(fx, PRESS_ANCHOR)["status"] > 0, True)
    # the core is a link, not a machine: being a power block must not make it
    # draw or deliver power of its own
    check_close("power_core.status", power(fx, CORE_ANCHOR)["status"], 0.0)

    fx.remove(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1])
    fx.tick(5)
    check_close("power_core.press-unpowered", power(fx, PRESS_ANCHOR)["status"], 0.0)
    check_close("power_core.status-after", power(fx, CORE_ANCHOR)["status"], 0.0)


def test_power_leave(fx):
    """Breaking the shell takes the interior press off the core's power graph."""
    fx.reset(48, 48)
    place_structure(fx)

    check("power_leave.formed", core_state(fx)["formed"], True)

    # the press must be powered first; otherwise the leave state is meaningless
    fx.tick(5)
    check("power_leave.joined-before", power(fx, PRESS_ANCHOR)["graph"], power(fx, CORE_ANCHOR)["graph"])

    # (4, 4) is an outer corner of the frame: removing it keeps the bounding box
    # but leaves a gap in the band
    fx.remove(ORIGIN[0], ORIGIN[1])
    state = core_state(fx)
    check("power_leave.not-formed", state["formed"], False)

    fx.tick(5)
    press = power(fx, PRESS_ANCHOR)
    core = power(fx, CORE_ANCHOR)
    check("power_leave.graph-differs", press["graph"] != core["graph"], True)
    check_close("power_leave", press["status"], 0.0)


def test_power_factory_replaced(fx):
    """A swapped interior factory rejoins, and an unchanged rescan keeps the same grid."""
    fx.reset(48, 48)
    place_structure(fx)

    check("power_replace.formed", core_state(fx)["formed"], True)
    fx.tick(5)
    check("power_replace.joined-before", power(fx, PRESS_ANCHOR)["graph"], power(fx, CORE_ANCHOR)["graph"])

    # remove the interior factory: the structure stays formed, so the scan must
    # rebuild the graph and leave no dangling connection to the removed factory
    fx.remove(PRESS_ANCHOR[0], PRESS_ANCHOR[1])
    check("power_replace.removed", fx.building(PRESS_ANCHOR[0], PRESS_ANCHOR[1]), None)
    check("power_replace.still-formed", core_state(fx)["formed"], True)

    # a replacement in the same spot must join the core's graph again
    fx.place(PRESS_ANCHOR[0], PRESS_ANCHOR[1], PRESS)
    core_state(fx)
    fx.tick(5)
    check("power_replace.rejoined", power(fx, PRESS_ANCHOR)["graph"], power(fx, CORE_ANCHOR)["graph"])
    check("power_replace.status", power(fx, PRESS_ANCHOR)["status"] > 0, True)

    # a scan with no connection change must not rebuild the grid
    graph_before = power(fx, CORE_ANCHOR)["graph"]
    fx.place(40, 40, SHELL)
    fx.remove(40, 40)
    fx.tick(1)
    check("power_replace.same-grid", power(fx, CORE_ANCHOR)["graph"], graph_before)
    check("power_replace.still-joined", power(fx, PRESS_ANCHOR)["graph"], graph_before)

    # replacing the factory between two scans puts a new building on the same
    # tiles; the scan must notice the new object, not just the same positions
    fx.remove(PRESS_ANCHOR[0], PRESS_ANCHOR[1])
    fx.place(PRESS_ANCHOR[0], PRESS_ANCHOR[1], PRESS)
    check("power_replace.same-step-formed", core_state(fx)["formed"], True)
    fx.tick(5)
    check("power_replace.same-step-rejoined", power(fx, PRESS_ANCHOR)["graph"], power(fx, CORE_ANCHOR)["graph"])
    check("power_replace.same-step-status", power(fx, PRESS_ANCHOR)["status"] > 0, True)


def place_bare_structure(fx):
    """Builds the frame, the core and the interior press, with no generator."""
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(PRESS_ANCHOR[0], PRESS_ANCHOR[1], PRESS)


def test_power_laser_insulated(fx):
    """A beam node outside the frame cannot shoot power through the shell."""
    fx.reset(48, 48)
    place_bare_structure(fx)
    check("power_laser.formed", core_state(fx)["formed"], True)

    # the beam points straight down through two shell tiles into the press
    fx.place(BEAM_ANCHOR[0], BEAM_ANCHOR[1], BEAM_NODE)
    fx.place(BEAM_SOURCE_ANCHOR[0], BEAM_SOURCE_ANCHOR[1], POWER_SOURCE)
    fx.tick(5)

    press = power(fx, PRESS_ANCHOR)
    core = power(fx, CORE_ANCHOR)
    beam = power(fx, BEAM_ANCHOR)
    check_close("power_laser.press-status", press["status"], 0.0)
    check("power_laser.press-on-core", press["graph"], core["graph"])
    check("power_laser.beam-separate", press["graph"] != beam["graph"], True)


def test_power_orientation_rotation(fx):
    """Turning a core out of its interior cuts the press off; turning it back restores power."""
    fx.reset(48, 48)
    place_structure(fx)
    check("power_rotation.formed", core_state(fx)["formed"], True)
    fx.tick(5)
    check("power_rotation.joined-before", power(fx, PRESS_ANCHOR)["graph"],
          power(fx, CORE_ANCHOR)["graph"])
    check("power_rotation.powered-before", power(fx, PRESS_ANCHOR)["status"] > 0, True)

    fx.rotate(CORE_ANCHOR[0], CORE_ANCHOR[1], 2)
    fx.tick(1)
    state = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1],
                        fields=("formed", "failReason"))["fields"]
    check("power_rotation.turned-formed", state["formed"], False)
    check("power_rotation.turned-reason", state["failReason"], "NOT_FACING_INSIDE")
    fx.tick(5)
    check("power_rotation.turned-graph-split",
          power(fx, PRESS_ANCHOR)["graph"] != power(fx, CORE_ANCHOR)["graph"], True)
    check_close("power_rotation.turned-stalled", power(fx, PRESS_ANCHOR)["status"], 0.0)

    fx.rotate(CORE_ANCHOR[0], CORE_ANCHOR[1], 0)
    fx.tick(1)
    check("power_rotation.restored-formed", core_state(fx)["formed"], True)
    fx.tick(5)
    check("power_rotation.restored-joined", power(fx, PRESS_ANCHOR)["graph"],
          power(fx, CORE_ANCHOR)["graph"])
    check("power_rotation.restored-powered", power(fx, PRESS_ANCHOR)["status"] > 0, True)


def test_power_shared_boundary_isolation(fx):
    """Two stacked factories sharing a band stay formed with separate power graphs."""
    fx.reset(48, 48)
    for origin_y in (4, 10):
        for dx in range(SIZE):
            for dy in range(SIZE):
                if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                    fx.place(ORIGIN[0] + dx, origin_y + dy, SHELL)
    top = (4, 7)
    bottom = (4, 13)
    top_press = (8, 7)
    bottom_press = (8, 13)
    fx.place(top[0], top[1], CORE, rotation=0)
    fx.place(bottom[0], bottom[1], CORE, rotation=0)
    fx.place(top_press[0], top_press[1], PRESS)
    fx.place(bottom_press[0], bottom_press[1], PRESS)
    fx.place(3, 7, POWER_SOURCE)
    fx.place(3, 13, POWER_SOURCE)
    fx.tick(1)

    for label, anchor, rect in (("top", top, (4, 4, 8, 8)), ("bottom", bottom, (4, 10, 8, 8))):
        state = fx.building(anchor[0], anchor[1],
                            fields=("formed", "failReason", "boundsX", "boundsY",
                                    "boundsWidth", "boundsHeight"))["fields"]
        check(f"power_shared_boundary.{label}-formed", state["formed"], True)
        check(f"power_shared_boundary.{label}-reason", state["failReason"], "NONE")
        check(f"power_shared_boundary.{label}-bounds",
              (state["boundsX"], state["boundsY"], state["boundsWidth"], state["boundsHeight"]),
              rect)

    fx.tick(5)
    check("power_shared_boundary.top-joined", power(fx, top_press)["graph"], power(fx, top)["graph"])
    check("power_shared_boundary.bottom-joined",
          power(fx, bottom_press)["graph"], power(fx, bottom)["graph"])
    check("power_shared_boundary.top-separate",
          power(fx, top_press)["graph"] != power(fx, bottom)["graph"], True)
    check("power_shared_boundary.bottom-separate",
          power(fx, bottom_press)["graph"] != power(fx, top)["graph"], True)
    check("power_shared_boundary.top-powered", power(fx, top_press)["status"] > 0, True)
    check("power_shared_boundary.bottom-powered", power(fx, bottom_press)["status"] > 0, True)
