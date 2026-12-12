package integratedfactory.world.blocks.integrated;

import arc.math.geom.*;
import arc.struct.*;
import mindustry.gen.Building;
import mindustry.world.*;

import static mindustry.Vars.*;

/**
 * Scans the integrated-factory structure a core belongs to and decides whether
 * it is formed.
 *
 * <p>A structure is the four-neighbour connected mass of shells, ports and
 * cores around the core. Its bounding box is the candidate rectangle: it must
 * be 8 to 16 tiles wide and high, its two-tile-thick frame must consist only of
 * shells, ports or cores, its interior may not contain a shell or a core, and
 * exactly one core may live inside it. A second core invalidates the whole
 * rectangle, so no core keeps working after another one is added.
 *
 * <p>The scan only reads the world; it keeps no state. {@link FactoryCore.FactoryCoreBuild}
 * copies the result onto itself and decides when to scan again.
 */
public class FactoryStructure{
    /** Inclusive bounds of the structure's outer edge, in tiles. */
    public static final int minSize = 8, maxSize = 16;
    /** Thickness of the shell band, in tiles. */
    public static final int thickness = 2;

    /** Why a scan did not end in a formed structure. */
    public enum FailReason{
        /** The rectangle is formed; no failure. */
        NONE,
        /** The connected structure's bounding box is outside {@link #minSize}..{@link #maxSize}. */
        SIZE_OUT_OF_RANGE,
        /** A tile of the two-tile-thick frame is not a shell, a port or a core. */
        FRAME_GAP,
        /** Two or more cores share one rectangle; none of them is trusted. */
        MULTIPLE_CORES,
        /** The frame encloses a shell in its interior space. */
        INTERIOR_BLOCK,
        /** The core is not fully inside the band, or is attached to no frame at all. */
        CORE_OFF_FRAME
    }

    /** One immutable scan result, in tile coordinates. */
    public static class Result{
        public final boolean formed;
        public final FailReason reason;
        public final int x, y, width, height;

        Result(boolean formed, FailReason reason, int x, int y, int width, int height){
            this.formed = formed;
            this.reason = reason;
            this.x = x;
            this.y = y;
            this.width = width;
            this.height = height;
        }
    }

    private FactoryStructure(){
    }

    /** Scans the structure around {@code core} and returns whether it is formed. */
    public static Result scan(Building core){
        if(core == null || core.tile == null || !(core.block instanceof FactoryCore)){
            return new Result(false, FailReason.CORE_OFF_FRAME, 0, 0, 0, 0);
        }

        int mapWidth = world.width();
        boolean[] visited = new boolean[mapWidth * world.height()];
        IntSeq queue = new IntSeq();
        Tile start = core.tile;

        int minX = start.x, minY = start.y, maxX = start.x, maxY = start.y;
        boolean framePartFound = false;

        visited[start.array()] = true;
        queue.add(start.array());

        //four-neighbour flood fill over the structure's own blocks; anything else ends the mass
        for(int index = 0; index < queue.size; index++){
            int position = queue.get(index);
            int x = position % mapWidth, y = position / mapWidth;
            minX = Math.min(minX, x);
            minY = Math.min(minY, y);
            maxX = Math.max(maxX, x);
            maxY = Math.max(maxY, y);

            for(Point2 direction : Geometry.d4){
                Tile next = world.tile(x + direction.x, y + direction.y);
                if(next == null || !isFramePart(next.block())) continue;

                int nextPosition = next.array();
                if(visited[nextPosition]) continue;
                visited[nextPosition] = true;
                //a core on its own is not sitting in a band, which the size check cannot express
                if(!(next.block() instanceof FactoryCore)) framePartFound = true;
                queue.add(nextPosition);
            }
        }

        int width = maxX - minX + 1, height = maxY - minY + 1;

        if(!framePartFound){
            return new Result(false, FailReason.CORE_OFF_FRAME, minX, minY, width, height);
        }
        if(width < minSize || width > maxSize || height < minSize || height > maxSize){
            return new Result(false, FailReason.SIZE_OUT_OF_RANGE, minX, minY, width, height);
        }

        //every tile of the two-tile band must be a shell, a port or a core
        for(int x = minX; x <= maxX; x++){
            for(int y = minY; y <= maxY; y++){
                boolean onFrame = x < minX + thickness || x > maxX - thickness
                    || y < minY + thickness || y > maxY - thickness;
                if(onFrame && !isFramePart(world.tile(x, y).block())){
                    return new Result(false, FailReason.FRAME_GAP, minX, minY, width, height);
                }
            }
        }

        //count the cores over the whole rectangle, so a core that is not connected
        //to the band cannot keep working next to the one that is
        ObjectSet<Building> cores = new ObjectSet<>();
        for(int x = minX; x <= maxX; x++){
            for(int y = minY; y <= maxY; y++){
                Tile tile = world.tile(x, y);
                if(tile.block() instanceof FactoryCore && tile.build != null){
                    cores.add(tile.build);
                }
            }
        }
        if(cores.size > 1){
            return new Result(false, FailReason.MULTIPLE_CORES, minX, minY, width, height);
        }

        //the interior may hold factories and ports, but no shell and no core
        for(int x = minX + thickness; x <= maxX - thickness; x++){
            for(int y = minY + thickness; y <= maxY - thickness; y++){
                Block block = world.tile(x, y).block();
                if(block instanceof FactoryCore){
                    return new Result(false, FailReason.CORE_OFF_FRAME, minX, minY, width, height);
                }
                if(block instanceof IntegratedShell){
                    return new Result(false, FailReason.INTERIOR_BLOCK, minX, minY, width, height);
                }
            }
        }

        return new Result(true, FailReason.NONE, minX, minY, width, height);
    }

    /** Whether a block counts as part of the structure's shell band. */
    static boolean isFramePart(Block block){
        return block instanceof IntegratedShell
            || block instanceof FactoryCore
            || block instanceof ItemInputPort
            || block instanceof ItemOutputPort
            || block instanceof LiquidInputPort
            || block instanceof LiquidOutputPort;
    }
}
