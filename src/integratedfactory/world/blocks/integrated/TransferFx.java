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
 * core (collect). The two directions read differently on purpose: a feed is the
 * vanilla {@code Fx.itemTransfer} particle stream, a collect is the
 * two-layer {@link Fx#collectRay} beam, both coloured with the moved item or
 * liquid. No liquid stream is drawn: a liquid move reuses the same effect with
 * the liquid's colour, as the spec requires.
 *
 * <p>The throttle key is the core, the target building and the direction: one
 * effect per key per interval <b>ticks</b>, and the two directions count
 * separately. Items and liquids use different windows ({@link #itemInterval},
 * {@link #liquidInterval}) <i>and</i> different logs, so a mixed factory that
 * moves both cannot let its item move refresh the liquid window; the throttle
 * state lives in the core (one {@link Log} per direction and content kind) so it
 * is cleared by a structure rescan and never saved, synced or sent over the
 * network.
 *
 * <p>Every window here is counted in ticks of the core itself
 * ({@code FactoryCoreBuild.fxTick}), not in {@code Time.time}, and it advances
 * once per core {@code updateTile} regardless of the building's {@code timeScale}.
 * A core or interior factory boosted through {@code applyBoost} therefore keeps
 * exactly the same item window: the throttle must stay on this unscaled tick
 * count and never be switched to {@code delta()} / {@code edelta()} or scaled by
 * {@code timeScale}. The interval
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
    /**
     * Ticks between two item effects of the same core, target and direction:
     * 8 ticks = 0.133 s at 60 ticks per second, 7.5 effects per second. #49
     * lowered the frequency by 25% from the previous 6-tick window (10 effects
     * per second): 8 is the only integer tick window that gives exactly 3/4.
     */
    public static final long itemInterval = 8L;
    /**
     * Ticks between two liquid effects of the same core, target and direction:
     * 30 ticks = 0.5 s at 60 ticks per second, 3.75 times sparser than the
     * item window. A liquid factory moves every tick, so the item window drew a
     * stream that buried the blocks underneath; the liquid path keeps the same
     * event, just much sparser.
     */
    public static final long liquidInterval = 30L;
    /**
     * Ticks between two ambient motes of one core: 100 ticks = about 1.7 s at
     * 60 ticks per second. This is the 1/4 frequency of the previous 25-tick
     * window: the motes are background atmosphere, not a readout of the core's
     * work, and one per 0.42 s read as a busy stream around the sprite.
     */
    public static final long ambientInterval = 100L;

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

        /**
         * Whether the effect of this key is due. The first move of a key is
         * always shown; afterwards the window is measured from the previous
         * effect, not from the last move, and against the caller's interval
         * because items and liquids throttle at different rates.
         */
        public boolean ready(Building target, long tick, long interval){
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

    /** One item move from the core into a factory: the vanilla transfer particles. */
    public static void feedItem(FactoryCore.FactoryCoreBuild core, Building factory, Color color){
        feed(core, core.feedFxLog, factory, color, itemInterval);
    }

    /** One liquid move from the core into a factory: the same particles, at the liquid rate. */
    public static void feedLiquid(FactoryCore.FactoryCoreBuild core, Building factory, Color color){
        feed(core, core.feedLiquidFxLog, factory, color, liquidInterval);
    }

    /** One item move from a factory back into the core: the collect ray. */
    public static void collectItem(FactoryCore.FactoryCoreBuild core, Building factory, Color color){
        collect(core, core.collectFxLog, factory, color, itemInterval);
    }

    /** One liquid move from a factory back into the core: the same ray, at the liquid rate. */
    public static void collectLiquid(FactoryCore.FactoryCoreBuild core, Building factory, Color color){
        collect(core, core.collectLiquidFxLog, factory, color, liquidInterval);
    }

    private static void feed(FactoryCore.FactoryCoreBuild core, Log log, Building factory, Color color, long interval){
        if(!active() || !log.ready(factory, core.fxTick, interval)) return;

        log.mark(factory, core.fxTick);
        core.feedFxEmissions++;
        //the vanilla effect keeps its 12-tick lifetime and travels the same
        //pow3 path a player-to-building transfer does; only the colour differs
        mindustry.content.Fx.itemTransfer.at(core.x, core.y, 0f, color, factory);
    }

    private static void collect(FactoryCore.FactoryCoreBuild core, Log log, Building factory, Color color, long interval){
        if(!active() || !log.ready(factory, core.fxTick, interval)) return;

        log.mark(factory, core.fxTick);
        core.collectFxEmissions++;
        //the ray runs from the factory to the core: the source is the factory,
        //the data of the effect is the core it is delivered to
        Fx.collectRay.at(factory.x, factory.y, 0f, color, core);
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
}
