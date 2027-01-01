"""Liquid routing, storage, filtering and output checks.

Covers input ports, the core cache, fair feeding, batch moves, the output threshold and required output filter. Run with:

    python verification/run.py liquids"""

from verification.lib.checks import check, check_close

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"

CORE = PREFIX + "factory-core"

LIQUID_INPUT = PREFIX + "liquid-input-port"

LIQUID_OUTPUT = PREFIX + "liquid-output-port"

ELECTROLYZER = "electrolyzer"

POWER_SOURCE = "power-source"

LIQUID_SOURCE = "liquid-source"

LIQUID_TANK = "liquid-tank"

WATER = "water"

OZONE = "ozone"

HYDROGEN = "hydrogen"

SLAG = "slag"

BAND = 2

SIZE = 8

ORIGIN = (4, 4)

CORE_ANCHOR = (4, 7)

INPUT = (6, 4)

OUTPUT = (9, 4)

ELECTROLYZER_ANCHOR = (8, 7)

GENERATOR_ANCHOR = (3, 7)

WATER_SOURCE = (6, 3)

TANK_ANCHOR = (9, 2)

CAPACITY_PORT = (10, 20)

CAPACITY_SOURCE = (10, 21)

PUSH_START = 50

PUSH_EXPECTED = 50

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
    fx.place(3, 7, POWER_SOURCE)
    fx.tick(1)
    check("liquid_core_storage.formed", core_state(fx)["formed"], True)

    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], liquids={OZONE: STORAGE_SEED})
    # five units per tick; 120 ticks request 600, more than the 200-unit capacity
    fx.tick(120)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_close("liquid_core_storage.core", liquid(core, OZONE), 200.0)
    electrolyzer = fx.building(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1])
    check_close("liquid_core_storage.factory-kept", liquid(electrolyzer, OZONE), STORAGE_SEED - 200)

def test_liquid_feed_redistribution(fx):
    """An unused share is passed to a factory that still has room (task #26, #48).

    The core holds 10 water and both electrolyzers want it. The first one has room
    for only two units, so its unused share is passed to the second, which ends
    with eight and the core with zero; the first reaches its 50-unit capacity.
    """
    fx.reset(48, 48)
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B), water=False, enabled=False)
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

SUPPLY_ORIGIN = (4, 4)

SUPPLY_SIZE = 12

SUPPLY_CORE_ANCHOR = (4, 7)

SUPPLY_INPUT = (6, 4)

SUPPLY_WATER_SOURCE = (6, 3)

SUPPLY_GENERATOR = (3, 7)

SUPPLY_A = (7, 7)    # occupies 6..8 x 6..8

SUPPLY_B = (11, 7)   # occupies 10..12 x 6..8

SUPPLY_C = (7, 11)   # occupies 6..8 x 10..12

def place_supply_frame(fx):
    """Places only the 12x12 two-tile-thick shell frame."""
    for dx in range(SUPPLY_SIZE):
        for dy in range(SUPPLY_SIZE):
            if dx < BAND or dy < BAND or dx >= SUPPLY_SIZE - BAND or dy >= SUPPLY_SIZE - BAND:
                fx.place(SUPPLY_ORIGIN[0] + dx, SUPPLY_ORIGIN[1] + dy, SHELL)

def place_supply_structure(fx, factories, water=True, power=True, enabled=True):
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
        if not enabled:
            fx.set(anchor[0], anchor[1], fields={"enabled": False})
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
    fx.place(3, 7, POWER_SOURCE)
    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], fields={"enabled": False})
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
    fx.place(3, 7, POWER_SOURCE)
    fx.set(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], fields={"enabled": False})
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
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False, enabled=False)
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
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False, enabled=False)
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
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False, enabled=False)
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
    place_supply_structure(fx, (SUPPLY_A, SUPPLY_B, SUPPLY_C), water=False, enabled=False)
    fx.set(SUPPLY_B[0], SUPPLY_B[1], fields={"team": "crux"})
    fx.set(SUPPLY_C[0], SUPPLY_C[1], liquids={WATER: 50})
    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], liquids={WATER: 10})
    fx.tick(1)
    check_close("liquid_fair.team-same-receives-all", supply_water(fx, SUPPLY_A), 10.0, tolerance=0.05)
    check_close("liquid_fair.team-enemy-receives-none", supply_water(fx, SUPPLY_B), 0.0, tolerance=0.05)
    check_close("liquid_fair.team-core-empty",
                liquid(fx.building(*SUPPLY_CORE_ANCHOR), WATER), 0.0, tolerance=0.05)
