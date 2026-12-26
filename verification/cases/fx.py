"""Transfer, glow and ambient effect counters of an integrated factory (issues #27, #49).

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
