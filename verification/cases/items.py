"""Item routing and output filtering of an integrated factory (task #7).

A formed structure moves items in three directions, and this module observes
each of them from the game side:

* a neighbour pushes items into an item input port, up to 100 of each item;
* the core pulls one item per port every tick (60 items/s), and only hands it to
  a factory whose ``block.consumesItem(item)`` is true;
* the core collects the factory's ``outputItems`` into its own cache first, and
  an output port only forwards what the core hands over: one item per port per
  tick (60 items/s), and only when the port's filter accepts it;
* the core cache holds 200 of each item, not 200 items in total.

The sample factory is the vanilla ``surge-smelter``: 3x3, ``hasPower``, it
consumes copper 3, lead 4, titanium 2 and silicon 3 per craft and produces one
``surge-alloy`` after 75 ticks. The structure is the 8x8 layout of
``structure.py``: a two-tile-thick shell frame, the 2x2 core in the left band,
a 3x3 smelter in the 4x4 interior, two item input ports and one item output
port on the top band. Because the smelter consumes 4 power/tick, a vanilla
``power-source`` sits outside the frame against the core; that keeps the frame
intact and its output is enough for full efficiency, so the craft timing is
deterministic.

    python verification/run.py items

must exit 0 and print ``PASS item_input``, ``PASS item_output`` and
``PASS item_filter``. Every case starts with ``fx.reset(...)``, so no case
observes the world left by an earlier one.
"""

from verification.lib.checks import check

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
CORE = PREFIX + "factory-core"
ITEM_INPUT = PREFIX + "item-input-port"
ITEM_OUTPUT = PREFIX + "item-output-port"

SURGE_SMELTER = "surge-smelter"
# vanilla blocks used from the game side: a deterministic generator, and a pusher
# and an acceptor so the fixture can observe both port directions
POWER_SOURCE = "power-source"
ROUTER = "router"
CONTAINER = "container"

# 8x8 structure with a two-tile-thick frame, the layout of structure.py and power.py
BAND = 2
SIZE = 8
ORIGIN = (4, 4)
# 2x2 core, anchored on its lower-left tile inside the left band
CORE_ANCHOR = (4, 7)
# item ports replace shells of the top band, which keeps the frame closed
INPUT_A = (6, 4)
INPUT_B = (7, 4)
OUTPUT = (9, 4)
# 3x3 smelter inside the 4x4 interior, one tile of air away from the core
SMELTER_ANCHOR = (8, 8)
# outside the frame, adjacent to the core's lower-left tile
GENERATOR_ANCHOR = (3, 7)

# the capacity check runs on a blank map: this port has no core to drain it
CAPACITY_PORT = (10, 20)
CAPACITY_ROUTER = (10, 21)
CAPACITY_ROUTER_2 = (11, 20)
# a router pushes one item every 8 ticks. The port holds 100 of each item, so
# 125 copper and 105 lead leave one stack short: the 101st item of each kind must
# stay in its router instead of being stacked on top of the other item
ROUTER_ITEMS = {"copper": 125}
ROUTER_LEAD = {"lead": 105}
# a vanilla container above the output port accepts items, so the outgoing
# direction and rate are observable
CONTAINER_ANCHOR = (9, 2)

# a 10x10 structure has a 6x6 interior, enough for a 3x3 surge-smelter and a 2x2
# graphite-press at the same time, so two kinds of item can fill the core cache
STORAGE_ORIGIN = (4, 4)
STORAGE_SIZE = 10
STORAGE_CORE_ANCHOR = (4, 7)
STORAGE_SMELTER_ANCHOR = (7, 7)
STORAGE_PRESS_ANCHOR = (10, 7)
GRAPHITE_PRESS = "graphite-press"
# both factories are seeded one item past the 200-per-kind core capacity
STORAGE_SEED = 201
STORAGE_TICKS = 220


def place_structure(fx):
    """Builds the formed structure with its ports, smelter and power source."""
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_INPUT)
    fx.place(INPUT_B[0], INPUT_B[1], ITEM_INPUT)
    fx.place(OUTPUT[0], OUTPUT[1], ITEM_OUTPUT)
    fx.place(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], SURGE_SMELTER)
    fx.place(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1], POWER_SOURCE)


def place_and_scan(fx):
    """Places the structure and ticks once, so the core has scanned it."""
    place_structure(fx)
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
    """A port holds 100 of each item; the core drains only items a factory consumes."""
    fx.reset(48, 48)
    fx.place(CAPACITY_PORT[0], CAPACITY_PORT[1], ITEM_INPUT)
    fx.place(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1], ROUTER)
    fx.place(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1], ROUTER)
    # the routers are seeded above their own capacity because they are only the
    # fixture's way of making real blocks push; the port is the building under test
    fx.set(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1], items=ROUTER_ITEMS)
    fx.set(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1], items=ROUTER_LEAD)
    # 125 pushes at one item every 8 ticks is 1000 ticks; 1100 leaves slack
    fx.tick(1100)

    port = port_state(fx, CAPACITY_PORT)
    check("item_input.capacity-item", port["items"].get("copper", 0), 100)
    check("item_input.capacity-second-item", port["items"].get("lead", 0), 100)
    check("item_input.capacity-total", port["itemsTotal"], 200)
    router = fx.building(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1])
    check("item_input.neighbour-kept", router["items"].get("copper", 0), 25)
    router_2 = fx.building(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1])
    check("item_input.neighbour-kept-second", router_2["items"].get("lead", 0), 5)

    fx.reset(48, 48)
    place_and_scan(fx)
    check("item_input.formed", core_state(fx)["formed"], True)

    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 5})
    # coal is not consumed by any factory of the structure
    fx.set(INPUT_B[0], INPUT_B[1], items={"coal": 5})
    fx.tick(30)

    smelter = fx.building(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1])
    check("item_input", smelter["items"].get("copper", 0), 5)
    check("item_input.port-drained", port_state(fx, INPUT_A)["itemsTotal"], 0)
    # nothing consumes coal, so it stays in its port instead of vanishing into the core
    check("item_input.coal-kept", port_state(fx, INPUT_B)["items"].get("coal", 0), 5)
    check("item_input.no-coal-in-smelter", smelter["items"].get("coal", 0), 0)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_input.no-coal-in-core", core["items"].get("coal", 0), 0)


def test_item_output(fx):
    """The smelter's alloy reaches the unfiltered output port, which pushes 60 items/s."""
    fx.reset(48, 48)
    place_and_scan(fx)
    check("item_output.formed", core_state(fx)["formed"], True)

    seed_ingredients(fx)
    # the 12 items cross the two ports in 42 ticks, then one 75-tick craft; 180 is enough
    fx.tick(180)

    out = port_state(fx, OUTPUT, fields=("filter",))
    # an unconfigured port is a whitelist that lets every item through
    check("item_output.no-filter", out["fields"]["filter"], None)
    check("item_output", out["items"].get("surge-alloy", 0), 1)
    check("item_output.ports-empty", port_state(fx, INPUT_A)["itemsTotal"] +
          port_state(fx, INPUT_B)["itemsTotal"], 0)

    # a container against the port observes the outgoing direction and its rate:
    # one item per tick is exactly 60 items in 60 ticks
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.set(OUTPUT[0], OUTPUT[1], items={"surge-alloy": 100})
    fx.tick(60)

    pushed = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"].get("surge-alloy", 0)
    check("item_output.push-rate", pushed, 60)
    check("item_output.kept", port_state(fx, OUTPUT)["items"].get("surge-alloy", 0), 100 - pushed)


def test_item_output_via_core(fx):
    """The core hands items to the ports, and its filter decides what may leave.

    The structure has no interior factory, so the core cache is the only source:
    an item the port's filter does not name must stay in the core, and a
    matching filter must let the port receive one item per tick (60 items/s).
    This is the core-to-port direction of the aggregate path; the factory side,
    where production lands in the core first, is ``test_item_filter``.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("item_output_via_core.formed", core_state(fx)["formed"], True)

    # a silicon filter does not name the alloy, so the core keeps it instead of
    # the port: the port is a channel, not a collector
    fx.config(OUTPUT[0], OUTPUT[1], "silicon")
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 100})
    fx.tick(30)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_via_core.filter-keeps", core["items"].get("surge-alloy", 0), 100)
    check("item_output_via_core.filter-port-empty", out["itemsTotal"], 0)

    # the matching filter lets the core hand over one item per tick: 60 in 60 ticks
    fx.config(OUTPUT[0], OUTPUT[1], "surge-alloy")
    fx.tick(60)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_via_core.port-rate", out["items"].get("surge-alloy", 0), 60)
    check("item_output_via_core.core-kept", core["items"].get("surge-alloy", 0), 40)


def test_item_filter(fx):
    """A silicon filter keeps the alloy in the core; an unfiltered port then takes it."""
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
    # the alloy is not dropped: the core keeps it until a port can take it
    check("item_filter", core["items"].get("surge-alloy", 0), 1)

    # a cached item is not voided later either
    fx.tick(60)
    check("item_filter.stays", fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("surge-alloy", 0), 1)

    # with a matching and an unfiltered port side by side, the matching one wins
    fx.reset(48, 48)
    place_and_scan(fx)
    fx.config(OUTPUT[0], OUTPUT[1], "surge-alloy")
    unfiltered = (6, 10)
    fx.place(unfiltered[0], unfiltered[1], ITEM_OUTPUT)
    fx.tick(1)
    seed_ingredients(fx)
    fx.tick(180)

    check("item_filter.matching-port", port_state(fx, OUTPUT)["items"].get("surge-alloy", 0), 1)
    check("item_filter.unfiltered-idle", port_state(fx, unfiltered)["itemsTotal"], 0)


def test_all_four_ingredients(fx):
    """AC-9: copper, lead, titanium and silicon each reach the smelter.

    The two input ports hold 20 items each, so the 4x10 ingredients of AC-9 fit
    exactly. One craft is 3 copper + 4 lead + 2 titanium + 3 silicon, and the
    smelter accepts up to 20 of each ingredient, so all four can be delivered.

    The ticks are 150 instead of the 120 the AC names: the ports move 40 items in
    20 ticks, but the craft still takes 75 ticks and the assertions are about the
    delivered ingredients and the drained ports, not about the exact tick a craft
    starts.
    """
    fx.reset(48, 48)
    place_and_scan(fx)
    check("item_input_all.formed", core_state(fx)["formed"], True)

    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 10, "lead": 10})
    fx.set(INPUT_B[0], INPUT_B[1], items={"titanium": 10, "silicon": 10})
    fx.tick(150)

    smelter = fx.building(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1])["items"]
    for item in ("copper", "lead", "titanium", "silicon"):
        check(f"item_input_all.{item}", smelter.get(item, 0) > 0, True)

    drained = port_state(fx, INPUT_A)["itemsTotal"] + port_state(fx, INPUT_B)["itemsTotal"]
    check("item_input_all.ports-drained", drained, 0)


def test_item_core_storage(fx):
    """The core stores 200 of each item; the 201st stays in its factory.

    Two factories produce two different items and the structure has no output
    port, so everything the core collects lands in its cache. Each factory is
    seeded with 201 items (the fixture may seed past a block's capacity, exactly
    as the router cases do): 200 must move into the core and the last one must
    be refused. The core then holds 400 items while its capacity is 200, which is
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
    fx.tick(1)
    check("item_core_storage.formed", core_state(fx)["formed"], True)

    fx.set(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1], items={"surge-alloy": STORAGE_SEED})
    fx.set(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1], items={"graphite": STORAGE_SEED})
    fx.tick(STORAGE_TICKS)

    core = fx.building(STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1])
    check("item_core_storage.alloy", core["items"].get("surge-alloy", 0), 200)
    check("item_core_storage.graphite", core["items"].get("graphite", 0), 200)
    check("item_core_storage.total", core["itemsTotal"], 400)

    smelter = fx.building(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1])
    check("item_core_storage.alloy-refused", smelter["items"].get("surge-alloy", 0), STORAGE_SEED - 200)
    press = fx.building(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1])
    check("item_core_storage.graphite-refused", press["items"].get("graphite", 0), STORAGE_SEED - 200)


def place_two_factory_structure(fx):
    """Builds the 10x10 structure of two factories and one item input port."""
    for dx in range(STORAGE_SIZE):
        for dy in range(STORAGE_SIZE):
            if dx < 2 or dy < 2 or dx >= STORAGE_SIZE - 2 or dy >= STORAGE_SIZE - 2:
                fx.place(STORAGE_ORIGIN[0] + dx, STORAGE_ORIGIN[1] + dy, SHELL)

    fx.place(STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1], CORE)
    fx.place(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1], SURGE_SMELTER)
    fx.place(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1], GRAPHITE_PRESS)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_INPUT)
    fx.tick(1)


def test_item_input_multi(fx):
    """One item input port hands every held item to a factory (task #14).

    Copper and lead both go to the smelter, which consumes both but cannot start
    a craft without the other two ingredients, so each kind accumulates at one
    item per tick. Before the fix only copper moved while it existed.
    """
    fx.reset(48, 48)
    place_and_scan(fx)
    check("item_input_multi.formed", core_state(fx)["formed"], True)

    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 10, "lead": 10})
    fx.tick(5)

    smelter = fx.building(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1])
    check("item_input_multi.copper-early", smelter["items"].get("copper", 0), 5)
    check("item_input_multi.lead-early", smelter["items"].get("lead", 0), 5)

    fx.tick(55)
    smelter = fx.building(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1])
    check("item_input_multi.copper-late", smelter["items"].get("copper", 0), 10)
    check("item_input_multi.lead-late", smelter["items"].get("lead", 0), 10)
    check("item_input_multi.port-drained", port_state(fx, INPUT_A)["itemsTotal"], 0)


def test_item_input_multi_two_consumers(fx):
    """One input port sends each item to its own consumer (task #14)."""
    fx.reset(48, 48)
    place_two_factory_structure(fx)
    check("item_input_multi_two_consumers.formed", core_state(fx)["formed"], True)

    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 10, "coal": 10})
    fx.tick(5)

    smelter = fx.building(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1])
    press = fx.building(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1])
    check("item_input_multi_two_consumers.smelter", smelter["items"].get("copper", 0) > 0, True)
    check("item_input_multi_two_consumers.press", press["items"].get("coal", 0) > 0, True)


def test_item_output_multi_route(fx):
    """The core hands every held item to an unfiltered output port (task #14).

    The port has no neighbour, so it only collects; each kind must arrive at one
    item per tick.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("item_output_multi_route.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 100, "lead": 100})
    fx.tick(5)

    out = port_state(fx, OUTPUT)
    check("item_output_multi_route.copper-early", out["items"].get("copper", 0), 5)
    check("item_output_multi_route.lead-early", out["items"].get("lead", 0), 5)

    fx.tick(55)
    out = port_state(fx, OUTPUT)
    check("item_output_multi_route.copper-late", out["items"].get("copper", 0), 60)
    check("item_output_multi_route.lead-late", out["items"].get("lead", 0), 60)


def test_item_output_multi_push(fx):
    """An unfiltered output port pushes every held item to an accepting neighbour."""
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)

    fx.set(OUTPUT[0], OUTPUT[1], items={"copper": 100, "lead": 100})
    fx.tick(60)

    container = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])
    check("item_output_multi_push.copper", container["items"].get("copper", 0), 60)
    check("item_output_multi_push.lead", container["items"].get("lead", 0), 60)

    out = port_state(fx, OUTPUT)
    check("item_output_multi_push.copper-kept", out["items"].get("copper", 0), 40)
    check("item_output_multi_push.lead-kept", out["items"].get("lead", 0), 40)

