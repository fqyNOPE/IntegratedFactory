package integratedfactory.world.blocks.integrated;

import arc.Events;
import arc.struct.IntMap;
import mindustry.Vars;
import mindustry.game.EventType.TileChangeEvent;
import mindustry.game.EventType.TilePreChangeEvent;
import mindustry.game.EventType.WorldLoadEvent;
import mindustry.gen.Building;
import mindustry.world.Block;
import mindustry.world.Tile;

/**
 * Change source for {@link FactoryCore.FactoryCoreBuild}'s structure scans.
 *
 * <p>Only changes a scan can actually observe are recorded. A tile is relevant
 * when either side is a frame part (shell, core or port), or when either side
 * has an item, liquid or power module. A plain wall has none of those, so its
 * placement or removal does not advance {@link #revision()} and every core
 * skips it at the first comparison. The classification reads the old and new
 * tile in the two upstream change events while the reused {@code Tile} still
 * carries that side's block and building; only the resulting bit mask and
 * position are copied out. It never looks at a block name.
 *
 * <p>Recorded changes are indexed by tile and 16x16 bucket revision. A core
 * queries only its own dependency rectangle: the bucket's maximum revision
 * rejects untouched areas in O(1), and only buckets with newer records check
 * their exact tile revisions. There is no per-controller walk over the whole
 * change history, and an unrelated change anywhere costs one revision
 * comparison until it falls inside that core's box.
 *
 * <p>For a formed core the box is the candidate/prefix window around the anchor:
 * {@code [x-maxSize, x+maxSize] x [y-maxSize, y+maxSize]}, clipped to the map. That includes the one
 * extra anchor column/row outside the prefix window used to find a neighbouring
 * core, and covers a formed core's scan. An unformed core's full invalidation
 * range is wider: {@link FactoryCore.FactoryCoreBuild} also keeps the
 * {@link FactoryStructure.Dependency} reported by its last scan (the fallback
 * BFS bounding box plus an adjacent ring) and passes both ranges to
 * {@link #changedWithinBox}.
 *
 * <p>World loads increment an epoch and drop the grid and pending pre-change
 * masks; cores that have not observed the new epoch scan on their next update.
 * The tracker never reads all tiles or iterates all cores.
 */
public final class StructureInvalidation{
    /** Reach of a scan from the core anchor; the prefix window spans anchor-(maxSize-1)..anchor+maxSize and another core anchor may sit one tile further out. */
    static final int radius = FactoryStructure.maxSize;
    /** Bucket edge in tiles. A bucket's revision is the newest relevant change it contains. */
    private static final int bucketShift = 4;
    private static final int bucketSize = 1 << bucketShift;
    private static final int framePartBit = 1;
    private static final int modulesBit = 2;

    /** Newest relevant-change revision of every tile, indexed by y * gridWidth + x. */
    private static long[] tileRevision = new long[0];
    /** Newest relevant-change revision of every bucket, indexed by bucket row and column. */
    private static long[] bucketRevision = new long[0];
    private static int gridWidth, gridHeight, bucketColumns;
    /** Old-side masks saved by TilePreChangeEvent until the matching post-change event. */
    private static final IntMap<Integer> pendingMasks = new IntMap<>();
    /** Monotonic count of recorded relevant TileChangeEvents. */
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
        Events.on(TilePreChangeEvent.class, event -> remember(event.tile));
        Events.on(TileChangeEvent.class, event -> record(event.tile));
        Events.on(WorldLoadEvent.class, event -> reload());
    }

    /** Copies the old side's capability mask before the reused tile is overwritten. */
    private static void remember(Tile tile){
        if(tile == null) return;
        pendingMasks.put(tile.array(), capabilityMask(tile));
    }

    private static void record(Tile tile){
        if(tile == null) return;
        Integer old = pendingMasks.remove(tile.array());
        int oldMask = old == null ? -1 : old;
        int newMask = capabilityMask(tile);
        //A missing pre-change record is unknown, so it stays conservative. Both
        //sides empty means neither geometry, power nor logistics can observe it.
        if(oldMask == 0 && newMask == 0) return;

        ensureGrid();
        if(tileRevision.length == 0) return;
        revision++;
        FactoryStructure.clearSharedScans();

        //A multiblock placement only fires its final TileChangeEvent on the
        //anchor. Upstream assigns the other footprint tiles directly in pass 1
        //after their temporary air reset, so copy the complete final footprint
        //here. Every relevant cell then lands in the same revision and can be
        //found by whichever dependency box contains it.
        Block placed = tile.block();
        if(placed.size > 1){
            int offset = -(placed.size - 1) / 2;
            for(int dx = 0; dx < placed.size; dx++){
                for(int dy = 0; dy < placed.size; dy++){
                    Tile other = Vars.world.tile(tile.x + dx + offset, tile.y + dy + offset);
                    if(other == null || other.block() != placed || capabilityMask(other) == 0) continue;
                    mark(other.x, other.y);
                }
            }
        }
        mark(tile.x, tile.y);
    }

    private static void mark(int x, int y){
        tileRevision[y * gridWidth + x] = revision;
        bucketRevision[(y >> bucketShift) * bucketColumns + (x >> bucketShift)] = revision;
    }

    /**
     * The parts of a tile state the structure, power and routing scans read:
     * frame membership/type and the presence of modules that can join those
     * lists. This is capability based, not a block-name list.
     */
    private static int capabilityMask(Tile tile){
        Block block = tile.block();
        Building build = tile.build;
        int mask = 0;
        if(FactoryStructure.isFramePart(block)) mask |= framePartBit;
        if(block.hasItems || block.hasLiquids || block.hasPower
            || (build != null && (build.items != null || build.liquids != null || build.power != null))){
            mask |= modulesBit;
        }
        return mask;
    }

    private static void reload(){
        epoch++;
        FactoryStructure.clearSharedScans();
        pendingMasks.clear();
        gridWidth = 0;
        gridHeight = 0;
        bucketColumns = 0;
        tileRevision = new long[0];
        bucketRevision = new long[0];
    }

    /** Sizes the grids to the current map, discarding old sums after a resize. */
    private static void ensureGrid(){
        int width = Vars.world.width(), height = Vars.world.height();
        if(tileRevision.length > 0 && gridWidth == width && gridHeight == height) return;
        gridWidth = width;
        gridHeight = height;
        if(width <= 0 || height <= 0){
            tileRevision = new long[0];
            bucketRevision = new long[0];
            bucketColumns = 0;
            return;
        }
        bucketColumns = (width + bucketSize - 1) >> bucketShift;
        int bucketRows = (height + bucketSize - 1) >> bucketShift;
        tileRevision = new long[width * height];
        bucketRevision = new long[bucketColumns * bucketRows];
    }

    /** Revision of the newest recorded relevant change. */
    static long revision(){
        return revision;
    }

    /** Current world-load epoch. */
    static int epoch(){
        return epoch;
    }

    /**
     * Whether any recorded relevant change after {@code seenRevision} lies in the
     * candidate/prefix box {@code [cx-maxSize, cx+maxSize] x [cy-maxSize, cy+maxSize]} around the
     * core anchor. This is the complete range for a formed core, but only the
     * base range for an unformed core: its fallback dependency box from
     * {@link FactoryStructure.Dependency} must also be checked via
     * {@link #changedWithinBox}. Returns true when the tracker was never
     * installed, so the caller can only err on the side of scanning.
     */
    static boolean changedWithin(long seenRevision, int centerX, int centerY){
        return changedWithinBox(seenRevision,
            centerX - radius, centerY - radius, centerX + radius, centerY + radius);
    }

    /**
     * Whether any recorded relevant change after {@code seenRevision} lies in the
     * given inclusive rectangle, clipped to the current map. Returns true when
     * the tracker was never installed, so the caller can only err on the side of
     * scanning.
     */
    static boolean changedWithinBox(long seenRevision, int minX, int minY, int maxX, int maxY){
        if(!installed) return true;
        if(seenRevision > revision) return true;
        if(seenRevision == revision) return false;
        if(minX > maxX || minY > maxY) return false;

        int mapWidth = Vars.world.width(), mapHeight = Vars.world.height();
        if(mapWidth <= 0 || mapHeight <= 0) return false;
        ensureGrid();
        if(tileRevision.length == 0) return false;
        minX = Math.max(0, minX);
        maxX = Math.min(mapWidth - 1, maxX);
        minY = Math.max(0, minY);
        maxY = Math.min(mapHeight - 1, maxY);
        if(minX > maxX || minY > maxY) return false;

        //Buckets reject untouched neighbourhoods cheaply; only newer buckets
        //need their exact tiles inspected, so a change just outside the box in
        //the same bucket is not mistaken for a hit.
        int bx0 = minX >> bucketShift, bx1 = maxX >> bucketShift;
        int by0 = minY >> bucketShift, by1 = maxY >> bucketShift;
        for(int by = by0; by <= by1; by++){
            int row = by * bucketColumns;
            int y0 = Math.max(minY, by << bucketShift);
            int y1 = Math.min(maxY, ((by + 1) << bucketShift) - 1);
            for(int bx = bx0; bx <= bx1; bx++){
                if(bucketRevision[row + bx] <= seenRevision) continue;
                int x0 = Math.max(minX, bx << bucketShift);
                int x1 = Math.min(maxX, ((bx + 1) << bucketShift) - 1);
                for(int y = y0; y <= y1; y++){
                    int base = y * gridWidth;
                    for(int x = x0; x <= x1; x++){
                        if(tileRevision[base + x] > seenRevision) return true;
                    }
                }
            }
        }
        return false;
    }
}
