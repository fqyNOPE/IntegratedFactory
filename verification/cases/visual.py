"""Visual feedback and filter UI of an integrated factory (task #9).

The two client-only behaviours of this task cannot be observed from the
headless fixture: the core's state display and the ports' filter icons only
exist in the renderer, and the filter selection panel only exists in the
client's scene graph. Both are therefore observed inside the real desktop
client by the Java probe in ``src/integratedfactory/clientprobe/`` (shipped in
the mod JAR, installed from ``IntegratedFactory.init()`` when
``-Dmod.probe.scenario`` is set), and this module only drives that probe and
checks its artefacts:

* ``verification/lib/client_visual.py`` starts the isolated desktop client and
  validates the screenshots it writes;
* the probe itself, not this module, counts the rows of the item output port's
  configuration panel: the panel is an Arc scene table that only exists in the
  client process, so the panel assertion is logged there as
  ``[probe] CHECK filter-ui-items PASS actual=<rows> expected=<rows>`` and this
  module asserts the two numbers match.

The vanilla selection table skips content that is hidden or not shown on the
current planet (``ItemSelection.java:68`` in v160.8), so a panel row count is
always smaller than ``content.items().size``. The probe therefore also asserts
``rows + hidden + off-planet == content.items().size`` and logs all three
numbers; that accounting is what keeps the difference observable instead of
silently lowering the count.

The probe builds three structures side by side in one world: one formed and
powered, one formed but unpowered, and one whose shell band has a gap. A lone
core above them belongs to no frame, the fourth core state of the spec. It
takes two screenshots of that scene, one before and one after the output ports
get a filter, so both filter states (cross marker and colour icon) are captured.

A fourth structure below the row is the AC-16 scene: one core and a powered
interior press first, then a second core is added on the band facing the same
interior, which makes both cores unformed and cuts the press off the core's power graph. The probe
asserts that stall, removes the second core and asserts the recovery, taking a
screenshot of each state. That is the game screenshot AC-16 asks for.

Task #27 adds a fifth structure to the same run: a formed core with one idle
smelter, fed from the core and collected back into it, so both transfer
directions have live effects. The probe asserts that the vanilla
``itemTransfer`` and the custom link are alive and that the three counters are non-zero, then takes the
effects-on frame. It then switches the game's ``effects`` setting off, waits
out every effect lifetime, asserts that no effect of this task is alive and
that the counters stopped moving, and takes the effects-off frame.
``verification/lib/client_visual.py`` compares the two frames pixel by pixel:
the changed pixels must cover at least half the core-to-factory corridor. The probe logs the two building centres as ``[probe] GEOMETRY`` for
that comparison.

Task #28 adds the dome check. The probe reads the dome's eight edges from
``StructureDome`` itself, compares them with the structure's box and logs the
structure bounds as ``[probe] DOME``; ``verification/lib/client_visual.py`` then
measures the rendered frame against the shell sprites in
``visual-transfer-fx-on.png`` (a pixel that changes when the effects setting is
switched off is dome content) and requires every frame edge and every graticule
line to be within one pixel of the shell band's visible edge or of a tile
boundary anchored on it. The probe's own numbers share the renderer's
convention and cannot catch a wrong convention; the pixel measurement can, and
it is where the half-a-tile offset of the first rectangle dome was found.

    python verification/run.py visual

must exit 0 and print ``PASS visual_dual_core``, ``PASS visual_status``,
``PASS visual_filter_ui`` and ``PASS visual_transfer_fx``. Before the probe and
the draw code existed, the same command exited 1 because the mod JAR did not
contain the probe class.
"""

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
PROBE_CHECKS = (
    "core-formed-powered",
    "core-formed-unpowered",
    "core-unformed",
    "core-detached",
    "filter-icons-empty",
    "filter-icons-empty-liquid",
    "filter-icons-configured",
    "filter-icons-configured-liquid",
    "filter-applied",
    "filter-applied-liquid",
    "filter-cleared",
    "filter-reapplied",
    # one hover-panel bar per liquid of the core plus the health bar; the block
    # must no longer register the generic "liquid" bar
    "core-bars-formed",
    "panel-original",
    "panel-stable",
    "bars-stable",
    "bars-live",
    "panel-filter",
    "panel-added",
    "panel-roles",
    "panel-cleared",
    "panel-removed",
    "panel-stock",
    "panel-empty",
    "bars-gap",
    "panel-broken",
    "bars-reformed",
    "panel-restored",
    "core-bars-no-generic-liquid",
    "core-bars-health",
    "core-bars-not-total",
    "filter-panel-items",
    "filter-panel-liquids",
    "filter-ui-items",
    "filter-ui-items-accounted",
    "filter-ui-liquids",
    "filter-ui-liquids-accounted",
    # power-node auto-link to the core, placed through the real player path
    "node-core-formed",
    "node-autolink",
    "node-autolink-back-link",
    "node-autolink-neutral",
    "node-autolink-settled",
)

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

    # the probe's own assertions: formed+powered, formed+unpowered and unformed
    # cores must be distinguishable, and the filter graphics must be reachable
    for label in PROBE_CHECKS:
        checks.check_true(f"visual_status.probe.{label}", result.passed(label))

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
