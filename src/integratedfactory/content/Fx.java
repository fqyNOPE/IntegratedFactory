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
 * setting through {@link Effect#shouldCreate()}; the core's own glow checks
 * {@code renderer.enableEffects} itself because it is drawn from
 * {@code draw()}, not created as an effect.
 *
 * <p>Nothing here is a new content type: the class only holds the two instances
 * the transfer and ambient visuals need, and {@code FactoryItemRouter} /
 * {@code FactoryLiquidRouter} still move exactly the same amounts whether the
 * effects are on or off.
 */
public class Fx{
    /**
     * The logistics link: a pale line from the source building to the target,
     * fading out over its lifetime. It sits below the block layer so it cannot
     * hide a sprite, the core's state bar or a port's filter icon.
     */
    public static final Effect logisticsLink = new Effect(20f, 240f, e -> {
        if(!(e.data instanceof Position to)) return;

        color(e.color, e.fout() * 0.55f);
        stroke(1.4f);
        line(e.x, e.y, to.getX(), to.getY());
    }).layer(Layer.blockUnder);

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
