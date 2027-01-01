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

from verification.lib.checks import check, check_false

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
    """Every block is unlocked and shown on Serpulo and Erekir with available items."""
    for short, runtime in BLOCKS.items():
        block = fx.content(runtime)
        check(f"registration.planets-{short}-shown-serpulo", "serpulo" in block.get("shownPlanets", []), True)
        check(f"registration.planets-{short}-shown-erekir", "erekir" in block.get("shownPlanets", []), True)
        check(f"registration.planets-{short}-on-serpulo", block.get("onSerpulo"), True)
        check(f"registration.planets-{short}-on-erekir", block.get("onErekir"), True)
        check(f"registration.planets-{short}-visibility", block.get("buildVisibility"), "shown")
        check(f"registration.planets-{short}-unlocked", block.get("alwaysUnlocked"), True)

        requirements = block.get("requirements", [])
        check(f"registration.planets-{short}-has-requirements", len(requirements) > 0, True)
        for requirement in requirements:
            item = requirement["item"]
            check(f"registration.planets-{short}-{item}-on-serpulo", requirement.get("onSerpulo"), True)
            check(f"registration.planets-{short}-{item}-on-erekir", requirement.get("onErekir"), True)
