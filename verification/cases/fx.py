"""Transfer, glow and ambient effect counters of an integrated factory (issues #27, #49, #50, #51).

The three visuals of this task are client-only, but their *emissions* are
observable state of the core, so the throttle rule can be asserted headless:

* every successful move between the core and an interior factory emits at most
  one effect per ``(core, target building, direction)`` every 8 ticks for items
  and every 30 ticks for liquids; the two directions and the two target
  buildings count separately, and the throttle state is dropped by a rescan;
* the item window is measured on the core's own unscaled ``fxTick`` (one per
  ``updateTile``), so a real ``Building.applyBoost`` that raises ``timeScale``
  above 1 must not shorten it: 80 continuously moving ticks still give exactly
  10 item effects per key, while the boosted factory's own production delta is
  still faster than an identical unboosted control. The old 6-tick window gave
  14 effects over the same 80 ticks, which is what the Before run of #49 shows;
* the counters are incremented even though headless has no renderer, which is
  exactly what lets this module observe them. Ambient motes are the exception:
  they need a renderer, so they stay at zero here and are asserted in the client
  probe instead;
* #50/#51: each core has one 32-slot feed pool and a separate 32-slot collect
  pool, so up to 64 transfer effects may be alive on one core. Within one
  direction items and liquids still share that direction's 32 slots. The live
  counts are reconstructed separately for feed and collect from the per-tick
  emission deltas using the real Effect lifetimes (12 ticks for a feed, 16 for
  a collect) and the same unscaled clock; the tests cover each direction's
  saturation, both orders of filling the pools, simultaneous 64, independent
  expiry, refusal without spending the throttle, shared classes, per-core
  isolation, rescan independence, boost lifetime and reload ownership;
* nothing about the counters changes routing, so every other headless assertion
  keeps passing unchanged.

The continuous supply idiom of #49 hands the core one feed item and the factory
one collectable output *on every tick*, so a real move happens on every tick and
the emission count is decided by the throttle alone, never by a sparse supply
batch. The older one-batch-per-window idiom is kept only for the unformed and
liquid cases, whose assertions do not measure the item window.

    python verification/run.py fx

must exit 0 and print ``PASS fx_item_feed``, ``PASS fx_item_collect``,
``PASS fx_item_window.*``, ``PASS fx_two_factories``, ``PASS fx_unformed.*``,
``PASS fx_boost_item.*``, ``PASS fx_boost_production.*`` and
``PASS fx_liquid.*``.
"""

import zipfile

from verification.lib.checks import check, check_true
from verification.lib.fixture import MOD_JAR

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
CORE = PREFIX + "factory-core"

SURGE_SMELTER = "surge-smelter"
ELECTROLYZER = "electrolyzer"
POWER_SOURCE = "power-source"
WATER = "water"

# the four items one surge-smelter craft consumes; cycling them keeps every
# factory's per-kind room open for all 80 ticks (4 kinds x 20 capacity = 80)
INGREDIENTS = ("copper", "lead", "titanium", "silicon")
OUTPUT = "surge-alloy"

# 8x8 structure with a two-tile-thick frame, the layout of items.py and liquids.py
BAND = 2
SIZE = 8
ORIGIN = (4, 4)
# 2x2 core inside the left band; the ports are not needed for this task
CORE_ANCHOR = (4, 7)
# 3x3 factories inside the 4x4 interior
SMELTER_ANCHOR = (8, 8)
ELECTROLYZER_ANCHOR = (8, 7)
# outside the frame, adjacent to the core's lower-left tile
GENERATOR_ANCHOR = (3, 7)

# 10x10 structure: a 6x6 interior holds two non-overlapping 3x3 surge-smelters
# (anchors are their centre tiles: 6..8 and 9..11), so two throttle keys can
# move the very same item kinds on every tick
STORAGE_ORIGIN = (4, 4)
STORAGE_SIZE = 10
STORAGE_CORE_ANCHOR = (4, 7)
STORAGE_SMELTER_A = (7, 7)
STORAGE_SMELTER_B = (10, 7)

# #49: one item throttle window is 8 ticks and the spec measures 80 ticks, so
# ten windows have to fit; the old 6-tick window produced 14 effects in 80 ticks
WINDOW = 8
TICKS = 80
# exactly 10 item effects for one key in 80 continuously moving ticks
SINGLE = 10
# two independently keyed factories: 2 x 10 = 20 effects in 80 ticks
DOUBLE = 20
# the liquid window is 30 ticks, so 60 ticks carries two emissions and at most
# three around the edges; the first move of a key is always shown
LIQUID = (2, 3)

# #49 boost fixture: two identical 8x8 structures in one world, one control and
# one boosted through the game's own Building.applyBoost
BOOST_A = {"origin": (4, 4), "core": (4, 7), "factory": (8, 8)}
BOOST_B = {"origin": (16, 4), "core": (16, 7), "factory": (20, 8)}
BOOST_INTENSITY = 2.0
BOOST_DURATION = 200.0

# #50/#51: one core may have at most 32 live transfer effects per direction:
# one feed pool and one independent collect pool. A feed (Fx.itemTransfer, also
# used for liquids) lives 12 ticks and a collect (Fx.collectRay) lives 16
# ticks, measured on the same unscaled clock as the client Effect: Time.time
# advances by Time.delta, which the headless tick advances by exactly 1. A
# value emitted at tick e is alive through e + life - 1 and its direction's
# slot is free again at e + life.
CAP = 32
FEED_LIFE = 12
COLLECT_LIFE = 16

# 26x26 structure: the 6x6 interior holds 36 non-overlapping 3x3 smelters,
# more than the 32 shared slots. That is the smallest regular grid here that
# can attempt to create 36 feed effects in the same tick.
GRID_ORIGIN = (4, 4)
GRID_SIZE = 26
GRID_CORE_ANCHOR = (4, 7)
GRID_FACTORIES = tuple(
    (7 + 3 * column, 7 + 3 * row)
    for column in range(6)
    for row in range(6)
)
# ticks 0..20: saturate at 0, try again at 8 while the 12-tick feed effects
# live, wait for their expiry at 12, then check the normal 8-tick window at
# 16 and 20
GRID_TICKS = 21

# 16x16 structure with eight smelters and eight electrolyzers. All four
# transfer classes (item/liquid x feed/collect) are ready on tick 0. Items and
# liquids in each direction share that direction's 32 slots; feed and collect
# have separate pools.
MIX_ORIGIN = (4, 4)
MIX_SIZE = 16
MIX_CORE_ANCHOR = (4, 7)
MIX_FACTORIES = tuple(
    (7 + 3 * column, 7 + 3 * row)
    for column in range(4)
    for row in range(4)
)
# routingInterior is in tile order (column first); the first two columns are
# the smelters and the last two the electrolyzers
MIX_SMELTERS = tuple(anchor for anchor in MIX_FACTORIES if anchor[0] < 13)
MIX_ELECTROLYZERS = tuple(anchor for anchor in MIX_FACTORIES if anchor[0] >= 13)
MIX_TICKS = 36

# #51: all 36 slots of the 26x26 interior are factories, mixed by content:
# the first three tile columns (18 smelters) move items, the last three (18
# electrolyzers) move liquids. Each direction therefore receives 36 real
# attempts in one tick, mixed 18 item + 18 liquid, and may admit only 32.
MIXED_GRID_SMELTERS = tuple(anchor for anchor in GRID_FACTORIES if anchor[0] < 16)
MIXED_GRID_ELECTROLYZERS = tuple(anchor for anchor in GRID_FACTORIES if anchor[0] >= 16)
MIXED_GRID_TICKS = 9

# one small second structure for the per-core isolation check; placed east of
# the 26x26 grid (which ends at x=29) and still inside the 48x48 map
ISOLATION_ORIGIN = (32, 4)
ISOLATION_CORE_ANCHOR = (32, 7)
ISOLATION_FACTORY_ANCHOR = (36, 8)


def place_frame(fx, origin, size):
    """Places only the two-tile-thick shell frame."""
    for dx in range(size):
        for dy in range(size):
            if dx < BAND or dy < BAND or dx >= size - BAND or dy >= size - BAND:
                fx.place(origin[0] + dx, origin[1] + dy, SHELL)


def place_single_factory(fx, factory, anchor, power=False):
    """Places the 8x8 frame, the core and one 3x3 factory; the generator is optional."""
    place_frame(fx, ORIGIN, SIZE)
    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(anchor[0], anchor[1], factory)
    if power:
        fx.place(GENERATOR_ANCHOR[0], GENERATOR_ANCHOR[1], POWER_SOURCE)
    fx.tick(1)


def place_two_smelters(fx):
    """Places the 10x10 frame, the core and two non-overlapping surge-smelters."""
    place_frame(fx, STORAGE_ORIGIN, STORAGE_SIZE)
    fx.place(STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1], CORE)
    fx.place(STORAGE_SMELTER_A[0], STORAGE_SMELTER_A[1], SURGE_SMELTER)
    fx.place(STORAGE_SMELTER_B[0], STORAGE_SMELTER_B[1], SURGE_SMELTER)
    fx.tick(1)


def place_structure(fx, layout, power=False):
    """Places one 8x8 structure of the #49 boost fixture at its own origin."""
    origin = layout["origin"]
    place_frame(fx, origin, SIZE)
    fx.place(layout["core"][0], layout["core"][1], CORE)
    fx.place(layout["factory"][0], layout["factory"][1], SURGE_SMELTER)
    if power:
        # outside the frame, against the core's lower-left tile, as in items.py
        fx.place(origin[0] - 1, layout["core"][1], POWER_SOURCE)


def core_fields(fx):
    """Returns the core's structure state and the three visual counters."""
    return fx.building(
        CORE_ANCHOR[0], CORE_ANCHOR[1],
        fields=("formed", "feedFxEmissions", "collectFxEmissions", "ambientFxEmissions"),
    )["fields"]


def storage_fields(fx):
    """Returns the same fields of the two-factory structure's core."""
    return fx.building(
        STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1],
        fields=("formed", "feedFxEmissions", "collectFxEmissions", "ambientFxEmissions"),
    )["fields"]


def reset_counters(fx, anchor=CORE_ANCHOR):
    """Zeroes the three counters, so a case measures only its own windows."""
    fx.set(anchor[0], anchor[1], fields={
        "feedFxEmissions": 0,
        "collectFxEmissions": 0,
        "ambientFxEmissions": 0,
    })


def counters(fx, anchor):
    """Returns (feed, collect) emission counters of the core anchored at ``anchor``."""
    fields = fx.building(
        anchor[0], anchor[1], fields=("feedFxEmissions", "collectFxEmissions"),
    )["fields"]
    return fields["feedFxEmissions"], fields["collectFxEmissions"]


def scale(fx, anchor):
    """Reads the live ``timeScale`` of a building (written only by applyBoost)."""
    return fx.building(anchor[0], anchor[1], fields=("timeScale",))["fields"]["timeScale"]


def event_ticks(before, after, start):
    """Expands one tick's counter growth into zero-based tick indices."""
    return [start] * max(after - before, 0)


def move_every_tick(fx, core_anchor, factory_anchor, ticks=TICKS, feed=True, collect=True):
    """Makes a real item move happen on every tick and returns the effect ticks.

    ``feed`` seeds the next consumed ingredient into the core; ``collect`` seeds
    one produced item into the factory and clears the core's room for it. With
    ``feed`` the four ingredients rotate, so each kind fills only 20 of the
    factory's 20-per-kind room over 80 ticks and no tick runs out of room.
    Returns ``(feed_event_ticks, collect_event_ticks)``, zero-based.
    """
    feed_ticks = []
    collect_ticks = []
    previous = counters(fx, core_anchor)

    for index in range(ticks):
        items = {}
        if feed:
            items[INGREDIENTS[index % len(INGREDIENTS)]] = 1
        if collect:
            items[OUTPUT] = 0
        fx.set(core_anchor[0], core_anchor[1], items=items)
        if collect:
            fx.set(factory_anchor[0], factory_anchor[1], items={OUTPUT: 1})

        fx.tick(1)
        current = counters(fx, core_anchor)
        if feed:
            feed_ticks += event_ticks(previous[0], current[0], index)
        if collect:
            collect_ticks += event_ticks(previous[1], current[1], index)
        previous = current

    return feed_ticks, collect_ticks


def drip(fx, anchor, items, windows=10):
    """Puts one item into the core, then ticks one whole throttle window.

    Kept for the unformed/rescan and liquid cases; the item-window cases above
    never use it, because a sparse supply cannot distinguish a 6-tick from an
    8-tick throttle.
    """
    for _ in range(windows):
        fx.set(anchor[0], anchor[1], items=items)
        fx.tick(WINDOW)


def test_fx_item_feed(fx):
    """One smelter: a feed move on every tick emits exactly 10 times in 80 ticks.

    The four ingredients rotate through the core once per tick, so every tick
    the smelter really takes an item and after 80 ticks it holds 20 of each,
    never filling up early enough to hide a throttled emission. Without the
    power source the smelter never crafts, so the copper it takes is not
    consumed and the counts only come from the throttled emissions.
    """
    fx.reset(48, 48)
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR)
    state = core_fields(fx)
    check("fx_item_feed.formed", state["formed"], True)

    reset_counters(fx)
    feed_ticks, collect_ticks = move_every_tick(fx, CORE_ANCHOR, SMELTER_ANCHOR, feed=True, collect=False)

    state = core_fields(fx)
    print(f"OBS fx_item_feed feed={state['feedFxEmissions']} collect={state['collectFxEmissions']} "
          f"feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    check("fx_item_feed", state["feedFxEmissions"], SINGLE)
    check("fx_item_feed.events", feed_ticks, list(range(0, TICKS, WINDOW)))
    check("fx_item_feed.gaps", all(b - a == WINDOW for a, b in zip(feed_ticks, feed_ticks[1:])), True)
    #the collect direction has nothing to move, so its own window stays at zero
    check("fx_item_feed.collect", state["collectFxEmissions"], 0)
    #ambient motes need a renderer, which headless does not have
    check("fx_item_feed.ambient", state["ambientFxEmissions"], 0)

    #the moves themselves must still have happened: 20 of every ingredient
    #reached the smelter and the core cache is empty again
    smelter = fx.building(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1])
    for item in INGREDIENTS:
        check(f"fx_item_feed.delivered-{item}", smelter["items"].get(item, 0), TICKS // len(INGREDIENTS))
    check("fx_item_feed.core-empty", fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["itemsTotal"], 0)


def test_fx_item_collect(fx):
    """One smelter's collected output: a collect move on every tick emits 10 times in 80 ticks.

    The factory is handed one surge-alloy each tick and the core's alloy room is
    cleared again each tick, so the whole batch moves on every tick; the visual
    throttle, not a routing limit, decides how many emissions are counted.
    """
    fx.reset(48, 48)
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR)
    check("fx_item_collect.formed", core_fields(fx)["formed"], True)

    reset_counters(fx)
    feed_ticks, collect_ticks = move_every_tick(fx, CORE_ANCHOR, SMELTER_ANCHOR, feed=False, collect=True)

    state = core_fields(fx)
    print(f"OBS fx_item_collect feed={state['feedFxEmissions']} collect={state['collectFxEmissions']} "
          f"feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    check("fx_item_collect", state["collectFxEmissions"], SINGLE)
    check("fx_item_collect.events", collect_ticks, list(range(0, TICKS, WINDOW)))
    check("fx_item_collect.gaps", all(b - a == WINDOW for a, b in zip(collect_ticks, collect_ticks[1:])), True)
    check("fx_item_collect.feed", state["feedFxEmissions"], 0)

    #the item really moved: the last tick's output is in the core
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("fx_item_collect.core", core["items"].get(OUTPUT, 0), 1)


def test_fx_item_window(fx):
    """No second effect on ticks 1..7 after a shown move; the 8th tick may show it.

    The same real move is supplied on every one of the nine ticks, so a 6-tick
    throttle would already emit again on tick 6. After the feed window the
    collect direction starts on the very next tick and shows immediately: the
    two directions keep separate logs and do not consume each other's window.
    """
    fx.reset(48, 48)
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR)
    reset_counters(fx)

    # feed: the first move is shown at once, then ticks 1..7 are silent and tick 8 shows
    for index in range(WINDOW):
        fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 1})
        fx.tick(1)
        if index == 0:
            first = core_fields(fx)["feedFxEmissions"]
    before_eighth = core_fields(fx)["feedFxEmissions"]
    # index 7 was the 8th tick of the window (0..7); it must still be the first effect
    print(f"OBS fx_item_window feed first={first} before_eighth={before_eighth}")
    check("fx_item_window.feed-first", first, 1)
    check("fx_item_window.feed-before-8", before_eighth, 1)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items={"copper": 1})
    fx.tick(1)
    at_eighth = core_fields(fx)["feedFxEmissions"]
    print(f"OBS fx_item_window feed at_eighth={at_eighth}")
    check("fx_item_window.feed-at-8", at_eighth, 2)

    # collect starts right after the feed window was used: its own log is empty,
    # so the first collect move must be shown immediately
    reset_counters(fx)
    for index in range(WINDOW):
        fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], items={OUTPUT: 1})
        fx.tick(1)
        if index == 0:
            collected = core_fields(fx)["collectFxEmissions"]
    collected_before_eighth = core_fields(fx)["collectFxEmissions"]
    print(f"OBS fx_item_window collect first={collected} before_eighth={collected_before_eighth}")
    check("fx_item_window.collect-first", collected, 1)
    check("fx_item_window.collect-before-8", collected_before_eighth, 1)

    fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], items={OUTPUT: 1})
    fx.tick(1)
    collected_at_eighth = core_fields(fx)["collectFxEmissions"]
    print(f"OBS fx_item_window collect at_eighth={collected_at_eighth}")
    check("fx_item_window.collect-at-8", collected_at_eighth, 2)


def test_fx_two_factories(fx):
    """Two factories: the throttle key includes the target, so each key has its own window.

    Both smelters consume the same four ingredients. The first tick hands the
    core one copper, which only the first target takes (the reminder rule);
    from then on every tick hands it two, so both factories move the same item
    on every tick. The second target's first move is on tick 2 of the run, one
    tick after the first target just emitted, and it must emit immediately:
    that is only possible with a per-target log. Each key then fires every 8
    ticks, staggered by one tick, for 20 effects in 80 ticks.
    """
    fx.reset(48, 48)
    place_two_smelters(fx)
    check("fx_two_factories.formed", storage_fields(fx)["formed"], True)

    reset_counters(fx, STORAGE_CORE_ANCHOR)
    feed_ticks = []
    previous = storage_fields(fx)["feedFxEmissions"]
    for index in range(TICKS):
        item = INGREDIENTS[index % len(INGREDIENTS)]
        amount = 1 if index == 0 else 2
        fx.set(STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1], items={item: amount})
        fx.tick(1)
        current = storage_fields(fx)["feedFxEmissions"]
        feed_ticks += event_ticks(previous, current, index)
        previous = current

    state = storage_fields(fx)
    expected = [tick for pair in range(0, TICKS, WINDOW) for tick in (pair, pair + 1)]
    print(f"OBS fx_two_factories feed={state['feedFxEmissions']} collect={state['collectFxEmissions']} "
          f"feed_ticks={feed_ticks}")
    check("fx_two_factories", state["feedFxEmissions"], DOUBLE)
    check("fx_two_factories.collect", state["collectFxEmissions"], 0)
    check("fx_two_factories.events", feed_ticks, expected)
    #the second target is the only one that can emit at tick 1 (zero-based): the
    #first target emitted at tick 0 and is inside its 8-tick window
    check("fx_two_factories.first-target-first", feed_ticks[0], 0)
    check("fx_two_factories.second-target-first", feed_ticks[1], 1)

    #both factories really took their own item every tick: 159 items in total,
    #the first target got the extra copper, the core cache is empty
    smelter_a = fx.building(STORAGE_SMELTER_A[0], STORAGE_SMELTER_A[1])
    smelter_b = fx.building(STORAGE_SMELTER_B[0], STORAGE_SMELTER_B[1])
    check("fx_two_factories.smelter-a", smelter_a["items"].get("copper", 0), 20)
    check("fx_two_factories.smelter-b", smelter_b["items"].get("copper", 0), 19)
    check("fx_two_factories.smelter-a-total", smelter_a["itemsTotal"], 80)
    check("fx_two_factories.smelter-b-total", smelter_b["itemsTotal"], 79)
    check("fx_two_factories.still-formed", storage_fields(fx)["formed"], True)
    check("fx_two_factories.core-items", fx.building(
        STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1])["itemsTotal"], 0)


def test_fx_unformed(fx):
    """A broken frame stops the emissions; a rescan clears the window and they resume."""
    fx.reset(48, 48)
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR)
    check("fx_unformed.formed", core_fields(fx)["formed"], True)

    reset_counters(fx)
    drip(fx, CORE_ANCHOR, {"copper": 1}, windows=2)
    before = core_fields(fx)
    check_true("fx_unformed.before", before["feedFxEmissions"] >= 2)

    #one shell tile of the frame is gone, so the core reports no structure at all
    fx.remove(ORIGIN[0], ORIGIN[1])
    fx.tick(1)
    check("fx_unformed.broken", core_fields(fx)["formed"], False)
    broken = core_fields(fx)

    drip(fx, CORE_ANCHOR, {"copper": 1}, windows=10)
    stalled = core_fields(fx)
    print(f"OBS fx_unformed before={before['feedFxEmissions']} broken={broken['feedFxEmissions']} "
          f"stalled={stalled['feedFxEmissions']}")
    check("fx_unformed.stalled", stalled["feedFxEmissions"], broken["feedFxEmissions"])

    #the frame is closed again: the rescan drops the old throttle keys, so the
    #very next window emits once more
    fx.place(ORIGIN[0], ORIGIN[1], SHELL)
    fx.tick(WINDOW)
    recovered = core_fields(fx)
    check("fx_unformed.recovered-formed", recovered["formed"], True)
    check_true("fx_unformed.recovered", recovered["feedFxEmissions"] > stalled["feedFxEmissions"])


def test_fx_boost_item(fx):
    """A real applyBoost on the core and its factory must not shorten the item window.

    Two identical structures stand in one world. The second core and its
    smelter receive ``Building.applyBoost(2.0, 200)``, which must raise both
    live ``timeScale`` values above 1. Both structures still get a real feed
    move and a real collect move on every one of 80 ticks. The boosted side has
    to emit exactly like the unboosted control: 10 feed and 10 collect effects,
    at ticks 0, 8, ..., 72; the old 6-tick window emitted 14.
    """
    fx.reset(48, 48)
    place_structure(fx, BOOST_A)
    place_structure(fx, BOOST_B)
    fx.tick(1)
    check("fx_boost_item.formed-a", fx.building(BOOST_A["core"][0], BOOST_A["core"][1],
                                                fields=("formed",))["fields"]["formed"], True)
    check("fx_boost_item.formed-b", fx.building(BOOST_B["core"][0], BOOST_B["core"][1],
                                                fields=("formed",))["fields"]["formed"], True)

    reset_counters(fx, BOOST_A["core"])
    reset_counters(fx, BOOST_B["core"])

    applied_core = fx.boost(BOOST_B["core"][0], BOOST_B["core"][1], BOOST_INTENSITY, BOOST_DURATION)
    applied_factory = fx.boost(BOOST_B["factory"][0], BOOST_B["factory"][1], BOOST_INTENSITY, BOOST_DURATION)
    print(f"OBS fx_boost_item boost core={applied_core['timeScale']} factory={applied_factory['timeScale']}")
    check_true("fx_boost_item.boost-core-applied", applied_core["timeScale"] > 1)
    check_true("fx_boost_item.boost-factory-applied", applied_factory["timeScale"] > 1)

    previous = {
        "a": counters(fx, BOOST_A["core"]),
        "b": counters(fx, BOOST_B["core"]),
    }
    events = {"a-feed": [], "a-collect": [], "b-feed": [], "b-collect": []}
    for index in range(TICKS):
        item = INGREDIENTS[index % len(INGREDIENTS)]
        for layout in (BOOST_A, BOOST_B):
            fx.set(layout["core"][0], layout["core"][1], items={item: 1, OUTPUT: 0})
            fx.set(layout["factory"][0], layout["factory"][1], items={OUTPUT: 1})
        fx.tick(1)
        for key, layout in (("a", BOOST_A), ("b", BOOST_B)):
            current = counters(fx, layout["core"])
            events[f"{key}-feed"] += event_ticks(previous[key][0], current[0], index)
            events[f"{key}-collect"] += event_ticks(previous[key][1], current[1], index)
            previous[key] = current

    state_a = fx.building(BOOST_A["core"][0], BOOST_A["core"][1],
                          fields=("feedFxEmissions", "collectFxEmissions"))["fields"]
    state_b = fx.building(BOOST_B["core"][0], BOOST_B["core"][1],
                          fields=("feedFxEmissions", "collectFxEmissions"))["fields"]
    print(f"OBS fx_boost_item control feed={state_a['feedFxEmissions']} collect={state_a['collectFxEmissions']} "
          f"boosted feed={state_b['feedFxEmissions']} collect={state_b['collectFxEmissions']}")
    print(f"OBS fx_boost_item control-events={events['a-feed']} boosted-events={events['b-feed']}")

    expected = list(range(0, TICKS, WINDOW))
    check("fx_boost_item.control-feed", state_a["feedFxEmissions"], SINGLE)
    check("fx_boost_item.control-collect", state_a["collectFxEmissions"], SINGLE)
    check("fx_boost_item.boosted-feed", state_b["feedFxEmissions"], SINGLE)
    check("fx_boost_item.boosted-collect", state_b["collectFxEmissions"], SINGLE)
    check("fx_boost_item.same-feed-events", events["b-feed"], events["a-feed"])
    check("fx_boost_item.same-collect-events", events["b-collect"], events["a-collect"])
    check("fx_boost_item.boosted-feed-events", events["b-feed"], expected)
    check("fx_boost_item.boosted-collect-events", events["b-collect"], expected)

    control_core_scale = scale(fx, BOOST_A["core"])
    control_factory_scale = scale(fx, BOOST_A["factory"])
    boosted_core_scale = scale(fx, BOOST_B["core"])
    boosted_factory_scale = scale(fx, BOOST_B["factory"])
    print(f"OBS fx_boost_item scale control core={control_core_scale} factory={control_factory_scale} "
          f"boosted core={boosted_core_scale} factory={boosted_factory_scale}")
    check("fx_boost_item.control-core-scale", control_core_scale, 1.0)
    check("fx_boost_item.control-factory-scale", control_factory_scale, 1.0)
    check_true("fx_boost_item.timeScale-core", boosted_core_scale > 1)
    check_true("fx_boost_item.timeScale-factory", boosted_factory_scale > 1)

    #the moves still happened every tick on the boosted side: 80 items per factory
    boosted_factory = fx.building(BOOST_B["factory"][0], BOOST_B["factory"][1])
    check("fx_boost_item.boosted-factory-items", boosted_factory["itemsTotal"], 80)
    check("fx_boost_item.boosted-core-items", fx.building(
        BOOST_B["core"][0], BOOST_B["core"][1])["itemsTotal"], 1)


def test_fx_boost_production(fx):
    """A boosted factory still crafts faster; only the effect throttle ignores timeScale.

    Two identical powered structures get the same core seed of ingredients.
    Only the second factory receives ``applyBoost(2.0, 200)``. After 80 ticks
    the unboosted smelter has completed one craft and the boosted one two, so
    the core holds 1 vs 2 surge-alloy: its real consumption and production
    delta still scales with timeScale while the item effect window does not.
    """
    fx.reset(48, 48)
    place_structure(fx, BOOST_A, power=True)
    place_structure(fx, BOOST_B, power=True)
    fx.tick(1)
    check("fx_boost_production.formed-a", fx.building(BOOST_A["core"][0], BOOST_A["core"][1],
                                                      fields=("formed",))["fields"]["formed"], True)
    check("fx_boost_production.formed-b", fx.building(BOOST_B["core"][0], BOOST_B["core"][1],
                                                      fields=("formed",))["fields"]["formed"], True)

    seed = {"copper": 60, "lead": 80, "titanium": 40, "silicon": 60}
    for layout in (BOOST_A, BOOST_B):
        fx.set(layout["core"][0], layout["core"][1], items=seed)

    applied = fx.boost(BOOST_B["factory"][0], BOOST_B["factory"][1], BOOST_INTENSITY, BOOST_DURATION)
    check_true("fx_boost_production.apply", applied["timeScale"] > 1)
    fx.tick(TICKS)

    control_core = fx.building(BOOST_A["core"][0], BOOST_A["core"][1])
    boosted_core = fx.building(BOOST_B["core"][0], BOOST_B["core"][1])
    control_scale = scale(fx, BOOST_A["factory"])
    boosted_scale = scale(fx, BOOST_B["factory"])
    control_alloy = control_core["items"].get(OUTPUT, 0)
    boosted_alloy = boosted_core["items"].get(OUTPUT, 0)
    print(f"OBS fx_boost_production control alloy={control_alloy} items={control_core['items']} "
          f"scale={control_scale} boosted alloy={boosted_alloy} items={boosted_core['items']} "
          f"scale={boosted_scale}")
    check("fx_boost_production.control-scale", control_scale, 1.0)
    check_true("fx_boost_production.timeScale-factory", boosted_scale > 1)
    check("fx_boost_production.control-alloy", control_alloy, 1)
    check("fx_boost_production.boosted-alloy", boosted_alloy, 2)
    check_true("fx_boost_production.faster", boosted_alloy > control_alloy)
    #the extra craft also consumed more input: the boosted core has fewer
    #copper/lead/titanium/silicon left than the control that made one craft
    spent = {item: control_core["items"].get(item, 0) - boosted_core["items"].get(item, 0)
             for item in INGREDIENTS}
    print(f"OBS fx_boost_production spent={spent}")
    check("fx_boost_production.more-consumed", all(value == amount for value, amount in
                                                   zip(spent.values(), (3, 4, 2, 3))), True)


def test_fx_liquid(fx):
    """The liquid path feeds and collects through the same throttle at its own rate.

    The core holds 200 water and the electrolyzer consumes 10/60 of it per tick,
    so the feed direction has a successful move in every window once the
    factory is full. The electrolyzer also produces ozone and hydrogen, so the
    collect direction has one as well. The liquid window is 30 ticks, so 60
    ticks carry about two emissions on each side, five times fewer than the item
    path: the counters still prove the move happened, they just no longer count
    every tick of a liquid factory. #49 leaves this window untouched.
    """
    fx.reset(48, 48)
    place_single_factory(fx, ELECTROLYZER, ELECTROLYZER_ANCHOR, power=True)
    check("fx_liquid.formed", core_fields(fx)["formed"], True)

    reset_counters(fx)
    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], liquids={WATER: 200})
    fx.tick(60)

    state = core_fields(fx)
    print(f"OBS fx_liquid feed={state['feedFxEmissions']} collect={state['collectFxEmissions']}")
    check_true("fx_liquid.feed", LIQUID[0] <= state["feedFxEmissions"] <= LIQUID[1])
    check_true("fx_liquid.collect", LIQUID[0] <= state["collectFxEmissions"] <= LIQUID[1])

    #the liquid still moved: the factory holds water and the core holds the
    #produced liquids, so the counts did not replace the routing
    electrolyzer = fx.building(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1])
    check_true("fx_liquid.factory-water", electrolyzer["liquids"].get(WATER, 0) > 0)
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check_true("fx_liquid.core-products", sum(core["liquids"].values()) > 0)


# ---------------------------------------------------------------------------
# #50: at most 32 live transfer effects per core, shared by items, liquids,
# feeds and collects. The active count is reconstructed from the per-tick
# emission deltas and the two real Effect lifetimes, so the assertions use
# only fields that already exist on the baseline e1acff4 core.
# ---------------------------------------------------------------------------


def place_factories(fx, origin, size, core_anchor, layout):
    """Places a two-tile frame, one core and the ``(anchor, block)`` factories."""
    place_frame(fx, origin, size)
    fx.place(core_anchor[0], core_anchor[1], CORE)
    for anchor, block in layout:
        fx.place(anchor[0], anchor[1], block)
    fx.tick(1)


def core_state(fx, anchor):
    """Returns formed plus the three visual counters of the core at ``anchor``."""
    return fx.building(
        anchor[0], anchor[1],
        fields=("formed", "feedFxEmissions", "collectFxEmissions", "ambientFxEmissions"),
    )["fields"]


def active_at(feed_ticks, collect_ticks, tick):
    """Live transfer effects after ``tick``: 12-tick feeds and 16-tick collects.

    An event at tick ``e`` is still alive when ``e <= tick < e + lifetime``; it
    is released before admission at ``e + lifetime``. This is the same
    lifetime arithmetic the client Effect implements with ``Time.delta``.
    """
    return (
        sum(1 for event in feed_ticks if tick - FEED_LIFE < event <= tick)
        + sum(1 for event in collect_ticks if tick - COLLECT_LIFE < event <= tick)
    )


def active_series(feed_ticks, collect_ticks, ticks):
    """The live transfer-effect count after every tick of the run."""
    return [active_at(feed_ticks, collect_ticks, tick) for tick in range(ticks)]


def active_feed_at(feed_ticks, tick):
    """Live feed effects after ``tick``: a 12-tick slot, independent of collect."""
    return sum(1 for event in feed_ticks if tick - FEED_LIFE < event <= tick)


def active_collect_at(collect_ticks, tick):
    """Live collect effects after ``tick``: a 16-tick slot, independent of feed."""
    return sum(1 for event in collect_ticks if tick - COLLECT_LIFE < event <= tick)


def direction_active_series(feed_ticks, collect_ticks, ticks):
    """Returns the separate live feed and collect counts after every tick."""
    return (
        [active_feed_at(feed_ticks, tick) for tick in range(ticks)],
        [active_collect_at(collect_ticks, tick) for tick in range(ticks)],
    )


def record_step(fx, anchor, index, feed_ticks, collect_ticks, previous):
    """Ticks once and appends this tick's real feed and collect emissions."""
    fx.tick(1)
    current = counters(fx, anchor)
    feed_ticks += event_ticks(previous[0], current[0], index)
    collect_ticks += event_ticks(previous[1], current[1], index)
    return current


def grid_layout(block=SURGE_SMELTER):
    """The 36-factory layout of the 26x26 saturation structure."""
    return [(anchor, block) for anchor in GRID_FACTORIES]


def run_cap_feed_schedule(fx, anchor=GRID_CORE_ANCHOR):
    """Saturates one core with 36 feed attempts, then probes the refused key.

    Tick 0 hands the core 36 copper so all 36 smelters really take one item and
    try to feed. Tick 8 hands it one copper: only the first smelter takes it
    and its item window (last shown at tick 0) is ready again. The 12-tick
    feed effects are still alive, so a correct cap refuses that attempt without
    touching its throttle. Tick 12 hands it one copper again: the tick-0
    effects expire before admission, so the same still-ready key must show at
    once. Ticks 16 and 20 prove the ordinary 8-tick window then resumes (16 is
    too early, 20 is the next legal tick).
    """
    seeds = {0: len(GRID_FACTORIES), 8: 1, 12: 1, 16: 1, 20: 1}
    feed_ticks = []
    collect_ticks = []
    previous = counters(fx, anchor)
    for index in range(GRID_TICKS):
        fx.set(anchor[0], anchor[1], items={"copper": seeds.get(index, 0)})
        fx.tick(1)
        current = counters(fx, anchor)
        feed_ticks += event_ticks(previous[0], current[0], index)
        collect_ticks += event_ticks(previous[1], current[1], index)
        previous = current
    return feed_ticks, collect_ticks


def test_fx_cap_reject_keeps_throttle(fx):
    """The 33rd..36th feed attempts are refused and do not spend their window.

    On the unfixed baseline the core emits all 36 feed effects at tick 0
    (36 live > 32); tick 8 then shows the first smelter's next effect and the
    tick-12 probe stays silent because that rejected attempt refreshed the
    throttle. With the cap, tick 8 is silent, tick 12 shows the key at once
    (rejection at 8 did not mark its log), and the 8-tick window is intact at
    16/20. All 40 copper items still reach the smelters: five are on the first
    one, one on every other one, and none is left in the core.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    check("fx_cap_throttle.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    feed_ticks, collect_ticks = run_cap_feed_schedule(fx)
    active = active_series(feed_ticks, collect_ticks, GRID_TICKS)
    print(f"OBS fx_cap_throttle feed_ticks={feed_ticks} collect_ticks={collect_ticks} active={active}")
    check("fx_cap_throttle.max-active", max(active), CAP)
    check("fx_cap_throttle.reaches-cap", CAP in active, True)
    check("fx_cap_throttle.tick0", feed_ticks.count(0), CAP)
    check("fx_cap_throttle.full-other-direction", collect_ticks, [])
    check("fx_cap_throttle.rejected-at-8", feed_ticks.count(8), 0)
    check("fx_cap_throttle.released-at-12", feed_ticks.count(12), 1)
    check("fx_cap_throttle.throttled-at-16", feed_ticks.count(16), 0)
    check("fx_cap_throttle.window-restored-at-20", feed_ticks.count(20), 1)
    check("fx_cap_throttle.total", (len(feed_ticks), len(collect_ticks)), (34, 0))

    amounts = [
        fx.building(anchor[0], anchor[1])["items"].get("copper", 0)
        for anchor in GRID_FACTORIES
    ]
    print(f"OBS fx_cap_throttle copper first={amounts[0]} rest={sorted(set(amounts[1:]))} total={sum(amounts)}")
    check("fx_cap_throttle.moved-total", sum(amounts), 40)
    check("fx_cap_throttle.moved-first", amounts[0], 5)
    check("fx_cap_throttle.moved-rest", set(amounts[1:]), {1})
    check("fx_cap_throttle.core-empty", fx.building(*GRID_CORE_ANCHOR)["itemsTotal"], 0)


def test_fx_cap_mixed_four_kinds(fx):
    """One direction's items and liquids share its 32 slots; directions do not.

    Eight smelters and eight electrolyzers move real items/liquids every tick.
    On tick 0 the eight item feeds, eight liquid feeds, eight liquid collects
    and eight item collects are all ready. Each direction's 16 attempts fit in
    its own 32-slot pool, so on #51 both directions show 16, not one shared 32.
    On tick 8 each direction has 16 live slots and admits its eight ready item
    keys, reaching 24 and still staying below its own cap. Tick 12 releases the
    tick-0 slots of both directions; the item keys shown at tick 8 are still
    inside their 8-tick window and the liquid keys inside 30, so tick 12 emits
    nothing. The inventory checks prove every transfer still happened on every
    tick, including the refused ones. On the old shared pool tick 8 was fully
    refused and the live count never exceeded 32.
    """
    fx.reset(48, 48)
    layout = (
        [(anchor, SURGE_SMELTER) for anchor in MIX_SMELTERS]
        + [(anchor, ELECTROLYZER) for anchor in MIX_ELECTROLYZERS]
    )
    place_factories(fx, MIX_ORIGIN, MIX_SIZE, MIX_CORE_ANCHOR, layout)
    check("fx_cap_mixed.formed", core_state(fx, MIX_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, MIX_CORE_ANCHOR)

    feed_ticks = []
    collect_ticks = []
    previous = counters(fx, MIX_CORE_ANCHOR)
    for index in range(MIX_TICKS):
        item = INGREDIENTS[index % len(INGREDIENTS)]
        fx.set(
            MIX_CORE_ANCHOR[0], MIX_CORE_ANCHOR[1],
            items={item: len(MIX_SMELTERS), OUTPUT: 0},
            liquids={WATER: 200, "ozone": 0, "hydrogen": 0},
        )
        for anchor in MIX_SMELTERS:
            fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
        for anchor in MIX_ELECTROLYZERS:
            fx.set(anchor[0], anchor[1], liquids={WATER: 0, "ozone": 10, "hydrogen": 10})
        fx.tick(1)
        current = counters(fx, MIX_CORE_ANCHOR)
        feed_ticks += event_ticks(previous[0], current[0], index)
        collect_ticks += event_ticks(previous[1], current[1], index)
        previous = current

    feed_active, collect_active = direction_active_series(feed_ticks, collect_ticks, MIX_TICKS)
    total_active = [feed + collect for feed, collect in zip(feed_active, collect_active)]
    print(f"OBS fx_cap_mixed feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    print(f"OBS fx_cap_mixed feed_active={feed_active} collect_active={collect_active}")
    print(f"OBS fx_cap_mixed total_active={total_active} max={max(total_active)}")
    check("fx_cap_mixed.feed-max-active", max(feed_active), 24)
    check("fx_cap_mixed.collect-max-active", max(collect_active), 24)
    check("fx_cap_mixed.total-max-active", max(total_active), 48)
    check("fx_cap_mixed.feed-within-cap", all(value <= CAP for value in feed_active), True)
    check("fx_cap_mixed.collect-within-cap", all(value <= CAP for value in collect_active), True)
    check("fx_cap_mixed.total-within-cap", all(value <= 2 * CAP for value in total_active), True)
    check("fx_cap_mixed.tick0-feed", feed_ticks.count(0), 16)
    check("fx_cap_mixed.tick0-collect", collect_ticks.count(0), 16)
    check("fx_cap_mixed.tick8-feed", feed_ticks.count(8), 8)
    check("fx_cap_mixed.tick8-collect", collect_ticks.count(8), 8)
    check("fx_cap_mixed.tick12-feed", feed_ticks.count(12), 0)
    check("fx_cap_mixed.tick12-collect", collect_ticks.count(12), 0)
    check("fx_cap_mixed.totals", (len(feed_ticks), len(collect_ticks)), (56, 56))

    core = fx.building(MIX_CORE_ANCHOR[0], MIX_CORE_ANCHOR[1])
    feed_moved = {
        item: sum(fx.building(anchor[0], anchor[1])["items"].get(item, 0) for anchor in MIX_SMELTERS)
        for item in INGREDIENTS
    }
    water = [fx.building(anchor[0], anchor[1])["liquids"].get(WATER, 0) for anchor in MIX_ELECTROLYZERS]
    print(f"OBS fx_cap_mixed smelter-items={feed_moved} electrolyzer-water={water} "
          f"core-alloy={core['items'].get(OUTPUT, 0)} core-liquids={core['liquids']}")
    check("fx_cap_mixed.feed-moved", feed_moved, {item: 72 for item in INGREDIENTS})
    check("fx_cap_mixed.collect-moved", core["items"].get(OUTPUT, 0), 8)
    check("fx_cap_mixed.liquid-feed-moved", set(water), {25.0})
    check("fx_cap_mixed.liquid-collect-moved",
          (core["liquids"].get("ozone", 0), core["liquids"].get("hydrogen", 0)), (80.0, 80.0))


def test_fx_cap_feed_then_collect_reaches_64(fx):
    """A full feed pool does not reserve or block any collect slot.

    All 36 smelters are ready to feed one seeded copper item and to collect one
    seeded surge-alloy stack in the same tick. After #51 the 36 feeds show as
    32 live feed effects and the 36 collects still show as 32 live collect
    effects: 64 on one core, never more. The inventory proves all 36 moves in
    each direction happened, including the four refused visuals in each pool.
    On the old shared pool the 32 feeds fill it first and every collect is
    refused, leaving collect active at zero and the total at 32.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    check("fx_pools_feed_first.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    fx.set(
        GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1],
        items={"copper": len(GRID_FACTORIES), OUTPUT: 0},
    )
    for anchor in GRID_FACTORIES:
        fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
    fx.tick(1)

    feed_ticks, collect_ticks = counters(fx, GRID_CORE_ANCHOR)
    feed_ticks = [0] * feed_ticks
    collect_ticks = [0] * collect_ticks
    feed_active, collect_active = direction_active_series(feed_ticks, collect_ticks, 1)
    total_active = [feed + collect for feed, collect in zip(feed_active, collect_active)]
    print(f"OBS fx_pools_feed_first feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    print(f"OBS fx_pools_feed_first feed_active={feed_active} collect_active={collect_active} "
          f"total_active={total_active}")
    check("fx_pools_feed_first.feed-active", feed_active, [CAP])
    check("fx_pools_feed_first.collect-active", collect_active, [CAP])
    check("fx_pools_feed_first.total-active", total_active, [2 * CAP])
    check("fx_pools_feed_first.never-over-64", max(total_active) <= 2 * CAP, True)

    copper = [fx.building(anchor[0], anchor[1])["items"].get("copper", 0) for anchor in GRID_FACTORIES]
    alloy = [fx.building(anchor[0], anchor[1])["items"].get(OUTPUT, 0) for anchor in GRID_FACTORIES]
    core = fx.building(*GRID_CORE_ANCHOR)
    print(f"OBS fx_pools_feed_first factory-copper={copper} factory-alloy={alloy} "
          f"core-copper={core['items'].get('copper', 0)} core-alloy={core['items'].get(OUTPUT, 0)}")
    check("fx_pools_feed_first.all-feed-moves", copper, [1] * len(GRID_FACTORIES))
    check("fx_pools_feed_first.core-copper", core["items"].get("copper", 0), 0)
    check("fx_pools_feed_first.all-collect-moves", alloy, [0] * len(GRID_FACTORIES))
    check("fx_pools_feed_first.core-alloy", core["items"].get(OUTPUT, 0), len(GRID_FACTORIES))


def test_fx_cap_collect_then_feed_independent(fx):
    """A full collect pool does not reserve or block any feed slot.

    Tick 0 gives all 36 smelters an output to collect and no input to feed, so
    collect alone fills its 32 slots. Tick 1 clears the collected alloy from
    the core and gives the same 36 smelters one copper each: collect is still
    full from tick 0, yet all 36 feed moves must be accepted into the feed
    pool up to its own 32 while the collect occupancy stays at 32. The item
    movement proves no attempt was stopped by the visual cap. On the old
    shared pool tick 0 occupied all 32 slots with collect, so tick 1 admitted
    no feed and feed active stayed at zero.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    check("fx_pools_collect_first.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={OUTPUT: 0})
    for anchor in GRID_FACTORIES:
        fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
    fx.tick(1)
    core = fx.building(*GRID_CORE_ANCHOR)
    factories_alloy = [
        fx.building(anchor[0], anchor[1])["items"].get(OUTPUT, 0) for anchor in GRID_FACTORIES
    ]
    check("fx_pools_collect_first.tick0-feed", counters(fx, GRID_CORE_ANCHOR)[0], 0)
    check("fx_pools_collect_first.tick0-collect", counters(fx, GRID_CORE_ANCHOR)[1], CAP)
    check("fx_pools_collect_first.all-collect-moves", core["items"].get(OUTPUT, 0), len(GRID_FACTORIES))
    check("fx_pools_collect_first.factories-drained", factories_alloy, [0] * len(GRID_FACTORIES))

    # Clearing the collected alloy is fixture setup for the next real collect.
    fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={"copper": len(GRID_FACTORIES), OUTPUT: 0})
    fx.tick(1)
    state = core_state(fx, GRID_CORE_ANCHOR)
    # Tick 0 had no feed emission; tick 1's counter growth is the feed count.
    feed_now = state["feedFxEmissions"]
    collect_now = state["collectFxEmissions"]
    feed_ticks = [1] * feed_now
    collect_ticks = [0] * collect_now
    feed_active, collect_active = direction_active_series(feed_ticks, collect_ticks, 2)
    total_active = [feed + collect for feed, collect in zip(feed_active, collect_active)]
    print(f"OBS fx_pools_collect_first feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    print(f"OBS fx_pools_collect_first feed_active={feed_active} collect_active={collect_active} "
          f"total_active={total_active}")
    check("fx_pools_collect_first.feed-active", feed_active, [0, CAP])
    check("fx_pools_collect_first.collect-active", collect_active, [CAP, CAP])
    check("fx_pools_collect_first.total-active", total_active, [CAP, 2 * CAP])
    check("fx_pools_collect_first.never-over-64", max(total_active) <= 2 * CAP, True)

    copper = [fx.building(anchor[0], anchor[1])["items"].get("copper", 0) for anchor in GRID_FACTORIES]
    core = fx.building(*GRID_CORE_ANCHOR)
    print(f"OBS fx_pools_collect_first factory-copper={copper} remain={sorted(set(copper[1:]))} "
          f"core-copper={core['items'].get('copper', 0)}")
    check("fx_pools_collect_first.all-feed-moves", copper, [1] * len(GRID_FACTORIES))
    check("fx_pools_collect_first.core-copper", core["items"].get("copper", 0), 0)


def test_fx_cap_pools_expire_independently(fx):
    """Expiry releases only the direction that owns the expired slot.

    Tick 0 saturates both pools: 32 feed records expire at tick 12 and 32
    collect records at tick 16. With no more moves, one real feed at tick 12
    must find a free feed slot while all 32 collect records remain live. One
    real collect at tick 16 must find a free collect slot while the tick-12
    feed record remains live. A single shared expiry table, or a cap that made
    both directions wait for the later deadline, fails these observations.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    check("fx_pools_expire.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    feed_ticks = []
    collect_ticks = []
    previous = counters(fx, GRID_CORE_ANCHOR)
    fx.set(
        GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1],
        items={"copper": len(GRID_FACTORIES), OUTPUT: 0},
    )
    for anchor in GRID_FACTORIES:
        fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
    previous = record_step(fx, GRID_CORE_ANCHOR, 0, feed_ticks, collect_ticks, previous)
    check("fx_pools_expire.tick0-feed", feed_ticks.count(0), CAP)
    check("fx_pools_expire.tick0-collect", collect_ticks.count(0), CAP)

    # Let the tick-0 records age without any new move.
    for index in range(1, 12):
        previous = record_step(fx, GRID_CORE_ANCHOR, index, feed_ticks, collect_ticks, previous)

    # Feed expires at 12; collect from tick 0 is alive through tick 15.
    fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={"copper": 1, OUTPUT: 0})
    previous = record_step(fx, GRID_CORE_ANCHOR, 12, feed_ticks, collect_ticks, previous)
    feed_active, collect_active = direction_active_series(feed_ticks, collect_ticks, 13)
    print(f"OBS fx_pools_expire at12 feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    print(f"OBS fx_pools_expire at12 feed_active={feed_active} collect_active={collect_active}")
    check("fx_pools_expire.at12-feed-active", feed_active[12], 1)
    check("fx_pools_expire.at12-collect-active", collect_active[12], CAP)

    for index in range(13, 16):
        previous = record_step(fx, GRID_CORE_ANCHOR, index, feed_ticks, collect_ticks, previous)

    # Collect expires at 16; the lone feed emitted at 12 is alive through 23.
    fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={OUTPUT: 0})
    fx.set(GRID_FACTORIES[0][0], GRID_FACTORIES[0][1], items={OUTPUT: 1})
    previous = record_step(fx, GRID_CORE_ANCHOR, 16, feed_ticks, collect_ticks, previous)
    feed_active, collect_active = direction_active_series(feed_ticks, collect_ticks, 17)
    total_active = [feed + collect for feed, collect in zip(feed_active, collect_active)]
    print(f"OBS fx_pools_expire at16 feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    print(f"OBS fx_pools_expire at16 feed_active={feed_active} collect_active={collect_active}")
    print(f"OBS fx_pools_expire total_active={total_active}")
    check("fx_pools_expire.at16-feed-active", feed_active[16], 1)
    check("fx_pools_expire.at16-collect-active", collect_active[16], 1)
    check("fx_pools_expire.tick12-feed", feed_ticks.count(12), 1)
    check("fx_pools_expire.tick16-collect", collect_ticks.count(16), 1)
    check("fx_pools_expire.feed-max", max(feed_active), CAP)
    check("fx_pools_expire.collect-max", max(collect_active), CAP)
    check("fx_pools_expire.total-max", max(total_active), 2 * CAP)


def test_fx_cap_mixed_direction_pools(fx):
    """Within each direction, item and liquid attempts share the same 32 slots.

    The 26x26 core has 18 smelters (items) and 18 electrolyzers (liquids), all
    ready on tick 0. Feed has 18 item + 18 liquid attempts and collect has 18
    liquid + 18 item attempts. Each direction admits exactly 32 in total, not
    32 per content kind: the item/liquid mix cannot sum to 36 in one direction.
    At tick 8 the 32 records in each direction are still alive, so another 18
    ready item feed and 18 ready item collect attempts in each direction are
    refused while all deliveries and collections still happen. The old shared
    pool admitted 32 feed attempts and zero collect attempts.
    """
    fx.reset(48, 48)
    layout = (
        [(anchor, SURGE_SMELTER) for anchor in MIXED_GRID_SMELTERS]
        + [(anchor, ELECTROLYZER) for anchor in MIXED_GRID_ELECTROLYZERS]
    )
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, layout)
    check("fx_cap_mixed_direction.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    feed_ticks = []
    collect_ticks = []
    previous = counters(fx, GRID_CORE_ANCHOR)
    fx.set(
        GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1],
        items={"copper": len(MIXED_GRID_SMELTERS), OUTPUT: 0},
        liquids={WATER: 200, "ozone": 0, "hydrogen": 0},
    )
    for anchor in MIXED_GRID_SMELTERS:
        fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
    for anchor in MIXED_GRID_ELECTROLYZERS:
        fx.set(anchor[0], anchor[1], liquids={WATER: 0, "ozone": 10, "hydrogen": 10})
    previous = record_step(fx, GRID_CORE_ANCHOR, 0, feed_ticks, collect_ticks, previous)
    feed_active, collect_active = direction_active_series(feed_ticks, collect_ticks, 1)
    total_active = [feed + collect for feed, collect in zip(feed_active, collect_active)]
    print(f"OBS fx_cap_mixed_direction tick0 feed={feed_ticks.count(0)} collect={collect_ticks.count(0)}")
    print(f"OBS fx_cap_mixed_direction tick0 feed_active={feed_active} collect_active={collect_active} "
          f"total_active={total_active}")
    check("fx_cap_mixed_direction.tick0-feed", feed_ticks.count(0), CAP)
    check("fx_cap_mixed_direction.tick0-collect", collect_ticks.count(0), CAP)
    check("fx_cap_mixed_direction.tick0-total", total_active, [2 * CAP])

    core = fx.building(*GRID_CORE_ANCHOR)
    copper = [fx.building(anchor[0], anchor[1])["items"].get("copper", 0) for anchor in MIXED_GRID_SMELTERS]
    water = [fx.building(anchor[0], anchor[1])["liquids"].get(WATER, 0) for anchor in MIXED_GRID_ELECTROLYZERS]
    print(f"OBS fx_cap_mixed_direction tick0 smelter-copper={copper} electrolyzer-water={water}")
    print(f"OBS fx_cap_mixed_direction tick0 core-alloy={core['items'].get(OUTPUT, 0)} "
          f"core-liquids={core['liquids']}")
    check("fx_cap_mixed_direction.all-feed-item-moves", copper, [1] * len(MIXED_GRID_SMELTERS))
    check("fx_cap_mixed_direction.all-feed-liquid-moves", all(value > 0 for value in water), True)
    check_true("fx_cap_mixed_direction.core-water-drained", core["liquids"].get(WATER, 0) < 0.001)
    check("fx_cap_mixed_direction.all-collect-item-moves", core["items"].get(OUTPUT, 0),
          len(MIXED_GRID_SMELTERS))
    check("fx_cap_mixed_direction.all-collect-liquid-moves",
          (core["liquids"].get("ozone", 0), core["liquids"].get("hydrogen", 0)), (180.0, 180.0))

    # Tick 8: only the 18 item feed and 18 item collect keys are offered again;
    # both directions still hold all 32 tick-0 records, so none may show.
    for index in range(1, MIXED_GRID_TICKS):
        fx.set(
            GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1],
            items={"copper": len(MIXED_GRID_SMELTERS), OUTPUT: 0} if index == 8 else {},
        )
        if index == 8:
            for anchor in MIXED_GRID_SMELTERS:
                fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
        previous = record_step(fx, GRID_CORE_ANCHOR, index, feed_ticks, collect_ticks, previous)

    feed_active, collect_active = direction_active_series(feed_ticks, collect_ticks, MIXED_GRID_TICKS)
    total_active = [feed + collect for feed, collect in zip(feed_active, collect_active)]
    print(f"OBS fx_cap_mixed_direction feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    print(f"OBS fx_cap_mixed_direction feed_active={feed_active} collect_active={collect_active}")
    print(f"OBS fx_cap_mixed_direction total_active={total_active}")
    check("fx_cap_mixed_direction.refused-at-8-feed", feed_ticks.count(8), 0)
    check("fx_cap_mixed_direction.refused-at-8-collect", collect_ticks.count(8), 0)
    check("fx_cap_mixed_direction.feed-max-active", max(feed_active), CAP)
    check("fx_cap_mixed_direction.collect-max-active", max(collect_active), CAP)
    check("fx_cap_mixed_direction.total-max-active", max(total_active), 2 * CAP)
    copper_after = [fx.building(anchor[0], anchor[1])["items"].get("copper", 0) for anchor in MIXED_GRID_SMELTERS]
    core_after = fx.building(*GRID_CORE_ANCHOR)
    print(f"OBS fx_cap_mixed_direction tick8 smelter-copper={copper_after} "
          f"core-alloy={core_after['items'].get(OUTPUT, 0)}")
    check("fx_cap_mixed_direction.refused-feed-still-moved", copper_after, [2] * len(MIXED_GRID_SMELTERS))
    check("fx_cap_mixed_direction.refused-collect-still-moved",
          core_after["items"].get(OUTPUT, 0), len(MIXED_GRID_SMELTERS))


def test_fx_rescan_log_clear_preserved(fx):
    """A rescan still drops the throttle log, so its first move shows at once.

    One smelter collects at tick 0. The shell is removed and restored, which
    clears the log at tick 2; the next real collect at tick 3 is only three
    ticks after the last shown effect, so it can only appear immediately if the
    old log-clearing rule is still in place. This has no cap pressure and
    passes both before and after #50.
    """
    fx.reset(48, 48)
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR)
    check("fx_rescan_log.formed", core_fields(fx)["formed"], True)
    reset_counters(fx)

    collect_ticks = []
    previous = counters(fx, CORE_ANCHOR)
    for index in range(4):
        if index == 1:
            fx.remove(ORIGIN[0], ORIGIN[1])
        if index == 2:
            fx.place(ORIGIN[0], ORIGIN[1], SHELL)
        if index in (0, 3):
            fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], items={OUTPUT: 1})
        fx.tick(1)
        current = counters(fx, CORE_ANCHOR)
        collect_ticks += event_ticks(previous[1], current[1], index)
        previous = current
        if index == 1:
            check("fx_rescan_log.broken", core_fields(fx)["formed"], False)
        if index == 2:
            check("fx_rescan_log.restored", core_fields(fx)["formed"], True)

    print(f"OBS fx_rescan_log collect_ticks={collect_ticks}")
    check("fx_rescan_log.events", collect_ticks, [0, 3])
    check("fx_rescan_log.core-alloy", fx.building(*CORE_ANCHOR)["items"].get(OUTPUT, 0), 2)


def test_fx_cap_rescan_keeps_active(fx):
    """A rescan clears throttles but never the live 32-slot records.

    Tick 0 saturates the core with 36 collect attempts (32 shown, collectRay
    lifetime 16). The frame is broken and restored, which clears all four
    throttle logs. Ticks 3..15 hand every smelter an output again: every key is
    ready because its log was cleared, yet all attempts must still be refused
    while the tick-0 collects live. Their items still move into the core. At
    tick 16 the old collects have expired and 32 of the 36 ready keys take the
    freed slots immediately. On the baseline tick 0 already shows 36 and the
    live count reaches 72 after the rescan.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    check("fx_cap_rescan.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    feed_ticks = []
    collect_ticks = []
    previous = counters(fx, GRID_CORE_ANCHOR)

    def step(index, seed=True):
        nonlocal previous
        if seed:
            fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={OUTPUT: 0})
            for anchor in GRID_FACTORIES:
                fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
        fx.tick(1)
        current = counters(fx, GRID_CORE_ANCHOR)
        feed_ticks.extend(event_ticks(previous[0], current[0], index))
        collect_ticks.extend(event_ticks(previous[1], current[1], index))
        previous = current

    step(0)
    check("fx_cap_rescan.tick0", collect_ticks.count(0), CAP)

    fx.remove(GRID_ORIGIN[0], GRID_ORIGIN[1])
    step(1, seed=False)
    check("fx_cap_rescan.broken", core_state(fx, GRID_CORE_ANCHOR)["formed"], False)
    fx.place(GRID_ORIGIN[0], GRID_ORIGIN[1], SHELL)
    step(2, seed=False)
    check("fx_cap_rescan.restored", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)

    for index in range(3, 16):
        step(index)
    factories = [fx.building(anchor[0], anchor[1])["items"].get(OUTPUT, 0) for anchor in GRID_FACTORIES]
    core_alloy = fx.building(*GRID_CORE_ANCHOR)["items"].get(OUTPUT, 0)
    print(f"OBS fx_cap_rescan after tick15 factories-alloy={set(factories)} core-alloy={core_alloy}")
    check("fx_cap_rescan.rejected-after-rescan", sum(collect_ticks.count(t) for t in range(3, 16)), 0)
    check("fx_cap_rescan.rejected-moves-factories", set(factories), {0})
    check("fx_cap_rescan.rejected-moves-core", core_alloy, 36)

    step(16)
    active = active_series(feed_ticks, collect_ticks, 17)
    print(f"OBS fx_cap_rescan collect_ticks={collect_ticks} active={active}")
    check("fx_cap_rescan.released-at-16", collect_ticks.count(16), CAP)
    check("fx_cap_rescan.max-active", max(active), CAP)
    check("fx_cap_rescan.reaches-cap", CAP in active, True)
    check("fx_cap_rescan.final-core-alloy", fx.building(*GRID_CORE_ANCHOR)["items"].get(OUTPUT, 0), 36)


def test_fx_cap_two_cores_independent(fx):
    """One full core must not block another core's ordinary feed effects.

    Core A has 36 smelters and saturates its own 32 slots at tick 0; core B is
    a separate 8x8 structure with one smelter. Both get a real feed move on
    tick 0 and tick 8. B shows both effects (two live at tick 8, still far
    below a global cap of 32) while A refuses its tick-8 attempt. A's refused
    item still reaches its first smelter. On the baseline A shows 36 at tick 0.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    place_factories(
        fx, ISOLATION_ORIGIN, SIZE, ISOLATION_CORE_ANCHOR,
        [(ISOLATION_FACTORY_ANCHOR, SURGE_SMELTER)],
    )
    check("fx_cap_two_cores.formed-a", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    check("fx_cap_two_cores.formed-b", core_state(fx, ISOLATION_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)
    reset_counters(fx, ISOLATION_CORE_ANCHOR)

    events = {"a": [], "b": []}
    previous = {"a": counters(fx, GRID_CORE_ANCHOR), "b": counters(fx, ISOLATION_CORE_ANCHOR)}
    for index in range(9):
        amount_a = {0: len(GRID_FACTORIES), 8: 1}.get(index, 0)
        amount_b = 1 if index in (0, 8) else 0
        fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={"copper": amount_a})
        fx.set(ISOLATION_CORE_ANCHOR[0], ISOLATION_CORE_ANCHOR[1], items={"copper": amount_b})
        fx.tick(1)
        for key, anchor in (("a", GRID_CORE_ANCHOR), ("b", ISOLATION_CORE_ANCHOR)):
            current = counters(fx, anchor)
            events[key] += event_ticks(previous[key][0], current[0], index)
            previous[key] = current

    active_a = active_series(events["a"], [], 9)
    active_b = active_series(events["b"], [], 9)
    print(f"OBS fx_cap_two_cores a_feed_ticks={events['a']} b_feed_ticks={events['b']}")
    print(f"OBS fx_cap_two_cores active-a={active_a} active-b={active_b}")
    check("fx_cap_two_cores.a-max-active", max(active_a), CAP)
    check("fx_cap_two_cores.a-reaches-cap", CAP in active_a, True)
    check("fx_cap_two_cores.a-tick0", events["a"].count(0), CAP)
    check("fx_cap_two_cores.a-rejected-at-8", events["a"].count(8), 0)
    check("fx_cap_two_cores.b-tick0", events["b"].count(0), 1)
    check("fx_cap_two_cores.b-tick8", events["b"].count(8), 1)
    check("fx_cap_two_cores.b-max-active", max(active_b), 2)
    check("fx_cap_two_cores.a-first-copper",
          fx.building(*GRID_FACTORIES[0])["items"].get("copper", 0), 2)
    check("fx_cap_two_cores.b-factory-copper",
          fx.building(*ISOLATION_FACTORY_ANCHOR)["items"].get("copper", 0), 2)


def test_fx_cap_boost_lifetime(fx):
    """A real boost must not shorten the feed pool's 12-tick lifetime.

    The core and all 36 smelters receive ``Building.applyBoost(2.0, 200)``.
    The same tick-0/8/12/16/20 schedule as the unboosted throttle test is run:
    tick 8 stays silent, tick 12 is the first tick that may show again (the
    feed lifetime is still 12 despite timeScale=2), tick 16 is inside the
    ordinary 8-tick window and tick 20 is the next shown effect. A slot timer
    that used delta()/edelta()/scaled time would free the tick-0 effects by
    tick 6 and wrongly allow tick 8; a window that scaled would move tick 16
    and tick 20. All items still move and the final scales stay above 1.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    check("fx_cap_boost.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    applied_core = fx.boost(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], BOOST_INTENSITY, BOOST_DURATION)
    check("fx_cap_boost.core-applied", applied_core["timeScale"] > 1, True)
    applied_factories = [
        fx.boost(anchor[0], anchor[1], BOOST_INTENSITY, BOOST_DURATION)["timeScale"]
        for anchor in GRID_FACTORIES
    ]
    check("fx_cap_boost.factories-applied", all(value > 1 for value in applied_factories), True)

    feed_ticks, collect_ticks = run_cap_feed_schedule(fx)
    active = active_series(feed_ticks, collect_ticks, GRID_TICKS)
    print(f"OBS fx_cap_boost feed_ticks={feed_ticks} collect_ticks={collect_ticks} active={active}")
    check("fx_cap_boost.max-active", max(active), CAP)
    check("fx_cap_boost.reaches-cap", CAP in active, True)
    check("fx_cap_boost.tick0", feed_ticks.count(0), CAP)
    check("fx_cap_boost.rejected-at-8", feed_ticks.count(8), 0)
    check("fx_cap_boost.released-at-12", feed_ticks.count(12), 1)
    check("fx_cap_boost.throttled-at-16", feed_ticks.count(16), 0)
    check("fx_cap_boost.window-restored-at-20", feed_ticks.count(20), 1)
    check("fx_cap_boost.total", (len(feed_ticks), len(collect_ticks)), (34, 0))

    core_scale = scale(fx, GRID_CORE_ANCHOR)
    factory_scale = scale(fx, GRID_FACTORIES[0])
    print(f"OBS fx_cap_boost core-scale={core_scale} factory-scale={factory_scale}")
    check_true("fx_cap_boost.core-still-boosted", core_scale > 1)
    check_true("fx_cap_boost.factory-still-boosted", factory_scale > 1)
    check("fx_cap_boost.moved-first",
          fx.building(*GRID_FACTORIES[0])["items"].get("copper", 0), 5)


def test_fx_cap_boost_collect_lifetime(fx):
    """A real boost must not shorten the collect pool's 16-tick lifetime.

    The core and all 36 smelters receive ``Building.applyBoost(2.0, 200)``.
    Tick 0 offers one real collect from every factory and fills the collect
    pool with 32 records. Ticks 8 and 12 offer the same 36 ready keys again,
    but the tick-0 collectRay effects are still alive on the unscaled clock:
    both ticks must refuse every new visual while their items still reach the
    core. Tick 16 is the first legal tick after the 16-tick lifetime expires;
    it admits 32 of the 36 ready attempts at once. A collect timer shortened
    by timeScale would release at tick 8, and one that reused the feed's
    12-tick lifetime would wrongly admit at tick 12.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    check("fx_cap_boost_collect.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    applied_core = fx.boost(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], BOOST_INTENSITY, BOOST_DURATION)
    check("fx_cap_boost_collect.core-applied", applied_core["timeScale"] > 1, True)
    applied_factories = [
        fx.boost(anchor[0], anchor[1], BOOST_INTENSITY, BOOST_DURATION)["timeScale"]
        for anchor in GRID_FACTORIES
    ]
    check("fx_cap_boost_collect.factories-applied", all(value > 1 for value in applied_factories), True)

    feed_ticks = []
    collect_ticks = []
    previous = counters(fx, GRID_CORE_ANCHOR)
    for index in range(17):
        if index in (0, 8, 12, 16):
            fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={OUTPUT: 0})
            for anchor in GRID_FACTORIES:
                fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
        previous = record_step(fx, GRID_CORE_ANCHOR, index, feed_ticks, collect_ticks, previous)
        if index in (8, 12):
            moved = fx.building(*GRID_CORE_ANCHOR)["items"].get(OUTPUT, 0)
            check(f"fx_cap_boost_collect.moved-at-{index}", moved, len(GRID_FACTORIES))

    feed_active, collect_active = direction_active_series(feed_ticks, collect_ticks, 17)
    print(f"OBS fx_cap_boost_collect feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    print(f"OBS fx_cap_boost_collect feed_active={feed_active} collect_active={collect_active}")
    check("fx_cap_boost_collect.tick0", collect_ticks.count(0), CAP)
    check("fx_cap_boost_collect.feed-none", feed_ticks, [])
    check("fx_cap_boost_collect.refused-at-8", collect_ticks.count(8), 0)
    check("fx_cap_boost_collect.refused-at-12", collect_ticks.count(12), 0)
    check("fx_cap_boost_collect.live-at-12", collect_active[12], CAP)
    check("fx_cap_boost_collect.released-at-16", collect_ticks.count(16), CAP)
    check("fx_cap_boost_collect.max-active", max(collect_active), CAP)
    core_scale = scale(fx, GRID_CORE_ANCHOR)
    factory_scale = scale(fx, GRID_FACTORIES[0])
    print(f"OBS fx_cap_boost_collect core-scale={core_scale} factory-scale={factory_scale}")
    check_true("fx_cap_boost_collect.core-still-boosted", core_scale > 1)
    check_true("fx_cap_boost_collect.factory-still-boosted", factory_scale > 1)
    core = fx.building(*GRID_CORE_ANCHOR)
    factories_alloy = [
        fx.building(anchor[0], anchor[1])["items"].get(OUTPUT, 0) for anchor in GRID_FACTORIES
    ]
    check("fx_cap_boost_collect.final-moved", core["items"].get(OUTPUT, 0), len(GRID_FACTORIES))
    check("fx_cap_boost_collect.final-factories-drained", factories_alloy, [0] * len(GRID_FACTORIES))


def test_fx_boost_liquid_window(fx):
    """The 30-tick liquid window still ignores a real boost.

    One electrolyzer gets a real water feed and a real ozone/hydrogen collect
    every tick for 60 ticks after the core and factory are boosted through
    ``applyBoost(2.0, 200)``. Both liquid directions must still show exactly at
    ticks 0 and 30, with timeScale above 1 at the end.
    """
    fx.reset(48, 48)
    place_single_factory(fx, ELECTROLYZER, ELECTROLYZER_ANCHOR, power=True)
    check("fx_boost_liquid.formed", core_fields(fx)["formed"], True)
    reset_counters(fx)

    applied_core = fx.boost(CORE_ANCHOR[0], CORE_ANCHOR[1], BOOST_INTENSITY, BOOST_DURATION)
    applied_factory = fx.boost(ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1], BOOST_INTENSITY, BOOST_DURATION)
    check("fx_boost_liquid.core-applied", applied_core["timeScale"] > 1, True)
    check("fx_boost_liquid.factory-applied", applied_factory["timeScale"] > 1, True)

    feed_ticks = []
    collect_ticks = []
    previous = counters(fx, CORE_ANCHOR)
    for index in range(60):
        fx.set(
            CORE_ANCHOR[0], CORE_ANCHOR[1],
            liquids={WATER: 200, "ozone": 0, "hydrogen": 0},
        )
        fx.set(
            ELECTROLYZER_ANCHOR[0], ELECTROLYZER_ANCHOR[1],
            liquids={WATER: 0, "ozone": 10, "hydrogen": 10},
        )
        fx.tick(1)
        current = counters(fx, CORE_ANCHOR)
        feed_ticks += event_ticks(previous[0], current[0], index)
        collect_ticks += event_ticks(previous[1], current[1], index)
        previous = current

    print(f"OBS fx_boost_liquid feed_ticks={feed_ticks} collect_ticks={collect_ticks}")
    check("fx_boost_liquid.feed-events", feed_ticks, [0, 30])
    check("fx_boost_liquid.collect-events", collect_ticks, [0, 30])
    check_true("fx_boost_liquid.core-still-boosted", scale(fx, CORE_ANCHOR) > 1)
    check_true("fx_boost_liquid.factory-still-boosted", scale(fx, ELECTROLYZER_ANCHOR) > 1)
    core = fx.building(*CORE_ANCHOR)
    check_true("fx_boost_liquid.moved", sum(core["liquids"].values()) > 0)


def test_fx_cap_reload_new_object(fx):
    """A reloaded core is a new object: both active pools start empty.

    Tick 0 saturates both the feed and collect pools of the grid core, then
    saves at once, so the old records would still be alive on the unscaled
    clock. After the real save/load round trip the new core object has neither
    active feed nor active collect records and cleared logs: one real move in
    each direction on the first loaded tick is shown immediately. Both
    counters restart with the fresh object, so each reads exactly one.
    """
    fx.reset(48, 48)
    place_factories(fx, GRID_ORIGIN, GRID_SIZE, GRID_CORE_ANCHOR, grid_layout())
    check("fx_cap_reload.formed", core_state(fx, GRID_CORE_ANCHOR)["formed"], True)
    reset_counters(fx, GRID_CORE_ANCHOR)

    fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={"copper": len(GRID_FACTORIES)})
    for anchor in GRID_FACTORIES:
        fx.set(anchor[0], anchor[1], items={OUTPUT: 1})
    fx.tick(1)
    check("fx_cap_reload.before-saturated-feed", counters(fx, GRID_CORE_ANCHOR)[0], CAP)
    check("fx_cap_reload.before-saturated-collect", counters(fx, GRID_CORE_ANCHOR)[1], CAP)
    saved = fx.save()
    check_true("fx_cap_reload.save-written", saved["size"] > 0)

    loaded = fx.load()
    check("fx_cap_reload.load-state", loaded["state"], "playing")
    fx.set(GRID_CORE_ANCHOR[0], GRID_CORE_ANCHOR[1], items={"copper": 1, OUTPUT: 0})
    fx.set(GRID_FACTORIES[0][0], GRID_FACTORIES[0][1], items={OUTPUT: 1})
    fx.tick(1)
    state = core_state(fx, GRID_CORE_ANCHOR)
    print(f"OBS fx_cap_reload after-load formed={state['formed']} feed={state['feedFxEmissions']} "
          f"collect={state['collectFxEmissions']}")
    check("fx_cap_reload.new-core-formed", state["formed"], True)
    check("fx_cap_reload.empty-active-slots-feed", state["feedFxEmissions"], 1)
    check("fx_cap_reload.empty-active-slots-collect", state["collectFxEmissions"], 1)


# the seven block sprites and both bundles of AC-1, plus the classes this task adds
SPRITES = (
    "integrated-shell",
    "integrated-shell-large",
    "factory-core",
    "item-input-port",
    "item-output-port",
    "liquid-input-port",
    "liquid-output-port",
)
BUNDLES = ("bundles/bundle.properties", "bundles/bundle_zh_CN.properties")
NEW_CLASSES = (
    "integratedfactory/world/blocks/integrated/TransferFx.class",
    "integratedfactory/content/Fx.class",
)


def test_fx_jar_entries(fx):
    """AC-1: the JAR still ships the old entries and the two new effect classes.

    The fixture builds the JAR before any case runs and fails the run when
    Gradle does, so reaching this test already proves the build exited 0. The
    archive entries are read with ``zipfile``, the same observation as
    ``jar tf``, and the new classes must be in the Mod JAR because the client
    probe and the headless fixture both rely on them at runtime.
    """
    check_true("fx_jar.exists", MOD_JAR.is_file())

    with zipfile.ZipFile(MOD_JAR) as archive:
        entries = set(archive.namelist())

    for name in SPRITES:
        check_true(f"fx_jar.sprite-{name}", f"sprites/{name}.png" in entries)
    for bundle in BUNDLES:
        check_true(f"fx_jar.bundle-{bundle.split('/')[-1]}", bundle in entries)
    # the client probe ships with the mod; the headless harness under
    # integratedfactory/verification is excluded by build.gradle and is not expected here
    check_true("fx_jar.probe", "integratedfactory/clientprobe/VisualProbe.class" in entries)
    for name in NEW_CLASSES:
        check_true(f"fx_jar.{name.split('/')[-1]}", name in entries)
