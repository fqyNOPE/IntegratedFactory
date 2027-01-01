"""Maps the eight acceptance criteria to the cases that prove them.

Each criterion names the case functions that gate it and any screenshots it
needs. Individual assertion names stay in the case modules; a failure anywhere
in ``run.py all`` already fails the run.
"""

from dataclasses import dataclass

@dataclass(frozen=True)
class Criterion:
    number: str
    kind: str
    command: str
    tests: tuple[str, ...]
    checks: tuple[str, ...] = ()
    screenshots: tuple[str, ...] = ()
    extra: tuple[str, ...] = ()
    note: str = ""

# screenshot labels of verification/cases/visual.py
DUAL_FAILED = "visual-dual-core-failed"
DUAL_RECOVERED = "visual-dual-core-recovered"
STATUS_SHOT = "visual-status-empty-filter"
FILTER_SHOT = "visual-status-filtered"
FX_ON_SHOT = "visual-transfer-fx-on"
FX_OFF_SHOT = "visual-transfer-fx-off"
ALL_SHOTS = (DUAL_FAILED, DUAL_RECOVERED, STATUS_SHOT, FILTER_SHOT, FX_ON_SHOT, FX_OFF_SHOT)

def criteria():
    """Returns the AC-1..AC-8 definitions in order."""
    return [
        Criterion(
            number="AC-1",
            kind="构建产物断言",
            command="python verification/run.py jar",
            tests=("jar.test_jar_entries",),
            extra=("build/libs/IntegratedFactoryDesktop.jar",),
        ),
        Criterion(
            number="AC-2",
            kind="headless 断言",
            command="python verification/run.py registration",
            tests=(
                "registration.test_registration",
                "registration.test_core_direction_indicators_match_vanilla",
                "registration.test_buildable_on_both_planets",
                "registration.test_tech_tree_structure",
                "registration.test_default_research_costs",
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
                "structure.test_shared_frame_vertical",
                "structure.test_2x2_shell_on_border_forms",
                "structure.test_multiple_cores_in_one_rectangle",
                "structure.test_invalidation_formed_read_box",
                "structure.test_core_limit_first_eight_then_reject",
                "structure.test_orientation_requires_arrow_inside",
                "structure.test_nested_outer_built_after_inner",
                "structure.test_nested_recovery_remove_rotate_reform",
            ),
        ),
        Criterion(
            number="AC-4",
            kind="headless 断言 + 客户端探针",
            command="python verification/run.py power visual",
            tests=(
                "power.test_power_join",
                "power.test_power_core_neutral",
                "power.test_power_leave",
                "power.test_power_laser_insulated",
                "power.test_power_shared_boundary_isolation",
                "power.test_power_gates_item_supply_and_collection",
                "power.test_power_gates_liquid_supply_and_collection",
                "visual.test_visual_dual_core",
            ),
            screenshots=(DUAL_FAILED, DUAL_RECOVERED),
        ),
        Criterion(
            number="AC-5",
            kind="headless 断言",
            command="python verification/run.py items fx",
            tests=(
                "items.test_item_input",
                "items.test_item_output_via_core",
                "items.test_item_filter",
                "items.test_item_core_storage",
                "items.test_item_supply_two_factories",
                "items.test_item_output_threshold",
                "items.test_item_input_cap_ceiling",
                "items.test_item_feed_fair_batch",
                "items.test_separator_collects_products_without_output_port",
                "items.test_item_batch_each_path",
                "fx.test_fx_item_feed",
                "fx.test_fx_item_collect",
                "fx.test_fx_item_window",
                "fx.test_fx_boost_production",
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
                "liquids.test_liquid_feed_redistribution",
                "liquids.test_liquid_supply_two_factories",
                "liquids.test_liquid_output_threshold",
                "liquids.test_liquid_feed_fair_batch",
                "liquids.test_liquid_batch_each_path",
                "fx.test_fx_liquid",
            ),
        ),
        Criterion(
            number="AC-7",
            kind="headless 断言",
            command="python verification/run.py reload",
            tests=("reload.test_save_reload",),
        ),
        Criterion(
            number="AC-8",
            kind="客户端探针 + 截图",
            command="python verification/run.py visual",
            tests=(
                "visual.test_visual_status",
                "visual.test_visual_filter_ui",
                "visual.test_visual_filter_rendering",
                "visual.test_visual_dual_core",
                "visual.test_visual_transfer_fx",
            ),
            screenshots=ALL_SHOTS,
        ),
    ]
