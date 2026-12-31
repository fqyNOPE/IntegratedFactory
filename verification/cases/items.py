"""Item routing and output filtering of an integrated factory (tasks #7, #17, #26, #31, #34, #35, #37).

A formed structure has one cache, the core, and this module observes each leg of
the path from the game side:

* a neighbour pushes items into an item input port, up to 20 of each item;
* task #37 and #48: an item input port hands a held kind to the core only while
  the live core stock of that kind is below ``itemCapacity / 2 - 1`` (below 49
  of 100). One move fills whatever room is left up to 49, so one tick can move
  a whole 20-item port but never reaches 50. A blocked kind waits in the port
  without stopping another kind or another port, and the stock is read again
  before every move;
* #48: every path moves the whole allowed batch in one tick. The core pulls all
  of each held kind that fits its cache, splits it among the interior factories
  that consume and accept it (an equal share with remainder in fixed order,
  and unused shares passed on), collects every produced item that fits, and
  hands each output port its remaining per-kind room. An empty filter accepts
  every item and a filter is a whitelist, including for items already cached in
  the port when the filter changes;
* task #35 with #48 batching: the core hands an item kind to an output port only
  while its own stock of that kind is at least half of its 100-per-kind
  capacity, i.e. 50, re-checked before every port. One delivery is as large as
  the port's remaining per-kind room, so starting at 50 an empty port receives
  20 and the core is at 30, below the gate for every later port of that tick. A
  kind at 49 stays in the core even when the port is empty and unfiltered. The
  port's own push of what it already holds does not depend on the core's stock;
* the core cache holds 100 of each item, not 100 items in total.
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
cases ``item_filter_change.*`` and ``item_filter_switch_back.*`` and the input
ceiling cases ``item_input_cap.*``. Every case starts with ``fx.reset(...)``, so
no case observes the world left by an earlier one.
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
# a router pushes one item every 8 ticks. The port holds 20 of each item, so the
# 21st item of each kind must stay in its router instead of being stacked on top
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
# both factories are seeded one item past the 100-per-kind core capacity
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
    """A first alloy waits below the 50 gate; seeding 50 fills the unfiltered port's 20-kind room in one tick."""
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
    # task #35: one produced alloy is below the 50-per-kind threshold, so it waits in the core
    check("item_output.produced-below-threshold-core", core.get("surge-alloy", 0), 1)
    check("item_output.produced-below-threshold-port", out["items"].get("surge-alloy", 0), 0)

    # #48: reaching the threshold (half of 100) lets the whole port room move in
    # one tick; from 50 the unfiltered port takes its 20-per-kind capacity and
    # leaves the core at 30, below the gate
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"surge-alloy": 50})
    fx.tick(1)
    out = port_state(fx, OUTPUT, fields=("filter",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    check("item_output", out["items"].get("surge-alloy", 0), 20)
    check("item_output.core-after-delivery", core.get("surge-alloy", 0), 30)
    check("item_output.ports-empty", port_state(fx, INPUT_A)["itemsTotal"] +
          port_state(fx, INPUT_B)["itemsTotal"], 0)

    # #48: a container against the port observes the outgoing direction in one
    # tick: the port's whole 20-per-kind stock is pushed until it is empty
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.set(OUTPUT[0], OUTPUT[1], items={"surge-alloy": 20})
    fx.tick(1)

    pushed = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"].get("surge-alloy", 0)
    check("item_output.push-batch", pushed, 20)
    check("item_output.kept", port_state(fx, OUTPUT)["items"].get("surge-alloy", 0), 0)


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
    observed by the filter regression. Under #48 batching one move fills the
    port's 20-per-kind room: 59 copper leaves 20 cached and 39 in the core, and
    64 lead leaves 20 cached and 44 in the core.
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
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 59})
    fx.tick(12)
    port, receiver = filter_observation(fx, f"{prefix}.copper-blocked")
    check(f"{prefix}.copper-cached-while-blocked", port["items"].get("copper", 0), 20)
    check(f"{prefix}.receiver-full-copper", receiver.get("copper", 0), 300)
    check(f"{prefix}.copper-core-below-threshold",
          fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("copper", 0), 39)

    fx.config(OUTPUT[0], OUTPUT[1], "lead")
    check(
        f"{prefix}.filter-is-lead",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        "lead",
    )
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"lead": 64})
    fx.tick(16)
    port, receiver = filter_observation(fx, f"{prefix}.lead-blocked")
    check(f"{prefix}.copper-kept-while-blocked", port["items"].get("copper", 0), 20)
    check(f"{prefix}.lead-cached-while-blocked", port["items"].get("lead", 0), 20)
    check(f"{prefix}.receiver-full-lead", receiver.get("lead", 0), 300)
    check(f"{prefix}.lead-core-below-threshold",
          fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("lead", 0), 44)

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
    check("item_filter_change.next-output-allows-lead", receiver.get("lead", 0), 20)
    check("item_filter_change.next-output-keeps-copper-in-port", port["items"].get("copper", 0), 20)
    check("item_filter_change.next-output-lead-in-port", port["items"].get("lead", 0), 0)

    # The whole filtered lead stock was delivered in one batch; copper remains
    # cached and the old kind does not leak while the new one drains.
    fx.tick(5)
    port, receiver = filter_observation(fx, "item_filter_change.six-cycles")
    check("item_filter_change.lead-batch", receiver.get("lead", 0), 20)
    check("item_filter_change.copper-retained-six-cycles", port["items"].get("copper", 0), 20)
    check("item_filter_change.only-lead-delivered-six-cycles", receiver.get("copper", 0), 0)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    # Both kinds sit below the gate in the core: no new supply reaches
    # the port once the receiver is open, but that sub-threshold stock is not voided.
    check("item_filter_change.no-new-supply-core-copper", core.get("copper", 0), 39)
    check("item_filter_change.no-new-supply-core-lead", core.get("lead", 0), 44)

    # Supply stays paused under the lead filter before the filter is cleared.
    fx.tick(4)
    port, receiver = filter_observation(fx, "item_filter_change.supply-paused")
    check("item_filter_change.paused-lead-kept", receiver.get("lead", 0), 20)
    check("item_filter_change.paused-copper-stays", port["items"].get("copper", 0), 20)
    check("item_filter_change.paused-lead-port", port["items"].get("lead", 0), 0)
    check("item_filter_change.paused-total-copper", port["items"].get("copper", 0) + receiver.get("copper", 0), 20)
    check("item_filter_change.paused-total-lead", port["items"].get("lead", 0) + receiver.get("lead", 0), 20)

    # The fixture can configure a named item but has no UI clear action; setting
    # the live filter field to None establishes the same unfiltered state that
    # configClear produces. Both cached kinds must then be pushed again.
    fx.set(OUTPUT[0], OUTPUT[1], fields={"filter": None})
    check(
        "item_filter_change.filter-cleared",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        None,
    )
    fx.tick(1)
    port, receiver = filter_observation(fx, "item_filter_change.filter-cleared")
    check("item_filter_change.clear-allows-copper", receiver.get("copper", 0), 20)
    check("item_filter_change.clear-allows-lead", receiver.get("lead", 0), 20)
    check("item_filter_change.clear-copper-batch", port["items"].get("copper", 0), 0)
    check("item_filter_change.clear-lead-batch", port["items"].get("lead", 0), 0)
    check("item_filter_change.clear-total-copper", port["items"].get("copper", 0) + receiver.get("copper", 0), 20)
    check("item_filter_change.clear-total-lead", port["items"].get("lead", 0) + receiver.get("lead", 0), 20)

    fx.tick(8)
    port, receiver = filter_observation(fx, "item_filter_change.unfiltered-drained")
    check("item_filter_change.unfiltered-port-empty", port["itemsTotal"], 0)
    check("item_filter_change.unfiltered-all-copper", receiver.get("copper", 0), 20)
    check("item_filter_change.unfiltered-all-lead", receiver.get("lead", 0), 20)


def test_item_filter_switch_back(fx):
    """Switching lead back to copper resumes only copper output (task #31 control)."""
    cache_copper_and_lead_with_blocked_receiver(fx, "item_filter_switch_back")

    # With the receiver open and the filter still lead, the whole lead stock is
    # delivered in one batch and all copper stays cached in the port.
    fx.tick(8)
    port, receiver = filter_observation(fx, "item_filter_switch_back.lead-eight-cycles")
    check("item_filter_switch_back.before-switch-lead", receiver.get("lead", 0), 20)
    check("item_filter_switch_back.before-switch-no-copper", receiver.get("copper", 0), 0)
    check("item_filter_switch_back.before-switch-copper-port", port["items"].get("copper", 0), 20)
    check("item_filter_switch_back.before-switch-lead-port", port["items"].get("lead", 0), 0)

    fx.config(OUTPUT[0], OUTPUT[1], "copper")
    check(
        "item_filter_switch_back.filter-is-copper",
        port_state(fx, OUTPUT, fields=("filter",))["fields"]["filter"],
        "copper",
    )
    fx.tick(1)
    port, receiver = filter_observation(fx, "item_filter_switch_back.copper-first-output")
    check("item_filter_switch_back.next-output-copper", receiver.get("copper", 0), 20)
    check("item_filter_switch_back.next-output-lead-stays", receiver.get("lead", 0), 20)
    check("item_filter_switch_back.next-output-keeps-lead-in-port", port["items"].get("lead", 0), 0)

    fx.tick(2)
    port, receiver = filter_observation(fx, "item_filter_switch_back.copper-after-three-ticks")
    check("item_filter_switch_back.copper-continues", receiver.get("copper", 0), 20)
    check("item_filter_switch_back.copper-drained", port["items"].get("copper", 0), 0)
    check("item_filter_switch_back.lead-remains-delivered", port["items"].get("lead", 0), 0)
    check("item_filter_switch_back.lead-not-pushed-again", receiver.get("lead", 0), 20)
    check("item_filter_switch_back.total-copper", port["items"].get("copper", 0) + receiver.get("copper", 0), 20)
    check("item_filter_switch_back.total-lead", port["items"].get("lead", 0) + receiver.get("lead", 0), 20)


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
    a craft without the other two ingredients, so each kind accumulates. Under
    #48 batching both kinds move all ten items in the first tick. Before the fix
    only copper moved while it existed.
    """
    fx.reset(48, 48)
    place_and_scan(fx)
    check("item_input_multi.formed", core_state(fx)["formed"], True)

    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 10, "lead": 10})
    fx.tick(5)

    smelter = fx.building(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1])
    check("item_input_multi.copper-early", smelter["items"].get("copper", 0), 10)
    check("item_input_multi.lead-early", smelter["items"].get("lead", 0), 10)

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

    The port has no neighbour, so it only collects; under #48 each kind arrives
    as one batch filling the port's 20-per-kind capacity and leaves the other 50
    in the core.
    """
    fx.reset(48, 48)
    place_bare(fx)
    check("item_output_multi_route.formed", core_state(fx)["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 70, "lead": 70})
    fx.tick(5)

    out = port_state(fx, OUTPUT)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_multi_route.copper-early", out["items"].get("copper", 0), 20)
    check("item_output_multi_route.lead-early", out["items"].get("lead", 0), 20)
    check("item_output_multi_route.copper-early-core", core["items"].get("copper", 0), 50)
    check("item_output_multi_route.lead-early-core", core["items"].get("lead", 0), 50)

    # the port counts each kind separately, so both kinds reach their own 20
    fx.tick(55)
    out = port_state(fx, OUTPUT)
    check("item_output_multi_route.copper-late", out["items"].get("copper", 0), 20)
    check("item_output_multi_route.lead-late", out["items"].get("lead", 0), 20)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("item_output_multi_route.copper-kept", core["items"].get("copper", 0), 50)
    check("item_output_multi_route.lead-kept", core["items"].get("lead", 0), 50)
    check("item_output_multi_route.conserved",
          out["items"].get("copper", 0) + core["items"].get("copper", 0), 70)
    check("item_output_multi_route.conserved-lead",
          out["items"].get("lead", 0) + core["items"].get("lead", 0), 70)


def test_item_output_multi_push(fx):
    """An unfiltered output port pushes every held item to an accepting neighbour in one tick."""
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)

    fx.set(OUTPUT[0], OUTPUT[1], items={"copper": 20, "lead": 20})
    fx.tick(1)

    container = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])
    check("item_output_multi_push.copper", container["items"].get("copper", 0), 20)
    check("item_output_multi_push.lead", container["items"].get("lead", 0), 20)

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
    """A nearly full core collects the whole room from the first press once (task #17, #48).

    The core holds 98 graphite of its 100-per-kind limit, and each press holds
    10. The first press in tile order hands over both free slots as one batch and
    the second keeps its stock; the 2x2 press is still collected once per tick,
    and nothing is created or voided.
    """
    fx.reset(48, 48)
    place_item_supply_structure(fx)
    check("item_collect.two-formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_PRESS_A[0], SUPPLY_PRESS_A[1], items={GRAPHITE: 10})
    fx.set(SUPPLY_PRESS_B[0], SUPPLY_PRESS_B[1], items={GRAPHITE: 10})
    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], items={GRAPHITE: 98})
    fx.tick(1)

    a, b = held(fx, SUPPLY_PRESS_A, GRAPHITE), held(fx, SUPPLY_PRESS_B, GRAPHITE)
    core = fx.building(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1])["items"].get(GRAPHITE, 0)
    print(f"OBS item_collect.two a={a} b={b} core={core}")
    check("item_collect.a-batch-room", a, 8)
    check("item_collect.b-kept-when-core-full", b, 10)
    check("item_collect.core-full", core, 100)
    # neither the router nor a full core may create or void an item
    check("item_collect.conserved", a + b + core, 118)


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
# task #35: one item below the core's 50-per-kind output threshold. Seeding this
# floor before the craft lets each produced item cross the gate and be exported
# while the floor itself stays in the core.
OUTPUT_FLOOR = 49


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

    The same 49-per-kind floor sits in the core before the crafts. The first
    product of each kind raises it to 50 in the collect step, so the route step
    hands the port's whole 20-per-kind room to the unfiltered port in one batch;
    the core then sits below the gate again and keeps the rest. The receiver
    therefore gets 20 of every product kind and the core keeps 29 plus the
    number of that kind the separator produced.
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
        check(f"separator_unfiltered.receiver-{item}", receiver["items"].get(item, 0), 20)
    for item in SEPARATOR_RESULTS:
        check(f"separator_unfiltered.core-kept-{item}", core["items"].get(item, 0),
              29 + SEPARATOR_RESULTS[item])
    check("separator_unfiltered.core-only-products", sorted(core["items"]), sorted(SEPARATOR_RESULTS))
    check("separator_unfiltered.core-total", core["itemsTotal"],
          29 * len(SEPARATOR_RESULTS) + sum(SEPARATOR_RESULTS.values()))
    check("separator_unfiltered.conserved", receiver["itemsTotal"] + core["itemsTotal"],
          OUTPUT_FLOOR * len(SEPARATOR_RESULTS) + sum(SEPARATOR_RESULTS.values()))
    check("separator_unfiltered.port-empty", port["itemsTotal"], 0)
    check("separator_unfiltered.factory-empty", factory["itemsTotal"], 0)
    check("separator_unfiltered.receiver-only-products", sorted(receiver["items"]), sorted(SEPARATOR_RESULTS))


def test_separator_filtered_output_port(fx):
    """A filtered port carries only its item; clearing it lets the other products out.

    The 49-per-kind floor is seeded before the crafts. Only lead has a matching
    filter, so only lead crosses the gate: its first produced unit brings it to
    50, one 20-item batch goes to the receiver, and the core keeps 33 after all
    four leads. The other kinds pile up on top of their floor in the core.
    Clearing the filter lets each kind that reached 50 (copper, graphite,
    titanium) send one more 20-item batch; lead is then below the gate and stays.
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
    check("separator_filtered.receiver-lead", receiver["items"].get("lead", 0), 20)
    for item in ("copper", "graphite", "titanium"):
        check(f"separator_filtered.receiver-keeps-{item}", receiver["items"].get(item, 0), 0)
        check(f"separator_filtered.core-{item}", core["items"].get(item, 0),
              OUTPUT_FLOOR + SEPARATOR_RESULTS[item])
    check("separator_filtered.core-lead", core["items"].get("lead", 0),
          OUTPUT_FLOOR + SEPARATOR_RESULTS["lead"] - 20)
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
        check(f"separator_filtered.cleared-receiver-{item}", receiver["items"].get(item, 0), 20)
    for item in ("copper", "graphite", "titanium"):
        check(f"separator_filtered.cleared-core-{item}", core["items"].get(item, 0),
              OUTPUT_FLOOR + SEPARATOR_RESULTS[item] - 20)
    check("separator_filtered.cleared-core-lead", core["items"].get("lead", 0),
          OUTPUT_FLOOR + SEPARATOR_RESULTS["lead"] - 20)
    check("separator_filtered.cleared-core-total", core["itemsTotal"],
          OUTPUT_FLOOR * len(SEPARATOR_RESULTS) + sum(SEPARATOR_RESULTS.values()) - 80)
    check("separator_filtered.cleared-port-empty", port["itemsTotal"], 0)
    check("separator_filtered.cleared-factory-empty", factory["itemsTotal"], 0)


def test_separator_capacity_and_rate(fx):
    """Full core keeps products in the separator; freeing room collects the whole batch in one tick."""
    fx.reset(48, 48)
    place_factory_structure(fx, SEPARATOR_ANCHOR, SEPARATOR, output=False)
    check("separator_capacity.formed", core_state(fx)["formed"], True)

    # The core is full for the two product kinds the first three crafts make;
    # the products themselves still come from the vanilla random recipe.
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 100, "lead": 100})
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
    check("separator_capacity.core-copper-stays-full", core["items"].get("copper", 0), 100)
    check("separator_capacity.core-lead-stays-full", core["items"].get("lead", 0), 100)

    # Free exactly two copper slots in the core. Both copper items move in one
    # batch on the next tick; lead stays put because its slot is still full.
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 98})
    fx.tick(1)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    print(
        f"OBS separator_capacity.after-one-tick factory={factory['items']} core={core['items']}"
    )
    check("separator_capacity.whole-batch-collected", core["items"].get("copper", 0), 100)
    check("separator_capacity.factory-copper-after-one", factory["items"].get("copper", 0), 0)
    check("separator_capacity.copper-conserved-first", core["items"].get("copper", 0) + factory["items"].get("copper", 0), 100)
    check("separator_capacity.lead-still-in-factory", factory["items"].get("lead", 0), 1)
    check("separator_capacity.core-lead-still-full", core["items"].get("lead", 0), 100)

    fx.tick(1)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1], fields=("seed",))
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    print(
        f"OBS separator_capacity.after-two-ticks factory={factory['items']} core={core['items']}"
    )
    check("separator_capacity.second-tick-core-stays-full", core["items"].get("copper", 0), 100)
    check("separator_capacity.factory-copper-empty", factory["items"].get("copper", 0), 0)
    check("separator_capacity.copper-conserved-second", core["items"].get("copper", 0) + factory["items"].get("copper", 0), 100)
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
    # Route-phase fixture: seed each produced amount above a 49-per-kind floor.
    # Collection itself was asserted above; this phase observes only routing.
    # Each kind is at least 50, so the unfiltered port takes its 20-item batch in
    # one tick and the core drops below the gate, keeping 29 plus the produced
    # amount.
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
    for item in DISASSEMBLER_RESULTS:
        check(f"disassembler.receiver-{item}", receiver["items"].get(item, 0), 20)
    check("disassembler.receiver-no-scrap", receiver["items"].get("scrap", 0), 0)
    check("disassembler.receiver-no-coal", receiver["items"].get("coal", 0), 0)
    check("disassembler.receiver-only-products", sorted(receiver["items"]), sorted(DISASSEMBLER_RESULTS))
    for item in DISASSEMBLER_RESULTS:
        check(f"disassembler.routed-core-kept-{item}", core["items"].get(item, 0),
              OUTPUT_FLOOR + DISASSEMBLER_RESULTS[item] - 20)
    check("disassembler.routed-core-total", core["itemsTotal"],
          OUTPUT_FLOOR * len(DISASSEMBLER_RESULTS) + sum(DISASSEMBLER_RESULTS.values()) - 80)
    check("disassembler.routed-conserved", receiver["itemsTotal"] + core["itemsTotal"],
          OUTPUT_FLOOR * len(DISASSEMBLER_RESULTS) + sum(DISASSEMBLER_RESULTS.values()))
    check("disassembler.routed-port-empty", port["itemsTotal"], 0)
    check("disassembler.coal-still-kept", factory["items"].get("coal", 0), 2)


# task #35: the core only hands a kind to an output port once the core itself
# holds half of its per-kind capacity. The four cases below observe the 49/50
# boundary, the internal consumer first, a port that already has stock, and a
# full core with a blocked-then-recovering port.
ITEM_GATE = 50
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


def test_item_output_internal_first(fx):
    """Items: an interior consumer takes the available stock before the output port.

    The surge smelter consumes silicon; the silicon smelter produces it. In the
    first half no production adds stock, so the smelter's feed fills its whole
    20-item room and leaves the core at 30, below the gate: the unfiltered port
    gets nothing. In the second half the producer holds one silicon: feed first
    (50 -> 30), collect then adds that product (30 -> 31), and the route step
    still cannot cross the 50 gate, so nothing reaches the port.
    """
    fx.reset(48, 48)
    place_item_internal_structure(fx)
    check("item_internal.no-surplus-formed", core_state(fx)["formed"], True)

    fx.set(INTERNAL_CORE_ANCHOR[0], INTERNAL_CORE_ANCHOR[1], items={SILICON: 50})
    fx.tick(1)
    core, producer, consumer, port, receiver = item_internal_inventories(fx, "item_internal.no-surplus.tick1")
    check("item_internal.no-surplus-factory-first", consumer.get(SILICON, 0), 20)
    check("item_internal.no-surplus-core-after-feed", core.get(SILICON, 0), 30)
    check("item_internal.no-surplus-producer", producer.get(SILICON, 0), 0)
    check("item_internal.no-surplus-port", port.get(SILICON, 0), 0)
    check("item_internal.no-surplus-receiver", receiver.get(SILICON, 0), 0)

    fx.tick(1)
    core, producer, consumer, port, receiver = item_internal_inventories(fx, "item_internal.no-surplus.tick2")
    check("item_internal.no-surplus-factory-keeps-taking", consumer.get(SILICON, 0), 20)
    check("item_internal.no-surplus-core-keeps-feeding", core.get(SILICON, 0), 30)
    check("item_internal.no-surplus-port-stays-empty", port.get(SILICON, 0), 0)
    check("item_internal.no-surplus-receiver-stays-empty", receiver.get(SILICON, 0), 0)
    check("item_internal.no-surplus-conserved",
          core.get(SILICON, 0) + producer.get(SILICON, 0) + consumer.get(SILICON, 0)
          + port.get(SILICON, 0) + receiver.get(SILICON, 0), 50)

    fx.reset(48, 48)
    place_item_internal_structure(fx)
    check("item_internal.surplus-formed", core_state(fx)["formed"], True)
    fx.set(INTERNAL_CORE_ANCHOR[0], INTERNAL_CORE_ANCHOR[1], items={SILICON: 50})
    # one tick's worth of output already in the producer; the craft itself is not
    # what this case observes, the collect step is
    fx.set(INTERNAL_PRODUCER[0], INTERNAL_PRODUCER[1], items={SILICON: 1})
    fx.tick(1)
    core, producer, consumer, port, receiver = item_internal_inventories(fx, "item_internal.surplus.tick1")
    check("item_internal.surplus-factory-first", consumer.get(SILICON, 0), 20)
    check("item_internal.surplus-core-after-feed-and-collect", core.get(SILICON, 0), 31)
    check("item_internal.surplus-producer-drained", producer.get(SILICON, 0), 0)
    # the collected unit only lifts the core to 31, so the port stays empty
    check("item_internal.surplus-port", port.get(SILICON, 0), 0)
    check("item_internal.surplus-receiver", receiver.get(SILICON, 0), 0)
    check("item_internal.surplus-conserved",
          core.get(SILICON, 0) + producer.get(SILICON, 0) + consumer.get(SILICON, 0)
          + port.get(SILICON, 0) + receiver.get(SILICON, 0), 51)

    fx.tick(1)
    core, producer, consumer, port, receiver = item_internal_inventories(fx, "item_internal.surplus.tick2")
    check("item_internal.surplus-factory-keeps-taking", consumer.get(SILICON, 0), 20)
    check("item_internal.surplus-core-keeps-feeding", core.get(SILICON, 0), 31)
    check("item_internal.surplus-port-remains-empty", port.get(SILICON, 0), 0)
    check("item_internal.surplus-receiver-keeps", receiver.get(SILICON, 0), 0)
    check("item_internal.surplus-conserved-later",
          core.get(SILICON, 0) + producer.get(SILICON, 0) + consumer.get(SILICON, 0)
          + port.get(SILICON, 0) + receiver.get(SILICON, 0), 51)


def test_item_output_port_stock_below_threshold(fx):
    """Items: a port's own stock keeps pushing while the core is below the gate.

    The port starts with its full 20 copper and the core with 49. One tick
    pushes the whole port stock to the adjacent container without any help from
    the core. Raising the core to 50 then lets the port's whole 20-item room in;
    the port pushes that on to the container and the core is 30, below the gate.
    """
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)
    check("item_port_stock.formed", core_state(fx)["formed"], True)

    fx.set(OUTPUT[0], OUTPUT[1], items={"copper": 20})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 49})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    check("item_port_stock.pushed-while-core-below", receiver.get("copper", 0), 20)
    check("item_port_stock.port-kept", out.get("copper", 0), 0)
    check("item_port_stock.core-not-sent", core.get("copper", 0), 49)

    fx.tick(10)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    check("item_port_stock.all-pushed", receiver.get("copper", 0), 20)
    check("item_port_stock.port-empty", out.get("copper", 0), 0)
    check("item_port_stock.core-still-49", core.get("copper", 0), 49)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 50})
    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    check("item_port_stock.core-resumes-at-gate", core.get("copper", 0), 30)
    check("item_port_stock.port-receives-and-pushes-in-tick", out.get("copper", 0), 0)
    check("item_port_stock.receiver-gets-after-gate", receiver.get("copper", 0), 40)

    fx.tick(1)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    check("item_port_stock.core-below-gate-again", core.get("copper", 0), 30)
    check("item_port_stock.port-stays-empty", out.get("copper", 0), 0)
    check("item_port_stock.receiver-stays", receiver.get("copper", 0), 40)


def test_item_output_core_full_and_blocked_recovery(fx):
    """Items: a 100-per-kind core, a full port and a receiver that opens again.

    A full container refuses both kinds, so the 100-per-kind core fills the
    20-per-kind port and keeps 80. Draining the container lets the port push
    again; under #48 batching each refill is a 20-item batch while the core is
    at least 50, so the initial port stock plus batches take the core 80 -> 60
    -> 40. Each kind conserves its 100 after the external drain.
    """
    fx.reset(48, 48)
    place_bare(fx)
    fx.place(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], CONTAINER)
    fx.tick(1)
    check("item_core_full.formed", core_state(fx)["formed"], True)

    fx.set(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], items={"copper": 300, "lead": 300})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 100, "lead": 100})
    fx.tick(60)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    for item in ("copper", "lead"):
        check(f"item_core_full.{item}-port-full", out.get(item, 0), 20)
        check(f"item_core_full.{item}-core-left", core.get(item, 0), 80)
        check(f"item_core_full.{item}-receiver-still-full", receiver.get(item, 0), 300)
        check(f"item_core_full.{item}-conserved", out.get(item, 0) + core.get(item, 0) + receiver.get(item, 0), 400)

    fx.tick(5)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    check("item_core_full.blocked-core-stays", core.get("copper", 0), 80)
    check("item_core_full.blocked-port-stays-full", out.get("copper", 0), 20)

    # external drain: the 300-per-kind seed leaves the experiment, the port and
    # the core carry on with the 100 each that were in the core and port
    fx.set(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1], items={"copper": 0, "lead": 0})
    fx.tick(200)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"]
    out = port_state(fx, OUTPUT)["items"]
    receiver = fx.building(CONTAINER_ANCHOR[0], CONTAINER_ANCHOR[1])["items"]
    for item in ("copper", "lead"):
        check(f"item_core_full.{item}-recovered-receiver", receiver.get(item, 0), 60)
        check(f"item_core_full.{item}-recovered-port-empty", out.get(item, 0), 0)
        check(f"item_core_full.{item}-recovered-core-40", core.get(item, 0), 40)
        check(f"item_core_full.{item}-recovered-conserved",
              receiver.get(item, 0) + out.get(item, 0) + core.get(item, 0), 100)


# task #37: an item input port stops once the live core stock of that kind
# reaches 49, one below the 50 output gate. A 2x2 graphite-press fits the 4x4
# interior of the 8x8 frame; its default per-kind capacity is 10 and it consumes
# coal, so seeding it with 9 makes the next factory feed observable in two ticks.
INPUT_CAP = 49
INPUT_CAP_PRESS_SEED = 9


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


def test_item_input_cap_refill_boundary(fx):
    """From 48 exactly one item enters; with two ports only one of them supplies it.

    The first tick moves the port's only copper to the core (48 -> 49). Restocking
    the port does not let another item enter while the core stays at 49. With two
    input ports holding one copper each and the core at 48, the live stock is read
    again after the first move, so the second port keeps its item and the core
    ends at 49 instead of crossing the output gate.
    """
    fx.reset(48, 48)
    place_input_cap_structure(fx)
    check("item_input_cap.refill-formed", core_state(fx)["formed"], True)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 48})
    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 1})
    fx.tick(1)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.from-48")
    check("item_input_cap.from-48-core-49", core.get("copper", 0), INPUT_CAP)
    check("item_input_cap.from-48-port-empty", a.get("copper", 0), 0)
    check("item_input_cap.from-48-output-empty", out.get("copper", 0), 0)
    check("item_input_cap.from-48-receiver-empty", receiver.get("copper", 0), 0)

    # Refill the port after the core has reached 49: the next tick must not take
    # another item while the input side is the only source.
    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 3})
    fx.tick(1)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.at-49-restocked")
    check("item_input_cap.at-49-no-refill-core", core.get("copper", 0), INPUT_CAP)
    check("item_input_cap.at-49-no-refill-port", a.get("copper", 0), 3)
    check("item_input_cap.at-49-no-refill-output", out.get("copper", 0), 0)
    check("item_input_cap.at-49-no-refill-receiver", receiver.get("copper", 0), 0)
    fx.tick(1)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.at-49-restocked-second")
    check("item_input_cap.at-49-stays-core", core.get("copper", 0), INPUT_CAP)
    check("item_input_cap.at-49-stays-port", a.get("copper", 0), 3)

    fx.reset(48, 48)
    place_input_cap_structure(fx)
    check("item_input_cap.two-inputs-formed", core_state(fx)["formed"], True)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 48})
    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 1})
    fx.set(INPUT_B[0], INPUT_B[1], items={"copper": 1})
    fx.tick(1)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.two-inputs")
    acount, bcount = a.get("copper", 0), b.get("copper", 0)
    check("item_input_cap.two-inputs-core-49", core.get("copper", 0), INPUT_CAP)
    check("item_input_cap.two-inputs-total-1", acount + bcount, 1)
    check("item_input_cap.two-inputs-one-retains", sorted([acount, bcount]), [0, 1])
    check("item_input_cap.two-inputs-output-empty", out.get("copper", 0), 0)
    check("item_input_cap.two-inputs-receiver-empty", receiver.get("copper", 0), 0)
    check("item_input_cap.two-inputs-conserved",
          core.get("copper", 0) + acount + bcount + out.get("copper", 0)
          + receiver.get("copper", 0), 50)


def test_item_input_cap_output_gate(fx):
    """The 50 gate sends a whole 20-item batch first; input cannot then refill to 50.

    With the core at 50 and the input port holding 5, the deposit step refuses
    because the live stock is not below 49. The route step fills the unfiltered
    port's 20-item room, which pushes it to the container in the same tick, and
    the core drops to 30. On the next tick the deposit step may refill it only
    to 49 (the 5 port items all fit), so the core stays below the 50 gate and
    nothing more is sent.

    A copper stock stuck at 49 does not block lead in the same port. Lead starts
    at 0 and reaches 49 in one tick, while copper and its 5 port items stay put
    on the input side.
    """
    fx.reset(48, 48)
    place_input_cap_structure(fx)
    check("item_input_cap.at-50-formed", core_state(fx)["formed"], True)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": ITEM_GATE})
    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 5})
    fx.tick(1)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.at-50-first-tick")
    check("item_input_cap.at-50-first-tick-core-30", core.get("copper", 0), 30)
    check("item_input_cap.at-50-first-tick-input-kept", a.get("copper", 0), 5)
    check("item_input_cap.at-50-first-tick-port-empty", out.get("copper", 0), 0)
    check("item_input_cap.at-50-first-tick-receiver-20", receiver.get("copper", 0), 20)

    fx.tick(10)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.at-50-later")
    check("item_input_cap.at-50-later-core-35", core.get("copper", 0), 35)
    check("item_input_cap.at-50-later-input-drained", a.get("copper", 0), 0)
    check("item_input_cap.at-50-later-port-empty", out.get("copper", 0), 0)
    check("item_input_cap.at-50-later-receiver-20", receiver.get("copper", 0), 20)
    check("item_input_cap.at-50-conserved",
          core.get("copper", 0) + a.get("copper", 0) + b.get("copper", 0)
          + out.get("copper", 0) + receiver.get("copper", 0), 55)

    fx.reset(48, 48)
    place_input_cap_structure(fx)
    check("item_input_cap.other-kind-formed", core_state(fx)["formed"], True)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": INPUT_CAP})
    fx.set(INPUT_A[0], INPUT_A[1], items={"copper": 5, "lead": 50})
    fx.tick(60)
    core, a, b, out, receiver, _ = input_cap_inventory(fx, "item_input_cap.other-kind")
    check("item_input_cap.blocked-copper-core-49", core.get("copper", 0), INPUT_CAP)
    check("item_input_cap.blocked-copper-port-keeps-5", a.get("copper", 0), 5)
    check("item_input_cap.other-lead-core-49", core.get("lead", 0), INPUT_CAP)
    check("item_input_cap.other-lead-port-keeps-1", a.get("lead", 0), 1)
    check("item_input_cap.other-kinds-output-empty", sum(out.values()), 0)
    check("item_input_cap.other-kinds-receiver-empty",
          sum(receiver.values()), 0)
    check("item_input_cap.other-copper-conserved",
          core.get("copper", 0) + a.get("copper", 0) + b.get("copper", 0)
          + out.get("copper", 0) + receiver.get("copper", 0), 54)
    check("item_input_cap.other-lead-conserved",
          core.get("lead", 0) + a.get("lead", 0) + b.get("lead", 0)
          + out.get("lead", 0) + receiver.get("lead", 0), 50)


def test_item_input_cap_internal_consumer(fx):
    """An internal consumer lowers the core, then the port refills it to 49 only.

    The graphite-press consumes coal and is seeded with 9 of its 10-item
    capacity. From core 49 the deposit step refuses, the feed step gives one coal
    to the press and the core drops to 48. On the next tick the deposit step sees
    48, refills the core to 49 and the press is full, so the coal stays at 49 in
    the core and the input port keeps 4. Nothing goes to the unfiltered output
    port or its container; the 63 coal of the three seeded inventories is conserved.
    """
    fx.reset(48, 48)
    place_input_cap_structure(fx, GRAPHITE_PRESS, SMELTER_ANCHOR)
    check("item_input_cap.consumer-formed", core_state(fx)["formed"], True)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={COAL: INPUT_CAP})
    fx.set(INPUT_A[0], INPUT_A[1], items={COAL: 5})
    fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], items={COAL: INPUT_CAP_PRESS_SEED})
    fx.tick(1)
    core, a, b, out, receiver, factory = input_cap_inventory(
        fx, "item_input_cap.consumer-first-tick", SMELTER_ANCHOR
    )
    check("item_input_cap.consumer-core-drops-48", core.get(COAL, 0), 48)
    check("item_input_cap.consumer-input-held-5", a.get(COAL, 0), 5)
    check("item_input_cap.consumer-factory-10", factory.get(COAL, 0), 10)
    check("item_input_cap.consumer-output-empty", out.get(COAL, 0), 0)
    check("item_input_cap.consumer-receiver-empty", receiver.get(COAL, 0), 0)
    check("item_input_cap.consumer-conserved",
          core.get(COAL, 0) + a.get(COAL, 0) + b.get(COAL, 0) + factory.get(COAL, 0)
          + out.get(COAL, 0) + receiver.get(COAL, 0), 63)

    fx.tick(1)
    core, a, b, out, receiver, factory = input_cap_inventory(
        fx, "item_input_cap.consumer-refill", SMELTER_ANCHOR
    )
    check("item_input_cap.consumer-refill-core-49", core.get(COAL, 0), INPUT_CAP)
    check("item_input_cap.consumer-refill-input-4", a.get(COAL, 0), 4)
    check("item_input_cap.consumer-refill-factory-10", factory.get(COAL, 0), 10)
    check("item_input_cap.consumer-refill-output-empty", out.get(COAL, 0), 0)
    check("item_input_cap.consumer-refill-receiver-empty", receiver.get(COAL, 0), 0)
    check("item_input_cap.consumer-refill-conserved",
          core.get(COAL, 0) + a.get(COAL, 0) + b.get(COAL, 0) + factory.get(COAL, 0)
          + out.get(COAL, 0) + receiver.get(COAL, 0), 63)

    fx.tick(3)
    core, a, b, out, receiver, factory = input_cap_inventory(
        fx, "item_input_cap.consumer-stays", SMELTER_ANCHOR
    )
    check("item_input_cap.consumer-stays-core-49", core.get(COAL, 0), INPUT_CAP)
    check("item_input_cap.consumer-stays-input-4", a.get(COAL, 0), 4)
    check("item_input_cap.consumer-stays-factory-10", factory.get(COAL, 0), 10)
    check("item_input_cap.consumer-stays-output-empty", out.get(COAL, 0), 0)
    check("item_input_cap.consumer-stays-receiver-empty", receiver.get(COAL, 0), 0)


def test_item_input_cap_factory_collection(fx):
    """Factory products still cross the collection path, reach 50 and leave in a batch.

    A real separator craft with the fixed seed produces its first lead after 35
    ticks. The core floor is 49 lead and the item input port holds 5 lead: the
    deposit and route steps both stay still. When the separator's lead is
    collected the core rises to 50, the route step fills the unfiltered port's
    20-item room and the port pushes it to the adjacent container. The core is
    at 30, and on the following tick the input port's 5 lead move in because the
    core is below 49, bringing it to 35. The input ceiling did not cap factory
    collection, and all 55 lead is conserved.
    """
    fx.reset(48, 48)
    place_factory_structure(fx, SEPARATOR_ANCHOR, SEPARATOR, output=True)
    fx.place(INPUT_A[0], INPUT_A[1], ITEM_INPUT)
    fx.place(INPUT_B[0], INPUT_B[1], ITEM_INPUT)
    fx.tick(1)
    check("item_input_cap.factory-output-formed", core_state(fx)["formed"], True)

    fx.set(
        SEPARATOR_ANCHOR[0],
        SEPARATOR_ANCHOR[1],
        liquids={"slag": SEPARATOR_SLAG},
        fields={"seed": SEPARATOR_SEED},
    )
    fx.set(INPUT_A[0], INPUT_A[1], items={"lead": 5})
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"lead": INPUT_CAP})
    fx.tick(35)
    factory = fx.building(SEPARATOR_ANCHOR[0], SEPARATOR_ANCHOR[1])
    check("item_input_cap.factory-output-first-craft", factory["items"].get("lead", 0), 1)
    check("item_input_cap.factory-output-before-collect-core",
          fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("lead", 0), INPUT_CAP)

    fx.tick(1)
    core, a, b, out, receiver, factory = input_cap_inventory(
        fx, "item_input_cap.factory-output", SEPARATOR_ANCHOR
    )
    check("item_input_cap.factory-output-collected-core-30", core.get("lead", 0), 30)
    check("item_input_cap.factory-output-input-kept-5", a.get("lead", 0), 5)
    check("item_input_cap.factory-output-port-empty", out.get("lead", 0), 0)
    check("item_input_cap.factory-output-receiver-20", receiver.get("lead", 0), 20)
    check("item_input_cap.factory-output-factory-empty", factory.get("lead", 0), 0)
    check("item_input_cap.factory-output-conserved",
          core.get("lead", 0) + a.get("lead", 0) + b.get("lead", 0) + factory.get("lead", 0)
          + out.get("lead", 0) + receiver.get("lead", 0), 55)

    fx.tick(2)
    core, a, b, out, receiver, factory = input_cap_inventory(
        fx, "item_input_cap.factory-output-stays", SEPARATOR_ANCHOR
    )
    check("item_input_cap.factory-output-stays-core-35", core.get("lead", 0), 35)
    check("item_input_cap.factory-output-stays-input-0", a.get("lead", 0), 0)
    check("item_input_cap.factory-output-stays-receiver-20", receiver.get("lead", 0), 20)
    check("item_input_cap.factory-output-stays-port-empty", out.get("lead", 0), 0)
    check("item_input_cap.factory-output-stays-factory-empty", factory.get("lead", 0), 0)


# ---------------------------------------------------------------------------
# #48: no fixed per-tick throughput. Every leg moves the whole amount allowed
# by the live source stock, target room, acceptance/filter and team in one tick.
# ---------------------------------------------------------------------------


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


def test_item_collect_batch(fx):
    """#48: a multi-tile press is collected once per building for its whole allowed batch."""
    fx.reset(48, 48)
    place_item_supply_structure(fx, factories=(SUPPLY_PRESS_A,))
    check("item_collect_batch.formed", core_state(fx)["formed"], True)

    fx.set(SUPPLY_PRESS_A[0], SUPPLY_PRESS_A[1], items={GRAPHITE: 7})
    fx.tick(1)
    check("item_collect_batch.core-7", held(fx, SUPPLY_CORE_ANCHOR, GRAPHITE), 7)
    check("item_collect_batch.factory-empty", held(fx, SUPPLY_PRESS_A, GRAPHITE), 0)

    # only 3 room in the core: exactly 3 of the 10 leave the 2x2 press once in the tick
    fx.set(SUPPLY_PRESS_A[0], SUPPLY_PRESS_A[1], items={GRAPHITE: 10})
    fx.set(SUPPLY_CORE_ANCHOR[0], SUPPLY_CORE_ANCHOR[1], items={GRAPHITE: 97})
    fx.tick(1)
    check("item_collect_batch.room-core-100", held(fx, SUPPLY_CORE_ANCHOR, GRAPHITE), 100)
    check("item_collect_batch.room-factory-7", held(fx, SUPPLY_PRESS_A, GRAPHITE), 7)
    fx.tick(1)
    check("item_collect_batch.full-next-core", held(fx, SUPPLY_CORE_ANCHOR, GRAPHITE), 100)
    check("item_collect_batch.full-next-factory", held(fx, SUPPLY_PRESS_A, GRAPHITE), 7)


def test_item_shared_boundary_isolation(fx):
    """Two stacked factories sharing a band keep their own inputs and core stock."""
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
    fx.place(top_port[0], top_port[1], ITEM_INPUT)
    fx.place(bottom_port[0], bottom_port[1], ITEM_INPUT)
    fx.tick(1)
    for label, anchor, rect in (("top", top, (4, 4, 8, 8)), ("bottom", bottom, (4, 10, 8, 8))):
        state = fx.building(anchor[0], anchor[1],
                            fields=("formed", "failReason", "boundsX", "boundsY",
                                    "boundsWidth", "boundsHeight"))["fields"]
        check(f"item_shared_boundary.{label}-formed", state["formed"], True)
        check(f"item_shared_boundary.{label}-reason", state["failReason"], "NONE")
        check(f"item_shared_boundary.{label}-bounds",
              (state["boundsX"], state["boundsY"], state["boundsWidth"], state["boundsHeight"]),
              rect)

    fx.set(top_port[0], top_port[1], items={"copper": 10})
    fx.set(bottom_port[0], bottom_port[1], items={"lead": 10})
    fx.tick(1)
    top_items = fx.building(top[0], top[1])["items"]
    bottom_items = fx.building(bottom[0], bottom[1])["items"]
    check("item_shared_boundary.top-keeps-copper", top_items.get("copper", 0), 10)
    check("item_shared_boundary.top-has-no-lead", top_items.get("lead", 0), 0)
    check("item_shared_boundary.bottom-keeps-lead", bottom_items.get("lead", 0), 10)
    check("item_shared_boundary.bottom-has-no-copper", bottom_items.get("copper", 0), 0)
