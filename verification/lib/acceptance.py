"""Maps every acceptance criterion of the roadmap spec to the checks that prove it.

The verification report is only trustworthy when each row names the assertions
that had to pass for it. This module is that map, in one place: ``run.py all``
reads the ``PASS``/``FAIL`` lines of the run and marks an AC passed only when
every assertion listed here was observed and every screenshot it needs exists.

An AC fails when

* one of its tests printed a ``FAIL`` line (the original detail is kept),
* a required assertion is missing from the output (the label is printed), or
* a required screenshot is missing (the labels that do exist are printed).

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
    """Returns the AC-1..AC-16 definitions in order."""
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
            note="JAR 由用例开始前的 `gradle jar` 构建；Gradle 失败会让夹具直接报红。",
        ),
        Criterion(
            number="AC-2",
            kind="headless 断言",
            command="python verification/run.py registration",
            tests=("registration.test_registration",),
            checks=(
                "registration.content-errors",
                *_block_checks("registration.registered-{short}"),
                *_block_checks("registration.runtime-name-{short}"),
                *_block_checks("registration.short-name-null-{short}"),
                "registration.log-errors",
            ),
        ),
        Criterion(
            number="AC-3",
            kind="headless 断言",
            command="python verification/run.py structure",
            tests=("structure.test_formed_8x8",),
            checks=(
                "structure.8x8.not-scanned-before-tick",
                "structure.8x8.formed",
                "structure.8x8.reason",
                "structure.8x8.bounds",
                "structure.8x8.stable",
            ),
        ),
        Criterion(
            number="AC-4",
            kind="headless 断言",
            command="python verification/run.py structure",
            tests=("structure.test_removed_frame_cell_fails",),
            checks=(
                "structure.removed-cell.formed-first",
                "structure.removed-cell.formed",
                "structure.removed-cell.reason",
                "structure.removed-cell.bounds",
            ),
        ),
        Criterion(
            number="AC-5",
            kind="headless 断言",
            command="python verification/run.py structure",
            tests=("structure.test_size_out_of_range",),
            checks=(
                "structure.7x7.formed",
                "structure.7x7.reason",
                "structure.7x7.bounds",
                "structure.17x17.formed",
                "structure.17x17.reason",
                "structure.17x17.bounds",
            ),
        ),
        Criterion(
            number="AC-6",
            kind="headless 断言",
            command="python verification/run.py structure",
            tests=("structure.test_core_off_the_band", "structure.test_interior_shell_fails"),
            checks=(
                "structure.core-interior.formed",
                "structure.core-interior.reason",
                "structure.core-straddling.formed",
                "structure.core-straddling.reason",
                "structure.core-straddling.bounds",
                "structure.interior-shell.formed",
                "structure.interior-shell.reason",
                "structure.interior-shell.bounds",
            ),
        ),
        Criterion(
            number="AC-7",
            kind="headless 断言",
            command="python verification/run.py power",
            tests=("power.test_power_join",),
            checks=("power_join.formed", "power_join.graph", "power_join"),
        ),
        Criterion(
            number="AC-8",
            kind="headless 断言",
            command="python verification/run.py power",
            tests=("power.test_power_leave",),
            checks=(
                "power_leave.formed",
                "power_leave.joined-before",
                "power_leave.not-formed",
                "power_leave.graph-differs",
                "power_leave",
            ),
        ),
        Criterion(
            number="AC-9",
            kind="headless 断言",
            command="python verification/run.py items",
            tests=("items.test_all_four_ingredients", "items.test_item_input"),
            checks=(
                "item_input_all.formed",
                "item_input_all.copper",
                "item_input_all.lead",
                "item_input_all.titanium",
                "item_input_all.silicon",
                "item_input_all.ports-drained",
                "item_input",
                "item_input.port-drained",
            ),
            note="AC 写 120 tick；用例跑 150 tick 以消除 6-tick 传输定时器的相位差，断言不变。",
        ),
        Criterion(
            number="AC-10",
            kind="headless 断言",
            command="python verification/run.py items",
            tests=("items.test_item_output", "items.test_item_filter"),
            checks=(
                "item_output.formed",
                "item_output.no-filter",
                "item_output",
                "item_output.ports-empty",
                "item_output.push-rate",
                "item_output.kept",
                "item_filter.matching-port",
                "item_filter.unfiltered-idle",
            ),
        ),
        Criterion(
            number="AC-11",
            kind="headless 断言",
            command="python verification/run.py items",
            tests=("items.test_item_filter",),
            checks=(
                "item_filter.formed",
                "item_filter.configured",
                "item_filter.port-empty",
                "item_filter",
                "item_filter.stays",
            ),
            note="规格写「元玻璃」，但样例工厂 surge-smelter 的产物是合金；用例验证的是同一条规则（非匹配产物留在核心缓存）。",
        ),
        Criterion(
            number="AC-12",
            kind="headless 断言",
            command="python verification/run.py liquids",
            tests=("liquids.test_liquid_input", "liquids.test_liquid_filter"),
            checks=(
                "liquid_input.capacity",
                "liquid_input.formed",
                "liquid_input",
                "liquid_input.output-port-empty",
                "liquid_input.input-port-clean",
                "liquid_filter.formed",
                "liquid_filter.configured",
                "liquid_filter",
                "liquid_filter.hydrogen-kept",
                "liquid_filter.conserved",
                "liquid_filter.push-rate",
                "liquid_filter.kept",
            ),
        ),
        Criterion(
            number="AC-13",
            kind="headless 断言",
            command="python verification/run.py reload",
            tests=("reload.test_save_reload",),
            checks=(
                "reload.formed-before-save",
                "reload.before-items-total",
                "reload.save-written",
                "reload.load-state",
                "reload.load-size",
                "reload.formed",
                "reload.reason",
                "reload.core-items",
                "reload.core-items-total",
                "reload.core-liquid-water",
                "reload.item-filter",
                "reload.liquid-filter",
                "reload.item-port-items",
                "reload.port-liquid-ozone",
            ),
        ),
        Criterion(
            number="AC-14",
            kind="客户端探针 + 截图",
            command="python verification/run.py visual",
            tests=("visual.test_visual_filter_ui",),
            checks=(
                "visual_status.probe.filter-panel-items",
                "visual_status.probe.filter-panel-liquids",
                "visual_status.probe.filter-ui-items",
                "visual_status.probe.filter-ui-items-accounted",
                "visual_status.probe.filter-ui-liquids",
                "visual_status.probe.filter-ui-liquids-accounted",
                "visual_status.probe.filter-applied",
                "visual_status.probe.filter-applied-liquid",
                "visual_status.probe.filter-cleared",
                "visual_status.probe.filter-reapplied",
                "visual_status.probe.filter-icons-configured",
                "visual_status.probe.filter-icons-configured-liquid",
                "visual_filter_ui.items",
                "visual_filter_ui.liquids",
                "visual_filter_ui",
            ),
            screenshots=(FILTER_SHOT,),
        ),
        Criterion(
            number="AC-15",
            kind="截图 + 客户端探针",
            command="python verification/run.py visual",
            tests=("visual.test_visual_status",),
            checks=(
                "visual_status.probe.core-formed-powered",
                "visual_status.probe.core-formed-unpowered",
                "visual_status.probe.core-unformed",
                "visual_status.probe.core-detached",
                "visual_status.probe.filter-icons-empty",
                "visual_status.probe.filter-icons-empty-liquid",
                "visual_status",
                f"visual_status.{STATUS_SHOT}.bytes",
                f"visual_status.{STATUS_SHOT}.dimensions",
                f"visual_status.{STATUS_SHOT}.colours",
                f"visual_status.{FILTER_SHOT}.bytes",
                f"visual_status.{FILTER_SHOT}.dimensions",
                f"visual_status.{FILTER_SHOT}.colours",
            ),
            screenshots=(STATUS_SHOT, FILTER_SHOT),
        ),
        Criterion(
            number="AC-16",
            kind="headless 断言 + 截图",
            command="python verification/run.py structure visual",
            tests=("structure.test_second_core_stalls_factory", "visual.test_visual_dual_core"),
            checks=(
                "structure.second-core-stall.formed-before",
                "structure.second-core-stall.press-joined",
                "structure.second-core-stall.press-powered",
                "structure.second-core-stall.first-formed",
                "structure.second-core-stall.first-reason",
                "structure.second-core-stall.second-formed",
                "structure.second-core-stall.second-reason",
                "structure.second-core-stall.press-graph-split",
                "structure.second-core-stall.press-stalled",
                "structure.second-core-stall.recovered",
                "structure.second-core-stall.recovered-reason",
                "structure.second-core-stall.press-rejoined",
                "structure.second-core-stall.press-restored",
                "visual_status.probe.dual-core-formed",
                "visual_status.probe.dual-core-press-powered",
                "visual_status.probe.dual-core-first-unformed",
                "visual_status.probe.dual-core-second-unformed",
                "visual_status.probe.dual-core-press-stalled",
                "visual_status.probe.dual-core-recovered",
                "visual_status.probe.dual-core-recovered-powered",
                "visual_status.probe.dual-core-press-restored",
                "visual_dual_core",
                f"visual_dual_core.{DUAL_FAILED}.bytes",
                f"visual_dual_core.{DUAL_FAILED}.dimensions",
                f"visual_dual_core.{DUAL_FAILED}.colours",
                f"visual_dual_core.{DUAL_RECOVERED}.bytes",
                f"visual_dual_core.{DUAL_RECOVERED}.dimensions",
                f"visual_dual_core.{DUAL_RECOVERED}.colours",
            ),
            screenshots=(DUAL_FAILED, DUAL_RECOVERED),
        ),
    ]
