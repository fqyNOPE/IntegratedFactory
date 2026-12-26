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
    "integrated-shell-large",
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
                # task #36: the large shell's own 64x64 sprite is packed
                "jar.sprite-integrated-shell-large-size",
                "fx_jar.sprite-integrated-shell-large",
                "jar.bundle-name-integrated-shell-large-en",
                "jar.bundle-name-integrated-shell-large-zh",
                "jar.bundle-description-integrated-shell-large-en",
                "jar.bundle-description-integrated-shell-large-zh",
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
                # task #36: the large shell resolves under its prefixed name only
                "registration.runtime-name-integrated-shell-large",
                "registration.short-name-null-integrated-shell-large",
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
                # task #36: core-owned rectangles, shared frames and the 2x2 shell
                "structure.test_shared_frame_vertical",
                "structure.test_shared_frame_horizontal",
                "structure.test_shared_2x2_shell",
                "structure.test_2x2_shell_on_border_forms",
                "structure.test_2x2_shell_interior_blocks",
                "structure.test_2x2_shell_insulates_power",
                "structure.test_multiple_cores_in_one_rectangle",
                "structure.test_two_band_cores_in_one_rectangle",
                "structure.test_partially_overlapping_core_counts",
                "structure.test_shared_rectangle_isolated_from_other_multi_core",
            ),
            checks=(
                "structure.8x8.formed",
                "structure.removed-cell.formed",
                "structure.below-min.formed",
                "structure.above-max.formed",
                "structure.min-size.formed",
                "structure.max-size.formed",
                "structure.core-interior.formed",
                "structure.interior-shell.formed",
                "structure.second-core-stall.press-stalled",
                "structure.second-core-stall.recovered",
                "structure.shared-vertical.top-formed",
                "structure.shared-vertical.top-reason",
                "structure.shared-vertical.top-bounds",
                "structure.shared-vertical.bottom-formed",
                "structure.shared-vertical.bottom-reason",
                "structure.shared-vertical.bottom-bounds",
                "structure.shared-port.top-received",
                "structure.shared-port.bottom-received",
                "structure.shared-vertical.removed-top-formed",
                "structure.shared-vertical.removed-top-reason",
                "structure.shared-vertical.removed-bottom-formed",
                "structure.shared-vertical.removed-bottom-reason",
                "structure.shared-vertical.restored-top-formed",
                "structure.shared-vertical.restored-bottom-formed",
                "structure.shared-vertical.restored-top-bounds",
                "structure.shared-vertical.restored-bottom-bounds",
                "structure.shared-horizontal.left-formed",
                "structure.shared-horizontal.right-formed",
                "structure.shared-horizontal.port-left-received",
                "structure.shared-horizontal.port-right-received",
                "structure.shared-2x2.top-formed",
                "structure.shared-2x2.bottom-formed",
                "structure.2x2-border.formed",
                "structure.2x2-border.reason",
                "structure.2x2-border.bounds",
                "structure.2x2-interior-top-left.reason",
                "structure.2x2-interior-top-right.reason",
                "structure.2x2-interior-bottom-left.reason",
                "structure.2x2-interior-bottom-right.reason",
                "structure.2x2-power.formed",
                "structure.2x2-power.press-status",
                "structure.2x2-power.press-on-core",
                "structure.2x2-power.beam-separate",
                "structure.multi-core.first-formed",
                "structure.multi-core.first-reason",
                "structure.multi-core.second-formed",
                "structure.multi-core.second-reason",
                "structure.multi-core.first-bounds",
                "structure.multi-core.second-bounds",
                "structure.multi-core.recovered-formed",
                "structure.multi-core.recovered-reason",
                "structure.multi-core.recovered-bounds",
                "structure.two-band-cores.single-formed",
                "structure.two-band-cores.single-reason",
                "structure.two-band-cores.single-bounds",
                "structure.two-band-cores.lower-formed",
                "structure.two-band-cores.lower-reason",
                "structure.two-band-cores.lower-bounds",
                "structure.two-band-cores.upper-formed",
                "structure.two-band-cores.upper-reason",
                "structure.two-band-cores.upper-bounds",
                "structure.two-band-cores.recovered-formed",
                "structure.two-band-cores.recovered-reason",
                "structure.two-band-cores.recovered-bounds",
                "structure.partial-core.first-reason",
                "structure.partial-core.partial-reason",
                "structure.partial-core.recovered-bounds",
                "structure.shared-isolation.top-formed",
                "structure.shared-isolation.bottom-first-reason",
                "structure.shared-isolation.bottom-second-reason",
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
                # task #37: the input-side ceiling of 49 and the unchanged 50 output gate
                "items.test_item_input_cap_ceiling",
                "items.test_item_input_cap_refill_boundary",
                "items.test_item_input_cap_output_gate",
                "items.test_item_input_cap_internal_consumer",
                "items.test_item_input_cap_factory_collection",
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
                # task #35: below the 50 gate nothing leaves, at 50 one item does
                "item_threshold.below-49-port-empty",
                "item_threshold.at-50-port-one",
                "item_threshold.at-50-core-49",
                "item_threshold.contention-second-port-idle",
                "item_internal.no-surplus-port",
                "item_internal.surplus-receiver",
                "item_port_stock.pushed-while-core-below",
                "item_core_full.copper-port-full",
                # task #37: input ports stop at 49; factory collection still reaches 50
                "item_input_cap.ceiling-formed",
                "item_input_cap.empty-core-stops-at-49",
                "item_input_cap.empty-core-port-keeps-11",
                "item_input_cap.empty-core-output-empty",
                "item_input_cap.empty-core-receiver-empty",
                "item_input_cap.empty-core-conserved",
                "item_input_cap.at-49-core-stays-49",
                "item_input_cap.at-49-port-keeps-5",
                "item_input_cap.at-49-output-empty",
                "item_input_cap.at-49-receiver-empty",
                "item_input_cap.at-49-conserved",
                "item_input_cap.refill-formed",
                "item_input_cap.from-48-core-49",
                "item_input_cap.from-48-port-empty",
                "item_input_cap.from-48-output-empty",
                "item_input_cap.from-48-receiver-empty",
                "item_input_cap.at-49-no-refill-core",
                "item_input_cap.at-49-no-refill-port",
                "item_input_cap.at-49-no-refill-output",
                "item_input_cap.at-49-no-refill-receiver",
                "item_input_cap.at-49-stays-core",
                "item_input_cap.at-49-stays-port",
                "item_input_cap.two-inputs-formed",
                "item_input_cap.two-inputs-core-49",
                "item_input_cap.two-inputs-total-1",
                "item_input_cap.two-inputs-one-retains",
                "item_input_cap.two-inputs-output-empty",
                "item_input_cap.two-inputs-receiver-empty",
                "item_input_cap.two-inputs-conserved",
                "item_input_cap.at-50-formed",
                "item_input_cap.at-50-first-tick-core-49",
                "item_input_cap.at-50-first-tick-input-kept",
                "item_input_cap.at-50-first-tick-port-empty",
                "item_input_cap.at-50-first-tick-receiver-1",
                "item_input_cap.at-50-later-core-49",
                "item_input_cap.at-50-later-input-kept",
                "item_input_cap.at-50-later-port-empty",
                "item_input_cap.at-50-later-receiver-1",
                "item_input_cap.at-50-conserved",
                "item_input_cap.other-kind-formed",
                "item_input_cap.blocked-copper-core-49",
                "item_input_cap.blocked-copper-port-keeps-5",
                "item_input_cap.other-lead-core-49",
                "item_input_cap.other-lead-port-keeps-1",
                "item_input_cap.other-kinds-output-empty",
                "item_input_cap.other-kinds-receiver-empty",
                "item_input_cap.other-copper-conserved",
                "item_input_cap.other-lead-conserved",
                "item_input_cap.consumer-formed",
                "item_input_cap.consumer-core-drops-48",
                "item_input_cap.consumer-input-held-5",
                "item_input_cap.consumer-factory-10",
                "item_input_cap.consumer-output-empty",
                "item_input_cap.consumer-receiver-empty",
                "item_input_cap.consumer-conserved",
                "item_input_cap.consumer-refill-core-49",
                "item_input_cap.consumer-refill-input-4",
                "item_input_cap.consumer-refill-factory-10",
                "item_input_cap.consumer-refill-output-empty",
                "item_input_cap.consumer-refill-receiver-empty",
                "item_input_cap.consumer-refill-conserved",
                "item_input_cap.consumer-stays-core-49",
                "item_input_cap.consumer-stays-input-4",
                "item_input_cap.consumer-stays-factory-10",
                "item_input_cap.consumer-stays-output-empty",
                "item_input_cap.consumer-stays-receiver-empty",
                "item_input_cap.factory-output-formed",
                "item_input_cap.factory-output-first-craft",
                "item_input_cap.factory-output-before-collect-core",
                "item_input_cap.factory-output-collected-core-49",
                "item_input_cap.factory-output-input-kept-5",
                "item_input_cap.factory-output-port-empty",
                "item_input_cap.factory-output-receiver-one",
                "item_input_cap.factory-output-factory-empty",
                "item_input_cap.factory-output-conserved",
                "item_input_cap.factory-output-stays-core-49",
                "item_input_cap.factory-output-stays-input-5",
                "item_input_cap.factory-output-stays-receiver-1",
                "item_input_cap.factory-output-stays-port-empty",
                "item_input_cap.factory-output-stays-factory-empty",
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
                # task #35: below the 100 gate nothing leaves, at 100 five units do
                "liquid_threshold.below-99-port-empty",
                "liquid_threshold.at-100-port-five",
                "liquid_threshold.at-100-core-95",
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
