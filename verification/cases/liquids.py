"""Liquid routing and output filtering of an integrated factory (tasks #8, #15, #26, #35).

A formed structure has one cache, the core, and this module observes each leg of
the path from the game side:

* a neighbour pushes liquid into a liquid input port, up to 50 units of each
  liquid;
* #48: the core moves the whole allowed batch in every tick. It pulls all of
  each held liquid that fits into its own cache, hands the factories as much as
  they accept (when the cache cannot cover the whole demand the available
  amount is shared evenly between the factories, with any unused share passed
  on, instead of all going to the first one in tile order; task #15), collects
  everything the factory's ``outputLiquids`` hold up to the core's room, and
  fills every filtered output port's remaining per-liquid capacity;
* a liquid output port only forwards what the core hands over, and only into the
  port whose filter names that liquid (task #26). An unconfigured liquid output
  port accepts and pushes nothing;
* the core cache holds 200 units of each liquid, not 200 units in total.
* task #35 with #48 batching: the core hands a liquid to a filtered output port
  only while its own stock of that liquid is at least half of its 200-per-liquid
  capacity, i.e. 100, re-checked before every port. One delivery is as large as
  the port's remaining per-liquid room, so starting at 100 an empty port
  receives 50 and the core is at 50, below the gate for every later port of
  that tick. A liquid at 99 stays in the core even when a filtered port has
  room. The port's own push of what it already holds does not depend on the
  core's stock.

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

from verification.lib.checks import check, check_close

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

# a port with 50 ozone (its per-kind capacity) pushes its whole stock in one tick
PUSH_TICKS = 10
PUSH_START = 50
PUSH_EXPECTED = 50

# the core cache case seeds one factory past the 200-unit core capacity
STORAGE_SEED = 400


def place_frame(fx, size=SIZE):
    """Places a two-tile-thick shell frame."""
    for dx in range(size):
        for dy in range(size):
            if dx < BAND or dy < BAND or dx >= size - BAND or dy >= size - BAND:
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
    # slag fills its own 50 next to the 50 water instead of sharing one port pool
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
    check("liquid_input.no-panel", fx.building(*CORE_ANCHOR, fields=("liquidRoles",))["fields"]["liquidRoles"], None)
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
    filter must let the port receive its whole 50-unit room in one tick.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_output_via_core.formed", core_state(fx)["formed"], True)

    # a hydrogen filter does not name ozone, so the core keeps the ozone
    fx.config(OUTPUT[0], OUTPUT[1], HYDROGEN, kind="liquid")
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 150})
    fx.tick(30)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_via_core.filter-keeps", liquid(core, OZONE), 150.0)
    check_close("liquid_output_via_core.filter-port-empty", liquid(out, OZONE), 0.0)

    # one batch fills the port's 50-per-kind capacity; the core keeps the rest
    fx.reset(48, 48)
    place_bare(fx)
    fx.config(OUTPUT[0], OUTPUT[1], HYDROGEN, kind="liquid")
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={HYDROGEN: 150})
    fx.tick(1)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_via_core.port-rate", liquid(out, HYDROGEN), 50.0, tolerance=0.05)
    check_close("liquid_output_via_core.core-kept", liquid(core, HYDROGEN), 100.0, tolerance=0.05)


def test_liquid_filter(fx):
    """An ozone filter lets only ozone through; hydrogen waits in the core cache.

    The core is seeded with 150 of each kind, so both are above the 100 gate:
    only the ozone filter lets its liquid into the port, hydrogen stays in the
    core because of the filter, not because of the gate.
    """
    fx.reset(48, 48)
    place_and_scan(fx)
    check("liquid_filter.formed", core_state(fx)["formed"], True)

    # whitelist: only ozone may pass through this port
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    check("liquid_filter.configured", port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"], OZONE)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 150, HYDROGEN: 150})
    fx.tick(180)

    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("liquid_filter", liquid(out, OZONE) > 0 and liquid(out, HYDROGEN) == 0, True)
    check("liquid_filter.hydrogen-kept", liquid(core, HYDROGEN) > 0, True)

    # the port pushes its whole stock to an adjacent acceptor; a blank map
    # isolates the outgoing direction from the electrolyzer still producing. The
    # tank is placed first so its own dump runs before the port's push on the tick
    # the port empties: a liquid tank also dumps into a neighbour, and if it ran
    # after the port it would push half of its contents back into the empty port.
    fx.reset(48, 48)
    fx.place(TANK_ANCHOR[0], TANK_ANCHOR[1], LIQUID_TANK)
    fx.place(OUTPUT[0], OUTPUT[1], LIQUID_OUTPUT)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.set(OUTPUT[0], OUTPUT[1], liquids={OZONE: PUSH_START})
    fx.tick(1)

    pushed = liquid(fx.building(TANK_ANCHOR[0], TANK_ANCHOR[1]), OZONE)
    kept = liquid(port_state(fx, OUTPUT), OZONE)
    check_close("liquid_filter.conserved", pushed + kept, PUSH_START)
    check_close("liquid_filter.push-rate", pushed, PUSH_EXPECTED, tolerance=0.05)
    check_close("liquid_filter.kept", kept, PUSH_START - PUSH_EXPECTED, tolerance=0.05)


def test_liquid_core_storage(fx):
    """The core holds 200 units of each liquid; the rest waits in the factory.

    The structure has no liquid output port, so the electrolyzer's ozone can only
    go into the core cache. The electrolyzer is seeded with 400 units, which is
    more than the core's 200-unit-per-liquid capacity: after enough ticks the core
    must be exactly full and the remaining 200 units must still be in the factory.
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
    # five units per tick; 120 ticks request 600, more than the 200-unit capacity
    fx.tick(120)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_core_storage.core", liquid(core, OZONE), 200.0)
    electrolyzer = fx.building(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1])
    check_close("liquid_core_storage.factory-kept", liquid(electrolyzer, OZONE), STORAGE_SEED - 200)


def test_liquid_collect_dedup(fx):
    """A 3x3 factory's output is collected once per tick, not once per tile (task #26).

    The interior scan lists a multi-tile factory once per tile, so without dedupe
    the electrolyzer's nine tile entries would each visit it. Under #48 the
    first visit moves the whole 20 ozone into the core in one tick, and the
    following tick finds the factory empty: the 20 is conserved and never
    collected per tile.
    """
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], ELECTROLYZER)
    fx.tick(1)
    check("liquid_collect_dedup.formed", core_state(fx)["formed"], True)

    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], liquids={OZONE: 20})
    fx.tick(1)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    electrolyzer = fx.building(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1])
    check_close("liquid_collect_dedup.core", liquid(core, OZONE), 20.0)
    check_close("liquid_collect_dedup.factory-drained", liquid(electrolyzer, OZONE), 0.0)

    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    electrolyzer = fx.building(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1])
    check_close("liquid_collect_dedup.next-tick-core", liquid(core, OZONE), 20.0)
    check_close("liquid_collect_dedup.next-tick-factory", liquid(electrolyzer, OZONE), 0.0)


def test_liquid_feed_redistribution(fx):
    """An unused share is passed to a factory that still has room (task #26, #48).

    The core holds 10 water and both electrolyzers want it. The first one has room
    for only two units, so its unused share is passed to the second, which ends
    with eight and the core with zero; the first reaches its 50-unit capacity.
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
    check_close("liquid_feed_rate.b-redistributed", b, 8.0)
    check_close("liquid_feed_rate.core-empty", core, 0.0)


def test_liquid_output_empty_filter(fx):
    """AC-7: an unconfigured liquid output port takes nothing; a filter fills its 50."""
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_output_empty.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 150, HYDROGEN: 100})
    fx.tick(60)

    check_close("liquid_output_empty.empty-filter-hydrogen", liquid(port_state(fx, OUTPUT), HYDROGEN), 0.0)
    check_close("liquid_output_empty.empty-filter-port", liquid(port_state(fx, OUTPUT), OZONE), 0.0)
    check_close(
        "liquid_output_empty.empty-filter-core",
        liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE),
        150.0,
    )

    # #48: one batch fills the port's 50-per-kind capacity
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.tick(1)
    check_close("liquid_output_empty.batch", liquid(port_state(fx, OUTPUT), OZONE), 50.0)
    fx.tick(5)
    check_close("liquid_output_empty.whitelist", liquid(port_state(fx, OUTPUT), HYDROGEN), 0.0)
    check_close("liquid_output_empty.hydrogen-kept", liquid(fx.building(*CORE_ANCHOR), HYDROGEN), 100.0)
    check_close(
        "liquid_output_empty.filtered-port",
        liquid(port_state(fx, OUTPUT), OZONE),
        50.0,
        tolerance=0.05,
    )
    check_close(
        "liquid_output_empty.filtered-core",
        liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE),
        100.0,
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

    # ozone starts 25 above the 100 gate and fills the 50-unit port in one tick;
    # hydrogen is at the gate but its only ports do not name it
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 125, HYDROGEN: 100})
    fx.tick(1)

    first = port_state(fx, OUTPUT)
    other = port_state(fx, second)
    check_close("liquid_output_multi_two_ports.filtered", liquid(first, OZONE), 50.0, tolerance=0.05)
    check_close("liquid_output_multi_two_ports.unfiltered-empty", liquid(other, OZONE), 0.0)
    check_close("liquid_output_multi_two_ports.second-empty", liquid(other, HYDROGEN), 0.0)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_output_multi_two_ports.hydrogen-kept", liquid(core, HYDROGEN), 100.0)


def test_liquid_filtered_ports_control(fx):
    """Control: two filtered ports fill their own 50 in one tick (task #14, #48)."""
    fx.reset(48, 48)
    place_bare(fx)
    second = INPUT
    fx.place(second[0], second[1], LIQUID_OUTPUT)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.config(second[0], second[1], HYDROGEN, kind="liquid")
    fx.tick(1)

    # 150 of each is 50 above the 100 gate: one batch fills both 50-per-kind
    # ports and leaves each core slot at 100
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 150, HYDROGEN: 150})
    fx.tick(1)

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
        200.0,
        tolerance=0.05,
    )
    check_close(
        "liquid_filtered_ports.conserved",
        liquid(core, OZONE) + liquid(core, HYDROGEN)
        + liquid(ozone_port, OZONE) + liquid(hydrogen_port, HYDROGEN),
        300.0,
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
    """The core holds 200 units of every liquid, not 200 units in total (task #14)."""
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], ELECTROLYZER)
    fx.tick(1)
    check("liquid_core_multi_capacity.formed", core_state(fx)["formed"], True)

    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], liquids={OZONE: 1000, HYDROGEN: 1000})
    # five units per liquid per tick; 120 ticks request 600 of each, more than 200
    fx.tick(120)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_core_multi_capacity.ozone", liquid(core, OZONE), 200.0)
    check_close("liquid_core_multi_capacity.hydrogen", liquid(core, HYDROGEN), 200.0)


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
    """One factory receives its whole 50-unit room in one tick (task #15, #48).

    The single-target guard: the 500 water in the input port fills the core's
    200-unit room in the first tick, the electrolyzer takes its whole 50-unit
    room, and the remaining 300 stays in the port.
    """
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A,), water=False, power=False)
    check("liquid_supply.single-formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_INPUT[0], SUPPLY_INPUT[1], liquids={WATER: 500})
    fx.tick(1)
    check_close("liquid_supply.single-batch", supply_water(fx, SUPPLY_A), 50.0)
    check_close("liquid_supply.single-core", liquid(fx.building(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1]), WATER),
                150.0, tolerance=0.05)
    check_close("liquid_supply.single-port", liquid(fx.building(SUPPLY_INPUT[0], SUPPLY_INPUT[1]), WATER),
                300.0, tolerance=0.05)


def test_liquid_core_third_liquid(fx):
    """A third liquid is still collected into a core that already holds 200 of two others."""
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(MELTER_ANCHOR[0], MELTER_ANCHOR[1], MELTER)
    fx.tick(1)
    check("liquid_core_third_liquid.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 200, HYDROGEN: 200})
    fx.set(MELTER_ANCHOR[0], MELTER_ANCHOR[1], liquids={SLAG: 400})
    fx.tick(120)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_core_third_liquid.slag", liquid(core, SLAG), 200.0)
    check_close("liquid_core_third_liquid.ozone-kept", liquid(core, OZONE), 200.0)
    check_close("liquid_core_third_liquid.hydrogen-kept", liquid(core, HYDROGEN), 200.0)


def test_headless_bars(fx):
    """Match the 16x16 dome scene after its screenshots."""
    fx.reset(48, 48)
    place_frame(fx, 16)
    x, y = ORIGIN
    core_x, core_y = x, y + 2
    # the core sits in the left band and faces east into the interior
    fx.place(core_x, core_y, CORE, rotation=0)
    fx.place(x - 1, core_y, POWER_SOURCE)
    fx.place(x + 7, y + 7, "multi-press")
    fx.place(x + 4, y, LIQUID_OUTPUT)
    fx.config(x + 4, y, OZONE, kind="liquid")
    fx.set(core_x, core_y, liquids={SLAG: 200})
    fx.tick(60)
    fields = ("fxTick", "barRebuilds")
    start = fx.building(core_x, core_y, fields=fields)["fields"]
    fx.tick(600)
    end = fx.building(core_x, core_y, fields=fields)["fields"]
    print("BARS", {key: end[key] - start[key] for key in fields})
    check("headless.ticks", end["fxTick"] - start["fxTick"], 600)
    check("headless.rebuilds", end["barRebuilds"], 0)

    def check_panel(stage, formed=True):
        state = fx.building(core_x, core_y, fields=("formed", "liquidRoles"))["fields"]
        check(f"headless.{stage}.formed", state["formed"], formed)
        check(f"headless.{stage}.no-panel", state["liquidRoles"], None)

    check_panel("stable")
    fx.config(x + 4, y, "oil", kind="liquid")
    fx.tick(1)
    check_panel("filter")
    fx.place(x + 3, y + 3, ELECTROLYZER)
    fx.tick(1)
    check_panel("added")
    fx.remove(x + 3, y + 3)
    fx.remove(x + 7, y + 7)
    fx.set(core_x, core_y, liquids={SLAG: 0})
    fx.tick(1)
    check_panel("removed")
    fx.set(core_x, core_y, liquids={SLAG: 200})
    fx.tick(1)
    check_panel("stock")
    fx.set(core_x, core_y, liquids={SLAG: 0})
    fx.tick(1)
    check_panel("empty")
    fx.remove(x + 15, y + 15)
    fx.tick(1)
    check_panel("broken", False)
    fx.place(x + 15, y + 15, SHELL)
    fx.tick(1)
    check_panel("restored")


# task #35: the core only hands a liquid to a filtered output port once the core
# itself holds half of its 200-per-liquid capacity. These cases observe the
# 99/100 boundary, the internal consumer first, a port that already has stock,
# and a 200-unit core with a port that fills, blocks and is drained again.
LIQUID_GATE = 100

# 10x10 structure: the 6x6 interior holds an electrolyzer (producer of ozone)
# and a chemical combustion chamber (consumer of ozone), an ozone-filtered
# liquid output port sits on the top band and a liquid tank touches it.
LIQUID_INTERNAL_ORIGIN = (4, 4)
LIQUID_INTERNAL_SIZE = 10
LIQUID_INTERNAL_CORE = (4, 7)
LIQUID_INTERNAL_PRODUCER = (7, 7)   # electrolyzer 3x3 centre, occupies 6..8 x 6..8
LIQUID_INTERNAL_CONSUMER = (10, 10) # chamber 3x3 centre, occupies 9..11 x 9..11
LIQUID_INTERNAL_OUTPUT = (9, 4)
LIQUID_INTERNAL_TANK = (9, 2)


def place_liquid_internal_structure(fx):
    """Places the liquid producer, consumer, ozone-filtered port and tank."""
    for dx in range(LIQUID_INTERNAL_SIZE):
        for dy in range(LIQUID_INTERNAL_SIZE):
            if dx < 2 or dy < 2 or dx >= LIQUID_INTERNAL_SIZE - 2 or dy >= LIQUID_INTERNAL_SIZE - 2:
                fx.place(LIQUID_INTERNAL_ORIGIN[0] + dx, LIQUID_INTERNAL_ORIGIN[1] + dy, SHELL)
    fx.place(LIQUID_INTERNAL_CORE[0], LIQUID_INTERNAL_CORE[1], CORE)
    fx.place(LIQUID_INTERNAL_PRODUCER[0], LIQUID_INTERNAL_PRODUCER[1], ELECTROLYZER)
    fx.place(LIQUID_INTERNAL_CONSUMER[0], LIQUID_INTERNAL_CONSUMER[1], CHAMBER)
    fx.place(LIQUID_INTERNAL_OUTPUT[0], LIQUID_INTERNAL_OUTPUT[1], LIQUID_OUTPUT)
    fx.config(LIQUID_INTERNAL_OUTPUT[0], LIQUID_INTERNAL_OUTPUT[1], OZONE, kind="liquid")
    fx.place(LIQUID_INTERNAL_TANK[0], LIQUID_INTERNAL_TANK[1], LIQUID_TANK)
    fx.tick(1)


def liquid_internal_inventories(fx, label):
    """Prints and returns the core, producer, consumer, port and tank ozone."""
    core = fx.building(LIQUID_INTERNAL_CORE[0], LIQUID_INTERNAL_CORE[1])["liquids"]
    producer = fx.building(LIQUID_INTERNAL_PRODUCER[0], LIQUID_INTERNAL_PRODUCER[1])["liquids"]
    consumer = fx.building(LIQUID_INTERNAL_CONSUMER[0], LIQUID_INTERNAL_CONSUMER[1])["liquids"]
    port = liquid(port_state(fx, LIQUID_INTERNAL_OUTPUT), OZONE)
    tank = liquid(fx.building(LIQUID_INTERNAL_TANK[0], LIQUID_INTERNAL_TANK[1]), OZONE)
    print(
        f"OBS {label} core={core} producer={producer} factory={consumer} "
        f"port_ozone={port} receiver_ozone={tank}"
    )
    return core, producer, consumer, port, tank


def liquid_value(inventories, name):
    """Returns one liquid amount from an already-read ``liquids`` snapshot."""
    return inventories.get(name, 0.0)


def test_liquid_output_threshold(fx):
    """Liquids: 99 stay in the core; from 100 an empty port takes its whole 50-unit batch.

    The gate is half of the 200-unit per-liquid core capacity. The stock is
    checked live before every port: 99 sends nothing through an ozone-filtered
    port, 100 fills one empty port (50) and leaves 50, below the gate for any
    later port of the tick. With 150 the first batch leaves 100, still at the
    gate, so a second port may take its 50 too and the core ends at 50.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_threshold.formed", core_state(fx)["formed"], True)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 99})
    fx.tick(1)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_threshold.below-99-port-empty", liquid(out, OZONE), 0.0)
    check_close("liquid_threshold.below-99-core-kept", liquid(core, OZONE), 99.0)
    fx.tick(5)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_threshold.below-99-still-port-empty", liquid(out, OZONE), 0.0)
    check_close("liquid_threshold.below-99-still-core-kept", liquid(core, OZONE), 99.0)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 100})
    fx.tick(1)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_threshold.at-100-port-50", liquid(out, OZONE), 50.0, tolerance=0.05)
    check_close("liquid_threshold.at-100-core-50", liquid(core, OZONE), 50.0, tolerance=0.05)
    fx.tick(3)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_threshold.after-move-stops-port", liquid(out, OZONE), 50.0, tolerance=0.05)
    check_close("liquid_threshold.after-move-stops-core", liquid(core, OZONE), 50.0, tolerance=0.05)

    # two filtered ports, different liquids: 99 ozone does not open its port,
    # while hydrogen at 100 opens only the hydrogen-filtered port
    fx.reset(48, 48)
    place_bare(fx)
    second = INPUT
    fx.place(second[0], second[1], LIQUID_OUTPUT)
    fx.config(second[0], second[1], OZONE, kind="liquid")
    fx.config(OUTPUT[0], OUTPUT[1], HYDROGEN, kind="liquid")
    fx.tick(1)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 99, HYDROGEN: 100})
    fx.tick(1)
    ozone_port = port_state(fx, second)
    hydrogen_port = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_threshold.kind-ozone-stays", liquid(core, OZONE), 99.0, tolerance=0.05)
    check_close("liquid_threshold.kind-ozone-port-empty", liquid(ozone_port, OZONE), 0.0, tolerance=0.05)
    check_close("liquid_threshold.kind-hydrogen-moves", liquid(core, HYDROGEN), 50.0, tolerance=0.05)
    check_close("liquid_threshold.kind-hydrogen-port-50", liquid(hydrogen_port, HYDROGEN), 50.0, tolerance=0.05)

    # two ports both filtered to ozone contend: at 100 only the first gets its 50
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(second[0], second[1], LIQUID_OUTPUT)
    fx.config(second[0], second[1], OZONE, kind="liquid")
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.tick(1)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 100})
    fx.tick(1)
    first_port = port_state(fx, second)
    second_port = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_threshold.contention-first-port-50", liquid(first_port, OZONE), 50.0, tolerance=0.05)
    check_close("liquid_threshold.contention-second-port-idle", liquid(second_port, OZONE), 0.0, tolerance=0.05)
    check_close("liquid_threshold.contention-core-50", liquid(core, OZONE), 50.0, tolerance=0.05)

    # at 150 the first batch leaves 100, still at the gate, so the second port
    # may also take its 50; the core is then at 50 and a third port would wait
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(second[0], second[1], LIQUID_OUTPUT)
    fx.config(second[0], second[1], OZONE, kind="liquid")
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.tick(1)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 150})
    fx.tick(1)
    first_port = port_state(fx, second)
    second_port = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_threshold.above-150-first-port-50", liquid(first_port, OZONE), 50.0, tolerance=0.05)
    check_close("liquid_threshold.above-150-second-port-50", liquid(second_port, OZONE), 50.0, tolerance=0.05)
    check_close("liquid_threshold.above-150-core-50", liquid(core, OZONE), 50.0, tolerance=0.05)


def test_liquid_output_internal_first(fx):
    """Liquids: an interior consumer takes its whole room before the output port.

    The chemical combustion chamber consumes ozone and the electrolyzer produces
    ozone. With the core at exactly 100 the chamber's feed takes all 100 (its
    full per-liquid room), leaving nothing for the ozone-filtered port. With
    the core at 200 and five ozone already in the producer, the feed takes the
    chamber's 100 first (200 -> 100), the collect step adds the five (105), and
    then the route step hands the port's 50-unit room to the port (105 -> 55).
    The port pushes to the tank in the same tick; the tank (created after the
    port) sends half back, so 25 ends up in each.
    """
    fx.reset(48, 48)
    place_liquid_internal_structure(fx)
    check("liquid_internal.no-surplus-formed", core_state(fx)["formed"], True)

    fx.set(LIQUID_INTERNAL_CORE[0], LIQUID_INTERNAL_CORE[1], liquids={OZONE: 100})
    fx.tick(1)
    core, producer, consumer, port, tank = liquid_internal_inventories(fx, "liquid_internal.no-surplus.tick1")
    check_close("liquid_internal.no-surplus-factory-first", liquid_value(consumer, OZONE), 100.0, tolerance=0.05)
    check_close("liquid_internal.no-surplus-core-after-feed", liquid_value(core, OZONE), 0.0, tolerance=0.05)
    check_close("liquid_internal.no-surplus-producer", liquid_value(producer, OZONE), 0.0, tolerance=0.05)
    check_close("liquid_internal.no-surplus-port", port, 0.0, tolerance=0.05)
    check_close("liquid_internal.no-surplus-receiver", tank, 0.0, tolerance=0.05)

    fx.tick(1)
    core, producer, consumer, port, tank = liquid_internal_inventories(fx, "liquid_internal.no-surplus.tick2")
    check_close("liquid_internal.no-surplus-factory-keeps-taking", liquid_value(consumer, OZONE), 100.0, tolerance=0.05)
    check_close("liquid_internal.no-surplus-core-keeps-feeding", liquid_value(core, OZONE), 0.0, tolerance=0.05)
    check_close("liquid_internal.no-surplus-port-stays-empty", port, 0.0, tolerance=0.05)
    check_close("liquid_internal.no-surplus-receiver-stays-empty", tank, 0.0, tolerance=0.05)

    fx.reset(48, 48)
    place_liquid_internal_structure(fx)
    check("liquid_internal.surplus-formed", core_state(fx)["formed"], True)
    fx.set(LIQUID_INTERNAL_CORE[0], LIQUID_INTERNAL_CORE[1], liquids={OZONE: 200})
    # one tick's worth of liquid already in the producer; the craft itself is
    # not what this case observes, the collect step is
    fx.set(LIQUID_INTERNAL_PRODUCER[0], LIQUID_INTERNAL_PRODUCER[1], liquids={OZONE: 5})
    fx.tick(1)
    core, producer, consumer, port, tank = liquid_internal_inventories(fx, "liquid_internal.surplus.tick1")
    check_close("liquid_internal.surplus-factory-first", liquid_value(consumer, OZONE), 100.0, tolerance=0.05)
    check_close("liquid_internal.surplus-core-after-feed-and-collect", liquid_value(core, OZONE), 55.0, tolerance=0.05)
    check_close("liquid_internal.surplus-producer-drained", liquid_value(producer, OZONE), 0.0, tolerance=0.05)
    # the port pushes its 50 to the tank in the same tick and the tank hands
    # half back, so the batch is split evenly between the two
    check_close("liquid_internal.surplus-port", port, 25.0, tolerance=0.05)
    check_close("liquid_internal.surplus-receiver", tank, 25.0, tolerance=0.05)
    check_close(
        "liquid_internal.surplus-conserved",
        liquid_value(core, OZONE) + liquid_value(producer, OZONE) + liquid_value(consumer, OZONE) + port + tank,
        205.0,
        tolerance=0.05,
    )

    fx.tick(1)
    core, producer, consumer, port, tank = liquid_internal_inventories(fx, "liquid_internal.surplus.tick2")
    check_close("liquid_internal.surplus-factory-keeps-taking", liquid_value(consumer, OZONE), 100.0, tolerance=0.05)
    check_close("liquid_internal.surplus-core-keeps-feeding", liquid_value(core, OZONE), 55.0, tolerance=0.05)
    check_close("liquid_internal.surplus-port-steady", port, 25.0, tolerance=0.05)
    check_close("liquid_internal.surplus-receiver-steady", tank, 25.0, tolerance=0.05)
    check_close(
        "liquid_internal.surplus-conserved-later",
        liquid_value(core, OZONE) + liquid_value(producer, OZONE) + liquid_value(consumer, OZONE) + port + tank,
        205.0,
        tolerance=0.05,
    )


def test_liquid_output_port_stock_below_threshold(fx):
    """Liquids: a port's cached liquid keeps pushing while the core is below 100.

    The port starts with 50 ozone against a tank and the core with 99. Every
    tick the port pushes its stock on to the tank, and the tank (created after
    the port) sends half back, so 25 sits in each with no help from the core.
    Raising the core to 100 lets the port's remaining 25-unit room in: the core
    is at 75 and the port holds 50; the port pushes that to the tank and the
    tank hands half back, leaving 37.5 in each. The next tick keeps 37.5/37.5
    while the core stays at 75 below the gate.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_port_stock.formed", core_state(fx)["formed"], True)
    # the tank is created after the port, so its own dump runs after the port's
    # push in the same tick and hands half the batch back
    fx.place(TANK_ANCHOR[0], TANK_ANCHOR[1], LIQUID_TANK)
    fx.tick(1)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.set(OUTPUT[0], OUTPUT[1], liquids={OZONE: PUSH_START})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 99})
    fx.tick(PUSH_TICKS)

    pushed = liquid(fx.building(TANK_ANCHOR[0], TANK_ANCHOR[1]), OZONE)
    port = liquid(port_state(fx, OUTPUT), OZONE)
    core = liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE)
    print(f"OBS liquid_port_stock.after10 tank={pushed} port={port} core={core}")
    check_close("liquid_port_stock.pushed-while-core-below", pushed, 25.0, tolerance=0.05)
    check_close("liquid_port_stock.port-kept-while-core-below", port, 25.0, tolerance=0.05)
    check_close("liquid_port_stock.conserved-while-core-below", pushed + port, 50.0, tolerance=0.05)
    check_close("liquid_port_stock.core-not-sent", core, 99.0, tolerance=0.05)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 100})
    fx.tick(1)
    core = liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE)
    port = liquid(port_state(fx, OUTPUT), OZONE)
    pushed = liquid(fx.building(TANK_ANCHOR[0], TANK_ANCHOR[1]), OZONE)
    print(f"OBS liquid_port_stock.after-gate-tick1 tank={pushed} port={port} core={core}")
    check_close("liquid_port_stock.core-resumes-at-gate", core, 75.0, tolerance=0.05)
    check_close("liquid_port_stock.port-kept-after-gate", port, 37.5, tolerance=0.05)
    check_close("liquid_port_stock.receiver-after-gate", pushed, 37.5, tolerance=0.05)
    check_close("liquid_port_stock.conserved-after-gate", core + port + pushed, 150.0, tolerance=0.05)

    fx.tick(1)
    core = liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE)
    port = liquid(port_state(fx, OUTPUT), OZONE)
    pushed = liquid(fx.building(TANK_ANCHOR[0], TANK_ANCHOR[1]), OZONE)
    print(f"OBS liquid_port_stock.after-gate-tick2 tank={pushed} port={port} core={core}")
    check_close("liquid_port_stock.receiver-gets-after-gate", pushed, 37.5, tolerance=0.05)
    check_close("liquid_port_stock.port-sends-on-while-core-below", port, 37.5, tolerance=0.05)
    check_close("liquid_port_stock.core-below-gate-again", core, 75.0, tolerance=0.05)


def test_liquid_output_core_full_and_blocked_recovery(fx):
    """Liquids: a 200-unit core, a full port and recovery by draining the port.

    The core starts full at 200 and fills the 50-unit port in one tick, leaving
    150. The full port blocks further moves. Each external drain lets the core
    refill the emptied port with one 50-unit batch while it is still at the 100
    gate: 150 -> 100 -> 50. The fourth drain therefore finds the core at 50
    below the gate and the port stays empty; further ticks change nothing.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("liquid_core_full.formed", core_state(fx)["formed"], True)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 200})
    fx.tick(1)
    core = liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE)
    port = liquid(port_state(fx, OUTPUT), OZONE)
    check_close("liquid_core_full.max-port-full", port, 50.0, tolerance=0.05)
    check_close("liquid_core_full.max-core-kept", core, 150.0, tolerance=0.05)
    check_close("liquid_core_full.max-conserved", core + port, 200.0, tolerance=0.05)

    fx.tick(5)
    core = liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE)
    port = liquid(port_state(fx, OUTPUT), OZONE)
    check_close("liquid_core_full.blocked-port-stays-full", port, 50.0, tolerance=0.05)
    check_close("liquid_core_full.blocked-core-stays", core, 150.0, tolerance=0.05)

    for expected_core, expected_port in ((100.0, 50.0), (50.0, 50.0), (50.0, 0.0), (50.0, 0.0)):
        fx.set(OUTPUT[0], OUTPUT[1], liquids={OZONE: 0})
        fx.tick(1)
        core = liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE)
        port = liquid(port_state(fx, OUTPUT), OZONE)
        label = int(expected_core)
        check_close(f"liquid_core_full.drain-core-{label}", core, expected_core, tolerance=0.05)
        check_close(f"liquid_core_full.drain-port-{label}", port, expected_port, tolerance=0.05)

    fx.set(OUTPUT[0], OUTPUT[1], liquids={OZONE: 0})
    fx.tick(10)
    core = liquid(fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1]), OZONE)
    port = liquid(port_state(fx, OUTPUT), OZONE)
    check_close("liquid_core_full.gate-stop-core", core, 50.0, tolerance=0.05)
    check_close("liquid_core_full.gate-stop-port", port, 0.0, tolerance=0.05)
    check_close("liquid_core_full.gate-stop-conserved", core + port, 50.0, tolerance=0.05)


# ---------------------------------------------------------------------------
# #48: no fixed per-tick throughput. Every liquid leg moves the whole amount
# allowed by the live source stock, target room, filter and team in one tick.
# ---------------------------------------------------------------------------


def test_liquid_batch_each_path(fx):
    """#48: every liquid leg moves more than the old five-unit cap in a single tick."""
    # input port -> core: the whole 50-unit port moves in one tick
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(INPUT[0], INPUT[1], LIQUID_INPUT)
    fx.tick(1)
    check("liquid_batch.input-formed", core_state(fx)["formed"], True)
    fx.set(INPUT[0], INPUT[1], liquids={WATER: 50})
    fx.tick(1)
    check_close("liquid_batch.input-core-50", liquid(fx.building(*CORE_ANCHOR), WATER), 50.0, tolerance=0.05)
    check_close("liquid_batch.input-port-empty", liquid(port_state(fx, INPUT), WATER), 0.0, tolerance=0.05)

    # core -> interior factory: the electrolyzer's whole 50-unit room in one tick
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], ELECTROLYZER)
    fx.tick(1)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={WATER: 200})
    fx.tick(1)
    check_close("liquid_batch.feed-factory-50", liquid(fx.building(*ELECTROLYZER_ANCHOR), WATER), 50.0, tolerance=0.05)
    check_close("liquid_batch.feed-core-150", liquid(fx.building(*CORE_ANCHOR), WATER), 150.0, tolerance=0.05)

    # interior factory -> core: everything the factory holds up to the core's room
    fx.reset(48, 48)
    place_frame(fx)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], ELECTROLYZER)
    fx.tick(1)
    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], liquids={OZONE: 100})
    fx.tick(1)
    check_close("liquid_batch.collect-core-100", liquid(fx.building(*CORE_ANCHOR), OZONE), 100.0, tolerance=0.05)
    check_close("liquid_batch.collect-factory-empty", liquid(fx.building(*ELECTROLYZER_ANCHOR), OZONE), 0.0, tolerance=0.05)

    # core -> output port: from the 100 gate an empty filtered port takes its 50-unit room
    fx.reset(48, 48)
    place_bare(fx)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={OZONE: 150})
    fx.tick(1)
    check_close("liquid_batch.route-port-50", liquid(port_state(fx, OUTPUT), OZONE), 50.0, tolerance=0.05)
    check_close("liquid_batch.route-core-100", liquid(fx.building(*CORE_ANCHOR), OZONE), 100.0, tolerance=0.05)

    # output port -> neighbour: the whole 50-unit cached stock leaves in one tick
    fx.reset(48, 48)
    fx.place(TANK_ANCHOR[0], TANK_ANCHOR[1], LIQUID_TANK)
    fx.place(OUTPUT[0], OUTPUT[1], LIQUID_OUTPUT)
    fx.config(OUTPUT[0], OUTPUT[1], OZONE, kind="liquid")
    fx.set(OUTPUT[0], OUTPUT[1], liquids={OZONE: 50})
    fx.tick(1)
    check_close("liquid_batch.push-tank-50", liquid(fx.building(*TANK_ANCHOR), OZONE), 50.0, tolerance=0.05)
    check_close("liquid_batch.push-port-empty", liquid(port_state(fx, OUTPUT), OZONE), 0.0, tolerance=0.05)


def test_liquid_feed_fair_batch(fx):
    """#48: liquid feeding shares a short stock evenly, fills all rooms when it is enough, and redistributes."""
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False, power=False)
    check("liquid_fair.formed", core_state(fx)["formed"], True)

    # 100 across three factories: 33.333 each, no first-factory monopoly
    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], liquids={WATER: 100})
    fx.tick(1)
    a, b, c = supply_water(fx, SUPPLY_A), supply_water(fx, SUPPLY_B), supply_water(fx, SUPPLY_C)
    print(f"OBS liquid_fair.short a={a} b={b} c={c}")
    check_close("liquid_fair.short-a", a, 100.0 / 3.0, tolerance=0.05)
    check_close("liquid_fair.short-b", b, 100.0 / 3.0, tolerance=0.05)
    check_close("liquid_fair.short-c", c, 100.0 / 3.0, tolerance=0.05)
    check_close("liquid_fair.short-core-empty",
                liquid(fx.building(*SUPPLY_CORE_ANCHOR), WATER), 0.0, tolerance=0.05)
    check_close("liquid_fair.short-conserved", a + b + c, 100.0, tolerance=0.05)

    # 200 fills all three 50-unit rooms in the same tick and keeps the remaining 50 in the core
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False, power=False)
    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], liquids={WATER: 200})
    fx.tick(1)
    a, b, c = supply_water(fx, SUPPLY_A), supply_water(fx, SUPPLY_B), supply_water(fx, SUPPLY_C)
    check_close("liquid_fair.enough-a", a, 50.0, tolerance=0.05)
    check_close("liquid_fair.enough-b", b, 50.0, tolerance=0.05)
    check_close("liquid_fair.enough-c", c, 50.0, tolerance=0.05)
    check_close("liquid_fair.enough-core-50",
                liquid(fx.building(*SUPPLY_CORE_ANCHOR), WATER), 50.0, tolerance=0.05)

    # first factory has only 2 room and the third is full: 10 units split as 2 / 8 / 0
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False, power=False)
    fx.set(SUPPLY_A[0], SUPPLY_A[1], liquids={WATER: 48})
    fx.set(SUPPLY_C[0], SUPPLY_C[1], liquids={WATER: 50})
    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], liquids={WATER: 10})
    fx.tick(1)
    a, b, c = supply_water(fx, SUPPLY_A), supply_water(fx, SUPPLY_B), supply_water(fx, SUPPLY_C)
    check_close("liquid_fair.redistribute-limited", a, 50.0, tolerance=0.05)
    check_close("liquid_fair.redistribute-unused-share", b, 8.0, tolerance=0.05)
    check_close("liquid_fair.redistribute-full-target", c, 50.0, tolerance=0.05)
    check_close("liquid_fair.redistribute-core-empty",
                liquid(fx.building(*SUPPLY_CORE_ANCHOR), WATER), 0.0, tolerance=0.05)

    # an enemy factory is not a target; its would-be share goes to the same-team one
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False, power=False)
    fx.set(SUPPLY_B[0], SUPPLY_B[1], fields={"team": "crux"})
    fx.set(SUPPLY_C[0], SUPPLY_C[1], liquids={WATER: 50})
    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], liquids={WATER: 10})
    fx.tick(1)
    check_close("liquid_fair.team-same-receives-all", supply_water(fx, SUPPLY_A), 10.0, tolerance=0.05)
    check_close("liquid_fair.team-enemy-receives-none", supply_water(fx, SUPPLY_B), 0.0, tolerance=0.05)
    check_close("liquid_fair.team-core-empty",
                liquid(fx.building(*SUPPLY_CORE_ANCHOR), WATER), 0.0, tolerance=0.05)


def test_liquid_shared_boundary_isolation(fx):
    """Two stacked factories sharing a band keep their own liquid inputs and core stock."""
    fx.reset(48, 48)
    for origin_y in (4, 10):
        for dx in range(SIZE):
            for dy in range(SIZE):
                if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                    fx.place(ORIGIN[0] + dx, origin_y + dy, SHELL)
    top = (4, 7)
    bottom = (4, 13)
    top_port = (8, 4)
    bottom_port = (8, 16)
    fx.place(top[0], top[1], CORE, rotation=0)
    fx.place(bottom[0], bottom[1], CORE, rotation=0)
    fx.place(top_port[0], top_port[1], LIQUID_INPUT)
    fx.place(bottom_port[0], bottom_port[1], LIQUID_INPUT)
    fx.tick(1)
    for label, anchor, rect in (("top", top, (4, 4, 8, 8)), ("bottom", bottom, (4, 10, 8, 8))):
        state = fx.building(anchor[0], anchor[1],
                            fields=("formed", "failReason", "boundsX", "boundsY",
                                    "boundsWidth", "boundsHeight"))["fields"]
        check(f"liquid_shared_boundary.{label}-formed", state["formed"], True)
        check(f"liquid_shared_boundary.{label}-reason", state["failReason"], "NONE")
        check(f"liquid_shared_boundary.{label}-bounds",
              (state["boundsX"], state["boundsY"], state["boundsWidth"], state["boundsHeight"]),
              rect)

    fx.set(top_port[0], top_port[1], liquids={WATER: 10})
    fx.set(bottom_port[0], bottom_port[1], liquids={OZONE: 10})
    fx.tick(1)
    check_close("liquid_shared_boundary.top-keeps-water",
                liquid(fx.building(top[0], top[1]), WATER), 10.0, tolerance=0.05)
    check_close("liquid_shared_boundary.top-has-no-ozone",
                liquid(fx.building(top[0], top[1]), OZONE), 0.0, tolerance=0.05)
    check_close("liquid_shared_boundary.bottom-keeps-ozone",
                liquid(fx.building(bottom[0], bottom[1]), OZONE), 10.0, tolerance=0.05)
    check_close("liquid_shared_boundary.bottom-has-no-water",
                liquid(fx.building(bottom[0], bottom[1]), WATER), 0.0, tolerance=0.05)
