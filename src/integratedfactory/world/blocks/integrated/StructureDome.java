package integratedfactory.world.blocks.integrated;

import arc.graphics.Color;
import arc.graphics.g2d.Draw;
import arc.graphics.g2d.Fill;
import arc.graphics.g2d.Lines;
import arc.math.Mathf;
import arc.struct.FloatSeq;
import arc.util.Time;
import arc.util.Tmp;
import mindustry.graphics.Drawf;
import mindustry.graphics.Layer;
import mindustry.graphics.Pal;

import static mindustry.Vars.*;

/**
 * The client-only dome of one formed integrated factory.
 *
 * <p>It is drawn from {@link FactoryCore.FactoryCoreBuild#draw()}, not created
 * as an {@link mindustry.entities.Effect}, so it cannot rely on
 * {@code Effect.shouldCreate()} and checks the game's {@code effects} setting
 * itself. On structure failure only the returning drone remains visible.
 * Flight and opacity are local visual state, never saved or synced.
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

    /** The frame can still be fading out after a power loss. */
    public static boolean visible(FactoryCore.FactoryCoreBuild core){
        return !headless && renderer != null && renderer.enableEffects && core.formed
            && core.domeAlpha > minPower;
    }

    /**
     * The fraction of the power the structure asked for that the graph actually
     * supplied, in {@code 0..1}. The graph's satisfaction is the same value the
     * vanilla consumers use for their status, so a half-powered structure draws
     * a half-opacity dome and an unpowered one draws none after fading.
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

    private static final float landingDuration = 40f;
    private static final float launchDuration = 108f;

    static void update(FactoryCore.FactoryCoreBuild core){
        float power = powerFraction(core);
        float dt = Time.delta;
        float previousFlight = core.flight;
        if(core.formed && (core.flight > 0f || power > minPower)){
            // Keep the last valid destination while the scanner clears invalid bounds.
            core.destinationX = (outerLeft(core) + outerRight(core)) / 2f;
            core.destinationY = (outerBottom(core) + outerTop(core)) / 2f;
            core.flight = Math.min(1f, core.flight + dt / launchDuration);
        }else{
            core.flight = Math.max(0f, core.flight - dt / 72f);
        }
        core.landingTime = previousFlight > 0f && core.flight == 0f ? landingDuration : Math.max(0f, core.landingTime - dt);
        core.satelliteAge = core.flight > 0f ? core.satelliteAge + dt : 0f;
        float target = power > minPower ? intensity(power) : 0f;
        core.domeAlpha = core.flight < 1f || !core.formed ? 0f :
            Mathf.approach(core.domeAlpha, target, dt / 36f);
    }

    public static void draw(FactoryCore.FactoryCoreBuild core){
        if(headless || renderer == null || !renderer.enableEffects || (core.flight <= 0f && core.landingTime <= 0f)) return;
        float z = Draw.z();
        if(visible(core)) drawFrameLayers(core);
        Draw.z(Layer.power + 1.5f);
        if(core.landingTime > 0f) padBurst(core, landingDuration - core.landingTime, true);
        if(core.flight > 0f){
            if(core.satelliteAge < 40f && core.formed) padBurst(core, core.satelliteAge, false);
            satellite(core, core.destinationX, core.destinationY);
        }
        Draw.z(z);
        Draw.reset();
    }

    private static void drawFrameLayers(FactoryCore.FactoryCoreBuild core){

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
        float dim = core.domeAlpha;
        Color color = Pal.accent;
        float previousZ = Draw.z();

        //above blocks and props, below the transfer links and the state bar
        Draw.z(Layer.blockOver - 0.5f);

        drawFill(innerLeft, innerBottom, innerRight, innerTop, color, dim);
        drawGrid(innerLeft, innerBottom, innerRight, innerTop, color, dim);
        drawFrame(left, bottom, right, top, innerLeft, innerBottom, innerRight, innerTop, color, dim);
        drawEnergy(innerLeft, innerBottom, innerRight, innerTop, color, dim);

        //the state bar and every later block assume the z and colour they left behind
        Draw.z(previousZ);
        Draw.reset();
    }

    // Deterministic particles keep their directions between renders, including map screenshots.
    private static void padBurst(FactoryCore.FactoryCoreBuild core, float age, boolean landing){
        float x = core.x, y = core.y, fade = 1f - age / 40f;
        float wave = Mathf.clamp(age / (landing ? 13f : 23f));
        float spread = 1f - fade * fade * fade;
        for(int i = 0; i < 20; i++){
            float angle = i * 137.51f + core.id % 90;
            float dx = Mathf.cosDeg(angle), dy = Mathf.sinDeg(angle);
            float distance = 4f + spread * (12f + i * 7 % 17);
            float px = x + dx * distance, py = y + dy * distance;
            if(landing || i % 2 == 0){
                Draw.color(Color.lightGray, (landing ? 0.58f : 0.32f) * fade);
                Fill.circle(px, py, (2f + i % 4) * spread);
            }
            if(!landing){
                Draw.color(core.team.color, fade);
                Lines.stroke(1.7f * fade);
                Lines.line(px, py, px + dx * 7f * fade, py + dy * 7f * fade);
            }
        }
        if(wave < 1f){
            Draw.color(core.team.color, Color.white, 1f - wave);
            Lines.stroke((landing ? 3f : 2.4f) * (1f - wave));
            Lines.circle(x, y, 3f + (landing ? 23f * wave : 26f * wave * (2f - wave)));
            float flash = Mathf.clamp(1f - age / 10f);
            Draw.color(core.team.color, flash * 0.48f);
            Fill.circle(x, y, 14f * flash);
            Draw.color(Color.white, flash);
            Fill.circle(x, y, 7f * flash);
        }
        Lines.stroke(1f);
        Draw.color();
    }

    // Accelerate away from the pad, then brake at the hover point. The same
    // curve is traversed in reverse if the shell breaks during ascent.
    private static float travel(float t){
        float u = t * t;
        return u * u * (3f - 2f * u);
    }

    private static float altitude(float t, float p){
        return 26f * Mathf.sin(p * Mathf.pi) + 32f * t * t * (1f - p);
    }

    private static void flare(float x, float y, float angle, float strength, Color team){
        Draw.color();
        Draw.blend(arc.graphics.Blending.additive);
        float alpha = Mathf.clamp(strength);
        Fill.light(x, y, 32, 46f * strength, Tmp.c2.set(team).a(0.95f * alpha), Tmp.c1.set(team).a(0f));
        Fill.light(x, y, 24, 23f * strength, Tmp.c2.set(Color.white).a(alpha), Tmp.c1.set(team).a(0f));
        for(int i = 0; i < 4; i++){
            float a = angle + 90f * i;
            Draw.color(team, 0.84f * strength);
            Drawf.tri(x, y, 8f * strength, 44f * strength, a);
            Draw.color(Color.white, alpha);
            Drawf.tri(x, y, 3f * strength, 32f * strength, a);
        }
        Draw.blend();
        Draw.color();
    }

    // PROTOTYPE / 一次性. The ground shadow follows the flight across the roof.
    private static void satellite(FactoryCore.FactoryCoreBuild core, float cx, float cy){
        float t = core.flight;
        float p = travel(t);
        float x = core.x + (cx - core.x) * p, ground = core.y + (cy - core.y) * p;
        float lift = altitude(t, p) + 1.6f * Mathf.sin((core.satelliteAge - launchDuration) / 15f) * p;
        float boost = Mathf.sin(t * Mathf.pi);
        float y = ground + lift, size = Mathf.clamp(t * 9f) * (1f + 0.38f * boost * boost);
        Draw.z(Layer.power + 2f);
        Draw.color(Color.black, 0.38f);
        Fill.circle(x, ground - 5f * p, 5f * size);
        if(core.formed && t < 1f){
            // Sample the ascent arc behind the nozzle. Fade out before hovering.
            float thrust = Mathf.clamp((1f - t) * 4f) * Mathf.clamp(core.satelliteAge / 12f);
            for(int i = 20; i > 0; i--){
                float u = t - i / launchDuration;
                if(u <= 0f) continue;
                float q = travel(u);
                float tx = core.x + (cx - core.x) * q;
                float ty = core.y + (cy - core.y) * q + altitude(u, q);
                float heat = 1f - i / 21f;
                Draw.color(Color.lightGray, core.team.color, heat);
                Draw.alpha(thrust * heat);
                Fill.circle(tx, ty, (7f - heat * 3f) * thrust);
                Draw.color(Color.white, heat * heat * thrust);
                Fill.circle(tx, ty, 2.6f * heat * thrust);
            }
            flare(x, y, 150f * t + 15f, thrust * (0.38f + 0.72f * boost * boost), core.team.color);
        }else if(!core.formed && t < 0.4f){
            float brake = 1f - t / 0.4f;
            Draw.color(core.team.color, brake);
            Lines.stroke(1.3f);
            Lines.circle(core.x, core.y, 4f + 15f * (1f - brake));
            Lines.stroke(1f);
        }
        float angle = -108f * (1f - t) * (1f - t);
        for(int i = 0; i < 4; i++){
            float direction = angle + i * 90f;
            float dx = Mathf.cosDeg(direction), dy = Mathf.sinDeg(direction);
            float r = size * (2f + 0.55f * Mathf.sin(core.satelliteAge / 3f + i * 0.3f) + 1.3f * (1f - t));
            float ex = x + size * 7f * dx;
            float ey = y + size * 7f * dy;
            Draw.color(core.team.color, 0.22f);
            Fill.circle(ex, ey, r * 1.55f);
            Draw.color(core.team.color);
            Fill.circle(ex, ey, r);
            Draw.color(Color.white);
            Fill.circle(ex - dx * r * 0.35f, ey - dy * r * 0.35f, r * 0.52f);
        }
        Draw.color();
        Draw.rect(arc.Core.atlas.find("integrated-factory-target-dummy-unit-full"), x, y, 13f * size, 13f * size, angle);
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
