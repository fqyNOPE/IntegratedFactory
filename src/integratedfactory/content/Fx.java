package integratedfactory.content;

import arc.math.Mathf;
import arc.math.geom.Position;
import mindustry.entities.Effect;
import mindustry.graphics.Layer;

import static arc.graphics.g2d.Draw.color;
import static arc.graphics.g2d.Fill.circle;
import static arc.graphics.g2d.Lines.line;
import static arc.graphics.g2d.Lines.stroke;

/**
 * Client-only effects of the integrated factory.
 *
 * <p>Both are created once and never saved or synced: an {@link Effect} only
 * exists while it renders. They are controlled by the game's {@code effects}
 * setting through {@link Effect#shouldCreate()}; the core's dome checks
 * {@code renderer.enableEffects} itself because it is drawn from
 * {@code draw()}, not created as an effect.
 *
 * <p>Nothing here is a new content type: the class only holds the two instances
 * the transfer and ambient visuals need, and {@code FactoryItemRouter} /
 * {@code FactoryLiquidRouter} still move exactly the same amounts whether the
 * effects are on or off.
 */
public class Fx{
    /** Alpha of the collect ray's outer halo. */
    public static final float rayOuterAlpha = 0.28f;
    /** Stroke width of the collect ray's outer halo, in pixels at 1x zoom. */
    public static final float rayOuterStroke = 5f;
    /** Alpha of the collect ray's inner core. */
    public static final float rayInnerAlpha = 0.9f;
    /** Stroke width of the collect ray's inner core, in pixels at 1x zoom. */
    public static final float rayInnerStroke = 1.6f;

    /**
     * The collect ray: a two-layer line from an interior factory back into the
     * core, fading out over its short life. It sits on {@link Layer#blockOver},
     * above the block sprites and props, so the move is readable across the
     * shell and the interior factories; the colour is the collected item's or
     * liquid's and is faded by {@code e.fout()}.
     *
     * <p>Only the collect direction uses a line. The feed direction stays the
     * vanilla {@code Fx.itemTransfer} particle stream, so the two directions
     * read differently: material arriving into a factory is a moving mote,
     * production flowing back into the core is a beam.
     */
    public static final Effect collectRay = new Effect(16f, 240f, e -> {
        if(!(e.data instanceof Position to)) return;

        //a wide faint halo first, then the bright core on top of it; drawing
        //the core last keeps it crisp regardless of the stroke of the halo
        color(e.color, e.fout() * rayOuterAlpha);
        stroke(rayOuterStroke);
        line(e.x, e.y, to.getX(), to.getY());

        color(e.color, e.fout() * rayInnerAlpha);
        stroke(rayInnerStroke);
        line(e.x, e.y, to.getX(), to.getY());
    }).layer(Layer.blockOver);

    /**
     * Compatibility alias for {@link #collectRay}, not a second effect: the
     * frozen client probe still compiles against {@code Fx.logisticsLink}
     * ({@code VisualProbe.java:726,772}) and this task's scope excludes that
     * file. Both names point at the same instance, so nothing is drawn twice.
     * Delete the alias together with the next probe change.
     *
     * @deprecated the link line was replaced by the collect ray; use
     * {@link #collectRay}
     */
    @Deprecated
    public static final Effect logisticsLink = collectRay;

    /**
     * One ambient mote of a formed core: it drifts up from a random offset and
     * fades out. The offset comes from the effect id, so one mote keeps its
     * place for its whole lifetime instead of jittering every frame.
     */
    public static final Effect coreAmbient = new Effect(90f, 40f, e -> {
        float offset = Mathf.randomSeed(e.id, -7f, 7f);

        color(e.color, e.fout() * 0.5f);
        circle(e.x + offset, e.y + e.fin() * 9f + Mathf.randomSeed(e.id + 1, -4f, 4f), 0.7f + e.fout() * 0.7f);
    }).layer(Layer.effect);
}
