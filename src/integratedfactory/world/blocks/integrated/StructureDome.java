package integratedfactory.world.blocks.integrated;

import arc.graphics.Color;
import arc.graphics.g2d.Draw;
import arc.graphics.g2d.Fill;
import arc.graphics.g2d.Lines;
import arc.math.Mathf;
import arc.struct.FloatSeq;
import arc.util.Time;
import mindustry.graphics.Layer;
import mindustry.graphics.Pal;

import static mindustry.Vars.*;

/**
 * The client-only dome of one formed integrated factory.
 *
 * <p>It is drawn from {@link FactoryCore.FactoryCoreBuild#draw()}, not created
 * as an {@link mindustry.entities.Effect}, so it cannot rely on
 * {@code Effect.shouldCreate()} and checks the game's {@code effects} setting
 * itself. Nothing here is saved, synced or registered as content: an unformed
 * structure, a headless server or a client with the effects setting off draws
 * nothing at all.
 *
 * <p>The dome is a rectangular hood over the whole structure, not an ellipse:
 * an outer rectangle exactly on the shell band's visible outer edge, a top face
 * exactly on the interior's boundary, four corner lines joining the two, a
 * graticule of horizontal and vertical lines on the top face, and three energy
 * lines that sweep across the top face along the grid. Both rectangles are
 * anchored on the blocks' *visible* edges, which are half a tile outside the
 * tile coordinates (see the geometry methods below), so the frame sits on the
 * sprites instead of floating near them.
 *
 * <p>The dome is yellow ({@link Pal#accent}) while the structure runs. Its whole
 * alpha is scaled by the power graph's satisfaction: a structure that gets only
 * half the power it asks for draws at half the opacity, and a structure with no
 * power at all draws nothing. The core's own status bar keeps using
 * {@link FactoryCore.FactoryCoreBuild#stateColor()} and is not affected.
 *
 * <p>The layer is {@code Layer.blockOver - 0.5} (34.5): above the block sprites
 * and props ({@code Layer.blockProp} = 32), below the transfer links
 * ({@code Layer.blockOver} = 35), the units and the core's state bar
 * ({@code Layer.power + 1} = 71). The exact values are v160.8
 * {@code core/src/mindustry/graphics/Layer.java:24,35,39,42,57}. The fractional
 * layer is allowed at runtime: {@code Effect.layer(float)} is a plain setter
 * ({@code core/src/mindustry/entities/Effect.java:81}).
 *
 * <p>Cost is fixed per structure per frame and allocates nothing: one fill
 * quad, two rectangle outlines plus four corner lines, one grid pass and three
 * energy lines. The polygon vertices live in one static {@link FloatSeq} (the
 * same idea as {@code Drawf.points}), so a frame does not create arrays or
 * textures.
 */
public final class StructureDome{
    /** Alpha of the top face fill, inside the spec's 0.08..0.12 window. */
    private static final float fillAlpha = 0.10f;
    /** Alpha of the graticule, inside the spec's 0.20..0.35 window. */
    private static final float gridAlpha = 0.28f;
    /** Alpha of the outer rectangle, the top face border and the corner lines (0.35..0.45). */
    private static final float frameAlpha = 0.40f;
    /** Peak alpha of one energy line before the cycle fade and the power dim. */
    private static final float energyAlpha = 0.75f;
    /** Ticks of one energy sweep: 240 ticks = about 4 s at 60 ticks per second. */
    private static final float cycleTicks = 240f;
    /** Energy lines, one per third of the cycle. */
    private static final int energyLines = 3;
    /** Below this satisfaction the dome is not drawn at all. */
    private static final float minPower = 0.001f;

    //one vertex buffer reused by every dome; nothing is allocated per frame
    private static final FloatSeq vertices = new FloatSeq();

    private StructureDome(){
    }

    /** Whether the dome may be drawn: client only, effects on, structure formed and powered. */
    public static boolean visible(FactoryCore.FactoryCoreBuild core){
        return !headless && renderer != null && renderer.enableEffects && core.formed
            && powerFraction(core) > minPower;
    }

    /**
     * The fraction of the power the structure asked for that the graph actually
     * supplied, in {@code 0..1}. The graph's satisfaction is the same value the
     * vanilla consumers use for their status, so a half-powered structure draws
     * a half-opacity dome and an unpowered one draws none.
     */
    public static float powerFraction(FactoryCore.FactoryCoreBuild core){
        if(core.power == null || core.power.graph == null) return 0f;
        return Mathf.clamp(core.power.graph.getSatisfaction());
    }

    /**
     * Maps a satisfaction fraction to the dome's alpha multiplier. Kept separate
     * so the probe can assert the mapping without a power graph of its own.
     */
    public static float intensity(float satisfaction){
        return Mathf.clamp(satisfaction);
    }

    /**
     * Draws the dome of the given core. A hidden dome costs one boolean check:
     * the visibility rule is the first statement, so the core calls this
     * unconditionally from {@code draw()}. The caller still owns the surrounding
     * draw state: this method restores the z it was called with and resets the
     * colour and stroke, so the core's state bar and the blocks around it are
     * drawn as if the dome had not been there.
     */
    public static void draw(FactoryCore.FactoryCoreBuild core){
        //a formed core always has a box; an empty one would draw a degenerate
        //rectangle at the origin of the map
        if(!visible(core) || core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        //every edge comes from the public geometry methods below, so the client
        //probe compares the same numbers the renderer uses
        float left = outerLeft(core);
        float right = outerRight(core);
        float bottom = outerBottom(core);
        float top = outerTop(core);
        float innerLeft = innerLeft(core);
        float innerRight = innerRight(core);
        float innerBottom = innerBottom(core);
        float innerTop = innerTop(core);

        //the dome is yellow at any nonzero power; only the alpha follows the
        //satisfaction, so a starved structure fades instead of changing hue
        float dim = intensity(powerFraction(core));
        if(dim <= minPower) return;
        Color color = Pal.accent;
        float previousZ = Draw.z();

        //above blocks and props, below the transfer links and the state bar
        Draw.z(Layer.blockOver - 0.5f);

        drawFill(innerLeft, innerBottom, innerRight, innerTop, color, dim);
        drawGrid(innerLeft, innerBottom, innerRight, innerTop, color, dim);
        drawFrame(left, bottom, right, top, innerLeft, innerBottom, innerRight, innerTop, color, dim);
        drawEnergy(innerLeft, innerBottom, innerRight, innerTop, color, dim);
        if(core.satelliteAge > 0f) satellite(core, (left + right) / 2f, (bottom + top) / 2f);

        //the state bar and every later block assume the z and colour they left behind
        Draw.z(previousZ);
        Draw.reset();
    }

    // PROTOTYPE / 一次性. The ground shadow follows the flight across the roof.
    private static void satellite(FactoryCore.FactoryCoreBuild core, float cx, float cy){
        float t = Mathf.clamp(core.satelliteAge / 72f);
        float p = t * t * (3f - 2f * t);
        float x = core.x + (cx - core.x) * p, ground = core.y + (cy - core.y) * p;
        float lift = 18f * Mathf.sin(t * Mathf.pi) + 1.6f * Mathf.sin((core.satelliteAge - 72f) / 15f) * p;
        float y = ground + lift, size = 0.25f + 0.75f * Mathf.clamp(t * 3f);
        Draw.z(Layer.power + 2f);
        Draw.color(Color.black, 0.38f);
        Fill.circle(x, ground - 5f * p, 5f * size);
        Draw.color(Pal.accent);
        if(t < 1f){
            Lines.stroke(1.6f * (1f - t));
            Lines.circle(core.x, core.y, 3f + 14f * t);
            Lines.line(x, y, x - 11f * (1f - t), y - 15f * (1f - t));
            Lines.stroke(1f);
        }
        Fill.circle(x, y - 5f * size, size * (1.1f + 2f * (1f - t)));
        Draw.color();
        Draw.rect(arc.Core.atlas.find("integrated-factory-satellite"), x, y, 20f * size, 12.5f * size, -18f * (1f - t));
    }

    // -- geometry ---------------------------------------------------------
    // The four outer edges and the four inner edges of the dome, in world
    // pixels. They are public so the client probe can assert the alignment
    // against the structure's own box instead of re-deriving it.
    //
    // Both rectangles are anchored on the shell band's *visible* edge, which is
    // half a tile outside the tile coordinate: Mindustry draws a tile's sprite
    // centred on (tile.x * tilesize, tile.y * tilesize) - Block.offset is zero
    // for odd sizes (Block.java:774), Tile.drawx() adds it to x * tilesize
    // (Tile.java) and Tile.getBounds() spans x * tilesize - tilesize / 2 - so a
    // one-tile shell block covers [(x - 0.5) * tilesize, (x + 0.5) * tilesize].
    // Using boundsX * tilesize puts the frame through the middle of the outer
    // shell column, which reads as a half-tile offset in game.

    /** Half a tile: a tile sprite's centre is its tile coordinate, so its edges are half a tile out. */
    private static final float spriteOffset = 0.5f;

    /** Left edge of the dome's outer rectangle, on the shell band's visible outer edge. */
    public static float outerLeft(FactoryCore.FactoryCoreBuild core){
        return (core.boundsX - spriteOffset) * tilesize;
    }

    /** Bottom edge of the dome's outer rectangle, on the shell band's visible outer edge. */
    public static float outerBottom(FactoryCore.FactoryCoreBuild core){
        return (core.boundsY - spriteOffset) * tilesize;
    }

    /** Right edge of the dome's outer rectangle, on the shell band's visible outer edge. */
    public static float outerRight(FactoryCore.FactoryCoreBuild core){
        return (core.boundsX + core.boundsWidth - spriteOffset) * tilesize;
    }

    /** Top edge of the dome's outer rectangle, on the shell band's visible outer edge. */
    public static float outerTop(FactoryCore.FactoryCoreBuild core){
        return (core.boundsY + core.boundsHeight - spriteOffset) * tilesize;
    }

    /** Left edge of the dome's top face, on the interior's boundary. */
    public static float innerLeft(FactoryCore.FactoryCoreBuild core){
        return (core.boundsX - spriteOffset + FactoryStructure.thickness) * tilesize;
    }

    /** Bottom edge of the dome's top face, on the interior's boundary. */
    public static float innerBottom(FactoryCore.FactoryCoreBuild core){
        return (core.boundsY - spriteOffset + FactoryStructure.thickness) * tilesize;
    }

    /** Right edge of the dome's top face, on the interior's boundary. */
    public static float innerRight(FactoryCore.FactoryCoreBuild core){
        return (core.boundsX + core.boundsWidth - spriteOffset - FactoryStructure.thickness) * tilesize;
    }

    /** Top edge of the dome's top face, on the interior's boundary. */
    public static float innerTop(FactoryCore.FactoryCoreBuild core){
        return (core.boundsY + core.boundsHeight - spriteOffset - FactoryStructure.thickness) * tilesize;
    }

    private static void drawFill(float left, float bottom, float right, float top, Color color, float dim){
        vertices.clear();
        vertices.add(left, bottom);
        vertices.add(right, bottom);
        vertices.add(right, top);
        vertices.add(left, top);

        //low alpha on purpose: the interior factories, the ports and their
        //filter readouts must stay readable through the dome
        Draw.color(color, fillAlpha * dim);
        Fill.poly(vertices);
    }

    private static void drawGrid(float left, float bottom, float right, float top, Color color, float dim){
        Draw.color(color, gridAlpha * dim);
        Lines.stroke(1f);

        //one line per tile: the graticule lines up with the blocks a player
        //would count, and the loop stays as cheap as the structure is large
        for(float x = left + tilesize; x < right; x += tilesize){
            Lines.line(x, bottom, x, top);
        }
        for(float y = bottom + tilesize; y < top; y += tilesize){
            Lines.line(left, y, right, y);
        }
    }

    private static void drawFrame(float left, float bottom, float right, float top,
                                  float innerLeft, float innerBottom, float innerRight, float innerTop,
                                  Color color, float dim){
        Draw.color(color, frameAlpha * dim);
        Lines.stroke(1.2f);

        rectangle(left, bottom, right, top);
        rectangle(innerLeft, innerBottom, innerRight, innerTop);

        //the four corner lines make the top face read as the raised face of the
        //hood instead of a second, unrelated rectangle
        Lines.line(left, bottom, innerLeft, innerBottom);
        Lines.line(right, bottom, innerRight, innerBottom);
        Lines.line(left, top, innerLeft, innerTop);
        Lines.line(right, top, innerRight, innerTop);
    }

    private static void drawEnergy(float left, float bottom, float right, float top, Color color, float dim){
        Lines.stroke(2f);

        for(int i = 0; i < energyLines; i++){
            //each line runs a third of the cycle apart and sweeps the top face
            //along the grid, from the bottom edge to the top edge
            float phase = (Time.time / cycleTicks + i / (float)energyLines) % 1f;
            float y = bottom + (top - bottom) * phase;
            //fade in at the bottom edge and out at the top edge, so a cycle has no pop
            float fade = Mathf.sin(phase * Mathf.pi);

            Draw.color(color, energyAlpha * fade * dim);
            Lines.line(left, y, right, y);
        }
    }

    private static void rectangle(float left, float bottom, float right, float top){
        Lines.line(left, bottom, right, bottom);
        Lines.line(right, bottom, right, top);
        Lines.line(right, top, left, top);
        Lines.line(left, top, left, bottom);
    }
}
