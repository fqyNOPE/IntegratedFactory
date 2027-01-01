"""Power graph join, leave and insulation checks.

Run with:

    python verification/run.py power"""

from verification.lib.checks import check, check_close

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"

CORE = PREFIX + "factory-core"

PRESS = "multi-press"

GENERATOR = "solar-panel"

BEAM_NODE = "beam-node"

POWER_SOURCE = "power-source"

BEAM_ANCHOR = (8, 3)

BEAM_SOURCE_ANCHOR = (8, 2)

BAND = 2

ORIGIN = (4, 4)

SIZE = 8

CORE_ANCHOR = (4, 7)

PRESS_ANCHOR = (8, 7)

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


def test_power_gates_item_supply_and_collection(fx):
    """No power: input ports still fill the core, but the core neither feeds nor collects."""
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(8, 8, "surge-smelter")
    fx.place(6, 4, PREFIX + "item-input-port")
    fx.place(7, 4, PREFIX + "item-input-port")
    check("power_items.formed", core_state(fx)["formed"], True)

    fx.set(6, 4, items={"copper": 3, "lead": 4})
    fx.set(7, 4, items={"titanium": 2, "silicon": 3})
    fx.set(8, 8, items={"surge-alloy": 5})
    fx.tick(2)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    smelter = fx.building(8, 8)
    for item, amount in (("copper", 3), ("lead", 4), ("titanium", 2), ("silicon", 3)):
        check(f"power_items.unpowered-core-{item}", core["items"].get(item, 0), amount)
        check(f"power_items.unpowered-factory-{item}", smelter["items"].get(item, 0), 0)
    check("power_items.unpowered-factory-keeps-product", smelter["items"].get("surge-alloy", 0), 5)
    check("power_items.unpowered-core-no-product", core["items"].get("surge-alloy", 0), 0)

    fx.place(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1], POWER_SOURCE)
    fx.tick(2)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    smelter = fx.building(8, 8)
    for item, amount in (("copper", 3), ("lead", 4), ("titanium", 2), ("silicon", 3)):
        check(f"power_items.powered-factory-{item}", smelter["items"].get(item, 0), amount)
        check(f"power_items.powered-core-{item}", core["items"].get(item, 0), 0)
    check("power_items.powered-core-collected", core["items"].get("surge-alloy", 0), 5)


def test_power_gates_liquid_supply_and_collection(fx):
    """No power: liquid stays in its side of the cache; power resumes feeding and collection."""
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(8, 7, "electrolyzer")
    check("power_liquids.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={"water": 10})
    fx.set(8, 7, liquids={"ozone": 5})
    fx.tick(2)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    factory = fx.building(8, 7)
    check_close("power_liquids.unpowered-core-water", core["liquids"].get("water", 0), 10.0, tolerance=0.05)
    check_close("power_liquids.unpowered-factory-water", factory["liquids"].get("water", 0), 0.0, tolerance=0.05)
    check_close("power_liquids.unpowered-core-ozone", core["liquids"].get("ozone", 0), 0.0, tolerance=0.05)
    check_close("power_liquids.unpowered-factory-ozone", factory["liquids"].get("ozone", 0), 5.0, tolerance=0.05)

    fx.place(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1], POWER_SOURCE)
    fx.tick(2)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    factory = fx.building(8, 7)
    check("power_liquids.powered-core-fed", core["liquids"].get("water", 0) < 10, True)
    check("power_liquids.powered-factory-received", factory["liquids"].get("water", 0) > 0, True)
    check("power_liquids.powered-core-collected", core["liquids"].get("ozone", 0) >= 5, True)
