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

    python verification/run.py visual

must exit 0 and print ``PASS visual_status`` and ``PASS visual_filter_ui``.
Before the probe and the draw code existed, the same command exited 1 because
the mod JAR did not contain the probe class.
"""

from verification.lib import checks, client_visual

# screenshot labels the probe announces, in order
STATUS_SHOT = "visual-status-empty-filter"
FILTER_SHOT = "visual-status-filtered"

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
    "filter-panel-items",
    "filter-panel-liquids",
    "filter-ui-items",
    "filter-ui-items-accounted",
    "filter-ui-liquids",
    "filter-ui-liquids-accounted",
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
        checks.check_true(f"visual_status.{shot.label}.bytes", shot.size > 0)
        checks.check_true(f"visual_status.{shot.label}.dimensions", shot.width > 0 and shot.height > 0)
        checks.check_true(
            f"visual_status.{shot.label}.colours",
            shot.colors >= client_visual.SCREENSHOT_MIN_COLORS,
        )
        print(f"SCREENSHOT {shot.label} {shot.path} {shot.width}x{shot.height} {shot.size} bytes colours={shot.colors}")

    labels = [shot.label for shot in result.screenshots]
    checks.check("visual_status", labels, [STATUS_SHOT, FILTER_SHOT])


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
