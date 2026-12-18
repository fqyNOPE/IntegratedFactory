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
# task #27: the same transfer scene with the game's effects setting on and off
FX_ON_SHOT = "visual-transfer-fx-on"
FX_OFF_SHOT = "visual-transfer-fx-off"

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
            command="python verification/run.py jar fx",
            tests=("jar.test_jar_entries", "fx.test_fx_jar_entries"),
            checks=(
                "jar.exists",
                *_block_checks("jar.sprite-{short}"),
                "jar.bundle-bundle.properties",
                "jar.bundle-bundle_zh_CN.properties",
                "jar.mod-hjson",
                # task #27: the new effect classes have to ship in the mod JAR
                "fx_jar.TransferFx.class",
                "fx_jar.Fx.class",
                "fx_jar.probe",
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
            command="python verification/run.py items fx",
            tests=(
                "items.test_item_input",
                "items.test_item_output",
                "items.test_item_output_via_core",
                "items.test_item_filter",
                "items.test_all_four_ingredients",
                "items.test_item_core_storage",
                # task #35: threshold-gated core-to-output delivery
                "items.test_item_output_threshold",
                "items.test_item_output_internal_first",
                "items.test_item_output_port_stock_below_threshold",
                "items.test_item_output_core_full_and_blocked_recovery",
                # task #27: the item transfer effects are throttled per key
                "fx.test_fx_item_feed",
                "fx.test_fx_item_collect",
                "fx.test_fx_two_factories",
                "fx.test_fx_unformed",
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
                # task #35: below the 100 gate nothing leaves, at 100 one item does
                "item_threshold.below-99-port-empty",
                "item_threshold.at-100-port-one",
                "item_threshold.at-100-core-99",
                "item_threshold.contention-second-port-idle",
                "item_internal.no-surplus-port",
                "item_internal.surplus-receiver",
                "item_port_stock.pushed-while-core-below",
                "item_core_full.copper-port-full",
                "fx_item_feed",
                "fx_item_collect",
                "fx_two_factories",
                "fx_unformed.stalled",
                "fx_unformed.recovered",
            ),
        ),
        Criterion(
            number="AC-6",
            kind="headless 断言",
            command="python verification/run.py liquids fx",
            tests=(
                "liquids.test_liquid_input",
                "liquids.test_liquid_output_via_core",
                "liquids.test_liquid_filter",
                "liquids.test_liquid_core_storage",
                # task #35: threshold-gated core-to-output delivery
                "liquids.test_liquid_output_threshold",
                "liquids.test_liquid_output_internal_first",
                "liquids.test_liquid_output_port_stock_below_threshold",
                "liquids.test_liquid_output_core_full_and_blocked_recovery",
                # task #27: the liquid path reuses the same throttle and counters
                "fx.test_fx_liquid",
            ),
            checks=(
                "liquid_input.capacity",
                "liquid_output_empty.filtered-port",
                "liquid_filter.push-rate",
                "liquid_output_via_core.port-rate",
                "liquid_core_storage.core",
                "liquid_collect_dedup.core",
                # task #35: below the 250 gate nothing leaves, at 250 five units do
                "liquid_threshold.below-249-port-empty",
                "liquid_threshold.at-250-port-five",
                "liquid_threshold.at-250-core-245",
                "liquid_threshold.contention-second-port-idle",
                "liquid_internal.no-surplus-port",
                "liquid_internal.surplus-receiver",
                "liquid_port_stock.pushed-while-core-below",
                "liquid_core_full.max-port-full",
                "fx_liquid.feed",
                "fx_liquid.collect",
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
                # task #27: the transfer effects, with pixel proof
                "visual.test_visual_transfer_fx",
            ),
            checks=(
                "visual_status.probe.core-formed-powered",
                "visual_status.probe.filter-panel-items",
                "visual_filter_ui.items",
                "visual_dual_core.probe.dual-core-press-stalled",
                "visual_transfer_fx.probe.transfer-fx-present",
                "visual_transfer_fx.probe.transfer-fx-counter",
                # task #28: the dome rectangles are aligned with the structure
                "visual_transfer_fx.probe.dome-align-outer",
                "visual_transfer_fx.probe.dome-align-inner",
                # the dome is yellow while powered, fades with power and is hidden at zero
                "visual_transfer_fx.probe.dome-power-full",
                "visual_transfer_fx.probe.dome-visible-powered",
                "visual_transfer_fx.probe.dome-power-none",
                "visual_transfer_fx.probe.dome-hidden-unpowered",
                "visual_transfer_fx.probe.dome-power-scale",
                # task #28: the frame and the graticule are within one pixel of
                # the shell sprites' visible edges in the screenshot
                "visual_transfer_fx.dome.outer-left",
                "visual_transfer_fx.dome.outer-right",
                "visual_transfer_fx.dome.outer-top",
                "visual_transfer_fx.dome.outer-bottom",
                "visual_transfer_fx.dome.inner-left",
                "visual_transfer_fx.dome.inner-right",
                "visual_transfer_fx.dome.inner-top",
                "visual_transfer_fx.dome.inner-bottom",
                "visual_transfer_fx.dome.grid",
                "visual_transfer_fx.corridor",
            ),
            screenshots=(STATUS_SHOT, FILTER_SHOT, DUAL_FAILED, DUAL_RECOVERED, FX_ON_SHOT, FX_OFF_SHOT),
        ),
    ]
