"""The seven blocks are registered under their prefixed runtime names (AC-2).

AC-2 loads the mod headless and queries ``content.block(name)``: all seven blocks
must resolve, the engine-prefixed name must be the one that works, and the
short source name must resolve to nothing. The case also reads the content
error flag the loader keeps and the game log the fixture captured, so a boot
with a content error cannot pass by accident.

    python verification/run.py registration

Each ``check`` line names one lookup or one log assertion.
"""

import re
import struct

from verification.lib.checks import check, check_false, check_none, check_true

PREFIX = "integrated-factory-"

# source short name -> runtime name the engine assigns after loading the mod
BLOCKS = {
    "integrated-shell": PREFIX + "integrated-shell",
    "integrated-shell-large": PREFIX + "integrated-shell-large",
    "factory-core": PREFIX + "factory-core",
    "item-input-port": PREFIX + "item-input-port",
    "item-output-port": PREFIX + "item-output-port",
    "liquid-input-port": PREFIX + "liquid-input-port",
    "liquid-output-port": PREFIX + "liquid-output-port",
}

# lines the loader prints when content failed; an empty list is the expected value
ERROR_PATTERN = re.compile(r"\[E\]|content error|exception|failed to load", re.IGNORECASE)


def test_registration(fx):
    """Asserts prefixed names resolve, short names do not, and the log is clean."""
    registry = fx.blocks()
    check_false("registration.content-errors", registry["contentErrors"])

    for short, runtime in BLOCKS.items():
        resolved = fx.content(runtime)
        check(f"registration.registered-{short}", resolved["found"], True)
        check(f"registration.runtime-name-{short}", resolved.get("resolved"), runtime)

    # the engine prefixes mod content, so the source short name must miss
    for short in BLOCKS:
        check(f"registration.short-name-null-{short}", fx.content(short)["found"], False)

    errors = [line for line in fx.log_lines() if ERROR_PATTERN.search(line)]
    check("registration.log-errors", errors, [])


def test_core_direction_indicators_match_vanilla(fx):
    """The core uses the same rotation and arrow presentation as vanilla conveyors."""
    core = fx.content(PREFIX + "factory-core")
    vanilla = fx.content("conveyor")
    check("registration.vanilla-conveyor-found", vanilla["found"], True)

    for field in ("rotate", "rotateDraw", "rotateDrawEditor", "drawArrow", "quickRotate"):
        check(f"registration.core-direction-{field}", core.get(field), vanilla.get(field))


def test_buildable_on_both_planets(fx):
    """Every block is shown on Serpulo and Erekir, locked for research, with available items."""
    for short, runtime in BLOCKS.items():
        block = fx.content(runtime)
        check(f"registration.planets-{short}-shown-serpulo", "serpulo" in block.get("shownPlanets", []), True)
        check(f"registration.planets-{short}-shown-erekir", "erekir" in block.get("shownPlanets", []), True)
        check(f"registration.planets-{short}-on-serpulo", block.get("onSerpulo"), True)
        check(f"registration.planets-{short}-on-erekir", block.get("onErekir"), True)
        check(f"registration.planets-{short}-visibility", block.get("buildVisibility"), "shown")
        check(f"registration.planets-{short}-locked-by-default", block.get("alwaysUnlocked"), False)

        requirements = block.get("requirements", [])
        check(f"registration.planets-{short}-has-requirements", len(requirements) > 0, True)
        for requirement in requirements:
            item = requirement["item"]
            check(f"registration.planets-{short}-{item}-on-serpulo", requirement.get("onSerpulo"), True)
            check(f"registration.planets-{short}-{item}-on-erekir", requirement.get("onErekir"), True)


def test_tech_tree_structure(fx):
    """Factory core hangs off each planet's starting core; the others hang off factory core."""
    nodes = fx.tech_tree()
    mod_nodes = [node for node in nodes if node["content"] in BLOCKS.values()]
    roots = {"serpulo": "core-shard", "erekir": "core-bastion"}

    for planet, vanilla_root in roots.items():
        tree_nodes = [node for node in mod_nodes if node["rootName"] == planet]
        check(f"registration.techtree-{planet}-node-count", len(tree_nodes), len(BLOCKS))
        check(
            f"registration.techtree-{planet}-block-set",
            sorted(node["content"] for node in tree_nodes),
            sorted(BLOCKS.values()),
        )

        core_nodes = [node for node in tree_nodes if node["content"] == PREFIX + "factory-core"]
        check(f"registration.techtree-{planet}-factory-core-count", len(core_nodes), 1)
        core = core_nodes[0]
        check(f"registration.techtree-{planet}-factory-core-parent", core["parent"], vanilla_root)
        check(f"registration.techtree-{planet}-factory-core-root", core["root"], vanilla_root)

        for short, runtime in BLOCKS.items():
            if runtime == PREFIX + "factory-core":
                continue
            children = [node for node in tree_nodes if node["content"] == runtime]
            check(f"registration.techtree-{planet}-{short}-count", len(children), 1)
            child = children[0]
            check(f"registration.techtree-{planet}-{short}-parent", child["parent"], PREFIX + "factory-core")
            check(f"registration.techtree-{planet}-{short}-root", child["root"], vanilla_root)


def _java_scaled_amount(amount, multiplier):
    """Matches TechNode's float multiplication followed by truncation to int."""
    scaled = struct.unpack("<f", struct.pack("<f", amount * multiplier))[0]
    return int(scaled)


def _pairs(stacks):
    return [(stack["item"], stack["amount"]) for stack in stacks]


def test_default_research_costs(fx):
    """All blocks omit explicit research costs and each planet's nodes use its default formula."""
    nodes = fx.tech_tree()
    mod_nodes = [node for node in nodes if node["content"] in BLOCKS.values()]
    erekir_root = next(
        node for node in nodes
        if node["content"] == "core-bastion" and node["parent"] is None and node["root"] is None
    )
    erekir_multipliers = erekir_root.get("researchCostMultipliers", {})
    check_true("registration.research-erekir-default-multipliers-present", len(erekir_multipliers) > 0)

    for short, runtime in BLOCKS.items():
        block = fx.content(runtime)
        check_none(f"registration.research-{short}-explicit-cost", block.get("researchCost"))
        check(f"registration.research-{short}-multiplier", block.get("researchCostMultiplier"), 1.0)
        check(f"registration.research-{short}-per-item-multipliers", block.get("researchCostMultipliers"), {})

        for planet in ("serpulo", "erekir"):
            planet_nodes = [node for node in mod_nodes if node["content"] == runtime and node["rootName"] == planet]
            check(f"registration.research-{planet}-{short}-node-count", len(planet_nodes), 1)
            expected = _pairs(block.get("researchRequirements", []))
            check_true(f"registration.research-{planet}-{short}-nonempty", len(expected) > 0)
            if planet == "erekir":
                expected = [
                    (item, _java_scaled_amount(amount, erekir_multipliers.get(item, 1.0)))
                    for item, amount in expected
                ]
            check(f"registration.research-{planet}-{short}-cost", _pairs(planet_nodes[0]["requirements"]), expected)
