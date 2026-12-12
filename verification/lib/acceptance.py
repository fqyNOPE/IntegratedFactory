"""Maps the eight acceptance criteria to the checks that prove them.

The report only needs one row per criterion; the individual assertions stay in
the case modules and still gate ``run.py all``. This module is the short list:
each criterion names a representative set of assertions plus any screenshot it
needs, so a missing assertion or screenshot fails that row with its label.

``tests`` are ``<case module>.<test function>`` names, the same names the runner
prints on a failure. Keep them in step with the case modules.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Criterion:
    """One acceptance criterion and the observations that decide it."""

    number: str
    kind: str
    command: str
    tests: tuple[str, ...]
    checks: tuple[str, ...]
    screenshots: tuple[str, ...] = ()
    # static paths that are evidence in their own right (a built JAR, a source file)
    extra: tuple[str, ...] = ()
    note: str = ""


# screenshot labels of verification/cases/visual.py
DUAL_FAILED = "visual-dual-core-failed"
DUAL_RECOVERED = "visual-dual-core-recovered"
STATUS_SHOT = "visual-status-empty-filter"
FILTER_SHOT = "visual-status-filtered"

PREFIX = "integrated-factory-"
BLOCK_SHORTS = (
    "integrated-shell",
    "factory-core",
    "item-input-port",
    "item-output-port",
    "liquid-input-port",
    "liquid-output-port",
)


def _block_checks(template):
    return tuple(template.format(short=short) for short in BLOCK_SHORTS)


def criteria():
    """Returns the AC-1..AC-8 definitions in order."""
    return [
        Criterion(
            number="AC-1",
            kind="构建产物断言",
            command="python verification/run.py jar",
            tests=("jar.test_jar_entries",),
            checks=(
                "jar.exists",
                *_block_checks("jar.sprite-{short}"),
                "jar.bundle-bundle.properties",
                "jar.bundle-bundle_zh_CN.properties",
                "jar.mod-hjson",
            ),
            extra=("build/libs/IntegratedFactoryDesktop.jar",),
        ),
        Criterion(
            number="AC-2",
            kind="headless 断言",
            command="python verification/run.py registration",
            tests=("registration.test_registration",),
            checks=(
                "registration.content-errors",
                *_block_checks("registration.registered-{short}"),
                "registration.log-errors",
            ),
        ),
        Criterion(
            number="AC-3",
            kind="headless 断言",
            command="python verification/run.py structure",
            tests=(
                "structure.test_formed_8x8",
                "structure.test_removed_frame_cell_fails",
                "structure.test_size_out_of_range",
                "structure.test_core_off_the_band",
                "structure.test_interior_shell_fails",
                "structure.test_second_core_stalls_factory",
            ),
            checks=(
                "structure.8x8.formed",
                "structure.removed-cell.formed",
                "structure.7x7.formed",
                "structure.17x17.formed",
                "structure.core-interior.formed",
                "structure.interior-shell.formed",
                "structure.second-core-stall.press-stalled",
                "structure.second-core-stall.recovered",
            ),
        ),
        Criterion(
            number="AC-4",
            kind="headless 断言 + 客户端探针",
            command="python verification/run.py power visual",
            tests=(
                "power.test_power_join",
                "power.test_power_leave",
                "power.test_power_core_neutral",
                "power.test_power_laser_insulated",
                "visual.test_visual_status",
            ),
            checks=(
                "power_join.graph",
                "power_leave.graph-differs",
                "power_laser.press-status",
                "power_core.press-powered",
                "visual_status.probe.node-autolink",
                "visual_status.probe.node-autolink-neutral",
            ),
        ),
        Criterion(
            number="AC-5",
            kind="headless 断言",
            command="python verification/run.py items",
            tests=(
                "items.test_item_input",
                "items.test_item_output",
                "items.test_item_output_via_core",
                "items.test_item_filter",
                "items.test_all_four_ingredients",
                "items.test_item_core_storage",
            ),
            checks=(
                "item_input.capacity-item",
                "item_input_to_core.core",
                "item_output.push-rate",
                "item_output_via_core.empty-filter-port",
                "item_output_via_core.port-rate",
                "item_filter.stays",
                "item_core_storage.alloy",
                "item_core_storage.graphite",
            ),
        ),
        Criterion(
            number="AC-6",
            kind="headless 断言",
            command="python verification/run.py liquids",
            tests=(
                "liquids.test_liquid_input",
                "liquids.test_liquid_output_via_core",
                "liquids.test_liquid_filter",
                "liquids.test_liquid_core_storage",
            ),
            checks=(
                "liquid_input.capacity",
                "liquid_output_empty.filtered-port",
                "liquid_filter.push-rate",
                "liquid_output_via_core.port-rate",
                "liquid_core_storage.core",
                "liquid_collect_dedup.core",
            ),
        ),
        Criterion(
            number="AC-7",
            kind="headless 断言",
            command="python verification/run.py reload",
            tests=("reload.test_save_reload",),
            checks=(
                "reload.formed",
                "reload.core-items-total",
                "reload.item-filter",
                "reload.liquid-filter",
            ),
        ),
        Criterion(
            number="AC-8",
            kind="客户端探针 + 截图",
            command="python verification/run.py visual",
            tests=(
                "visual.test_visual_status",
                "visual.test_visual_filter_ui",
                "visual.test_visual_dual_core",
            ),
            checks=(
                "visual_status.probe.core-formed-powered",
                "visual_status.probe.filter-panel-items",
                "visual_filter_ui.items",
                "visual_status.probe.dual-core-press-stalled",
            ),
            screenshots=(STATUS_SHOT, FILTER_SHOT, DUAL_FAILED, DUAL_RECOVERED),
        ),
    ]
