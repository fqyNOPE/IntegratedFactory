package integratedfactory.world.blocks.integrated;

import arc.graphics.Color;
import arc.struct.ObjectMap;
import integratedfactory.content.Fx;
import mindustry.gen.Building;

import static mindustry.Vars.*;

/**
 * The transfer and ambient visuals of one formed integrated factory.
 *
 * <p>These are the only effects the core emits: a move from the core to an
 * interior factory (feed) and a move from an interior factory back into the
 * core (collect). A move that already happened is highlighted with the vanilla
 * {@code Fx.itemTransfer}, coloured with the moved item or liquid, plus a pale
 * {@link Fx#logisticsLink} line along the same axis. No liquid stream is drawn:
 * a liquid move reuses the same effect with the liquid's colour, as the spec
 * requires.
 *
 * <p>The throttle key is the core, the target building and the direction: one
 * effect per key per {@link #interval} <b>ticks</b>, and the two directions
 * count separately. The throttle state lives in the core (one {@link Log} per
 * direction) so it is cleared by a structure rescan and never saved, synced or
 * sent over the network.
 *
 * <p>Every window here is counted in ticks of the core itself
 * ({@code FactoryCoreBuild.fxTick}), not in {@code Time.time}. The interval
 * must not be compared against {@code Time.time} directly: that clock is
 * scaled by {@code Time.delta}, and the delta provider is a runtime detail
 * (Arc's default is {@code min(graphics.getDeltaTime() * 60f, 3f)}, so it
 * advances in ticks in v160.8, but a paused or heavily hitched frame moves it
 * by something other than one). Vanilla converts the same way: {@code
 * Block.dumpTime} is documented in ticks (5 = 12 times per second,
 * {@code Block.java:444-445}) and {@code Drill} hands that tick count straight
 * to {@code timer(...)} ({@code Drill.java:288}); a building timer compares
 * against {@code Time.time} ({@code Building.timer(int, float)} uses
 * {@code arc.util.Interval}), so every such window depends on what
 * {@code Time.time} means. Counting the core's own ticks keeps the window
 * exact: one update is one tick, whatever the frame rate does.
 *
 * <p>The counters grow in headless too, because the verification fixture has no
 * renderer and would otherwise see nothing. They are incremented before the
 * effect is created, and only while the visuals are actually allowed: a client
 * with the {@code effects} setting off counts nothing, which is what makes the
 * off screenshot's counters stay put.
 */
public final class TransferFx{
    /** Ticks between two effects of the same core, target and direction: 6 ticks = 0.1 s at 60 ticks per second. */
    public static final long interval = 6L;
    /** Ticks between two ambient motes of one core: 25 ticks = about 0.42 s at 60 ticks per second. */
    public static final long ambientInterval = 25L;

    private TransferFx(){
    }

    /**
     * The last effect tick of one direction, keyed by the target building. The
     * map is plain runtime state of one core: a rescan clears it, nothing about
     * it is written to a save and it is never synced.
     */
    public static class Log{
        private final ObjectMap<Building, Long> last = new ObjectMap<>();

        public void clear(){
            last.clear();
        }

        public boolean ready(Building target, long tick){
            //the first move of a key is always shown; afterwards the 6-tick
            //window is measured from the previous effect, not from the last move
            Long previous = last.get(target);
            return previous == null || tick - previous >= interval;
        }

        public void mark(Building target, long tick){
            last.put(target, tick);
        }
    }

    /**
     * Whether the visuals may appear. Headless has no renderer and no player, so
     * the counters there stand in for the effects; a client follows the game's
     * {@code effects} setting, which {@code Renderer.enableEffects} mirrors.
     */
    public static boolean active(){
        return headless || (renderer != null && renderer.enableEffects);
    }

    /** One item or liquid move from the core into a factory. */
    public static void feed(FactoryCore.FactoryCoreBuild core, Building factory, Color color){
        if(!active() || !core.feedFxLog.ready(factory, core.fxTick)) return;

        core.feedFxLog.mark(factory, core.fxTick);
        core.feedFxEmissions++;
        emit(core.x, core.y, factory, color);
    }

    /** One item or liquid move from a factory back into the core. */
    public static void collect(FactoryCore.FactoryCoreBuild core, Building factory, Color color){
        if(!active() || !core.collectFxLog.ready(factory, core.fxTick)) return;

        core.collectFxLog.mark(factory, core.fxTick);
        core.collectFxEmissions++;
        emit(factory.x, factory.y, core, color);
    }

    /**
     * One ambient mote above a formed core. The caller decides when a mote is
     * due (one every {@link #ambientInterval} core ticks); this method still
     * checks the setting itself because the caller does not know it.
     */
    public static void ambient(FactoryCore.FactoryCoreBuild core, Color color){
        //no renderer, no ambient: headless stays at zero, which the fixture asserts
        if(headless || renderer == null || !renderer.enableEffects) return;

        core.ambientFxEmissions++;
        Fx.coreAmbient.at(core.x, core.y, 0f, color);
    }

    /** The vanilla transfer plus the link line, both from the source to the target building. */
    private static void emit(float sourceX, float sourceY, Building target, Color color){
        //the vanilla effect keeps its 12-tick lifetime and travels the same
        //pow3 path a player-to-building transfer does; only the colour differs
        mindustry.content.Fx.itemTransfer.at(sourceX, sourceY, 0f, color, target);
        Fx.logisticsLink.at(sourceX, sourceY, 0f, color, target);
    }
}
