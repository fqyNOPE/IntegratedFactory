"""First verification case: proves the fixture can drive the world.

It places every registered mod block by ``(x, y)``, removes blocks, advances
ticks and reads a building's ``items``, ``liquids``, ``power`` and custom
fields. This is the interface check for task #4:

    python verification/run.py smoke

must exit 0 and print ``SMOKE blocks=7`` as its last stdout line.

The custom-field channel reads any field of the building by name. The six
blocks of this mod have no mod-specific fields yet (they arrive with the
structure and routing tasks), so this case exercises the channel with the
engine's own ``enabled`` flag and the same code path will read later fields.
"""

from verification.lib.checks import check, check_close

PREFIX = "integrated-factory-"

SHELL = PREFIX + "integrated-shell"
SHELL_LARGE = PREFIX + "integrated-shell-large"
CORE = PREFIX + "factory-core"
ITEM_INPUT = PREFIX + "item-input-port"
ITEM_OUTPUT = PREFIX + "item-output-port"
LIQUID_INPUT = PREFIX + "liquid-input-port"
LIQUID_OUTPUT = PREFIX + "liquid-output-port"

# runtime name -> block size; the map also documents the seven-block contract
BLOCKS = {
    SHELL: 1,
    SHELL_LARGE: 2,
    CORE: 2,
    ITEM_INPUT: 1,
    ITEM_OUTPUT: 1,
    LIQUID_INPUT: 1,
    LIQUID_OUTPUT: 1,
}


def test_smoke(fx):
    fx.reset(48, 48)

    registry = fx.blocks()
    check("smoke.mod-block-count", registry["modCount"], 7)
    check("smoke.mod-block-names", sorted(registry["modBlocks"]), sorted(BLOCKS))

    # placement by (x, y): one case of each block, all on the same row
    anchors = {
        SHELL_LARGE: (6, 8),
        SHELL: (8, 8),
        CORE: (12, 8),
        ITEM_INPUT: (16, 8),
        ITEM_OUTPUT: (18, 8),
        LIQUID_INPUT: (20, 8),
        LIQUID_OUTPUT: (22, 8),
    }
    for name, (x, y) in anchors.items():
        placed = fx.place(x, y, name)
        check(f"smoke.place-{name}-size", placed["size"], BLOCKS[name])
        observed = fx.read(x, y)
        check(f"smoke.place-{name}-block", observed["building"]["block"], name)

    # the 2x2 shell occupies four tiles that all belong to the same building
    for x in (6, 7):
        for y in (8, 9):
            observed = fx.read(x, y)
            check(f"smoke.shell-large-tile-{x}-{y}-center", (observed["centerX"], observed["centerY"]), (6, 8))
            check(f"smoke.shell-large-tile-{x}-{y}-block", observed["building"]["block"], SHELL_LARGE)

    # a 2x2 block is anchored on its lower-left tile: all four tiles are one building
    for x in (12, 13):
        for y in (8, 9):
            observed = fx.read(x, y)
            check(f"smoke.core-tile-{x}-{y}-center", (observed["centerX"], observed["centerY"]), (12, 8))
            check(f"smoke.core-tile-{x}-{y}-block", observed["building"]["block"], CORE)

    # seed observable state, advance ticks, then read it back
    fx.set(12, 8, items={"copper": 7}, liquids={"water": 12.5}, power=0.5)
    advanced = fx.tick(30)
    check("smoke.tick-count", advanced["ticks"], 30)

    building = fx.building(12, 8, fields=("enabled",))
    check("smoke.items-copper", building["items"].get("copper", 0), 7)
    check("smoke.items-total", building["itemsTotal"], 7)
    check_close("smoke.liquids-water", building["liquids"].get("water", 0.0), 12.5)
    check("smoke.liquid-current", building["liquidCurrent"], "water")
    check_close("smoke.power-status", building["power"]["status"], 0.5)
    check("smoke.custom-field-enabled", building["fields"]["enabled"], True)

    # removal: a single tile block and a whole 2x2 multiblock
    fx.remove(8, 8)
    removed = fx.read(8, 8)
    check("smoke.remove-shell-block", removed["block"], "air")
    check("smoke.remove-shell-building", removed["hasBuilding"], False)

    fx.remove(13, 9)
    for x in (12, 13):
        for y in (8, 9):
            removed = fx.read(x, y)
            check(f"smoke.remove-core-{x}-{y}-block", removed["block"], "air")
            check(f"smoke.remove-core-{x}-{y}-building", removed["hasBuilding"], False)

    print(f"SMOKE blocks={registry['modCount']}")
