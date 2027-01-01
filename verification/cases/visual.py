"""Visual client probe: screenshots for core states, filters, dual-core recovery and transfer effects.

Run with:

    python verification/run.py visual"""


from verification.lib import checks, client_visual

# screenshot labels the probe announces, in order
DUAL_FAILED_SHOT = "visual-dual-core-failed"
DUAL_RECOVERED_SHOT = "visual-dual-core-recovered"
STATUS_SHOT = "visual-status-empty-filter"
FILTER_SHOT = "visual-status-filtered"
# task #27: the same transfer scene with the game's "effects" setting on and off
FX_ON_SHOT = "visual-transfer-fx-on"
FX_OFF_SHOT = "visual-transfer-fx-off"
SHOT_ORDER = [DUAL_FAILED_SHOT, DUAL_RECOVERED_SHOT, STATUS_SHOT, FILTER_SHOT, FX_ON_SHOT, FX_OFF_SHOT]

# probe-side CHECK labels this task requires
_result = None
_error = None

def probe():
    """Runs the client probe once per invocation and reuses its artefacts."""
    global _result, _error
    if _error is not None:
        raise checks.CheckFailed(_error) from None
    if _result is None:
        try:
            _result = client_visual.run()
        except client_visual.VisualError as error:
            _error = str(error)
            raise checks.CheckFailed(_error) from None
    return _result

def test_visual_status(fx):
    """The probe renders the formed/unformed states and its two screenshots are valid."""
    result = probe()

    for shot in result.screenshots:
        checks.check_true(
            f"visual_status.{shot.label}.colours",
            shot.colors >= client_visual.SCREENSHOT_MIN_COLORS,
        )
        print(f"SCREENSHOT {shot.label} {shot.path} {shot.width}x{shot.height} {shot.size} bytes colours={shot.colors}")

    labels = [shot.label for shot in result.screenshots]
    checks.check("visual_status", labels, SHOT_ORDER)

def test_visual_filter_ui(fx):
    """The output port panels list every selectable item/liquid and apply the selection."""
    result = probe()

    items = result.checks.get("filter-ui-items", {})
    liquids = result.checks.get("filter-ui-liquids", {})
    if not items or not liquids:
        raise checks.CheckFailed(
            f"probe did not report the filter panels; reported checks: {sorted(result.checks)}"
        )

    checks.check("visual_filter_ui.items", items.get("actual"), items.get("expected"))
    checks.check("visual_filter_ui.liquids", liquids.get("actual"), liquids.get("expected"))
    print(
        "PANEL item-output-port rows={} of content.items().size={} (hidden={}, off-planet={})".format(
            items.get("actual"), items.get("content-total"), items.get("hidden"), items.get("off-planet")
        )
    )
    print(
        "PANEL liquid-output-port rows={} of content.liquids().size={} (hidden={}, off-planet={})".format(
            liquids.get("actual"), liquids.get("content-total"), liquids.get("hidden"), liquids.get("off-planet")
        )
    )
    print(f"CLIENT LOG {result.log_path}")
    checks.check("visual_filter_ui", items.get("actual"), items.get("expected"))

def test_visual_filter_rendering(fx):
    """The filter must fill the transparent centre without painting over the port sprite."""
    result = probe()
    filters = result.pixel_diffs.get("filters")
    if not filters:
        raise checks.CheckFailed("client runner did not report the output-port filter pixel comparison")
    for label in ("item", "liquid"):
        stats = filters.get(label)
        if not stats:
            raise checks.CheckFailed(f"client runner did not report the {label} output-port filter comparison")
        print(
            f"FILTER {label} tile={stats['tile']} "
            f"ring-differences={stats['ring_differences']} inner-differences={stats['inner_differences']}"
        )
        checks.check(f"visual_filter_rendering.{label}.ring-differences", stats["ring_differences"], 0)
        checks.check_true(f"visual_filter_rendering.{label}.inner-differences", stats["inner_differences"] > 0)

def test_visual_dual_core(fx):
    """AC-16: a second core stalls the interior factory; removing it recovers both."""
    result = probe()

    for label in (
        "dual-core-formed",
        "dual-core-press-powered",
        "dual-core-first-unformed",
        "dual-core-second-unformed",
        "dual-core-press-stalled",
        "dual-core-recovered",
        "dual-core-recovered-powered",
        "dual-core-press-restored",
    ):
        checks.check_true(f"visual_dual_core.probe.{label}", result.passed(label))

def test_visual_transfer_fx(fx):
    """Task #27: transfer effects and ambient motes only with effects on.

    The runner already compared the two frames; this case requires the probe's
    own markers (the vanilla itemTransfer and the custom link are alive in the
    world, the three counters are non-zero, and after the game's effects setting
    is switched off no effect of this task is alive any more) and re-asserts the
    measured region differences so both numbers reach the log and the report.
    """
    result = probe()

    for label in (
        "transfer-fx-formed",
        "transfer-fx-present",
        "transfer-fx-counter",
        "transfer-fx-off-clean",
        "transfer-fx-off-counter",
        "dome-align-outer",
        "dome-align-inner",
        "dome-power-full",
        "dome-visible-powered",
        "dome-power-none",
        "dome-hidden-unpowered",
        "dome-power-scale",
    ):
        checks.check_true(f"visual_transfer_fx.probe.{label}", result.passed(label))

    corridor = result.pixel_diffs["corridor"]
    print(
        f"PIXELS corridor differences={corridor.differences} coverage={corridor.coverage:.2f} "
        f"bbox={corridor.bbox} threshold={client_visual.CORRIDOR_MIN_DIFF}px/"
        f"{client_visual.CORRIDOR_MIN_COVERAGE:.0%}"
    )

    checks.check_true("visual_transfer_fx.corridor", corridor.differences >= client_visual.CORRIDOR_MIN_DIFF)
    checks.check_true("visual_transfer_fx.coverage", corridor.coverage >= client_visual.CORRIDOR_MIN_COVERAGE)

    # task #28: the dome frame and graticule are measured against the shell
    # sprites of the same screenshot, not against the probe's own numbers
    dome = result.pixel_diffs.get("dome")
    if dome is None:
        raise checks.CheckFailed("visual_transfer_fx.dome: the runner did not measure the dome")
    for label, (expected, measured) in dome["edges"].items():
        offset = measured - expected
        print(f"DOME {label} line={measured:.1f}px shell-edge={expected:.1f}px offset={offset:+.1f}px")
        checks.check_true(
            f"visual_transfer_fx.dome.{label.replace(' ', '-')}",
            abs(offset) <= client_visual.DOME_PIXEL_TOLERANCE,
        )
    grid = dome["grid"]
    for label, expected, measured in grid:
        print(f"DOME {label} line={measured:.1f}px tile-boundary={expected:.1f}px offset={measured - expected:+.1f}px")
    checks.check_true(
        "visual_transfer_fx.dome.grid",
        bool(grid) and all(
            abs(measured - expected) <= client_visual.DOME_GRID_TOLERANCE for _, expected, measured in grid
        ),
    )
    print(f"DOME shell-band {dome['shell']} structure-rect {dome['rect']}")