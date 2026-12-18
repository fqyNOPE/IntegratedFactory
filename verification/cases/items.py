"""Item routing and output filtering of an integrated factory (tasks #7, #17, #26, #31, #34, #35).

A formed structure has one cache, the core, and this module observes each leg of
the path from the game side:

* a neighbour pushes items into an item input port, up to 50 of each item;
* the core pulls one item per held kind per port every tick (60 items/s) into its
  own cache, then hands one item per kind per tick to every factory whose
  ``block.consumesItem(item)`` is true, so an item the cache cannot hold waits in
  the port and an item no factory wants waits in the core;
* the core collects the factory's ``outputItems`` into its own cache first, and
  an output port only forwards what the core hands over: one item per port per
  tick (60 items/s), an empty filter accepts every item and a filter is a
  whitelist, including for items already cached in the port when the filter
  changes;
* task #35: the core hands an item kind to an output port only while its own
  stock of that kind is at least half of its 200-per-kind capacity, i.e. 100,
  re-checked before every move. From 100 one item moves and the core is at 99,
  so no other port may take that kind in the same tick. A kind at 99 stays in
  the core even when the port is empty and unfiltered. The port's own push of
  what it already holds does not depend on the core's stock;
* the core cache holds 200 of each item, not 200 items in total.
* vanilla ``separator`` and ``disassembler`` blocks pick one result of their
  weighted ``results`` table when a craft completes; the core collects those
  real products from the factory inventory into its cache, never the input
  items, and the existing output port rules send them on.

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

must exit 0 and print every ``PASS`` assertion, including the filter-change
cases ``item_filter_change.*`` and ``item_filter_switch_back.*``. Every case
starts with ``fx.reset(...)``, so no case observes the world left by an earlier
one.
"""

from verification.lib.checks import check, check_true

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
# a router pushes one item every 8 ticks. The port holds 50 of each item, so the
# 51st item of each kind must stay in its router instead of being stacked on top
# of the other item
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
    """A port holds 50 of each item; the core takes everything, factories only what they need."""
    fx.reset(48, 48)
    fx.place(CAPACITY_PORT[0], CAPACITY_PORT[1], ITEM_INPUT)
    fx.place(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1], ROUTER)
    fx.place(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1], ROUTER)
    # the routers are seeded above their own capacity because they are only the
    # fixture's way of making real blocks push; the port is the building under test
    fx.set(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1], items=ROUTER_ITEMS)
    fx.set(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1], items=ROUTER_LEAD)
    # 50 pushes at one item every 8 ticks is 400 ticks; 1100 leaves slack
    fx.tick(1100)

    port = port_state(fx, CAPACITY_PORT)
    check("item_input.capacity-item", port["items"].get("copper", 0), 50)
    check("item_input.capacity-second-item", port["items"].get("lead", 0), 50)
    check("item_input.capacity-total", port["itemsTotal"], 100)
    router = fx.building(CAPACITY_ROUTER[0], CAPACITY_ROUTER[1])
    check("item_input.neighbour-kept", router["items"].get("copper", 0), 75)
    router_2 = fx.building(CAPACITY_ROUTER_2[0], CAPACITY_ROUTER_2[1])
    check("item_input.neighbour-kept-second", router_2["items"].get("lead", 0), 55)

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


def test_item_input_to_core_without_factory(fx):
    """Without an interior factory, input items still reach the core (AC-4).

    The structure has one item input port and no factory, so the port has no
    direct consumer at all: the only place the 10 silicon can go is the core
    cache. Thirty ticks are more than the ten ticks ten items need at one item
    per tick. No item output port is placed either, otherwise the core would hand
    the silicon on instead of keeping it.
    """
    fx.reset(48, 48)
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_INPUT)
    fx.tick(1)
    check("item_input_to_core.formed", core_state(fx)["formed"], True)

    fx.set(INPUT_A[0], INPUT_A[1], items={"silicon": 10})
    fx.tick(30)

    check("item_input_to_core.port-empty", port_state(fx, INPUT_A)["itemsTotal"], 0)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_input_to_core.core", core["items"].get("silicon", 0), 10)


def test_item_output(fx):
    """A first alloy waits below the threshold; seeding 100 lets the unfiltered port push 60 items/s."""
    fx.reset(48, 48)
    place_and_scan(fx)
    check("item_output.formed", core_state(fx)["formed"], True)

    seed_ingredients(fx)
    # the 12 items cross the two ports in a few ticks, then one 75-tick craft; 180 is enough
    fx.tick(180)

    out = port_state(fx, OUTPUT, fields=("filter",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    # an unconfigured port is a whitelist that lets every item through
    check("item_output.no-filter", out["fields"]["filter"], None)
    # task #35: one produced alloy is below the 100-per-kind threshold, so it waits in the core
    check("item_output.produced-below-threshold-core", core.get("surge-alloy", 0), 1)
    check("item_output.produced-below-threshold-port", out["items"].get("surge-alloy", 0), 0)

    # reaching the threshold (half of 200) lets one item move to the unfiltered port
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 100})
    fx.tick(1)
    out = port_state(fx, OUTPUT, fields=("filter",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    check("item_output", out["items"].get("surge-alloy", 0), 1)
    check("item_output.core-after-delivery", core.get("surge-alloy", 0), 99)
    check("item_output.ports-empty", port_state(fx, INPUT_A)["itemsTotal"] +
          port_state(fx, INPUT_B)["itemsTotal"], 0)

    # a container against the port observes the outgoing direction and its rate:
    # one item per tick is exactly 50 items in 50 ticks, which also fills the
    # port's 50-per-kind capacity
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.set(OUTPUT[0], OUTPUT[1], items={"surge-alloy": 50})
    fx.tick(50)

    pushed = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"].get("surge-alloy", 0)
    check("item_output.push-rate", pushed, 50)
    check("item_output.kept", port_state(fx, OUTPUT)["items"].get("surge-alloy", 0), 0)


def test_item_output_via_core(fx):
    """The core hands items to the ports, and its filter decides what may leave.

    The structure has no interior factory, so the core cache is the only source.
    An empty item filter accepts every item, so 150 copper in the core reach the
    port at one item per tick until the port's 50-per-kind capacity is full: 50 in
    the port and 100 (the half-capacity threshold) left in the core after 60 ticks
    (AC-8). A filter that does not name an item keeps that item in the core, and a
    matching filter lets the port receive one item per tick up to the same capacity.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("item_output_via_core.formed", core_state(fx)["formed"], True)

    # an empty item filter still forwards everything the core hands over; 150 is
    # 50 above the 100 threshold, so exactly 50 items can reach the full port
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 150})
    fx.tick(60)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_via_core.empty-filter-port", out["items"].get("copper", 0), 50)
    check("item_output_via_core.empty-filter-core", core["items"].get("copper", 0), 100)
    check("item_output_via_core.empty-filter-conserved",
          out["items"].get("copper", 0) + core["items"].get("copper", 0), 150)

    # a silicon filter does not name the alloy, so the core keeps it instead of
    # the port: the port is a channel, not a collector
    fx.config(OUTPUT[0], OUTPUT[1], "silicon")
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 100})
    fx.tick(30)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_via_core.filter-keeps", core["items"].get("surge-alloy", 0), 100)
    check("item_output_via_core.filter-port-empty", out["items"].get("surge-alloy", 0), 0)

    # the matching filter lets the core hand over one item per tick until the port
    # is full: 150 in the core still leaves 100 after the port takes 50
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 150})
    fx.config(OUTPUT[0], OUTPUT[1], "surge-alloy")
    fx.tick(60)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_via_core.port-rate", out["items"].get("surge-alloy", 0), 50)
    check("item_output_via_core.core-kept", core["items"].get("surge-alloy", 0), 100)
    check("item_output_via_core.conserved",
          out["items"].get("surge-alloy", 0) + core["items"].get("surge-alloy", 0), 150)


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

    # raise the stock to the 100 threshold: the silicon filter still keeps it in the
    # core, so the gate is not what is being observed here
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 100})
    fx.tick(60)
    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_filter.stays", core["items"].get("surge-alloy", 0), 100)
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

    # at 100 the matching filter wins the single move; the core is then at 99 and
    # the unfiltered port behind it gets nothing, even though that port is empty
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 100})
    fx.tick(1)
    check("item_filter.matching-port", port_state(fx, OUTPUT)["items"].get("surge-alloy", 0), 1)
    check("item_filter.unfiltered-idle", port_state(fx, unfiltered)["itemsTotal"], 0)
    check("item_filter.core-kept-after-priority", fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("surge-alloy", 0), 99)


def filter_observation(fx, label):
    """Prints and returns the live filter, port inventory and receiver inventory."""
    port = port_state(fx, OUTPUT, fields=("filter",))
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    print(
        f"OBS {label} filter={port['fields']['filter']} "
        f"port={port['items']} receiver={receiver} core={core}"
    )
    return port, receiver


def cache_copper_and_lead_with_blocked_receiver(fx, prefix):
    """Caches copper, changes the filter to lead, then caches lead.

    The vanilla container holds 300 of each item in v160.8. Seeding its copper
    and lead slots to that limit makes it refuse both items without placing a
    test-only block next to the port. The receiver is emptied only after both
    kinds are already in the port, so the first output tick opens the phase
    observed by the filter regression. The core is seeded just above the 100
    threshold so exactly the stated amount reaches the blocked port and the core
    is left one below the gate: 109 copper gives ten moves and 114 lead fifteen.
    """
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    check(f"{prefix}.formed", core_state(fx)["formed"], True)

    fx.config(OUTPUT[0], OUTPUT[1], "copper")
    check(
        f"{prefix}.initial-filter",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        "copper",
    )
    fx.set(
        CONTAINER_ANCHOR[0],
        CONTAINER_ANCHOR[1],
        items={"copper": 300, "lead": 300},
    )
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 109})
    fx.tick(12)
    port, receiver = filter_observation(fx, f"{prefix}.copper-blocked")
    check(f"{prefix}.copper-cached-while-blocked", port["items"].get("copper", 0), 10)
    check(f"{prefix}.receiver-full-copper", receiver.get("copper", 0), 300)
    check(f"{prefix}.copper-core-below-threshold",
          fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("copper", 0), 99)

    fx.config(OUTPUT[0], OUTPUT[1], "lead")
    check(
        f"{prefix}.filter-is-lead",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        "lead",
    )
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"lead": 114})
    fx.tick(16)
    port, receiver = filter_observation(fx, f"{prefix}.lead-blocked")
    check(f"{prefix}.copper-kept-while-blocked", port["items"].get("copper", 0), 10)
    check(f"{prefix}.lead-cached-while-blocked", port["items"].get("lead", 0), 15)
    check(f"{prefix}.receiver-full-lead", receiver.get("lead", 0), 300)
    check(f"{prefix}.lead-core-below-threshold",
          fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("lead", 0), 99)

    # Draining the receiver's two seeded slots makes the same adjacent container
    # accept both items again. It is an external drain, so the conservation
    # window starts after this step.
    fx.set(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], items={"copper": 0, "lead": 0})
    filter_observation(fx, f"{prefix}.receiver-opened")


def test_item_filter_change(fx):
    """A lead filter stops old port copper immediately; clearing lets both kinds pass (task #31)."""
    cache_copper_and_lead_with_blocked_receiver(fx, "item_filter_change")

    # The first output cycle is the regression: before the fix the port still
    # dumped its cached copper even though the filter was already lead.
    fx.tick(1)
    port, receiver = filter_observation(fx, "item_filter_change.first-output")
    check("item_filter_change.next-output-rejects-old-copper", receiver.get("copper", 0), 0)
    check("item_filter_change.next-output-allows-lead", receiver.get("lead", 0), 1)
    check("item_filter_change.next-output-keeps-copper-in-port", port["items"].get("copper", 0), 10)
    check("item_filter_change.next-output-lead-in-port", port["items"].get("lead", 0), 14)

    # Five more cycles deliver one lead each (six in six ticks) while copper
    # remains in the port; the old kind neither leaks nor starves the new one.
    fx.tick(5)
    port, receiver = filter_observation(fx, "item_filter_change.six-cycles")
    check("item_filter_change.lead-rate-one-per-tick", receiver.get("lead", 0), 6)
    check("item_filter_change.copper-retained-six-cycles", port["items"].get("copper", 0), 10)
    check("item_filter_change.only-lead-delivered-six-cycles", receiver.get("copper", 0), 0)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    # Both kinds sit one item below the gate in the core: no new supply reaches
    # the port once the receiver is open, but that sub-threshold stock is not voided.
    check("item_filter_change.no-new-supply-core-copper", core.get("copper", 0), 99)
    check("item_filter_change.no-new-supply-core-lead", core.get("lead", 0), 99)

    # Supply is now paused. Four more cycles are still governed by the lead
    # filter before the filter is cleared.
    fx.tick(4)
    port, receiver = filter_observation(fx, "item_filter_change.supply-paused")
    check("item_filter_change.paused-lead-rate", receiver.get("lead", 0), 10)
    check("item_filter_change.paused-copper-stays", port["items"].get("copper", 0), 10)
    check("item_filter_change.paused-lead-port", port["items"].get("lead", 0), 5)
    check("item_filter_change.paused-total-copper", port["items"].get("copper", 0) + receiver.get("copper", 0), 10)
    check("item_filter_change.paused-total-lead", port["items"].get("lead", 0) + receiver.get("lead", 0), 15)

    # The fixture can configure a named item but has no UI clear action; setting
    # the live filter field to None establishes the same unfiltered state that
    # configClear produces. Both cached kinds must then be pushed again.
    fx.set(OUTPUT[0], OUTPUT[1], fields={"filter": None})
    check(
        "item_filter_change.filter-cleared",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        None,
    )
    fx.tick(3)
    port, receiver = filter_observation(fx, "item_filter_change.filter-cleared-three-cycles")
    check("item_filter_change.clear-allows-copper", receiver.get("copper", 0), 3)
    check("item_filter_change.clear-allows-lead", receiver.get("lead", 0), 13)
    check("item_filter_change.clear-copper-rate", port["items"].get("copper", 0), 7)
    check("item_filter_change.clear-lead-rate", port["items"].get("lead", 0), 2)
    check("item_filter_change.clear-total-copper", port["items"].get("copper", 0) + receiver.get("copper", 0), 10)
    check("item_filter_change.clear-total-lead", port["items"].get("lead", 0) + receiver.get("lead", 0), 15)

    fx.tick(8)
    port, receiver = filter_observation(fx, "item_filter_change.unfiltered-drained")
    check("item_filter_change.unfiltered-port-empty", port["itemsTotal"], 0)
    check("item_filter_change.unfiltered-all-copper", receiver.get("copper", 0), 10)
    check("item_filter_change.unfiltered-all-lead", receiver.get("lead", 0), 15)


def test_item_filter_switch_back(fx):
    """Switching lead back to copper resumes only copper output (task #31 control)."""
    cache_copper_and_lead_with_blocked_receiver(fx, "item_filter_switch_back")

    # With the receiver open and the filter still lead, eight cycles deliver
    # eight lead; seven lead and all ten copper stay cached in the port.
    fx.tick(8)
    port, receiver = filter_observation(fx, "item_filter_switch_back.lead-eight-cycles")
    check("item_filter_switch_back.before-switch-lead", receiver.get("lead", 0), 8)
    check("item_filter_switch_back.before-switch-no-copper", receiver.get("copper", 0), 0)
    check("item_filter_switch_back.before-switch-copper-port", port["items"].get("copper", 0), 10)
    check("item_filter_switch_back.before-switch-lead-port", port["items"].get("lead", 0), 7)

    fx.config(OUTPUT[0], OUTPUT[1], "copper")
    check(
        "item_filter_switch_back.filter-is-copper",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        "copper",
    )
    fx.tick(1)
    port, receiver = filter_observation(fx, "item_filter_switch_back.copper-first-output")
    check("item_filter_switch_back.next-output-copper", receiver.get("copper", 0), 1)
    check("item_filter_switch_back.next-output-lead-stays", receiver.get("lead", 0), 8)
    check("item_filter_switch_back.next-output-keeps-lead-in-port", port["items"].get("lead", 0), 7)

    fx.tick(2)
    port, receiver = filter_observation(fx, "item_filter_switch_back.copper-three-cycles")
    check("item_filter_switch_back.copper-continues", receiver.get("copper", 0), 3)
    check("item_filter_switch_back.copper-rate", port["items"].get("copper", 0), 7)
    check("item_filter_switch_back.lead-remains-cached", port["items"].get("lead", 0), 7)
    check("item_filter_switch_back.lead-not-pushed", receiver.get("lead", 0), 8)
    check("item_filter_switch_back.total-copper", port["items"].get("copper", 0) + receiver.get("copper", 0), 10)
    check("item_filter_switch_back.total-lead", port["items"].get("lead", 0) + receiver.get("lead", 0), 15)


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
    item per tick. One core holds 150 of each kind: that is 50 moves down to the
    port's 50-per-kind capacity, leaving the 100 threshold in the core.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("item_output_multi_route.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 150, "lead": 150})
    fx.tick(5)

    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_multi_route.copper-early", out["items"].get("copper", 0), 5)
    check("item_output_multi_route.lead-early", out["items"].get("lead", 0), 5)
    check("item_output_multi_route.copper-early-core", core["items"].get("copper", 0), 145)
    check("item_output_multi_route.lead-early-core", core["items"].get("lead", 0), 145)

    # the port counts each kind separately, so both kinds reach their own 50
    fx.tick(55)
    out = port_state(fx, OUTPUT)
    check("item_output_multi_route.copper-late", out["items"].get("copper", 0), 50)
    check("item_output_multi_route.lead-late", out["items"].get("lead", 0), 50)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_multi_route.copper-kept", core["items"].get("copper", 0), 100)
    check("item_output_multi_route.lead-kept", core["items"].get("lead", 0), 100)
    check("item_output_multi_route.conserved",
          out["items"].get("copper", 0) + core["items"].get("copper", 0), 150)
    check("item_output_multi_route.conserved-lead",
          out["items"].get("lead", 0) + core["items"].get("lead", 0), 150)


def test_item_output_multi_push(fx):
    """An unfiltered output port pushes every held item to an accepting neighbour."""
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)

    fx.set(OUTPUT[0], OUTPUT[1], items={"copper": 50, "lead": 50})
    fx.tick(50)

    container = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])
    check("item_output_multi_push.copper", container["items"].get("copper", 0), 50)
    check("item_output_multi_push.lead", container["items"].get("lead", 0), 50)

    out = port_state(fx, OUTPUT)
    check("item_output_multi_push.copper-kept", out["items"].get("copper", 0), 0)
    check("item_output_multi_push.lead-kept", out["items"].get("lead", 0), 0)


# a 12x12 structure has an 8x8 interior, enough for two 2x2 graphite-presses
# side by side (task #17). The press consumes 2 coal per 90-tick craft and holds
# 10 items of every kind, so one port at 1 item/tick can keep two of them busy.
SUPPLY_ORIGIN = (4, 4)
SUPPLY_SIZE = 12
SUPPLY_CORE_ANCHOR = (4, 7)
SUPPLY_INPUT = (6, 4)
# in tile order the interior scan sees press A first, then press B
SUPPLY_PRESS_A = (7, 7)    # occupies 7..8 x 7..8
SUPPLY_PRESS_B = (11, 7)   # occupies 11..12 x 7..8
SUPPLY_TICKS = 180
COAL = "coal"
GRAPHITE = "graphite"


def place_item_supply_structure(fx, factories=(SUPPLY_PRESS_A, SUPPLY_PRESS_B)):
    """Builds the 12x12 structure with one item input port and the presses."""
    for dx in range(SUPPLY_SIZE):
        for dy in range(SUPPLY_SIZE):
            if dx < BAND or dy < BAND or dx >= SUPPLY_SIZE - BAND or dy >= SUPPLY_SIZE - BAND:
                fx.place(SUPPLY_ORIGIN[0] + dx, SUPPLY_ORIGIN[1] + dy, SHELL)

    fx.place(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], CORE)
    fx.place(SUPPLY_INPUT[0], SUPPLY_INPUT[1], ITEM_INPUT)
    for anchor in factories:
        fx.place(anchor[0], anchor[1], GRAPHITE_PRESS)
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


def test_item_collect_two_factories(fx):
    """A nearly full core collects from both presses in the same tick (task #17).

    The core holds 198 graphite of its 200-per-kind limit, and each press holds
    10. Two free slots must be split between the two presses: before the fix the
    interior scan listed a 2x2 factory once per tile, so the first press in tile
    order filled both slots and the second one gave nothing.
    """
    fx.reset(48, 48)
    place_item_supply_structure(fx)
    check("item_collect.two-formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_PRESS_A[0], SUPPLY_PRESS_A[1], items={GRAPHITE: 10})
    fx.set(SUPPLY_PRESS_B[0], SUPPLY_PRESS_B[1], items={GRAPHITE: 10})
    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], items={GRAPHITE: 198})
    fx.tick(1)

    a, b = held(fx, SUPPLY_PRESS_A, GRAPHITE), held(fx, SUPPLY_PRESS_B, GRAPHITE)
    core = fx.building(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1])["items"].get(GRAPHITE, 0)
    print(f"OBS item_collect.two a={a} b={b} core={core}")
    check_true("item_collect.a-dropped", a < 10)
    check_true("item_collect.b-dropped", b < 10)
    # neither the router nor a full core may create or void an item
    check("item_collect.conserved", a + b + core, 218)


def test_item_supply_single_factory(fx):
    """One press still takes the whole one-item-per-tick budget (task #17).

    The single-target regression guard: with one consumer the move must stay at
    the port's rate, fill the press and leave the item it cannot take in the port.
    """
    fx.reset(48, 48)
    place_item_supply_structure(fx, factories=(SUPPLY_PRESS_A,))
    check("item_supply.single-formed", core_state(fx)["formed"], True)

    supply_one_per_tick(fx, ticks=30)

    # the press fills at the port's rate and then refuses: the one item of the
    # last tick stays in the port instead of vanishing or being forced in
    check("item_supply.single-held", held(fx, SUPPLY_PRESS_A, COAL), 10)
    check_true("item_supply.single-port-not-forced", port_state(fx, SUPPLY_INPUT)["itemsTotal"] <= 1)


def test_item_supply_conservation(fx):
    """Routing one item per tick neither creates nor voids items (task #17).

    The two consumers are surge-smelters fed only copper: they need four more
    ingredients and power, so they never craft and nothing is consumed. The 20
    copper seeded in the port must still be exactly what the port, the core and
    the two factories hold after 60 ticks.
    """
    fx.reset(48, 48)
    for dx in range(SUPPLY_SIZE):
        for dy in range(SUPPLY_SIZE):
            if dx < BAND or dy < BAND or dx >= SUPPLY_SIZE - BAND or dy >= SUPPLY_SIZE - BAND:
                fx.place(SUPPLY_ORIGIN[0] + dx, SUPPLY_ORIGIN[1] + dy, SHELL)

    fx.place(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], CORE)
    fx.place(SUPPLY_INPUT[0], SUPPLY_INPUT[1], ITEM_INPUT)
    fx.place(SUPPLY_PRESS_A[0], SUPPLY_PRESS_A[1], SURGE_SMELTER)
    fx.place(SUPPLY_PRESS_B[0], SUPPLY_PRESS_B[1], SURGE_SMELTER)
    fx.tick(1)
    check("item_supply.conservation-formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_INPUT[0], SUPPLY_INPUT[1], items={"copper": 20})
    fx.tick(60)

    port = port_state(fx, SUPPLY_INPUT)["itemsTotal"]
    core = fx.building(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1])["items"].get("copper", 0)
    a = held(fx, SUPPLY_PRESS_A, "copper")
    b = held(fx, SUPPLY_PRESS_B, "copper")
    print(f"OBS item_supply.conservation port={port} core={core} a={a} b={b}")
    check("item_supply.conserved", port + core + a + b, 20)


# task #34: vanilla probabilistic production inside the same formed structure.
# The separator is a 2x2 block in the 4x4 interior; the disassembler is the 3x3
# block that inherits Separator. Both are powered through the core's merged graph
# and fed with slag directly, then their recipes really complete from the game's
# own weighted results table. The seeds are fixed so the observed products and
# their counts are reproducible.
SEPARATOR = "separator"
DISASSEMBLER = "disassembler"
SEPARATOR_ANCHOR = (7, 8)
DISASSEMBLER_ANCHOR = (7, 7)
SEPARATOR_SEED = 12345
DISASSEMBLER_SEED = 12345
SEPARATOR_SLAG = 30
DISASSEMBLER_SLAG = 30
SEPARATOR_CRAFTS = 12
DISASSEMBLER_CRAFTS = 12
# crafted at 35 ticks each: the 12th craft lands on tick 420
SEPARATOR_TICKS = 430
# crafted at 15 ticks each: the 12th craft lands on tick 180
DISASSEMBLER_TICKS = 186
# first 12 outputs of the separator's results [copper 5, lead 3, graphite 2,
# titanium 2] with seed 12345: lead, copper, copper, copper, copper, graphite,
# copper, lead, lead, lead, titanium, copper
SEPARATOR_RESULTS = {"copper": 6, "lead": 4, "graphite": 1, "titanium": 1}
# first 12 outputs of the disassembler's results [sand 2, graphite 1, titanium 1,
# thorium 1] with seed 12345
DISASSEMBLER_RESULTS = {"sand": 5, "graphite": 3, "titanium": 2, "thorium": 2}
# task #35: one item below the core's 100-per-kind output threshold. Seeding this
# floor before the craft lets each produced item cross the gate and be exported
# while the floor itself stays in the core.
OUTPUT_FLOOR = 99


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


def test_separator_collects_products_with_unfiltered_output_port(fx):
    """All separator product kinds reach the core and an unfiltered port's receiver.

    The same 99-per-kind floor sits in the core before the crafts. Each product
    raises its kind to 100 in the collect step, so the route step may hand that
    one item to the unfiltered port; the floor never leaves the core.
    """
    fx.reset(48, 48)
    place_factory_structure(fx, SEPARATOR_ANCHOR, SEPARATOR, output=True)
    check("separator_unfiltered.formed", core_state(fx)["formed"], True)
    check(
        "separator_unfiltered.no-filter",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        None,
    )

    fx.set(
        SEPARATOR_ANCHOR[0],
        SEPARATOR_ANCHOR[1],
        liquids={"slag": SEPARATOR_SLAG},
        fields={"seed": SEPARATOR_SEED},
    )
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={item: OUTPUT_FLOOR for item in SEPARATOR_RESULTS})
    fx.tick(35)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1])
    check("separator_unfiltered.first-craft", factory["items"].get("lead", 0), 1)
    fx.tick(SEPARATOR_TICKS - 35)

    factory, core, port, receiver = factory_inventories(
        fx, "separator_unfiltered.all-crafts", SEPARATOR_ANCHOR, with_output=True
    )
    for item, amount in SEPARATOR_RESULTS.items():
        check(f"separator_unfiltered.receiver-{item}", receiver["items"].get(item, 0), amount)
    for item in SEPARATOR_RESULTS:
        check(f"separator_unfiltered.core-floor-{item}", core["items"].get(item, 0), OUTPUT_FLOOR)
    check("separator_unfiltered.core-floor-only", sorted(core["items"]), sorted(SEPARATOR_RESULTS))
    check("separator_unfiltered.core-floor-total", core["itemsTotal"], OUTPUT_FLOOR * len(SEPARATOR_RESULTS))
    check("separator_unfiltered.conserved", receiver["itemsTotal"] + core["itemsTotal"],
          OUTPUT_FLOOR * len(SEPARATOR_RESULTS) + sum(SEPARATOR_RESULTS.values()))
    check("separator_unfiltered.port-empty", port["itemsTotal"], 0)
    check("separator_unfiltered.factory-empty", factory["itemsTotal"], 0)
    check("separator_unfiltered.receiver-only-products", sorted(receiver["items"]), sorted(SEPARATOR_RESULTS))


def test_separator_filtered_output_port(fx):
    """A filtered port carries only its item; clearing it lets the other products out.

    The 99-per-kind floor is seeded before the crafts. Only lead has a matching
    filter, so only lead's produced units cross the gate and reach the receiver;
    the other produced units pile up on top of their floor in the core. Clearing
    the filter lets those excess units cross as well, exactly the produced counts.
    """
    fx.reset(48, 48)
    place_factory_structure(fx, SEPARATOR_ANCHOR, SEPARATOR, output=True, output_filter="lead")
    check("separator_filtered.formed", core_state(fx)["formed"], True)
    check(
        "separator_filtered.filter-is-lead",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        "lead",
    )

    fx.set(
        SEPARATOR_ANCHOR[0],
        SEPARATOR_ANCHOR[1],
        liquids={"slag": SEPARATOR_SLAG},
        fields={"seed": SEPARATOR_SEED},
    )
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={item: OUTPUT_FLOOR for item in SEPARATOR_RESULTS})
    fx.tick(SEPARATOR_TICKS)

    factory, core, port, receiver = factory_inventories(
        fx, "separator_filtered.all-crafts", SEPARATOR_ANCHOR, with_output=True
    )
    check("separator_filtered.receiver-lead", receiver["items"].get("lead", 0), SEPARATOR_RESULTS["lead"])
    for item in ("copper", "graphite", "titanium"):
        check(f"separator_filtered.receiver-keeps-{item}", receiver["items"].get(item, 0), 0)
        check(f"separator_filtered.core-{item}", core["items"].get(item, 0),
              OUTPUT_FLOOR + SEPARATOR_RESULTS[item])
    check("separator_filtered.core-lead", core["items"].get("lead", 0), OUTPUT_FLOOR)
    check("separator_filtered.port-lead-drained", port["items"].get("lead", 0), 0)
    check("separator_filtered.factory-empty", factory["itemsTotal"], 0)

    # Clearing the whitelist lets the products that waited in the core travel
    # through the same port to the receiver.
    fx.set(OUTPUT[0], OUTPUT[1], fields={"filter": None})
    check(
        "separator_filtered.filter-cleared",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        None,
    )
    fx.tick(30)
    factory, core, port, receiver = factory_inventories(
        fx, "separator_filtered.cleared", SEPARATOR_ANCHOR, with_output=True
    )
    for item, amount in SEPARATOR_RESULTS.items():
        check(f"separator_filtered.cleared-receiver-{item}", receiver["items"].get(item, 0), amount)
    for item in SEPARATOR_RESULTS:
        check(f"separator_filtered.cleared-core-floor-{item}", core["items"].get(item, 0), OUTPUT_FLOOR)
    check("separator_filtered.cleared-core-floor-total", core["itemsTotal"],
          OUTPUT_FLOOR * len(SEPARATOR_RESULTS))
    check("separator_filtered.cleared-port-empty", port["itemsTotal"], 0)
    check("separator_filtered.cleared-factory-empty", factory["itemsTotal"], 0)


def test_separator_capacity_and_rate(fx):
    """Full core keeps products in the separator; freeing room collects one per tick."""
    fx.reset(48, 48)
    place_factory_structure(fx, SEPARATOR_ANCHOR, SEPARATOR, output=False)
    check("separator_capacity.formed", core_state(fx)["formed"], True)

    # The core is full for the two product kinds the first three crafts make;
    # the products themselves still come from the vanilla random recipe.
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 200, "lead": 200})
    fx.set(
        SEPARATOR_ANCHOR[0],
        SEPARATOR_ANCHOR[1],
        liquids={"slag": SEPARATOR_SLAG},
        fields={"seed": SEPARATOR_SEED},
    )
    fx.tick(105)

    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    print(
        f"OBS separator_capacity.core-full factory={factory['items']} core={core['items']}"
    )
    check("separator_capacity.three-crafts", factory["fields"]["seed"], SEPARATOR_SEED + 3)
    check("separator_capacity.lead-stays-in-factory", factory["items"].get("lead", 0), 1)
    check("separator_capacity.copper-stays-in-factory", factory["items"].get("copper", 0), 2)
    check("separator_capacity.core-copper-stays-full", core["items"].get("copper", 0), 200)
    check("separator_capacity.core-lead-stays-full", core["items"].get("lead", 0), 200)

    # Free exactly two copper slots in the core. One item has to move on each
    # tick; lead stays put because its slot is still full.
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 198})
    fx.tick(1)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    print(
        f"OBS separator_capacity.after-one-tick factory={factory['items']} core={core['items']}"
    )
    check("separator_capacity.one-collected-per-tick", core["items"].get("copper", 0), 199)
    check("separator_capacity.factory-copper-after-one", factory["items"].get("copper", 0), 1)
    check("separator_capacity.copper-conserved-first", core["items"].get("copper", 0) + factory["items"].get("copper", 0), 200)
    check("separator_capacity.lead-still-in-factory", factory["items"].get("lead", 0), 1)
    check("separator_capacity.core-lead-still-full", core["items"].get("lead", 0), 200)

    fx.tick(1)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    print(
        f"OBS separator_capacity.after-two-ticks factory={factory['items']} core={core['items']}"
    )
    check("separator_capacity.second-collected", core["items"].get("copper", 0), 200)
    check("separator_capacity.factory-copper-empty", factory["items"].get("copper", 0), 0)
    check("separator_capacity.copper-conserved-second", core["items"].get("copper", 0) + factory["items"].get("copper", 0), 200)
    check("separator_capacity.seed-unchanged-by-collection", factory["fields"]["seed"], SEPARATOR_SEED + 3)
    check("separator_capacity.only-input-and-full-left", factory["itemsTotal"], 1)


def test_disassembler_collects_all_products(fx):
    """The 3x3 disassembler's products reach the core and an output port, not its scrap."""
    fx.reset(48, 48)
    place_factory_structure(fx, DISASSEMBLER_ANCHOR, DISASSEMBLER, output=False)
    check("disassembler.formed", core_state(fx)["formed"], True)

    # scrap is the real item input and coal is an unrelated non-product item held
    # by the factory: neither may be collected as an output.
    fx.set(
        DISASSEMBLER_ANCHOR[0],
        DISASSEMBLER_ANCHOR[1],
        items={"scrap": 20, "coal": 2},
        liquids={"slag": DISASSEMBLER_SLAG},
        fields={"seed": DISASSEMBLER_SEED},
    )
    fx.tick(DISASSEMBLER_TICKS)
    factory = fx.building(DISASSEMBLER_ANCHOR[0], DISASSEMBLER_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    print(f"OBS disassembler.after-crafts factory={factory['items']} core={core['items']}")
    check("disassembler.seed-after-crafts", factory["fields"]["seed"], DISASSEMBLER_SEED + DISASSEMBLER_CRAFTS)
    for item, amount in DISASSEMBLER_RESULTS.items():
        check(f"disassembler.core-{item}", core["items"].get(item, 0), amount)
    check("disassembler.core-no-scrap", core["items"].get("scrap", 0), 0)
    check("disassembler.core-no-coal", core["items"].get("coal", 0), 0)
    check("disassembler.core-only-products", sorted(core["items"]), sorted(DISASSEMBLER_RESULTS))
    check("disassembler.scrap-kept", factory["items"].get("scrap", 0), 8)
    check("disassembler.coal-kept", factory["items"].get("coal", 0), 2)

    # Stop further crafting so this second phase observes only the existing
    # products being routed through the port to the adjacent container.
    fx.set(DISASSEMBLER_ANCHOR[0], DISASSEMBLER_ANCHOR[1], items={"scrap": 0})
    # Route-phase fixture: seed each produced amount above a 99-per-kind floor.
    # Collection itself was asserted above; this phase observes only routing,
    # which lets exactly the produced amount out and leaves the floor in the core.
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1],
           items={item: OUTPUT_FLOOR + amount for item, amount in DISASSEMBLER_RESULTS.items()})
    fx.place(OUTPUT[0], OUTPUT[1], ITEM_OUTPUT)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)
    check("disassembler.output-formed", core_state(fx)["formed"], True)
    fx.tick(30)
    factory, core, port, receiver = factory_inventories(
        fx, "disassembler.output", DISASSEMBLER_ANCHOR, with_output=True
    )
    for item, amount in DISASSEMBLER_RESULTS.items():
        check(f"disassembler.receiver-{item}", receiver["items"].get(item, 0), amount)
    check("disassembler.receiver-no-scrap", receiver["items"].get("scrap", 0), 0)
    check("disassembler.receiver-no-coal", receiver["items"].get("coal", 0), 0)
    check("disassembler.receiver-only-products", sorted(receiver["items"]), sorted(DISASSEMBLER_RESULTS))
    for item in DISASSEMBLER_RESULTS:
        check(f"disassembler.routed-core-floor-{item}", core["items"].get(item, 0), OUTPUT_FLOOR)
    check("disassembler.routed-core-floor-total", core["itemsTotal"],
          OUTPUT_FLOOR * len(DISASSEMBLER_RESULTS))
    check("disassembler.routed-conserved", receiver["itemsTotal"] + core["itemsTotal"],
          OUTPUT_FLOOR * len(DISASSEMBLER_RESULTS) + sum(DISASSEMBLER_RESULTS.values()))
    check("disassembler.routed-port-empty", port["itemsTotal"], 0)
    check("disassembler.coal-still-kept", factory["items"].get("coal", 0), 2)


# task #35: the core only hands a kind to an output port once the core itself
# holds half of its per-kind capacity. The four cases below observe the 99/100
# boundary, the internal consumer first, a port that already has stock, and a
# full core with a blocked-then-recovering port.
ITEM_GATE = 100
SILICON = "silicon"
SILICON_SMELTER = "silicon-smelter"

# 10x10 structure: a 6x6 interior holds a 2x2 silicon smelter (producer) and a
# 3x3 surge smelter (consumer of silicon), with an unfiltered output port on
# the top band and a container against it.
INTERNAL_ORIGIN = (4, 4)
INTERNAL_SIZE = 10
INTERNAL_CORE_ANCHOR = (4, 7)
INTERNAL_PRODUCER = (6, 6)   # silicon smelter 2x2, occupies 6..7 x 6..7
INTERNAL_CONSUMER = (10, 10) # surge smelter 3x3 centre, occupies 9..11 x 9..11
INTERNAL_OUTPUT = (9, 4)
INTERNAL_RECEIVER = (9, 2)


def place_item_internal_structure(fx):
    """Places the producer, the consumer, the output port and the receiver."""
    for dx in range(INTERNAL_SIZE):
        for dy in range(INTERNAL_SIZE):
            if dx < 2 or dy < 2 or dx >= INTERNAL_SIZE - 2 or dy >= INTERNAL_SIZE - 2:
                fx.place(INTERNAL_ORIGIN[0] + dx, INTERNAL_ORIGIN[1] + dy, SHELL)
    fx.place(INTERNAL_CORE_ANCHOR[0], INTERNAL_CORE_ANCHOR[1], CORE)
    fx.place(INTERNAL_PRODUCER[0], INTERNAL_PRODUCER[1], SILICON_SMELTER)
    fx.place(INTERNAL_CONSUMER[0], INTERNAL_CONSUMER[1], SURGE_SMELTER)
    fx.place(INTERNAL_OUTPUT[0], INTERNAL_OUTPUT[1], ITEM_OUTPUT)
    fx.place(INTERNAL_RECEIVER[0], INTERNAL_RECEIVER[1], CONTAINER)
    fx.tick(1)


def item_internal_inventories(fx, label):
    """Prints and returns the core, producer, consumer, port and receiver items."""
    core = fx.building(INTERNAL_CORE_ANCHOR[0], INTERNAL_CORE_ANCHOR[1])["items"]
    producer = fx.building(INTERNAL_PRODUCER[0], INTERNAL_PRODUCER[1])["items"]
    consumer = fx.building(INTERNAL_CONSUMER[0], INTERNAL_CONSUMER[1])["items"]
    port = port_state(fx, INTERNAL_OUTPUT)["items"]
    receiver = fx.building(INTERNAL_RECEIVER[0], INTERNAL_RECEIVER[1])["items"]
    print(
        f"OBS {label} core={core} producer={producer} factory={consumer} "
        f"port={port} receiver={receiver}"
    )
    return core, producer, consumer, port, receiver


def place_item_output_pair(fx):
    """Bare structure with the standard output port and a second one on the top band."""
    place_bare(fx)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_OUTPUT)
    fx.tick(1)


def test_item_output_threshold(fx):
    """Items: 99 stay in the core, 100 moves one and a second port cannot take more.

    The core counts each kind against its own 200-item capacity, so the gate is
    100. The stock is checked live before every move: 99 sends nothing to an
    empty unfiltered port, 100 sends exactly one item and leaves 99, and 101 can
    give one to each of two ports before it also lands on 99.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("item_threshold.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 99})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_threshold.below-99-port-empty", out.get("copper", 0), 0)
    check("item_threshold.below-99-core-kept", core.get("copper", 0), 99)
    fx.tick(5)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_threshold.below-99-still-port-empty", out.get("copper", 0), 0)
    check("item_threshold.below-99-still-core-kept", core.get("copper", 0), 99)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 100})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_threshold.at-100-port-one", out.get("copper", 0), 1)
    check("item_threshold.at-100-core-99", core.get("copper", 0), 99)
    fx.tick(3)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_threshold.after-move-stops-port", out.get("copper", 0), 1)
    check("item_threshold.after-move-stops-core", core.get("copper", 0), 99)

    # one kind at 99 does not open the gate for itself, nor does another kind at
    # 100 close the gate for the kinds that are above it
    fx.reset(48, 48)
    place_item_output_pair(fx)
    check("item_threshold.pair-formed", core_state(fx)["formed"], True)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 99, "lead": 100})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    first = port_state(fx, INPUT_A)["items"]
    second = port_state(fx, OUTPUT)["items"]
    check("item_threshold.kind-copper-stays", core.get("copper", 0), 99)
    check("item_threshold.kind-copper-no-port", first.get("copper", 0) + second.get("copper", 0), 0)
    check("item_threshold.kind-lead-moves", core.get("lead", 0), 99)
    check("item_threshold.kind-lead-one-move", first.get("lead", 0) + second.get("lead", 0), 1)

    # two unfiltered ports contend for one kind at exactly 100: only one takes
    fx.reset(48, 48)
    place_item_output_pair(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 100})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    first = port_state(fx, INPUT_A)["items"]
    second = port_state(fx, OUTPUT)["items"]
    check("item_threshold.contention-first-port-takes", first.get("copper", 0), 1)
    check("item_threshold.contention-second-port-idle", second.get("copper", 0), 0)
    check("item_threshold.contention-core-99", core.get("copper", 0), 99)

    # at 101 the first move leaves 100, so the second port may also take one;
    # the stock then falls to 99 and a third port would have to wait
    fx.reset(48, 48)
    place_item_output_pair(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 101})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    check("item_threshold.above-101-first-port", port_state(fx, INPUT_A)["items"].get("copper", 0), 1)
    check("item_threshold.above-101-second-port", port_state(fx, OUTPUT)["items"].get("copper", 0), 1)
    check("item_threshold.above-101-core-99", core.get("copper", 0), 99)


def test_item_output_internal_first(fx):
    """Items: an interior consumer takes the available stock before the output port.

    The surge smelter consumes silicon; the silicon smelter produces it. In the
    first half no production adds stock, so the smelter's one-item feed leaves
    the core at 99 and the unfiltered port gets nothing. In the second half the
    producer holds one silicon: the feed still happens first (100 -> 99), the
    collect step then puts that product into the core (99 -> 100), and only then
    may the route step hand one item to the port (100 -> 99).
    """
    fx.reset(48, 48)
    place_item_internal_structure(fx)
    check("item_internal.no-surplus-formed", core_state(fx)["formed"], True)

    fx.set(INTERNAL_CORE_ANCHOR[0], INTERNAL_CORE_ANCHOR[1], items={SILICON: 100})
    fx.tick(1)
    core, producer, consumer, port, receiver = item_internal_inventories(fx, "item_internal.no-surplus.tick1")
    check("item_internal.no-surplus-factory-first", consumer.get(SILICON, 0), 1)
    check("item_internal.no-surplus-core-after-feed", core.get(SILICON, 0), 99)
    check("item_internal.no-surplus-producer", producer.get(SILICON, 0), 0)
    check("item_internal.no-surplus-port", port.get(SILICON, 0), 0)
    check("item_internal.no-surplus-receiver", receiver.get(SILICON, 0), 0)

    fx.tick(1)
    core, producer, consumer, port, receiver = item_internal_inventories(fx, "item_internal.no-surplus.tick2")
    check("item_internal.no-surplus-factory-keeps-taking", consumer.get(SILICON, 0), 2)
    check("item_internal.no-surplus-core-keeps-feeding", core.get(SILICON, 0), 98)
    check("item_internal.no-surplus-port-stays-empty", port.get(SILICON, 0), 0)
    check("item_internal.no-surplus-receiver-stays-empty", receiver.get(SILICON, 0), 0)
    check("item_internal.no-surplus-conserved",
          core.get(SILICON, 0) + producer.get(SILICON, 0) + consumer.get(SILICON, 0)
          + port.get(SILICON, 0) + receiver.get(SILICON, 0), 100)

    fx.reset(48, 48)
    place_item_internal_structure(fx)
    check("item_internal.surplus-formed", core_state(fx)["formed"], True)
    fx.set(INTERNAL_CORE_ANCHOR[0], INTERNAL_CORE_ANCHOR[1], items={SILICON: 100})
    # one tick's worth of output already in the producer; the craft itself is not
    # what this case observes, the collect step is
    fx.set(INTERNAL_PRODUCER[0], INTERNAL_PRODUCER[1], items={SILICON: 1})
    fx.tick(1)
    core, producer, consumer, port, receiver = item_internal_inventories(fx, "item_internal.surplus.tick1")
    check("item_internal.surplus-factory-first", consumer.get(SILICON, 0), 1)
    check("item_internal.surplus-core-after-feed-and-collect", core.get(SILICON, 0), 99)
    check("item_internal.surplus-producer-drained", producer.get(SILICON, 0), 0)
    # the port pushes the item on to the container in the same tick
    check("item_internal.surplus-port", port.get(SILICON, 0), 0)
    check("item_internal.surplus-receiver", receiver.get(SILICON, 0), 1)
    check("item_internal.surplus-conserved",
          core.get(SILICON, 0) + producer.get(SILICON, 0) + consumer.get(SILICON, 0)
          + port.get(SILICON, 0) + receiver.get(SILICON, 0), 101)

    fx.tick(1)
    core, producer, consumer, port, receiver = item_internal_inventories(fx, "item_internal.surplus.tick2")
    check("item_internal.surplus-factory-keeps-taking", consumer.get(SILICON, 0), 2)
    check("item_internal.surplus-core-keeps-feeding", core.get(SILICON, 0), 98)
    check("item_internal.surplus-port-remains-empty", port.get(SILICON, 0), 0)
    check("item_internal.surplus-receiver-keeps", receiver.get(SILICON, 0), 1)
    check("item_internal.surplus-conserved-later",
          core.get(SILICON, 0) + producer.get(SILICON, 0) + consumer.get(SILICON, 0)
          + port.get(SILICON, 0) + receiver.get(SILICON, 0), 101)


def test_item_output_port_stock_below_threshold(fx):
    """Items: a port's own stock keeps pushing while the core is below the gate.

    The port starts with 20 copper and the core with 99. Ten ticks push half the
    port's stock to the adjacent container at the old one-per-tick rate without
    any help from the core. Raising the core to 100 then lets one new item in;
    the port pushes it on to the container in the same tick and the core is 99
    again.
    """
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)
    check("item_port_stock.formed", core_state(fx)["formed"], True)

    fx.set(OUTPUT[0], OUTPUT[1], items={"copper": 20})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 99})
    fx.tick(10)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    check("item_port_stock.pushed-while-core-below", receiver.get("copper", 0), 10)
    check("item_port_stock.port-kept", out.get("copper", 0), 10)
    check("item_port_stock.core-not-sent", core.get("copper", 0), 99)

    fx.tick(10)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    check("item_port_stock.all-pushed", receiver.get("copper", 0), 20)
    check("item_port_stock.port-empty", out.get("copper", 0), 0)
    check("item_port_stock.core-still-99", core.get("copper", 0), 99)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 100})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    check("item_port_stock.core-resumes-at-gate", core.get("copper", 0), 99)
    check("item_port_stock.port-receives-and-pushes-in-tick", out.get("copper", 0), 0)
    check("item_port_stock.receiver-gets-after-gate", receiver.get("copper", 0), 21)

    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    check("item_port_stock.core-below-gate-again", core.get("copper", 0), 99)
    check("item_port_stock.port-stays-empty", out.get("copper", 0), 0)
    check("item_port_stock.receiver-stays", receiver.get("copper", 0), 21)


def test_item_output_core_full_and_blocked_recovery(fx):
    """Items: a 200-per-kind core, a full port and a receiver that opens again.

    A full container refuses both kinds, so the 200-per-kind core fills the
    50-per-kind port and keeps 150. Draining the container lets the port push
    again; the core refills it only while the core holds at least 100, stopping
    at 99. Each kind conserves its 200 after the external drain.
    """
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)
    check("item_core_full.formed", core_state(fx)["formed"], True)

    fx.set(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], items={"copper": 300, "lead": 300})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 200, "lead": 200})
    fx.tick(60)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    for item in ("copper", "lead"):
        check(f"item_core_full.{item}-port-full", out.get(item, 0), 50)
        check(f"item_core_full.{item}-core-left", core.get(item, 0), 150)
        check(f"item_core_full.{item}-receiver-still-full", receiver.get(item, 0), 300)
        check(f"item_core_full.{item}-conserved", out.get(item, 0) + core.get(item, 0) + receiver.get(item, 0), 500)

    fx.tick(5)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_core_full.blocked-core-stays", core.get("copper", 0), 150)
    check("item_core_full.blocked-port-stays-full", out.get("copper", 0), 50)

    # external drain: the 300-per-kind seed leaves the experiment, the port and
    # the core carry on with the 200 each that were in the core and port
    fx.set(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], items={"copper": 0, "lead": 0})
    fx.tick(200)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    for item in ("copper", "lead"):
        check(f"item_core_full.{item}-recovered-receiver", receiver.get(item, 0), 101)
        check(f"item_core_full.{item}-recovered-port-empty", out.get(item, 0), 0)
        check(f"item_core_full.{item}-recovered-core-99", core.get(item, 0), 99)
        check(f"item_core_full.{item}-recovered-conserved",
              receiver.get(item, 0) + out.get(item, 0) + core.get(item, 0), 200)
