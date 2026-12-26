"""Transfer, glow and ambient effect counters of an integrated factory (tasks #27, #28).

The three visuals of this task are client-only, but their *emissions* are
observable state of the core, so the throttle rule can be asserted headless:

* every successful move between the core and an interior factory emits at most
  one effect per ``(core, target building, direction)`` every 6 ticks for items
  and every 30 ticks for liquids; the two directions count separately, and the
  throttle state is dropped by a rescan;
* the counters are incremented even though headless has no renderer, which is
  exactly what lets this module observe them. Ambient motes are the exception:
  they need a renderer, so they stay at zero here and are asserted in the client
  probe instead;
* nothing about the counters changes routing, so every other headless assertion
  keeps passing unchanged.

The supply idiom is the one of ``items.py``: the fixture puts one item (or one
tick's water) into the core, ticks a whole window and repeats. One successful
move per window is all the throttle allows to be counted, so ten item windows of
60 ticks produce ten emissions per key, while the 30-tick liquid window produces
about two.

    python verification/run.py fx

must exit 0 and print ``PASS fx_item_feed``, ``PASS fx_item_collect``,
``PASS fx_two_factories``, ``PASS fx_unformed`` and ``PASS fx_liquid``.
"""

import zipfile

from verification.lib.checks import check, check_true
from verification.lib.fixture import MOD_JAR

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
CORE = PREFIX + "factory-core"

SURGE_SMELTER = "surge-smelter"
GRAPHITE_PRESS = "graphite-press"
ELECTROLYZER = "electrolyzer"
POWER_SOURCE = "power-source"
WATER = "water"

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

# 10x10 structure of items.py: a 6x6 interior holds a smelter and a press
STORAGE_ORIGIN = (4, 4)
STORAGE_SIZE = 10
STORAGE_CORE_ANCHOR = (4, 7)
STORAGE_SMELTER_ANCHOR = (7, 7)
STORAGE_PRESS_ANCHOR = (10, 7)

# one item throttle window is 6 ticks and the spec measures 60 ticks, so ten windows
WINDOW = 6
WINDOWS = 10
# 9..11 emissions for one item key in 60 ticks (one per window, 60 / 6 = 10)
SINGLE = (9, 11)
# two item keys on two factories: 2 x 10 = 20 emissions in 60 ticks
DOUBLE = (18, 22)
# the liquid window is 30 ticks, so 60 ticks carries two emissions and at most
# three around the edges; the first move of a key is always shown
LIQUID = (2, 3)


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


def place_two_factories(fx):
    """Places the 10x10 frame, the core, a smelter and a press."""
    place_frame(fx, STORAGE_ORIGIN, STORAGE_SIZE)
    fx.place(STORAGE_CORE_ANCHOR[0], STORAGE_CORE_ANCHOR[1], CORE)
    fx.place(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1], SURGE_SMELTER)
    fx.place(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1], GRAPHITE_PRESS)
    fx.tick(1)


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


def drip(fx, anchor, items, windows=WINDOWS):
    """Puts one window's supply into the core, then ticks a whole throttle window."""
    for _ in range(windows):
        fx.set(anchor[0], anchor[1], items=items)
        fx.tick(WINDOW)


def test_fx_item_feed(fx):
    """One smelter: the item feed emits once per 6-tick window, 10 times in 60 ticks.

    The fixture supplies one copper per window, so the feed direction has a
    successful move inside every window and nothing else moves. Without the
    power source the smelter never crafts, so the copper it takes is not
    consumed and the counts only come from the throttled emissions.
    """
    fx.reset(48, 48)
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR)
    state = core_fields(fx)
    check("fx_item_feed.formed", state["formed"], True)

    reset_counters(fx)
    drip(fx, CORE_ANCHOR, {"copper": 1})

    state = core_fields(fx)
    print(f"OBS fx_item_feed feed={state['feedFxEmissions']} collect={state['collectFxEmissions']}")
    check_true("fx_item_feed", SINGLE[0] <= state["feedFxEmissions"] <= SINGLE[1])
    #the collect direction has nothing to move, so its own window stays at zero
    check("fx_item_feed.collect", state["collectFxEmissions"], 0)
    #ambient motes need a renderer, which headless does not have
    check("fx_item_feed.ambient", state["ambientFxEmissions"], 0)

    #the move itself must still have happened: 10 copper reached the smelter and
    #the core cache is empty again
    smelter = fx.building(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1])
    check("fx_item_feed.delivered", smelter["items"].get("copper", 0), WINDOWS)
    check("fx_item_feed.core-empty", fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])["items"].get("copper", 0), 0)


def test_fx_item_collect(fx):
    """One smelter's collected output: the collect direction still emits once per 6-tick window.

    Under #48 the whole 6-item batch moves on the first tick of each window; the
    next five ticks have nothing left to collect, so the visual throttle, not a
    routing limit, decides how many emissions are counted.
    """
    fx.reset(48, 48)
    place_single_factory(fx, SURGE_SMELTER, SMELTER_ANCHOR)
    check("fx_item_collect.formed", core_fields(fx)["formed"], True)

    reset_counters(fx)
    #one 6-tick window's supply of output: collected in one batch on its first tick
    for _ in range(WINDOWS):
        fx.set(SMELTER_ANCHOR[0], SMELTER_ANCHOR[1], items={"surge-alloy": WINDOW})
        fx.tick(WINDOW)

    state = core_fields(fx)
    print(f"OBS fx_item_collect feed={state['feedFxEmissions']} collect={state['collectFxEmissions']}")
    check_true("fx_item_collect", SINGLE[0] <= state["collectFxEmissions"] <= SINGLE[1])
    check("fx_item_collect.feed", state["feedFxEmissions"], 0)

    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1])
    check("fx_item_collect.core", core["items"].get("surge-alloy", 0), 60)


def test_fx_two_factories(fx):
    """Two factories: the throttle key includes the target, so the count doubles."""
    fx.reset(48, 48)
    place_two_factories(fx)
    check("fx_two_factories.formed", storage_fields(fx)["formed"], True)

    reset_counters(fx, STORAGE_CORE_ANCHOR)
    drip(fx, STORAGE_CORE_ANCHOR, {"copper": 1, "coal": 1})

    state = storage_fields(fx)
    print(f"OBS fx_two_factories feed={state['feedFxEmissions']} collect={state['collectFxEmissions']}")
    check_true("fx_two_factories", DOUBLE[0] <= state["feedFxEmissions"] <= DOUBLE[1])
    check("fx_two_factories.collect", state["collectFxEmissions"], 0)

    #both factories really took their own item, so the second key is not idle
    smelter = fx.building(STORAGE_SMELTER_ANCHOR[0], STORAGE_SMELTER_ANCHOR[1])
    press = fx.building(STORAGE_PRESS_ANCHOR[0], STORAGE_PRESS_ANCHOR[1])
    check("fx_two_factories.smelter", smelter["items"].get("copper", 0), WINDOWS)
    check("fx_two_factories.press", press["items"].get("coal", 0), WINDOWS)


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

    drip(fx, CORE_ANCHOR, {"copper": 1})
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


def test_fx_liquid(fx):
    """The liquid path feeds and collects through the same throttle at its own rate.

    The core holds 200 water and the electrolyzer consumes 10/60 of it per tick,
    so the feed direction has a successful move in every window once the
    factory is full. The electrolyzer also produces ozone and hydrogen, so the
    collect direction has one as well. The liquid window is 30 ticks, so 60
    ticks carry about two emissions on each side, five times fewer than the item
    path: the counters still prove the move happened, they just no longer count
    every tick of a liquid factory.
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
