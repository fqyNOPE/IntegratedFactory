package integratedfactory.world.blocks.integrated;

import mindustry.Vars;
import mindustry.game.EventType.TileChangeEvent;
import mindustry.game.EventType.WorldLoadEvent;
import mindustry.world.Tile;

import arc.Events;

/**
 * Positional invalidation source for {@link FactoryCore.FactoryCoreBuild}'s
 * structure scans.
 *
 * <p>{@code world.tileChanges} is a session-wide counter: any tile change makes
 * every core that polls it rescan. This tracker keeps the positions of recent
 * {@code TileChangeEvent}s instead. {@link #changedWithin} is only the
 * candidate/prefix box around the core anchor:
 * {@code [x-16, x+16] x [y-16, y+16]}, clipped to the map. That includes the
 * one extra anchor column/row outside the prefix window used to find a
 * neighbouring core, and covers a formed core's scan. An unformed core's full
 * invalidation range is wider: {@link FactoryCore.FactoryCoreBuild} also keeps
 * the {@link FactoryStructure.Dependency} reported by its last scan (the
 * fallback BFS bounding box plus an adjacent ring) and passes both ranges to
 * {@link #changedWithinBox}.
 *
 * <p>Records are kept in a fixed-size ring by event revision. A core remembers
 * the last revision it checked (or scanned); if more changes happened than the
 * ring still holds, it conservatively rescans, so no change is ever lost. World
 * loads increment an epoch and clear the ring; cores that have not observed the
 * new epoch scan on their next update. The tracker never reads all tiles or
 * iterates all cores.
 */
public final class StructureInvalidation{
    /** Reach of a scan from the core anchor; the prefix window spans anchor-15..anchor+16 and a core anchor may sit one tile further out. */
    static final int radius = FactoryStructure.maxSize;
    /** Recent tile changes retained for per-core box checks. A full ring only forces a scan of cores that lost records. */
    private static final int capacity = 1 << 14;
    private static final int[] changedX = new int[capacity];
    private static final int[] changedY = new int[capacity];
    /** Index where the next change is written. */
    private static int next;
    /** Number of valid records in the ring; equals the revision span they cover. */
    private static int size;
    /** Monotonic count of recorded TileChangeEvents. */
    private static long revision;
    /** Incremented on every world load; a new core or a reloaded world has not observed the new value. */
    private static int epoch;
    private static boolean installed;

    private StructureInvalidation(){
    }

    /** Registers the world listeners once. Called from the mod's {@code init()}. */
    public static void install(){
        if(installed) return;
        installed = true;
        Events.on(TileChangeEvent.class, event -> record(event.tile));
        Events.on(WorldLoadEvent.class, event -> reload());
    }

    private static void record(Tile tile){
        if(tile == null) return;
        changedX[next] = tile.x;
        changedY[next] = tile.y;
        next = (next + 1) % capacity;
        if(size < capacity) size++;
        revision++;
    }

    private static void reload(){
        epoch++;
        size = 0;
        next = 0;
    }

    /** Revision of the newest recorded change. */
    static long revision(){
        return revision;
    }

    /** Current world-load epoch. */
    static int epoch(){
        return epoch;
    }

    /**
     * Whether any recorded change after {@code seenRevision} lies in the
     * candidate/prefix box {@code [cx-16, cx+16] x [cy-16, cy+16]} around the
     * core anchor. This is the complete range for a formed core, but only the
     * base range for an unformed core: its fallback dependency box from
     * {@link FactoryStructure.Dependency} must also be checked via
     * {@link #changedWithinBox}. Returns true when records were lost, or when
     * the tracker was never installed, so the caller can only err on the side
     * of scanning.
     */
    static boolean changedWithin(long seenRevision, int centerX, int centerY){
        return changedWithinBox(seenRevision,
            centerX - radius, centerY - radius, centerX + radius, centerY + radius);
    }

    /**
     * Whether any recorded change after {@code seenRevision} lies in the given
     * inclusive rectangle, clipped to the current map. Returns true when records
     * were lost, or when the tracker was never installed, so the caller can
     * only err on the side of scanning.
     */
    static boolean changedWithinBox(long seenRevision, int minX, int minY, int maxX, int maxY){
        if(!installed) return true;
        if(seenRevision > revision) return true;
        long pending = revision - seenRevision;
        if(pending <= 0) return false;
        if(pending > size) return true; // the oldest still-needed changes were overwritten
        if(minX > maxX || minY > maxY) return false;

        int mapWidth = Vars.world.width(), mapHeight = Vars.world.height();
        minX = Math.max(0, minX);
        maxX = Math.min(mapWidth - 1, maxX);
        minY = Math.max(0, minY);
        maxY = Math.min(mapHeight - 1, maxY);
        if(minX > maxX || minY > maxY) return false;
        int count = (int)pending;
        int start = (next - count) % capacity;
        if(start < 0) start += capacity;
        for(int i = 0; i < count; i++){
            int index = start + i;
            if(index >= capacity) index -= capacity;
            int x = changedX[index], y = changedY[index];
            if(x >= minX && x <= maxX && y >= minY && y <= maxY){
                return true;
            }
        }
        return false;
    }
}
