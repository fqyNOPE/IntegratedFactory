"""Liquid routing and output filtering of an integrated factory (tasks #8, #15, #26).

A formed structure has one cache, the core, and this module observes each leg of
the path from the game side:

* a neighbour pushes liquid into a liquid input port, up to 50 units of each
  liquid;
* the core pulls five units per port per liquid every tick (300 liquid/s) into
  its own cache, then hands up to five units per factory per liquid to every
  factory whose ``block.consumesLiquid(liquid)`` is true; when the cache cannot
  cover the whole demand the five units are shared between the factories instead
  of all going to the first one in tile order (task #15);
* the core collects the factory's ``outputLiquids`` into its own cache first;
  a liquid output port only forwards what the core hands over, five units per
  port per tick (300 liquid/s), and only into the port whose filter names that
  liquid (task #26). An unconfigured liquid output port accepts and pushes
  nothing;
* the core cache holds 500 units of each liquid, not 500 units in total.

The sample factory is the vanilla ``electrolyzer``: 3x3, ``hasPower``,
``hasLiquids``, it consumes water 10/60 per tick and 1 power per tick, and it
produces ozone 4/60 and hydrogen 6/60 per tick while crafting. The structure is
the 8x8 layout of ``structure.py``: a two-tile-thick shell frame, the 2x2 core
in the left band, a 3x3 electrolyzer in the 4x4 interior, one liquid input port
and one liquid output port on the top band. A liquid-source outside the frame
above the input port feeds it water, and a power-source outside the frame
against the core keeps the electrolyzer at full efficiency, so the craft timing
is deterministic.

    python verification/run.py liquids

must exit 0 and print ``PASS liquid_input`` and ``PASS liquid_filter``. Every
case starts with ``fx.reset(...)``, so no case observes the world left by an
earlier one.
"""

from verification.lib.checks import check, check_close, check_in

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
CORE = PREFIX + "factory-core"
LIQUID_INPUT = PREFIX + "liquid-input-port"
LIQUID_OUTPUT = PREFIX + "liquid-output-port"

ELECTROLYZER = "electrolyzer"
# vanilla blocks used from the game side: a deterministic generator, a liquid
# pusher, and a storage tank so the fixture can observe the outgoing direction
POWER_SOURCE = "power-source"
LIQUID_SOURCE = "liquid-source"
LIQUID_TANK = "liquid-tank"

WATER = "water"
OZONE = "ozone"
HYDROGEN = "hydrogen"
ARKYCITE = "arkycite"
SLAG = "slag"

# a generator that consumes both arkycite and ozone, so one input port can feed
# two liquids to the same factory
CHAMBER = "chemical-combustion-chamber"
# a 2x2 crafter that outputs slag, used as the third liquid a full core must
# still be able to collect
MELTER = "melter"

# 8x8 structure with a two-tile-thick frame, the layout of items.py and power.py
BAND = 2
SIZE = 8
ORIGIN = (4, 4)
# 2x2 core, anchored on its lower-left tile inside the left band
CORE_ANCHOR = (4, 7)
# liquid ports replace shells of the top band, which keeps the frame closed
INPUT = (6, 4)
OUTPUT = (9, 4)
# 3x3 electrolyzer, anchored on its center tile: it occupies 7..9 x 6..8 and
# stays inside the 4x4 interior
ELECTROLYZER_ANCHOR = (8, 7)
# 3x3 chemical-combustion-chamber, anchored on its center tile: it occupies
# 7..9 x 7..9 and stays inside the 4x4 interior
CHAMBER_ANCHOR = (8, 8)
# 2x2 melter, anchored on its lower-left tile: it occupies 8..9 x 8..9
MELTER_ANCHOR = (8, 8)
# outside the frame, adjacent to the core's lower-left tile
GENERATOR_ANCHOR = (3, 7)
# outside the frame, directly above the liquid input port
WATER_SOURCE = (6, 3)
# a 3x3 liquid tank outside the frame; its tile (9, 3) touches the output port
# at (9, 4), so the port's outgoing direction is observable. Its 1800-unit
# capacity is large enough that the vanilla fraction rule never pushes liquid
# back into the smaller port.
TANK_ANCHOR = (9, 2)

# the capacity check runs on a blank map: this port has no core to drain it
CAPACITY_PORT = (10, 20)
CAPACITY_SOURCE = (10, 21)

# a port with 50 ozone (its per-kind capacity) pushes five units per tick, so ten
# ticks move all 50 units into the tank
PUSH_TICKS = 10
PUSH_START = 50
PUSH_EXPECTED = 50

# the core cache case seeds one factory far past the 500-unit core capacity
STORAGE_SEED = 1000


def place_frame(fx):
    """Places only the 8x8 two-tile-thick shell frame."""
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)


def place_structure(fx):
    """Builds the formed structure with its ports, electrolyzer and supplies."""
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(INPUT[0], INPUT[1], LIQUID_INPUT)
    fx.place(OUTPUT[0], OUTPUT[1], LIQUID_OUTPUT)
    fx.place(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], ELECTROLYZER)
    fx.place(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1], POWER_SOURCE)
    fx.place(WATER_SOURCE[0], WATER_SOURCE[1], LIQUID_SOURCE)
    fx.config(WATER_SOURCE[0], WATER_SOURCE[1], WATER, kind="liquid")


def place_and_scan(fx):
    """Places the structure and ticks once, so the core has scanned it."""
    place_structure(fx)
    fx.tick(1)


def place_bare(fx):
    """Places the 8x8 frame, the core and the liquid output port, nothing inside.

    The routing case needs no factory between the core and the port: seeding the
    core observes the core-to-port direction on its own.
    """
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(OUTPUT[0], OUTPUT[1], LIQUID_OUTPUT)
    fx.tick(1)


def core_state(fx):
    """Returns the core's structure-state fields."""
    return fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1], fields=("formed",))["fields"]


def port_state(fx, anchor, fields=()):
    """Returns the building snapshot of a port."""
    return fx.building(anchor[0], anchor[1], fields=fields)


def liquid(build, name):
    """Returns the amount of ``name`` held by a building snapshot."""
    return build["liquids"].get(name, 0)


def test_liquid_input(fx):
    """A port holds 50 of each liquid; the core takes it and feeds only the electrolyzer."""
    fx.reset(48, 48)
    fx.place(CAPACITY_PORT[0], CAPACITY_PORT[1], LIQUID_INPUT)
    fx.place(CAPACITY_SOURCE[0], CAPACITY_SOURCE[1], LIQUID_SOURCE)
    fx.config(CAPACITY_SOURCE[0], CAPACITY_SOURCE[1], WATER, kind="liquid")
    # the liquid-source refills itself every tick, so the port must stop at 50
    fx.tick(30)

    port = port_state(fx, CAPACITY_PORT)
    check_close("liquid_input.capacity", liquid(port, WATER), 50.0)

    # a second liquid from the other side: the limit counts each liquid kind, so
    # slag fills its own 50 next to the 50 water instead of sharing one 500 pool
    fx.place(CAPACITY_PORT[0], CAPACITY_PORT[1] - 1, LIQUID_SOURCE)
    fx.config(CAPACITY_PORT[0], CAPACITY_PORT[1] - 1, SLAG, kind="liquid")
    fx.tick(30)
    port = port_state(fx, CAPACITY_PORT)
    check_close("liquid_input.capacity-second", liquid(port, SLAG), 50.0)
    check_close("liquid_input.capacity-first-kept", liquid(port, WATER), 50.0)

    fx.reset(48, 48)
    place_and_scan(fx)
    check("liquid_input.formed", core_state(fx)["formed"], True)

    # 60 water/s crosses the input port; the electrolyzer consumes 10/60 per tick,
    # so 180 ticks is far more than one craft
    fx.tick(180)

    electrolyzer = fx.building(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1])
    check("liquid_input", liquid(electrolyzer, WATER) > 0, True)
    # the input water enters the core first, so the cache holds some of it even
    # while the electrolyzer is being fed (AC-9)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("liquid_input.core-water", liquid(core, WATER) > 0, True)
    check_in("liquid_input.bars-contain-water", WATER, core_liquid_bars(fx)["liquidBarLiquids"])
    # an unconfigured liquid output port takes nothing, so the output side stays
    # clean while the products wait in the core
    check_close("liquid_input.output-port-empty", liquid(port_state(fx, OUTPUT), WATER), 0.0)
    # products never travel backwards into the input side
    input_port = port_state(fx, INPUT)
    check("liquid_input.input-port-clean", liquid(input_port, OZONE) + liquid(input_port, HYDROGEN) == 0, True)


def test_liquid_output_via_core(fx):
    """The core holds the liquid and only its filter lets it into the port.

    No factory sits in the structure, so the core cache is the only source: a
    liquid the port's filter does not name must stay in the core, and a matching
    filter must let the port receive five units per tick (300 liquid/s).
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_output_via_core.formed", core_state(fx)["formed"], True)

    # a hydrogen filter does not name ozone, so the core keeps the ozone
    fx.config(OUTPUT[0], OUTPUT[1], HYDROGEN, kind="liquid")
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 400})
    fx.tick(30)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_via_core.filter-keeps", liquid(core, OZONE), 400.0)
    check_close("liquid_output_via_core.filter-port-empty", liquid(out, OZONE), 0.0)

    # five units per tick is 50 units in 10 ticks, which fills the port's
    # 50-per-kind capacity; the core keeps the rest
    fx.reset(48, 48)
    place_bare(fx)
    fx.config(OUTPUT[0], OUTPUT[1], HYDROGEN, kind="liquid")
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={HYDROGEN: 500})
    fx.tick(10)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_via_core.port-rate", liquid(out, HYDROGEN), 50.0, tolerance=0.05)
    check_close("liquid_output_via_core.core-kept", liquid(core, HYDROGEN), 450.0, tolerance=0.05)


def test_liquid_filter(fx):
    """An ozone filter lets only ozone through; hydrogen waits in the core cache."""
    fx.reset(48, 48)
    place_and_scan(fx)
    check("liquid_filter.formed", core_state(fx)["formed"], True)

    # whitelist: only ozone may pass through this port
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    check("liquid_filter.configured", port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"], OZONE)

    fx.tick(180)

    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("liquid_filter", liquid(out, OZONE) > 0 and liquid(out, HYDROGEN) == 0, True)
    check("liquid_filter.hydrogen-kept", liquid(core, HYDROGEN) > 0, True)

    # the port pushes five units per tick to an adjacent acceptor; a blank map
    # isolates the outgoing direction from the electrolyzer still producing. The
    # tank is placed first so its own dump runs before the port's push on the tick
    # the port empties: a liquid tank also dumps into a neighbour, and if it ran
    # after the port it would push half of its contents back into the empty port.
    fx.reset(48, 48)
    fx.place(TANK_ANCHOR[0], TANK_ANCHOR[1], LIQUID_TANK)
    fx.place(OUTPUT[0], OUTPUT[1], LIQUID_OUTPUT)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.set(OUTPUT[0], OUTPUT[1], liquids={OZONE: PUSH_START})
    fx.tick(PUSH_TICKS)

    pushed = liquid(fx.building(TANK_ANCHOR[0], TANK_ANCHOR[1]), OZONE)
    kept = liquid(port_state(fx, OUTPUT), OZONE)
    check_close("liquid_filter.conserved", pushed + kept, PUSH_START)
    check_close("liquid_filter.push-rate", pushed, PUSH_EXPECTED, tolerance=0.05)
    check_close("liquid_filter.kept", kept, PUSH_START - PUSH_EXPECTED, tolerance=0.05)


def test_liquid_core_storage(fx):
    """The core holds 500 units of each liquid; the rest waits in the factory.

    The structure has no liquid output port, so the electrolyzer's ozone can only
    go into the core cache. The electrolyzer is seeded with 1000 units, which is
    more than the core's 500-unit-per-liquid capacity: after enough ticks the core
    must be exactly full and the remaining 500 units must still be in the factory.
    """
    fx.reset(48, 48)
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], ELECTROLYZER)
    fx.tick(1)
    check("liquid_core_storage.formed", core_state(fx)["formed"], True)

    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], liquids={OZONE: STORAGE_SEED})
    # five units per tick; 120 ticks request 600, more than the 500-unit capacity
    fx.tick(120)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_core_storage.core", liquid(core, OZONE), 500.0)
    electrolyzer = fx.building(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1])
    check_close("liquid_core_storage.factory-kept", liquid(electrolyzer, OZONE), STORAGE_SEED - 500)


def test_liquid_collect_dedup(fx):
    """A 3x3 factory's output is collected once per tick, not once per tile (task #26).

    The interior scan lists a multi-tile factory once per tile, so without dedupe
    the electrolyzer's nine tile entries would each move five units out of the
    factory: 45 per tick instead of the one tick's worth the spec allows. Seeding
    20 ozone therefore leaves 10 in the factory after two ticks.
    """
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], ELECTROLYZER)
    fx.tick(1)
    check("liquid_collect_dedup.formed", core_state(fx)["formed"], True)

    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], liquids={OZONE: 20})
    fx.tick(2)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    electrolyzer = fx.building(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1])
    check_close("liquid_collect_dedup.core", liquid(core, OZONE), 10.0)
    check_close("liquid_collect_dedup.factory-kept", liquid(electrolyzer, OZONE), 10.0)


def test_liquid_feed_rate_cap(fx):
    """No factory receives more than five units of one liquid in one tick (task #26).

    The core holds 10 water and both electrolyzers want it. The first one has room
    for only two units, so the even share leaves three units for the top-up round;
    the second factory already took its five, so the leftover must stay in the core
    instead of handing that factory eight units in a single tick.
    """
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B), water=False, power=False)
    check("liquid_feed_rate.formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], liquids={WATER: 10})
    fx.set(SUPPLY_A[0], SUPPLY_A[1], liquids={WATER: 48})
    fx.tick(1)

    a = supply_water(fx, SUPPLY_A)
    b = supply_water(fx, SUPPLY_B)
    core = liquid(fx.building(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1]), WATER)
    print(f"OBS liquid_feed_rate a={a} b={b} core={core}")
    check_close("liquid_feed_rate.a-room", a, 50.0)
    check_close("liquid_feed_rate.b-cap", b, 5.0)
    check_close("liquid_feed_rate.core-kept", core, 3.0)


def test_liquid_output_multi(fx):
    """An unconfigured output port takes nothing; a filter takes only its liquid (task #26).

    The core holds ozone and hydrogen. With no filter the port must stay empty even
    after the two liquids have been sitting in the cache for several ticks. Setting
    the ozone filter then moves ozone at five units per tick and leaves hydrogen in
    the core.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_output_multi.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 250, HYDROGEN: 250})
    fx.tick(5)

    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_multi.empty-filter-ozone", liquid(out, OZONE), 0.0)
    check_close("liquid_output_multi.empty-filter-hydrogen", liquid(out, HYDROGEN), 0.0)
    check_close("liquid_output_multi.core-kept", liquid(core, OZONE) + liquid(core, HYDROGEN), 500.0)

    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.tick(5)

    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_multi.ozone-rate", liquid(out, OZONE), 25.0, tolerance=0.05)
    check_close("liquid_output_multi.hydrogen-kept", liquid(out, HYDROGEN), 0.0)
    check_close("liquid_output_multi.hydrogen-core", liquid(core, HYDROGEN), 250.0)


def test_liquid_output_multi_conservation(fx):
    """An empty filter moves nothing and thus neither creates nor voids liquid."""
    fx.reset(48, 48)
    place_bare(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 250, HYDROGEN: 250})
    fx.tick(10)

    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_multi.conserved-port", liquid(out, OZONE) + liquid(out, HYDROGEN), 0.0)
    total = liquid(core, OZONE) + liquid(core, HYDROGEN) + liquid(out, OZONE) + liquid(out, HYDROGEN)
    check_close("liquid_output_multi.conserved", total, 500.0, tolerance=0.05)


def test_liquid_output_empty_filter(fx):
    """AC-7: an unconfigured liquid output port takes nothing; a filter fills its 50."""
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_output_empty.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 400})
    fx.tick(60)

    check_close("liquid_output_empty.empty-filter-port", liquid(port_state(fx, OUTPUT), OZONE), 0.0)
    check_close(
        "liquid_output_empty.empty-filter-core",
        liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE),
        400.0,
    )

    # five units per tick, so the port's 50-per-kind capacity fills in ten ticks
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.tick(10)

    check_close(
        "liquid_output_empty.filtered-port",
        liquid(port_state(fx, OUTPUT), OZONE),
        50.0,
        tolerance=0.05,
    )
    check_close(
        "liquid_output_empty.filtered-core",
        liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE),
        350.0,
        tolerance=0.05,
    )


def test_liquid_output_multi_two_ports(fx):
    """A filtered port still moves its liquid while an unconfigured one stays empty (task #26)."""
    fx.reset(48, 48)
    place_bare(fx)
    second = INPUT
    fx.place(second[0], second[1], LIQUID_OUTPUT)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.tick(1)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 250, HYDROGEN: 250})
    fx.tick(5)

    first = port_state(fx, OUTPUT)
    other = port_state(fx, second)
    check_close("liquid_output_multi_two_ports.filtered", liquid(first, OZONE), 25.0, tolerance=0.05)
    check_close("liquid_output_multi_two_ports.unfiltered-empty", liquid(other, OZONE), 0.0)
    check_close("liquid_output_multi_two_ports.second-empty", liquid(other, HYDROGEN), 0.0)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_multi_two_ports.hydrogen-kept", liquid(core, HYDROGEN), 250.0)


def test_liquid_filtered_ports_control(fx):
    """Control: two filtered ports still fill their own 50 in 10 ticks (task #14)."""
    fx.reset(48, 48)
    place_bare(fx)
    second = INPUT
    fx.place(second[0], second[1], LIQUID_OUTPUT)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.config(second[0], second[1], HYDROGEN, kind="liquid")
    fx.tick(1)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 250, HYDROGEN: 250})
    fx.tick(10)

    ozone_port = port_state(fx, OUTPUT)
    hydrogen_port = port_state(fx, second)
    check_close("liquid_filtered_ports.ozone", liquid(ozone_port, OZONE), 50.0, tolerance=0.05)
    check_close("liquid_filtered_ports.hydrogen", liquid(hydrogen_port, HYDROGEN), 50.0, tolerance=0.05)
    check(
        "liquid_filtered_ports.whitelist",
        liquid(ozone_port, HYDROGEN) == 0 and liquid(hydrogen_port, OZONE) == 0,
        True,
    )
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close(
        "liquid_filtered_ports.core-kept",
        liquid(core, OZONE) + liquid(core, HYDROGEN),
        400.0,
        tolerance=0.05,
    )
    check_close(
        "liquid_filtered_ports.conserved",
        liquid(core, OZONE) + liquid(core, HYDROGEN)
        + liquid(ozone_port, OZONE) + liquid(hydrogen_port, HYDROGEN),
        500.0,
        tolerance=0.05,
    )


def test_liquid_input_multi(fx):
    """One input port feeds both of the chamber's liquids (task #14).

    The port holds arkycite and ozone; the chamber consumes both. Before the fix
    only the first liquid in content order ever moved, so the chamber's ozone
    stayed at zero.
    """
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(INPUT[0], INPUT[1], LIQUID_INPUT)
    fx.place(CHAMBER_ANCHOR[0], CHAMBER_ANCHOR[1], CHAMBER)
    fx.tick(1)
    check("liquid_input_multi.formed", core_state(fx)["formed"], True)

    fx.set(INPUT[0], INPUT[1], liquids={ARKYCITE: 200, OZONE: 200})
    fx.tick(5)
    chamber = fx.building(CHAMBER_ANCHOR[0], CHAMBER_ANCHOR[1])
    check("liquid_input_multi.arkycite-early", liquid(chamber, ARKYCITE) > 0, True)
    check("liquid_input_multi.ozone-early", liquid(chamber, OZONE) > 0, True)

    fx.tick(55)
    chamber = fx.building(CHAMBER_ANCHOR[0], CHAMBER_ANCHOR[1])
    check("liquid_input_multi.arkycite-late", liquid(chamber, ARKYCITE) > 0, True)
    check("liquid_input_multi.ozone-late", liquid(chamber, OZONE) > 0, True)


def test_liquid_core_multi_capacity(fx):
    """The core holds 500 units of every liquid, not 500 units in total (task #14)."""
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], ELECTROLYZER)
    fx.tick(1)
    check("liquid_core_multi_capacity.formed", core_state(fx)["formed"], True)

    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], liquids={OZONE: 1000, HYDROGEN: 1000})
    # five units per liquid per tick; 120 ticks request 600 of each, more than 500
    fx.tick(120)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_core_multi_capacity.ozone", liquid(core, OZONE), 500.0)
    check_close("liquid_core_multi_capacity.hydrogen", liquid(core, HYDROGEN), 500.0)


# a 12x12 structure has an 8x8 interior, enough for two 3x3 electrolyzers side
# by side, or three of them (task #15)
SUPPLY_ORIGIN = (4, 4)
SUPPLY_SIZE = 12
# 2x2 core in the left band, one liquid input port and one power source, exactly
# the layout of the task's reproduction probe
SUPPLY_CORE_ANCHOR = (4, 7)
SUPPLY_INPUT = (6, 4)
SUPPLY_WATER_SOURCE = (6, 3)
SUPPLY_GENERATOR = (3, 7)
# 3x3 electrolyzers, anchored on their center tile; in tile order the interior
# scan sees A first, then B, then C
SUPPLY_A = (7, 7)    # occupies 6..8 x 6..8
SUPPLY_B = (11, 7)   # occupies 10..12 x 6..8
SUPPLY_C = (7, 11)   # occupies 6..8 x 10..12


def place_supply_frame(fx):
    """Places only the 12x12 two-tile-thick shell frame."""
    for dx in range(SUPPLY_SIZE):
        for dy in range(SUPPLY_SIZE):
            if dx < BAND or dy < BAND or dx >= SUPPLY_SIZE - BAND or dy >= SUPPLY_SIZE - BAND:
                fx.place(SUPPLY_ORIGIN[0] + dx, SUPPLY_ORIGIN[1] + dy, SHELL)


def place_supply_structure(fx, factories, water=True, power=True):
    """Builds the 12x12 structure with one liquid input port and the factories."""
    place_supply_frame(fx)
    fx.place(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], CORE)
    fx.place(SUPPLY_INPUT[0], SUPPLY_INPUT[1], LIQUID_INPUT)
    if water:
        fx.place(SUPPLY_WATER_SOURCE[0], SUPPLY_WATER_SOURCE[1], LIQUID_SOURCE)
        fx.config(SUPPLY_WATER_SOURCE[0], SUPPLY_WATER_SOURCE[1], WATER, kind="liquid")
    if power:
        fx.place(SUPPLY_GENERATOR[0], SUPPLY_GENERATOR[1], POWER_SOURCE)
    for anchor in factories:
        fx.place(anchor[0], anchor[1], ELECTROLYZER)
    fx.tick(1)


def supply_water(fx, anchor):
    """Returns the water held by one supply-case electrolyzer."""
    return liquid(fx.building(anchor[0], anchor[1]), WATER)


def test_liquid_supply_two_factories(fx):
    """One input port shares its five units between two electrolyzers (task #15).

    Both factories consume water. Before the fix the first one in tile order took
    the whole five units per tick, so the second one never received water: it was
    still empty at tick 60, and at tick 180 the two were 50 units apart. The
    five units must be shared, and the share must show up early, not only after
    a long accumulation.
    """
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B))
    check("liquid_supply.two-formed", core_state(fx)["formed"], True)

    # the water tank of an electrolyzer holds 50 units, so a full factory reads
    # 50; the tolerance is the task's lower bound
    fx.tick(59)
    check_close("liquid_supply.two-tick60-a", supply_water(fx, SUPPLY_A), 50.0, tolerance=10.0)
    check_close("liquid_supply.two-tick60-b", supply_water(fx, SUPPLY_B), 50.0, tolerance=10.0)

    fx.tick(120)
    a, b = supply_water(fx, SUPPLY_A), supply_water(fx, SUPPLY_B)
    check_close("liquid_supply.two-tick180-a", a, 50.0, tolerance=5.0)
    check_close("liquid_supply.two-tick180-b", b, 50.0, tolerance=5.0)
    check_close("liquid_supply.two-fair", abs(a - b), 0.0, tolerance=1.0)


def test_liquid_supply_three_factories(fx):
    """One input port shares its five units among three electrolyzers (task #15)."""
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False)
    check("liquid_supply.three-formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_INPUT[0], SUPPLY_INPUT[1], liquids={WATER: 500})
    fx.tick(120)
    check_close("liquid_supply.three-a", supply_water(fx, SUPPLY_A), 50.0, tolerance=5.0)
    check_close("liquid_supply.three-b", supply_water(fx, SUPPLY_B), 50.0, tolerance=5.0)
    check_close("liquid_supply.three-c", supply_water(fx, SUPPLY_C), 50.0, tolerance=5.0)


def test_liquid_supply_conservation(fx):
    """Routing five units per tick neither creates nor voids water (task #15).

    There is no liquid-source and no power-source: the factories cannot craft,
    so nothing consumes the water and the 500 units seeded in the input port must
    still be exactly the sum the port, the core and the two factories hold.
    """
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B), water=False, power=False)
    check("liquid_supply.conservation-formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_INPUT[0], SUPPLY_INPUT[1], liquids={WATER: 500})
    fx.tick(120)
    port = liquid(fx.building(SUPPLY_INPUT[0], SUPPLY_INPUT[1]), WATER)
    core = liquid(fx.building(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1]), WATER)
    total = port + core + supply_water(fx, SUPPLY_A) + supply_water(fx, SUPPLY_B)
    check_close("liquid_supply.conserved", total, 500.0, tolerance=0.05)


def test_liquid_supply_single_factory(fx):
    """One factory still receives exactly five units per tick (task #15).

    The single-target behaviour is the regression guard: a factory with room for
    more than five units must still be topped up at exactly the port's rate.
    """
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A,), water=False, power=False)
    check("liquid_supply.single-formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_INPUT[0], SUPPLY_INPUT[1], liquids={WATER: 500})
    fx.tick(10)
    check_close("liquid_supply.single-rate", supply_water(fx, SUPPLY_A), 50.0)
    check_close("liquid_supply.single-port", liquid(fx.building(SUPPLY_INPUT[0], SUPPLY_INPUT[1]), WATER), 450.0)


def test_liquid_core_third_liquid(fx):
    """A third liquid is still collected into a core that already holds 500 of two others."""
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(MELTER_ANCHOR[0], MELTER_ANCHOR[1], MELTER)
    fx.tick(1)
    check("liquid_core_third_liquid.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 500, HYDROGEN: 500})
    fx.set(MELTER_ANCHOR[0], MELTER_ANCHOR[1], liquids={SLAG: 1000})
    fx.tick(120)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_core_third_liquid.slag", liquid(core, SLAG), 500.0)
    check_close("liquid_core_third_liquid.ozone-kept", liquid(core, OZONE), 500.0)
    check_close("liquid_core_third_liquid.hydrogen-kept", liquid(core, HYDROGEN), 500.0)


def core_liquid_bars(fx):
    """Returns the core's hover-panel bar fields."""
    return fx.building(
        CORE_ANCHOR[0], CORE_ANCHOR[1], fields=("liquidBarLiquids", "liquidBarCount")
    )["fields"]


def test_liquid_bars_roles(fx):
    """Role liquids keep a bar after the cache is cleared, in content order (task #16).

    The structure has a water input port and an electrolyzer, so the roles are
    water (consumed), ozone and hydrogen (produced). The order is the order of
    ``content.liquids()`` in v160.8 (``Liquids.java``: water, ..., ozone,
    hydrogen), not the order in which routing moved the liquids. Cutting the
    power source, the water source and the factory's stock leaves a formed
    structure with an empty cache; the three role bars must still be listed and
    the count must not change.
    """
    fx.reset(48, 48)
    place_and_scan(fx)
    check("liquid_bars.formed", core_state(fx)["formed"], True)

    fx.tick(180)
    bars = core_liquid_bars(fx)
    names = bars["liquidBarLiquids"]
    check("liquid_bars.count-matches", bars["liquidBarCount"], len(names))
    check("liquid_bars.roles", names, [WATER, OZONE, HYDROGEN])

    # no water, no power and no factory stock: the cache can only stay empty. The
    # input port is cleared too, because input water now waits in the core cache
    fx.remove(WATER_SOURCE[0], WATER_SOURCE[1])
    fx.remove(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1])
    fx.set(INPUT[0], INPUT[1], liquids={WATER: 0, OZONE: 0, HYDROGEN: 0})
    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], liquids={WATER: 0, OZONE: 0, HYDROGEN: 0})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={WATER: 0, OZONE: 0, HYDROGEN: 0})
    fx.tick(1)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("liquid_bars.cache-empty", core["liquids"], {})
    cleared = core_liquid_bars(fx)
    check("liquid_bars.cleared", cleared["liquidBarLiquids"], [WATER, OZONE, HYDROGEN])
    check("liquid_bars.cleared-count", cleared["liquidBarCount"], len(names))


def test_liquid_bars_stock_only(fx):
    """A liquid only stored in the core gets a bar even with no role (task #16).

    The bare structure has no factory and no filter, so slag has no role at all;
    it can only appear because the fixture put it in the cache.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_bars.stock-only.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={SLAG: 200})
    fx.tick(1)

    bars = core_liquid_bars(fx)
    check("liquid_bars.stock-only-count", bars["liquidBarCount"], 1)
    check("liquid_bars.stock-only", bars["liquidBarLiquids"], [SLAG])
