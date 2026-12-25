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
 * <p>The unit of judgement is the rectangle owned by one core, not the bounding
 * box of the connected mass of shells, ports and cores. A rectangle is 8 to 16
 * tiles wide and high, its two-tile-thick band consists only of shells, ports
 * or cores, its interior contains no shell of either size and it covers exactly
 * one core, whose whole 2x2 footprint lies in the band. Adjacent rectangles may
 * share any cell of their bands; shared cells and ports keep counting for both.
 *
 * <p>When several rectangles are legal for the same core, the smallest area
 * wins, then the smallest {@code y}, then the smallest {@code x}. The scan only
 * reads the world and keeps no state. {@link FactoryCore.FactoryCoreBuild}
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

    /**
     * Inclusive tile rectangle the latest scan actually depended on: the
     * candidate/prefix window around the core anchor, expanded by the
     * connected fallback search's bounding box plus one adjacent ring when no
     * candidate formed. Filled by {@link #scan}; never saved or synced.
     */
    public static class Dependency{
        public int minX, minY, maxX, maxY;

        void set(int minX, int minY, int maxX, int maxY){
            this.minX = minX;
            this.minY = minY;
            this.maxX = maxX;
            this.maxY = maxY;
        }

        void include(int minX, int minY, int maxX, int maxY){
            this.minX = Math.min(this.minX, minX);
            this.minY = Math.min(this.minY, minY);
            this.maxX = Math.max(this.maxX, maxX);
            this.maxY = Math.max(this.maxY, maxY);
        }
    }

    private FactoryStructure(){
    }

    /** Scans the structure around {@code core} and returns whether it is formed. */
    public static Result scan(Building core){
        return scan(core, null);
    }

    /**
     * Same scan, also recording the inclusive rectangle the scan depended on
     * into {@code dependency} when it is non-null.
     */
    public static Result scan(Building core, Dependency dependency){
        if(core == null || core.tile == null || !(core.block instanceof FactoryCore)){
            if(dependency != null) dependency.set(0, 0, -1, -1);
            return new Result(false, FailReason.CORE_OFF_FRAME, 0, 0, 0, 0);
        }

        Tile start = core.tile;
        int mapWidth = world.width(), mapHeight = world.height();
        if(dependency != null){
            //Candidates and the prefix window only read this box around the anchor,
            //including the extra anchor column/row used to find a neighbouring core.
            dependency.set(
                Math.max(0, start.x - maxSize), Math.max(0, start.y - maxSize),
                Math.min(mapWidth - 1, start.x + maxSize), Math.min(mapHeight - 1, start.y + maxSize));
        }

        //Only rectangles that intersect the core matter, and a candidate is at
        //most maxSize wide: the prefix tables cover just that local window.
        int windowMinX = Math.max(0, start.x - maxSize + 1);
        int windowMinY = Math.max(0, start.y - maxSize + 1);
        int windowMaxX = Math.min(mapWidth - 1, start.x + maxSize);
        int windowMaxY = Math.min(mapHeight - 1, start.y + maxSize);
        int stride = windowMaxX - windowMinX + 2;
        int rows = windowMaxY - windowMinY + 2;
        int[] nonFrame = new int[stride * rows];
        int[] shells = new int[stride * rows];

        for(int wy = 0; wy <= windowMaxY - windowMinY; wy++){
            for(int wx = 0; wx <= windowMaxX - windowMinX; wx++){
                Tile tile = world.tile(windowMinX + wx, windowMinY + wy);
                Block block = tile.block();
                int index = (wy + 1) * stride + (wx + 1);
                int nonFrameValue = isFramePart(block) ? 0 : 1;
                int shellValue = block instanceof IntegratedShell ? 1 : 0;
                nonFrame[index] = nonFrame[index - stride] + nonFrame[index - 1]
                    - nonFrame[index - stride - 1] + nonFrameValue;
                shells[index] = shells[index - stride] + shells[index - 1]
                    - shells[index - stride - 1] + shellValue;
            }
        }

        //One entry per core building: the anchor tile is the only tile whose
        //tile.build.tile is itself. An anchor one tile outside the window may
        //still overlap a candidate rectangle.
        Seq<Building> cores = new Seq<>();
        int coreMinX = Math.max(0, windowMinX - 1), coreMinY = Math.max(0, windowMinY - 1);
        for(int y = coreMinY; y <= windowMaxY; y++){
            for(int x = coreMinX; x <= windowMaxX; x++){
                Tile tile = world.tile(x, y);
                if(tile.block() instanceof FactoryCore && tile.build != null && tile.build.tile == tile){
                    cores.add(tile.build);
                }
            }
        }

        Result formedBest = null;
        Result failureBest = null;
        int failureScore = Integer.MAX_VALUE;
        int coreSize = core.block.size;

        for(int width = minSize; width <= maxSize; width++){
            //Rectangles that at least partially overlap this core's footprint.
            int leftMin = start.x + 1 - width;
            int leftMax = start.x + 1;
            for(int height = minSize; height <= maxSize; height++){
                int bottomMin = start.y + 1 - height;
                int bottomMax = start.y + 1;
                for(int left = leftMin; left <= leftMax; left++){
                    int right = left + width - 1;
                    if(left < 0 || right >= mapWidth) continue;
                    for(int bottom = bottomMin; bottom <= bottomMax; bottom++){
                        int top = bottom + height - 1;
                        if(bottom < 0 || top >= mapHeight) continue;

                        int innerLeft = left + thickness, innerBottom = bottom + thickness;
                        int innerRight = right - thickness, innerTop = top - thickness;

                        int bandGaps = rect(nonFrame, stride, windowMinX, windowMinY,
                                left, bottom, right, top)
                            - rect(nonFrame, stride, windowMinX, windowMinY,
                                innerLeft, innerBottom, innerRight, innerTop);
                        int interiorShells = rect(shells, stride, windowMinX, windowMinY,
                                innerLeft, innerBottom, innerRight, innerTop);

                        int score = bandGaps + interiorShells;
                        boolean containsCore = left <= start.x && right >= start.x + coreSize - 1
                            && bottom <= start.y && top >= start.y + coreSize - 1;
                        if(!containsCore){
                            //A rectangle that only clips this core is still a
                            //rectangle that covers it. It matters when it already
                            //has another core, which makes every covered core fail
                            //with MULTIPLE_CORES; unrelated clipped shapes are not
                            //candidates for this core's own failure.
                            if(bandGaps == 0 && coreCount(cores, left, bottom, right, top) > 1){
                                Result result = new Result(false, FailReason.MULTIPLE_CORES,
                                    left, bottom, width, height);
                                if(failureBest == null || betterFailure(result, score, failureBest, failureScore)){
                                    failureBest = result;
                                    failureScore = score;
                                }
                            }
                            continue;
                        }

                        FailReason reason;
                        if(bandGaps > 0){
                            reason = FailReason.FRAME_GAP;
                        }else{
                            //Any tile of another core inside the rectangle counts that
                            //building once, whether it is fully or only partly inside.
                            int coreCount = coreCount(cores, left, bottom, right, top);

                            if(coreCount > 1){
                                reason = FailReason.MULTIPLE_CORES;
                            }else if(!coreInBand(start.x, start.y, coreSize, left, bottom, right, top)){
                                reason = FailReason.CORE_OFF_FRAME;
                            }else if(interiorShells > 0){
                                reason = FailReason.INTERIOR_BLOCK;
                            }else{
                                reason = FailReason.NONE;
                            }
                        }

                        Result result = new Result(reason == FailReason.NONE, reason, left, bottom, width, height);
                        if(reason == FailReason.NONE){
                            if(formedBest == null || preferred(left, bottom, width, height, formedBest)){
                                formedBest = result;
                            }
                        }else if(failureBest == null || betterFailure(result, score, failureBest, failureScore)){
                            failureBest = result;
                            failureScore = score;
                        }
                    }
                }
            }
        }

        if(formedBest != null) return formedBest;
        return fallback(start, failureBest, mapWidth, mapHeight, dependency);
    }

    /** Inclusive rectangle sum over a prefix table whose local origin is {@code (originX, originY)}. */
    private static int rect(int[] prefix, int stride, int originX, int originY,
                            int left, int bottom, int right, int top){
        int x1 = left - originX, y1 = bottom - originY, x2 = right - originX, y2 = top - originY;
        return prefix[(y2 + 1) * stride + (x2 + 1)]
            - prefix[y1 * stride + (x2 + 1)]
            - prefix[(y2 + 1) * stride + x1]
            + prefix[y1 * stride + x1];
    }

    private static boolean coreInBand(int coreX, int coreY, int coreSize,
                                      int left, int bottom, int right, int top){
        for(int dx = 0; dx < coreSize; dx++){
            for(int dy = 0; dy < coreSize; dy++){
                int x = coreX + dx, y = coreY + dy;
                boolean inBand = x >= left && x <= right && y >= bottom && y <= top
                    && (x < left + thickness || x > right - thickness
                        || y < bottom + thickness || y > top - thickness);
                if(!inBand) return false;
            }
        }
        return true;
    }

    /** Number of core buildings with at least one tile in the rectangle. */
    private static int coreCount(Seq<Building> cores, int left, int bottom, int right, int top){
        int count = 0;
        for(int i = 0; i < cores.size; i++){
            Building other = cores.get(i);
            Tile anchor = other.tile;
            int size = other.block.size;
            if(anchor.x <= right && anchor.x + size - 1 >= left
                && anchor.y <= top && anchor.y + size - 1 >= bottom){
                count++;
            }
        }
        return count;
    }

    /** Smallest area, then smallest y, then smallest x. */
    private static boolean preferred(int left, int bottom, int width, int height, Result current){
        int area = width * height, currentArea = current.width * current.height;
        if(area != currentArea) return area < currentArea;
        if(bottom != current.y) return bottom < current.y;
        return left < current.x;
    }

    private static boolean betterFailure(Result candidate, int score, Result current, int currentScore){
        if(score != currentScore) return score < currentScore;
        int rank = failureRank(candidate.reason), currentRank = failureRank(current.reason);
        if(rank != currentRank) return rank < currentRank;
        return preferred(candidate.x, candidate.y, candidate.width, candidate.height, current);
    }

    /**
     * Failure priority when several candidates have the same invalid-cell score,
     * matching the order the old single-rectangle scan applied: a frame gap
     * before a second core, then an interior core or shell.
     */
    private static int failureRank(FailReason reason){
        return switch(reason){
            case FRAME_GAP -> 0;
            case MULTIPLE_CORES -> 1;
            case CORE_OFF_FRAME -> 2;
            default -> 3;
        };
    }

    /**
     * Fallback for a core with no complete-band candidate: the connected frame
     * mass keeps the old out-of-range and detached-core reasons, and a missing
     * tile inside an otherwise valid-sized frame is still a frame gap.
     */
    private static Result fallback(Tile start, Result failureBest, int mapWidth, int mapHeight, Dependency dependency){
        boolean[] visited = new boolean[mapWidth * mapHeight];
        IntSeq queue = new IntSeq();

        int minX = start.x, minY = start.y, maxX = start.x, maxY = start.y;
        boolean framePartFound = false;

        visited[start.array()] = true;
        queue.add(start.array());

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
                if(!(next.block() instanceof FactoryCore)) framePartFound = true;
                queue.add(nextPosition);
            }
        }

        int width = maxX - minX + 1, height = maxY - minY + 1;
        if(dependency != null){
            //The fallback's BFS reads every visited frame part and all four
            //neighbours of each one; one ring around the visited bounding box
            //also covers a new frame part that could join the component.
            dependency.include(
                Math.max(0, minX - 1), Math.max(0, minY - 1),
                Math.min(mapWidth - 1, maxX + 1), Math.min(mapHeight - 1, maxY + 1));
        }
        if(!framePartFound){
            //A complete-band candidate is meaningful even when the core is not
            //connected to that band (an interior core, or a multi-core rectangle).
            if(failureBest != null && failureBest.reason != FailReason.FRAME_GAP){
                return failureBest;
            }
            return new Result(false, FailReason.CORE_OFF_FRAME, minX, minY, width, height);
        }
        if(width < minSize || width > maxSize || height < minSize || height > maxSize){
            return new Result(false, FailReason.SIZE_OUT_OF_RANGE, minX, minY, width, height);
        }
        if(failureBest != null){
            return failureBest;
        }
        return new Result(false, FailReason.FRAME_GAP, minX, minY, width, height);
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
