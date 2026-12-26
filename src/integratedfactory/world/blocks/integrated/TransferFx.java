package integratedfactory.world.blocks.integrated;

import arc.graphics.Color;
import arc.struct.ObjectMap;
import arc.util.Time;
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
 * <p>Two different unscaled clocks are used here, on purpose. Every throttle
 * window is counted in ticks of the core itself
 * ({@code FactoryCoreBuild.fxTick}), which advances once per core
 * {@code updateTile}: one update is one tick, whatever the frame rate or a
 * boost's {@code timeScale} does. The throttle must stay on that count and
 * never be switched to {@code delta()} / {@code edelta()} or scaled by
 * {@code timeScale}; comparing it with {@code Time.time} would let a paused or
 * hitched frame move a window by something other than one tick. Vanilla
 * converts the same way: {@code Block.dumpTime} is documented in ticks (5 = 12
 * times per second, {@code Block.java:444-445}) and {@code Drill} hands that
 * tick count straight to {@code timer(...)} ({@code Drill.java:288}); a
 * building timer compares against {@code Time.time}
 * ({@code Building.timer(int, float)} uses {@code arc.util.Interval}).
 *
 * <p>Feed and collect each own an independent {@link Active} pool with at most
 * {@link #maxActive} live slot records per core and direction. Their records
 * follow the lifetime of the client Effect itself on the global unscaled
 * {@code Time.time} clock. In v160.8 {@code EffectState.update()} adds
 * {@code Time.delta} to its own {@code time} and removes the effect once
 * {@code time >= lifetime}, while {@code Time.update()} adds that same delta
 * to {@code Time.time}. A slot therefore expires at emission time plus the
 * effect lifetime; it is never multiplied by a building's {@code timeScale},
 * which only reaches {@code delta()} / {@code edelta()}. Both
 * {@code Fx.itemTransfer} (12 ticks, also reused by the liquid feed) and
 * {@link Fx#collectRay} (16 ticks) obey this rule.
 *
 * <p>The throttle is checked before the cap: an attempt that is inside its
 * window never reaches the slot check, and one that reaches the slot check and
 * is refused must not mark the throttle or increment the emission counters.
 * Items and liquids of one direction share only that direction's pool; a full
 * feed pool neither reserves nor blocks collect slots, and the reverse is also
 * true. Slots belong to the building object, not to the structure: a rescan
 * still clears all four throttle logs (see {@link Log}), but live slot records
 * in both directions keep counting down until their effects actually end.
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
    /**
     * Most transfer effects one core may have alive at once per direction:
     * feed has a pool of this size, and collect has a separate pool of this
     * size. Items and liquids share the pool of their direction, so each
     * direction may have at most 32 and one core at most 64 in both directions
     * together. An emission occupies one slot for the whole lifetime of its
     * effect; the particles drawn inside one effect do not split the count.
     * Ambient motes, the dome, state bars and other direct drawing are not part
     * of either pool.
     */
    public static final int maxActive = 32;
    /**
     * Lifetime of a feed effect: v160.8 {@code Fx.itemTransfer} is created with
     * {@code new Effect(12f, ...)}. The liquid feed reuses that same effect.
     */
    public static final float feedLifetime = 12f;
    /** Lifetime of the collect beam: {@link Fx#collectRay} is a 16-tick Effect. */
    public static final float collectLifetime = 16f;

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
     * The live transfer slots of one direction of one core, independent of the
     * throttle {@link Log}s and of the other direction's slots. A core holds a
     * separate instance for feed and collect. The storage is fixed at
     * {@link #maxActive} entries and belongs to the building object: a new
     * building starts empty, nothing is saved or synced, and a structure rescan
     * never clears it. Expired entries are released before every admission, so
     * a free slot can be used by a later real move in the same tick; a refused
     * attempt adds no entry and leaves no pending emission.
     */
    public static final class Active{
        private final float[] expires = new float[maxActive];
        private int count;

        public void clear(){
            count = 0;
        }

        /** Drops every slot whose effect lifetime ended at or before {@code now}. */
        public void release(float now){
            int kept = 0;
            for(int i = 0; i < count; i++){
                if(expires[i] > now){
                    expires[kept++] = expires[i];
                }
            }
            count = kept;
        }

        /**
         * Releases due slots, then reserves one for an effect of
         * {@code lifetime} starting at {@code now}. Returns false without
         * changing anything when all {@link #maxActive} slots of this
         * direction are still alive.
         */
        public boolean acquire(float now, float lifetime){
            release(now);
            if(count >= maxActive) return false;
            expires[count++] = now + lifetime;
            return true;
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
        //the throttle check comes first; a refused slot must not spend the window
        if(!core.feedFxActive.acquire(Time.time, feedLifetime)) return;

        log.mark(factory, core.fxTick);
        core.feedFxEmissions++;
        //the vanilla effect keeps its 12-tick lifetime and travels the same
        //pow3 path a player-to-building transfer does; only the colour differs
        mindustry.content.Fx.itemTransfer.at(core.x, core.y, 0f, color, factory);
    }

    private static void collect(FactoryCore.FactoryCoreBuild core, Log log, Building factory, Color color, long interval){
        if(!active() || !log.ready(factory, core.fxTick, interval)) return;
        //the throttle check comes first; a refused slot must not spend the window
        if(!core.collectFxActive.acquire(Time.time, collectLifetime)) return;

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
