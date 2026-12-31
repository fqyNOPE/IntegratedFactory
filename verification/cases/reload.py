"""A saved integrated factory reloads with the same observable state (AC-13).

AC-13 saves the map and reloads it: the core must still be formed, the cached
item and liquid amounts must be the same, and the output ports' filter values
must survive. The case observes that through the game's own save writer and
reader, not through a copy of the fixture's state:

1. build the 8x8 structure with an item input port, an item output port and a
   liquid output port, all on the top band;
2. advance one tick so the core scans the structure, seed the core cache and
   the port caches, and configure both output-port filters;
3. snapshot the state, write ``verification.msav`` with ``SaveIO.write``;
4. reload it with ``SaveIO.load`` and start play again;
5. advance the ticks the first scan needs, then compare every observable with
   the snapshot from step 3.

The structure deliberately has no interior factory: this case is about the
save/load round trip, and an empty interior keeps routing from moving items
between the two snapshots.

    python verification/run.py reload

Each ``check`` line names one field and its expected value; a mismatch prints
the expected and the actual value.
"""

from verification.lib.checks import check, check_close, check_true

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
CORE = PREFIX + "factory-core"
ITEM_INPUT = PREFIX + "item-input-port"
ITEM_OUTPUT = PREFIX + "item-output-port"
LIQUID_OUTPUT = PREFIX + "liquid-output-port"

# 8x8 structure with a two-tile-thick frame, the layout of structure.py
BAND = 2
SIZE = 8
ORIGIN = (4, 4)
CORE_ANCHOR = (4, 7)
# ports replace shells of the top band, which keeps the frame closed
ITEM_INPUT_ANCHOR = (6, 4)
ITEM_OUTPUT_ANCHOR = (9, 4)
LIQUID_OUTPUT_ANCHOR = (11, 4)

# the state the save must carry: core cache, port caches and both filters
CORE_ITEMS = {"copper": 42, "surge-alloy": 7}
CORE_LIQUIDS = {"water": 33.5}
ITEM_PORT_ITEMS = {"silicon": 4}
LIQUID_PORT_LIQUIDS = {"ozone": 12.5}
ITEM_FILTER = "silicon"
LIQUID_FILTER = "ozone"

STATE_FIELDS = ("formed", "failReason")
PROBE_FIELDS = ("scanCount", "lastChange")
FILTER_FIELD = ("filter",)


def build_structure(fx):
    """Places the 8x8 frame, the core and the three ports on the top band."""
    for dx in range(SIZE):
        for dy in range(SIZE):
            if dx < BAND or dy < BAND or dx >= SIZE - BAND or dy >= SIZE - BAND:
                fx.place(ORIGIN[0] + dx, ORIGIN[1] + dy, SHELL)

    fx.place(CORE_ANCHOR[0], CORE_ANCHOR[1], CORE)
    fx.place(ITEM_INPUT_ANCHOR[0], ITEM_INPUT_ANCHOR[1], ITEM_INPUT)
    fx.place(ITEM_OUTPUT_ANCHOR[0], ITEM_OUTPUT_ANCHOR[1], ITEM_OUTPUT)
    fx.place(LIQUID_OUTPUT_ANCHOR[0], LIQUID_OUTPUT_ANCHOR[1], LIQUID_OUTPUT)

    # the scan is driven by world.tileChanges, so it needs one tick
    fx.tick(1)


def snapshot(fx):
    """Returns the observable state AC-13 compares across the save round trip."""
    core = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1], fields=STATE_FIELDS)
    item_port = fx.building(ITEM_OUTPUT_ANCHOR[0], ITEM_OUTPUT_ANCHOR[1], fields=FILTER_FIELD)
    liquid_port = fx.building(LIQUID_OUTPUT_ANCHOR[0], LIQUID_OUTPUT_ANCHOR[1], fields=FILTER_FIELD)
    return {
        "formed": core["fields"]["formed"],
        "failReason": core["fields"]["failReason"],
        "coreItems": dict(core.get("items") or {}),
        "coreItemsTotal": core.get("itemsTotal", 0),
        "coreLiquids": dict(core.get("liquids") or {}),
        "itemFilter": item_port["fields"]["filter"],
        "itemPortItems": dict(item_port.get("items") or {}),
        "liquidFilter": liquid_port["fields"]["filter"],
        "liquidPortLiquids": dict(liquid_port.get("liquids") or {}),
    }


def test_save_reload(fx):
    """Saves and reloads a formed structure and compares every observable field."""
    fx.reset(48, 48)
    build_structure(fx)

    before_scan = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1], fields=STATE_FIELDS)["fields"]
    check("reload.formed-before-save", before_scan["formed"], True)

    fx.set(CORE_ANCHOR[0], CORE_ANCHOR[1], items=CORE_ITEMS, liquids=CORE_LIQUIDS)
    fx.set(ITEM_OUTPUT_ANCHOR[0], ITEM_OUTPUT_ANCHOR[1], items=ITEM_PORT_ITEMS)
    fx.set(LIQUID_OUTPUT_ANCHOR[0], LIQUID_OUTPUT_ANCHOR[1], liquids=LIQUID_PORT_LIQUIDS)
    fx.config(ITEM_OUTPUT_ANCHOR[0], ITEM_OUTPUT_ANCHOR[1], ITEM_FILTER)
    fx.config(LIQUID_OUTPUT_ANCHOR[0], LIQUID_OUTPUT_ANCHOR[1], LIQUID_FILTER, kind="liquid")

    # let one tick run so the snapshot is the steady state, not a half-applied one
    fx.tick(1)
    before = snapshot(fx)
    check("reload.before-items-total", before["coreItemsTotal"], sum(CORE_ITEMS.values()))

    saved = fx.save()
    check_true("reload.save-written", saved["size"] > 0)

    loaded = fx.load()
    check("reload.load-state", loaded["state"], "playing")
    check("reload.load-size", (loaded["width"], loaded["height"]), (48, 48))

    # A loaded building is a new runtime object: the world load forces its first
    # scan on the next tick, and its probe counter/lastChange start fresh.
    loaded_probe = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1], fields=PROBE_FIELDS)["fields"]
    check("reload.loaded.scan-count-reset", loaded_probe["scanCount"], 0)
    check("reload.loaded.last-change-armed", loaded_probe["lastChange"], -2)

    # the first tick after load rescans; the second lets the port updates settle
    fx.tick(2)
    after = snapshot(fx)
    after_probe = fx.building(CORE_ANCHOR[0], CORE_ANCHOR[1], fields=PROBE_FIELDS)["fields"]

    check("reload.formed", after["formed"], True)
    check("reload.reason", after["failReason"], "NONE")
    check("reload.scanned-after-load", after_probe["scanCount"], 1)
    check("reload.last-change-recorded", after_probe["lastChange"] != -2, True)
    check("reload.core-items", after["coreItems"], before["coreItems"])
    check("reload.core-items-total", after["coreItemsTotal"], before["coreItemsTotal"])
    for liquid, amount in before["coreLiquids"].items():
        check_close(f"reload.core-liquid-{liquid}", after["coreLiquids"].get(liquid, 0.0), amount)

    check("reload.item-filter", after["itemFilter"], ITEM_FILTER)
    check("reload.liquid-filter", after["liquidFilter"], LIQUID_FILTER)
    check("reload.item-port-items", after["itemPortItems"], before["itemPortItems"])
    for liquid, amount in before["liquidPortLiquids"].items():
        check_close(f"reload.port-liquid-{liquid}", after["liquidPortLiquids"].get(liquid, 0.0), amount)


def test_save_reload_orientation(fx):
    """A saved off-facing core keeps its saved rotation and fails until the player rotates it."""
    fx.reset(48, 48)
    for dx in range(8):
        for dy in range(8):
            if dx < 2 or dy < 2 or dx >= 6 or dy >= 6:
                fx.place(4 + dx, 4 + dy, SHELL)
    anchor = (6, 4)  # bottom band of the 8x8 ring, saved facing east (not inside)
    fx.place(anchor[0], anchor[1], CORE, rotation=0)
    fx.tick(1)
    before = fx.building(anchor[0], anchor[1], fields=("formed", "failReason"))["fields"]
    check("reload_orientation.before-formed", before["formed"], False)
    check("reload_orientation.before-reason", before["failReason"], "NOT_FACING_INSIDE")
    check("reload_orientation.before-rotation",
          fx.building(anchor[0], anchor[1])["rotation"], 0)

    saved = fx.save("reload-orientation")
    check_true("reload_orientation.save-written", saved["size"] > 0)
    loaded = fx.load("reload-orientation")
    check("reload_orientation.load-state", loaded["state"], "playing")
    fx.tick(2)

    after = fx.building(anchor[0], anchor[1], fields=("formed", "failReason"))["fields"]
    check("reload_orientation.loaded-rotation",
          fx.building(anchor[0], anchor[1])["rotation"], 0)
    check("reload_orientation.loaded-formed", after["formed"], False)
    check("reload_orientation.loaded-reason", after["failReason"], "NOT_FACING_INSIDE")

    fx.rotate(anchor[0], anchor[1], 1)
    fx.tick(1)
    state = fx.building(anchor[0], anchor[1], fields=("formed", "failReason"))["fields"]
    check("reload_orientation.rotated-formed", state["formed"], True)
    check("reload_orientation.rotated-reason", state["failReason"], "NONE")


def test_save_reload_nested_factory(fx):
    """Reloading re-evaluates nesting from the world; no saved formed flag migrates."""
    fx.reset(48, 48)
    for dx in range(16):
        for dy in range(16):
            if dx < 2 or dy < 2 or dx >= 14 or dy >= 14:
                fx.place(4 + dx, 4 + dy, SHELL)
    fx.place(4, 7, CORE, rotation=0)
    for x in range(8, 16):
        for y in range(8, 16):
            if x < 10 or y < 10 or x >= 14 or y >= 14:
                fx.place(x, y, ITEM_INPUT)
    inner_anchor = (8, 11)
    fx.place(inner_anchor[0], inner_anchor[1], CORE, rotation=0)
    fx.tick(1)

    outer_before = fx.building(4, 7, fields=("formed", "failReason"))["fields"]
    inner_before = fx.building(inner_anchor[0], inner_anchor[1],
                               fields=("formed", "failReason", "boundsX", "boundsY",
                                       "boundsWidth", "boundsHeight"))["fields"]
    check("reload_nested.before-outer-formed", outer_before["formed"], False)
    check("reload_nested.before-outer-reason", outer_before["failReason"], "NESTED_FACTORY")
    check("reload_nested.before-inner-formed", inner_before["formed"], True)
    check("reload_nested.before-inner-reason", inner_before["failReason"], "NONE")
    check("reload_nested.before-inner-bounds",
          (inner_before["boundsX"], inner_before["boundsY"],
           inner_before["boundsWidth"], inner_before["boundsHeight"]), (8, 8, 8, 8))

    saved = fx.save("reload-nested")
    check_true("reload_nested.save-written", saved["size"] > 0)
    loaded = fx.load("reload-nested")
    check("reload_nested.load-state", loaded["state"], "playing")
    outer_probe = fx.building(4, 7, fields=PROBE_FIELDS)["fields"]
    check("reload_nested.loaded-scan-count-reset", outer_probe["scanCount"], 0)
    check("reload_nested.loaded-last-change-armed", outer_probe["lastChange"], -2)
    fx.tick(2)

    outer_after = fx.building(4, 7, fields=("formed", "failReason"))["fields"]
    inner_after = fx.building(inner_anchor[0], inner_anchor[1],
                              fields=("formed", "failReason", "boundsX", "boundsY",
                                      "boundsWidth", "boundsHeight"))["fields"]
    check("reload_nested.after-outer-formed", outer_after["formed"], False)
    check("reload_nested.after-outer-reason", outer_after["failReason"], "NESTED_FACTORY")
    check("reload_nested.after-inner-formed", inner_after["formed"], True)
    check("reload_nested.after-inner-reason", inner_after["failReason"], "NONE")
    check("reload_nested.after-inner-bounds",
          (inner_after["boundsX"], inner_after["boundsY"],
           inner_after["boundsWidth"], inner_after["boundsHeight"]), (8, 8, 8, 8))

    for x in range(8, 16):
        for y in range(8, 16):
            fx.remove(x, y)
    fx.tick(1)
    outer_recovered = fx.building(4, 7, fields=("formed", "failReason"))["fields"]
    check("reload_nested.removed-outer-formed", outer_recovered["formed"], True)
    check("reload_nested.removed-outer-reason", outer_recovered["failReason"], "NONE")
