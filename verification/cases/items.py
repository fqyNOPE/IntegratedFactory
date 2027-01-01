"""Item routing, storage, filtering and separator collection checks.

Covers input ports, the core cache, fair feeding of factories, output threshold and filter, batching and produced-item collection. Run with:

    python verification/run.py items"""

from verification.lib.checks import check, check_true

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"

CORE = PREFIX + "factory-core"

ITEM_INPUT = PREFIX + "item-input-port"

ITEM_OUTPUT = PREFIX + "item-output-port"

SURGE_SMELTER = "surge-smelter"

POWER_SOURCE = "power-source"

ROUTER = "router"

CONTAINER = "container"

BAND = 2

SIZE = 8

ORIGIN = (4, 4)

CORE_ANCHOR = (4, 7)

INPUT_A = (6, 4)

INPUT_B = (7, 4)

OUTPUT = (9, 4)

SMELTER_ANCHOR = (8, 8)

GENERATOR_ANCHOR = (3, 7)

CAPACITY_PORT = (10, 20)

CAPACITY_ROUTER = (10, 21)

CAPACITY_ROUTER_2 = (11, 20)

ROUTER_ITEMS = {"copper": 125}

ROUTER_LEAD = {"lead": 105}

CONTAINER_ANCHOR = (9, 2)

STORAGE_ORIGIN = (4, 4)

STORAGE_SIZE = 10

STORAGE_CORE_ANCHOR = (4, 7)

STORAGE_SMELTER_ANCHOR = (7, 7)

STORAGE_PRESS_ANCHOR = (10, 7)

GRAPHITE_PRESS = "graphite-press"

STORAGE_SEED = 101

STORAGE_TICKS = 220

def place_structure(fx, output=True):
    """Builds the formed structure with its ports, smelter and power source.

    ``output=False`` leaves the output port out, so the tile stays shell and the
    frame is still closed. The core keeps items no factory wants in that variant,
    because no unfiltered item output port can take them away.
    """
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_INPUT)
    fx.place(INPUT_B[0], INPUT_B[1], ITEM_INPUT)
    if output:
        fx.place(OUTPUT[0], OUTPUT[1], ITEM_OUTPUT)
    fx.place(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], SURGE_SMELTER)
    fx.place(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1], POWER_SOURCE)

def place_and_scan(fx, output=True):
    """Places the structure and ticks once, so the core has scanned it."""
    place_structure(fx, output=output)
    fx.tick(1)

def place_bare(fx):
    """Places the 8x8 frame, the core and the output port, with no factory inside.

    The routing case needs nothing between the core and the port: the core is
    the only place an item can wait, so seeding the core observes the
    core-to-port direction on its own.
    """
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(OUTPUT[0], OUTPUT[1], ITEM_OUTPUT)
    fx.tick(1)

def seed_ingredients(fx):
    """Puts exactly one craft of ingredients into the two input ports."""
    # copper 3 + lead 4 in A, titanium 2 + silicon 3 in B = the 12 items of one craft
    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 3, "lead": 4})
    fx.set(INPUT_B[0], INPUT_B[1], items={"titanium": 2, "silicon": 3})

def core_state(fx):
    """Returns the core's structure-state fields."""
    return fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1], fields=("formed",))["fields"]

def port_state(fx, anchor, fields=()):
    """Returns the building snapshot of a port."""
    return fx.building(anchor[0], anchor[1], fields=fields)

def test_item_input(fx):
    """A port holds 20 of each item; the core takes everything, factories only what they need."""
    fx.reset(48, 48)
    fx.place(CAPACITY_PORT[0], CAPACITY_PORT[1], ITEM_INPUT)
    fx.place(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1], ROUTER)
    fx.place(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1], ROUTER)
    # the routers are seeded above their own capacity because they are only the
    # fixture's way of making real blocks push; the port is the building under test
    fx.set(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1], items=ROUTER_ITEMS)
    fx.set(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1], items=ROUTER_LEAD)
    # 20 pushes at one item every 8 ticks is 160 ticks; 1100 leaves slack
    fx.tick(1100)

    port = port_state(fx, CAPACITY_PORT)
    check("item_input.capacity-item", port["items"].get("copper", 0), 20)
    check("item_input.capacity-second-item", port["items"].get("lead", 0), 20)
    check("item_input.capacity-total", port["itemsTotal"], 40)
    router = fx.building(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1])
    check("item_input.neighbour-kept", router["items"].get("copper", 0), 105)
    router_2 = fx.building(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1])
    check("item_input.neighbour-kept-second", router_2["items"].get("lead", 0), 85)

    fx.reset(48, 48)
    # no item output port: an unfiltered one would drain the unwanted coal from
    # the core again, and this case is about the input side reaching the core
    place_and_scan(fx, output=False)
    check("item_input.formed", core_state(fx)["formed"], True)

    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 5})
    # coal is not consumed by any factory of the structure
    fx.set(INPUT_B[0], INPUT_B[1], items={"coal": 5})
    fx.tick(30)

    smelter = fx.building(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1])
    check("item_input", smelter["items"].get("copper", 0), 5)
    check("item_input.port-drained", port_state(fx, INPUT_A)["itemsTotal"], 0)
    check("item_input.unwanted-port-drained", port_state(fx, INPUT_B)["itemsTotal"], 0)
    # nobody wants coal but the input still reaches the core instead of staying in
    # the port, which is what "input enters the core first" means
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_input.coal-in-core", core["items"].get("coal", 0), 5)
    check("item_input.no-coal-in-smelter", smelter["items"].get("coal", 0), 0)

def test_item_output_via_core(fx):
    """The core hands items to the ports, and its filter decides what may leave.

    The structure has no interior factory, so the core cache is the only source.
    An empty item filter accepts every item, so 70 copper in the core fill the
    port's 20-per-kind capacity in one tick: 20 in the port and 50 (the
    half-capacity threshold) left in the core (AC-8). A filter that does not name
    an item keeps that item in the core, and a matching filter lets the port
    receive its whole remaining room in one tick.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("item_output_via_core.formed", core_state(fx)["formed"], True)

    # an empty item filter still forwards everything the core hands over; 70 is
    # 20 above the 50 threshold, so exactly 20 items reach the full port in one tick
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 70})
    fx.tick(1)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_via_core.empty-filter-port", out["items"].get("copper", 0), 20)
    check("item_output_via_core.empty-filter-core", core["items"].get("copper", 0), 50)
    check("item_output_via_core.empty-filter-conserved",
          out["items"].get("copper", 0) + core["items"].get("copper", 0), 70)

    # a silicon filter does not name the alloy, so the core keeps it instead of
    # the port: the port is a channel, not a collector
    fx.config(OUTPUT[0], OUTPUT[1], "silicon")
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 50})
    fx.tick(30)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_via_core.filter-keeps", core["items"].get("surge-alloy", 0), 50)
    check("item_output_via_core.filter-port-empty", out["items"].get("surge-alloy", 0), 0)

    # the matching filter lets the core hand over the port's whole room in one
    # tick until the port is full: 70 in the core still leaves 50 after 20 arrive
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 70})
    fx.config(OUTPUT[0], OUTPUT[1], "surge-alloy")
    fx.tick(1)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_via_core.port-rate", out["items"].get("surge-alloy", 0), 20)
    check("item_output_via_core.core-kept", core["items"].get("surge-alloy", 0), 50)
    check("item_output_via_core.conserved",
          out["items"].get("surge-alloy", 0) + core["items"].get("surge-alloy", 0), 70)

def test_item_filter(fx):
    """A silicon filter keeps the alloy in the core; a matching filter then takes it first."""
    fx.reset(48, 48)
    place_and_scan(fx)
    check("item_filter.formed", core_state(fx)["formed"], True)

    # whitelist: only silicon may pass through this port
    fx.config(OUTPUT[0], OUTPUT[1], "silicon")
    check("item_filter.configured", port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"], "silicon")

    seed_ingredients(fx)
    fx.tick(180)

    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_filter.port-empty", out["itemsTotal"], 0)
    # the freshly produced alloy is below the threshold; the silicon filter also blocks it
    check("item_filter", core["items"].get("surge-alloy", 0), 1)

    # raise the stock to the 50 threshold: the silicon filter still keeps it in the
    # core, so the gate is not what is being observed here
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 50})
    fx.tick(60)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_filter.stays", core["items"].get("surge-alloy", 0), 50)
    check("item_filter.stays-port-empty", out["items"].get("surge-alloy", 0), 0)

    # with a matching and an unfiltered port side by side, the matching one wins
    fx.reset(48, 48)
    place_and_scan(fx)
    fx.config(OUTPUT[0], OUTPUT[1], "surge-alloy")
    unfiltered = (6, 10)
    fx.place(unfiltered[0], unfiltered[1], ITEM_OUTPUT)
    fx.tick(1)
    seed_ingredients(fx)
    fx.tick(180)

    # only one alloy exists and it is below the threshold: neither port may take it
    check("item_filter.matching-port-below-threshold", port_state(fx, OUTPUT)["items"].get("surge-alloy", 0), 0)
    check("item_filter.unfiltered-below-threshold", port_state(fx, unfiltered)["itemsTotal"], 0)

    # at 50 the matching filter wins the whole batch; the core is then at 30
    # and the unfiltered port behind it gets nothing, even though it is empty
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 50})
    fx.tick(1)
    check("item_filter.matching-port", port_state(fx, OUTPUT)["items"].get("surge-alloy", 0), 20)
    check("item_filter.unfiltered-idle", port_state(fx, unfiltered)["itemsTotal"], 0)
    check("item_filter.core-kept-after-priority", fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("surge-alloy", 0), 30)

def test_item_core_storage(fx):
    """The core stores 100 of each item; the 101st stays in its factory.

    Two factories produce two different items and the structure has no output
    port, so everything the core collects lands in its cache. Each factory is
    seeded with 101 items (the fixture may seed past a block's capacity, exactly
    as the router cases do): 100 must move into the core and the last one must
    be refused. The core then holds 200 items while its capacity is 100, which is
    only possible when the limit counts each item kind instead of the total.
    """
    fx.reset(48, 48)
    for dx in range(STORAGE_SIZE):
        for dy in range(STORAGE_SIZE):
            if dx < 2 or dy < 2 or dx >= STORAGE_SIZE - 2 or dy >= STORAGE_SIZE - 2:
                fx.place(STORAGE_ORIGIN[0] + dx, STORAGE_ORIGIN[1] + dy, SHELL)

    fx.place(STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1], CORE)
    fx.place(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1], SURGE_SMELTER)
    fx.place(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1], GRAPHITE_PRESS)
    fx.place(3, 7, POWER_SOURCE)
    fx.tick(1)
    check("item_core_storage.formed", core_state(fx)["formed"], True)

    fx.set(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1], items={"surge-alloy": STORAGE_SEED})
    fx.set(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1], items={"graphite": STORAGE_SEED})
    fx.tick(STORAGE_TICKS)

    core = fx.building(STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1])
    check("item_core_storage.alloy", core["items"].get("surge-alloy", 0), 100)
    check("item_core_storage.graphite", core["items"].get("graphite", 0), 100)
    check("item_core_storage.total", core["itemsTotal"], 200)

    smelter = fx.building(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1])
    check("item_core_storage.alloy-refused", smelter["items"].get("surge-alloy", 0), STORAGE_SEED - 100)
    press = fx.building(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1])
    check("item_core_storage.graphite-refused", press["items"].get("graphite", 0), STORAGE_SEED - 100)

SUPPLY_ORIGIN = (4, 4)

SUPPLY_SIZE = 12

SUPPLY_CORE_ANCHOR = (4, 7)

SUPPLY_INPUT = (6, 4)

SUPPLY_PRESS_A = (7, 7)    # occupies 7..8 x 7..8

SUPPLY_PRESS_B = (11, 7)   # occupies 11..12 x 7..8

SUPPLY_TICKS = 180

COAL = "coal"

def place_item_supply_structure(fx, factories=(SUPPLY_PRESS_A, SUPPLY_PRESS_B)):
    """Builds the 12x12 structure with one item input port, the presses and power."""
    for dx in range(SUPPLY_SIZE):
        for dy in range(SUPPLY_SIZE):
            if dx < BAND or dy < BAND or dx >= SUPPLY_SIZE - BAND or dy >= SUPPLY_SIZE - BAND:
                fx.place(SUPPLY_ORIGIN[0] + dx, SUPPLY_ORIGIN[1] + dy, SHELL)

    fx.place(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], CORE)
    fx.place(SUPPLY_INPUT[0], SUPPLY_INPUT[1], ITEM_INPUT)
    for anchor in factories:
        fx.place(anchor[0], anchor[1], GRAPHITE_PRESS)
    fx.place(3, 7, POWER_SOURCE)
    fx.tick(1)

def held(fx, anchor, item):
    """Returns how many of one item a building holds."""
    return fx.building(anchor[0], anchor[1])["items"].get(item, 0)

def supply_one_per_tick(fx, ticks=SUPPLY_TICKS):
    """Puts one coal in the port and ticks once, ``ticks`` times.

    A belt feeding the port at 1 item/tick is the task's low-rate supply; resetting
    the port to one item before each tick keeps the rate the same without letting
    a backed-up port hide how the move was split.
    """
    for _ in range(ticks):
        fx.set(SUPPLY_INPUT[0], SUPPLY_INPUT[1], items={COAL: 1})
        fx.tick(1)

def test_item_supply_two_factories(fx):
    """The issue's low-rate supply scenario, kept as a fairness guard (task #17).

    Both presses consume coal, and the port moves one coal per tick in total, so a
    fair split cannot feed both in the same tick; it has to show up over the run.

    Measured before the fix, this scenario is **not red**: the router hands every
    move to the first press that still accepts, and a press that is full refuses,
    so the first press fills up, the moves go to the second one, and both end at
    10. Only a consumer that never fills would be starved, and no vanilla factory
    consumes 1 item/tick. The assertion is kept because the task names it, but the
    reproducible red of this task is the collection case below.
    """
    fx.reset(48, 48)
    place_item_supply_structure(fx)
    check("item_supply.two-formed", core_state(fx)["formed"], True)

    supply_one_per_tick(fx)

    a, b = held(fx, SUPPLY_PRESS_A, COAL), held(fx, SUPPLY_PRESS_B, COAL)
    print(f"OBS item_supply.two a={a} b={b}")
    check_true("item_supply.two-fed", a > 0 and b > 0)
    check_true("item_supply.two-fair", abs(a - b) <= 2)

SEPARATOR = "separator"

SEPARATOR_ANCHOR = (7, 8)

SEPARATOR_SEED = 12345

SEPARATOR_SLAG = 30

SEPARATOR_CRAFTS = 12

SEPARATOR_TICKS = 430

SEPARATOR_RESULTS = {"copper": 6, "lead": 4, "graphite": 1, "titanium": 1}

def place_factory_structure(fx, anchor, block, output=False, output_filter=None):
    """Places the 8x8 frame with one probabilistic factory and hand-fed slag."""
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1], POWER_SOURCE)
    if output:
        fx.place(OUTPUT[0], OUTPUT[1], ITEM_OUTPUT)
        if output_filter is not None:
            fx.config(OUTPUT[0], OUTPUT[1], output_filter)
        fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.place(anchor[0], anchor[1], block)
    fx.tick(1)

def factory_inventories(fx, label, anchor, with_output=False):
    """Prints and returns the factory, core, port and receiver inventories."""
    factory = fx.building(anchor[0], anchor[1])
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    port = port_state(fx, OUTPUT) if with_output else None
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1]) if with_output else None
    print(
        f"OBS {label} factory={factory['items']} core={core['items']} "
        f"port={None if port is None else port['items']} "
        f"receiver={None if receiver is None else receiver['items']}"
    )
    return factory, core, port, receiver

def test_separator_collects_products_without_output_port(fx):
    """Separator products enter the core even with no item output port (task #34)."""
    fx.reset(48, 48)
    place_factory_structure(fx, SEPARATOR_ANCHOR, SEPARATOR, output=False)
    check("separator_no_output.formed", core_state(fx)["formed"], True)

    fx.set(
        SEPARATOR_ANCHOR[0],
        SEPARATOR_ANCHOR[1],
        liquids={"slag": SEPARATOR_SLAG},
        fields={"seed": SEPARATOR_SEED},
    )
    # The first craft of this fixed seed is lead: it must first exist in the
    # separator, then be collected by the core on the next tick.
    fx.tick(35)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    print(f"OBS separator_no_output.after-craft-1 factory={factory['items']} core={core['items']}")
    check("separator_no_output.first-craft", factory["items"].get("lead", 0), 1)
    check("separator_no_output.first-craft-seed", factory["fields"]["seed"], SEPARATOR_SEED + 1)
    check("separator_no_output.first-craft-core-before-collect", core["itemsTotal"], 0)

    fx.tick(1)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    print(f"OBS separator_no_output.after-collect-1 factory={factory['items']} core={core['items']}")
    check("separator_no_output.first-product-into-core", core["items"].get("lead", 0), 1)
    check("separator_no_output.first-product-left-factory", factory["itemsTotal"], 0)

    fx.tick(SEPARATOR_TICKS - 36)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    factory_inventories(fx, "separator_no_output.all-crafts", SEPARATOR_ANCHOR)
    check("separator_no_output.seed-after-crafts", factory["fields"]["seed"], SEPARATOR_SEED + SEPARATOR_CRAFTS)
    for item, amount in SEPARATOR_RESULTS.items():
        check(f"separator_no_output.core-{item}", core["items"].get(item, 0), amount)
    check("separator_no_output.factory-empty", factory["itemsTotal"], 0)
    check("separator_no_output.core-only-products", sorted(core["items"]), sorted(SEPARATOR_RESULTS))

def place_item_output_pair(fx):
    """Bare structure with the standard output port and a second one on the top band."""
    place_bare(fx)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_OUTPUT)
    fx.tick(1)

def test_item_output_threshold(fx):
    """Items: 49 stay in the core; from 50 an empty port takes its whole 20-item batch.

    The core counts each kind against its own 100-item capacity, so the gate is
    50. The stock is checked live before every port: 49 sends nothing, 50 fills
    one empty port (20) and leaves 30, below the gate for any later port of the
    tick. With 70 the first port leaves 50, so a second port may also take its
    20-item batch and the core ends at 30. A port that already holds stock only
    receives its remaining room.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("item_threshold.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 49})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_threshold.below-49-port-empty", out.get("copper", 0), 0)
    check("item_threshold.below-49-core-kept", core.get("copper", 0), 49)
    fx.tick(5)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_threshold.below-49-still-port-empty", out.get("copper", 0), 0)
    check("item_threshold.below-49-still-core-kept", core.get("copper", 0), 49)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 50})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_threshold.at-50-port-20", out.get("copper", 0), 20)
    check("item_threshold.at-50-core-30", core.get("copper", 0), 30)
    fx.tick(3)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_threshold.after-move-stops-port", out.get("copper", 0), 20)
    check("item_threshold.after-move-stops-core", core.get("copper", 0), 30)

    # one kind at 49 does not open the gate for itself, nor does another kind at
    # 50 close the gate for the kinds that are at or above it
    fx.reset(48, 48)
    place_item_output_pair(fx)
    check("item_threshold.pair-formed", core_state(fx)["formed"], True)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 49, "lead": 50})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    first = port_state(fx, INPUT_A)["items"]
    second = port_state(fx, OUTPUT)["items"]
    check("item_threshold.kind-copper-stays", core.get("copper", 0), 49)
    check("item_threshold.kind-copper-no-port", first.get("copper", 0) + second.get("copper", 0), 0)
    check("item_threshold.kind-lead-moves", core.get("lead", 0), 30)
    check("item_threshold.kind-lead-batch", first.get("lead", 0) + second.get("lead", 0), 20)

    # two unfiltered ports contend for one kind at exactly 50: only the first takes
    fx.reset(48, 48)
    place_item_output_pair(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 50})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    first = port_state(fx, INPUT_A)["items"]
    second = port_state(fx, OUTPUT)["items"]
    check("item_threshold.contention-first-port-takes", first.get("copper", 0), 20)
    check("item_threshold.contention-second-port-idle", second.get("copper", 0), 0)
    check("item_threshold.contention-core-30", core.get("copper", 0), 30)

    # at 70 the first batch leaves 50, still at the gate, so the second port may
    # also take its 20; the stock then falls to 30 and a third port would wait
    fx.reset(48, 48)
    place_item_output_pair(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 70})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    check("item_threshold.above-70-first-port", port_state(fx, INPUT_A)["items"].get("copper", 0), 20)
    check("item_threshold.above-70-second-port", port_state(fx, OUTPUT)["items"].get("copper", 0), 20)
    check("item_threshold.above-70-core-30", core.get("copper", 0), 30)

    # a port that already holds 15 only receives its remaining room of 5
    fx.reset(48, 48)
    place_bare(fx)
    fx.set(OUTPUT[0], OUTPUT[1], items={"copper": 15})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 80})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    check("item_threshold.room-bound-port", port_state(fx, OUTPUT)["items"].get("copper", 0), 20)
    check("item_threshold.room-bound-core", core.get("copper", 0), 75)

INPUT_CAP = 49

def place_input_cap_structure(fx, factory=None, factory_anchor=None):
    """Builds the 8x8 frame with core, both input ports, output port and container.

    The unfiltered output port sits on the top band with a container against it,
    so any item that leaves the core is visible both in the port and outside the
    structure. ``factory`` optionally fills the interior at ``factory_anchor``.
    """
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_INPUT)
    fx.place(INPUT_B[0], INPUT_B[1], ITEM_INPUT)
    fx.place(OUTPUT[0], OUTPUT[1], ITEM_OUTPUT)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    if factory is not None:
        fx.place(factory_anchor[0], factory_anchor[1], factory)
    fx.tick(1)

def input_cap_inventory(fx, label, factory_anchor=None):
    """Prints and returns the core, both input ports, output, receiver and factory items."""
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    a = port_state(fx, INPUT_A)["items"]
    b = port_state(fx, INPUT_B)["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    factory = fx.building(factory_anchor[0], factory_anchor[1])["items"] if factory_anchor else {}
    print(
        f"OBS {label} core={core} inputA={a} inputB={b} port={out} "
        f"receiver={receiver} factory={factory}"
    )
    return core, a, b, out, receiver, factory

def test_item_input_cap_ceiling(fx):
    """An input port stops at 49: 60 copper leaves 11 in the port and zero outside.

    An empty core takes exactly 49 of the 60 copper over 49 ticks and then the
    port's live stock check refuses every later deposit. The core never reaches
    the old 50 output gate, so neither the unfiltered port nor the adjacent
    container receives anything. A core already at 49 keeps both its 49 and the
    port's 5 for as long as the input side is the only source.
    """
    fx.reset(48, 48)
    place_input_cap_structure(fx)
    check("item_input_cap.ceiling-formed", core_state(fx)["formed"], True)

    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 60})
    fx.tick(70)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.empty-core")
    check("item_input_cap.empty-core-stops-at-49", core.get("copper", 0), INPUT_CAP)
    check("item_input_cap.empty-core-port-keeps-11", a.get("copper", 0), 11)
    check("item_input_cap.empty-core-output-empty", out.get("copper", 0), 0)
    check("item_input_cap.empty-core-receiver-empty", receiver.get("copper", 0), 0)
    check("item_input_cap.empty-core-conserved",
          core.get("copper", 0) + a.get("copper", 0) + b.get("copper", 0)
          + out.get("copper", 0) + receiver.get("copper", 0), 60)

    fx.reset(48, 48)
    place_input_cap_structure(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": INPUT_CAP})
    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 5})
    fx.tick(10)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.full-at-49")
    check("item_input_cap.at-49-core-stays-49", core.get("copper", 0), INPUT_CAP)
    check("item_input_cap.at-49-port-keeps-5", a.get("copper", 0), 5)
    check("item_input_cap.at-49-output-empty", out.get("copper", 0), 0)
    check("item_input_cap.at-49-receiver-empty", receiver.get("copper", 0), 0)
    check("item_input_cap.at-49-conserved",
          core.get("copper", 0) + a.get("copper", 0) + b.get("copper", 0)
          + out.get("copper", 0) + receiver.get("copper", 0), 54)

def test_item_batch_each_path(fx):
    """#48: every item leg moves more than the old one-item cap in a single tick."""
    # input port -> core: a full 20-item port moves in one tick
    fx.reset(48, 48)
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_INPUT)
    fx.tick(1)
    check("item_batch.input-formed", core_state(fx)["formed"], True)
    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 20})
    fx.tick(1)
    check("item_batch.input-core-20", fx.building(*CORE_ANCHOR)["items"].get("copper", 0), 20)
    check("item_batch.input-port-empty", port_state(fx, INPUT_A)["itemsTotal"], 0)

    # core -> interior factory: the smelter's whole 20-item room in one tick
    fx.reset(48, 48)
    place_and_scan(fx, output=False)
    check("item_batch.feed-formed", core_state(fx)["formed"], True)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 100})
    fx.tick(1)
    check("item_batch.feed-factory-20", held(fx, SMELTER_ANCHOR, "copper"), 20)
    check("item_batch.feed-core-80", fx.building(*CORE_ANCHOR)["items"].get("copper", 0), 80)

    # interior factory -> core: all ten produced items, not one
    fx.reset(48, 48)
    place_and_scan(fx, output=False)
    fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], items={"surge-alloy": 10})
    fx.tick(1)
    check("item_batch.collect-core-10", fx.building(*CORE_ANCHOR)["items"].get("surge-alloy", 0), 10)
    check("item_batch.collect-factory-empty", held(fx, SMELTER_ANCHOR, "surge-alloy"), 0)

    # core -> output port: from the 50 gate an empty port takes its 20-item room
    fx.reset(48, 48)
    place_bare(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 70})
    fx.tick(1)
    check("item_batch.route-port-20", port_state(fx, OUTPUT)["items"].get("copper", 0), 20)
    check("item_batch.route-core-50", fx.building(*CORE_ANCHOR)["items"].get("copper", 0), 50)

    # output port -> neighbour: the whole cached stock leaves in one tick
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)
    fx.set(OUTPUT[0], OUTPUT[1], items={"copper": 20})
    fx.tick(1)
    check("item_batch.push-container-20", held(fx, CONTAINER_ANCHOR, "copper"), 20)
    check("item_batch.push-port-empty", port_state(fx, OUTPUT)["itemsTotal"], 0)

def place_two_smelter_structure(fx):
    """12x12 frame, one core and two interior surge-smelters (20 items of each kind)."""
    for dx in range(SUPPLY_SIZE):
        for dy in range(SUPPLY_SIZE):
            if dx < BAND or dy < BAND or dx >= SUPPLY_SIZE - BAND or dy >= SUPPLY_SIZE - BAND:
                fx.place(SUPPLY_ORIGIN[0] + dx, SUPPLY_ORIGIN[1] + dy, SHELL)
    fx.place(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], CORE)
    fx.place(SUPPLY_PRESS_A[0], SUPPLY_PRESS_A[1], SURGE_SMELTER)
    fx.place(SUPPLY_PRESS_B[0], SUPPLY_PRESS_B[1], SURGE_SMELTER)
    fx.place(3, 7, POWER_SOURCE)
    fx.tick(1)

def test_item_feed_fair_batch(fx):
    """#48: item feeding shares a short stock evenly, keeps remainder order and redistributes."""
    fx.reset(48, 48)
    place_two_smelter_structure(fx)
    check("item_fair.formed", core_state(fx)["formed"], True)

    # not enough for both: 15 splits 8/7 in fixed tile order, nothing goes to the first alone
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 15})
    fx.tick(1)
    a, b = held(fx, SUPPLY_PRESS_A, "copper"), held(fx, SUPPLY_PRESS_B, "copper")
    print(f"OBS item_fair.short a={a} b={b}")
    check("item_fair.short-first-remainder", a, 8)
    check("item_fair.short-second", b, 7)
    check("item_fair.short-core-empty", fx.building(*CORE_ANCHOR)["items"].get("copper", 0), 0)
    check("item_fair.short-conserved", a + b, 15)

    # enough for both: one tick fills both factories to their 20-item room
    fx.reset(48, 48)
    place_two_smelter_structure(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 100})
    fx.tick(1)
    a, b = held(fx, SUPPLY_PRESS_A, "copper"), held(fx, SUPPLY_PRESS_B, "copper")
    check("item_fair.enough-first-full", a, 20)
    check("item_fair.enough-second-full", b, 20)
    check("item_fair.enough-core-60", fx.building(*CORE_ANCHOR)["items"].get("copper", 0), 60)

    # first factory has only 2 room: its unused share goes to the second (2/8)
    fx.reset(48, 48)
    place_two_smelter_structure(fx)
    fx.set(SUPPLY_PRESS_A[0], SUPPLY_PRESS_A[1], items={"copper": 18})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 10})
    fx.tick(1)
    a, b = held(fx, SUPPLY_PRESS_A, "copper"), held(fx, SUPPLY_PRESS_B, "copper")
    check("item_fair.redistribute-limited", a, 20)
    check("item_fair.redistribute-unused-share", b, 8)
    check("item_fair.redistribute-core-empty", fx.building(*CORE_ANCHOR)["items"].get("copper", 0), 0)

    # an enemy factory is not a target; its would-be share goes to the same-team one
    fx.reset(48, 48)
    place_two_smelter_structure(fx)
    fx.set(SUPPLY_PRESS_B[0], SUPPLY_PRESS_B[1], fields={"team": "crux"})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 10})
    fx.tick(1)
    check("item_fair.team-same-receives-all", held(fx, SUPPLY_PRESS_A, "copper"), 10)
    check("item_fair.team-enemy-receives-none", held(fx, SUPPLY_PRESS_B, "copper"), 0)
    check("item_fair.team-core-empty", fx.building(*CORE_ANCHOR)["items"].get("copper", 0), 0)
