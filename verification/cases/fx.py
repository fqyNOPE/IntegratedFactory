"""Transfer effect throttling and boost isolation checks.

Run with:

    python verification/run.py fx"""

from verification.lib.checks import check, check_true

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"

CORE = PREFIX + "factory-core"

SURGE_SMELTER = "surge-smelter"

ELECTROLYZER = "electrolyzer"

POWER_SOURCE = "power-source"

WATER = "water"

INGREDIENTS = ("copper", "lead", "titanium", "silicon")

OUTPUT = "surge-alloy"

BAND = 2

SIZE = 8

ORIGIN = (4, 4)

CORE_ANCHOR = (4, 7)

SMELTER_ANCHOR = (8, 8)

ELECTROLYZER_ANCHOR = (8, 7)

GENERATOR_ANCHOR = (3, 7)

WINDOW = 8

TICKS = 80

SINGLE = 10

LIQUID = (2, 3)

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

def test_fx_item_feed(fx):
    """One smelter: a feed move on every tick emits exactly 10 times in 80 ticks.

    The four ingredients rotate through the core once per tick, so every tick
    the smelter really takes an item and after 80 ticks it holds 20 of each,
    never filling up early enough to hide a throttled emission. The core is
    powered, while the smelter is disabled so it never crafts: the ingredients
    it takes are not consumed and the counts only come from the throttled emissions.
    """
    fx.reset(48, 48)
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR, power=True)
    fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], fields={"enabled": False})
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
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR, power=True)
    fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], fields={"enabled": False})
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
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR, power=True)
    fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], fields={"enabled": False})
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
