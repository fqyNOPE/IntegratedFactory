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
 * box of the connected mass of shells, ports and cores. A rectangle is 6 to 26
 * tiles wide and high, its two-tile-thick band consists only of shells, ports
 * or cores, its interior contains no shell of either size and it covers exactly
 * one core, whose whole 2x2 footprint lies in the band. Adjacent rectangles may
 * share any cell of their bands; shared cells and ports keep counting for both.
 *
 * <p>When several rectangles are legal for the same core, the smallest area
 * wins, then the smallest {@code y}, then the smallest {@code x}. The scan only
 * reads the world; its scratch buffers belong to one core and are never saved
 * or synced. {@link FactoryCore.FactoryCoreBuild} copies the result onto
 * itself and decides when to scan again.
 */
public class FactoryStructure{
    /** Inclusive bounds of the structure's outer edge, in tiles. */
    public static final int minSize = 6, maxSize = 26;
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

    /**
     * Scratch buffers owned by one core. A scan marks the workspace busy; a
     * reentrant scan that finds it busy uses a temporary workspace instead of
     * overwriting the outer scan's tables, visited marks or core list.
     */
    static final class Workspace{
        boolean busy;
        int[] nonFrame, shells;
        Seq<Building> cores;
        int[] visited;
        int visitMark;
        IntSeq queue;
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

        syncSharedScans();
        CachedScan cached = sharedScans.get(core);
        if(cached != null){
            if(dependency != null){
                dependency.set(cached.minX, cached.minY, cached.maxX, cached.maxY);
            }
            return cached.result;
        }

        Workspace workspace = acquire(core);
        try{
            return scan(core, dependency, workspace);
        }finally{
            //Do not keep the last candidate's building references alive until the next scan.
            if(workspace.cores != null) workspace.cores.clear();
            workspace.busy = false;
        }
    }

    /** Returns this core's idle workspace, or a temporary one for a reentrant scan. */
    private static Workspace acquire(Building core){
        if(core instanceof FactoryCore.FactoryCoreBuild build){
            Workspace workspace = build.scanWorkspace;
            if(workspace == null){
                workspace = new Workspace();
                build.scanWorkspace = workspace;
            }
            if(!workspace.busy){
                workspace.busy = true;
                return workspace;
            }
        }
        Workspace workspace = new Workspace();
        workspace.busy = true;
        return workspace;
    }

    /**
     * Per-controller candidate outcome. The shared geometry view evaluates
     * these with the same rectangle loop for every member of a component.
     */
    private static final class Candidate{
        boolean hasFormed, hasFailure;
        int formedX, formedY, formedWidth, formedHeight;
        int failureX, failureY, failureWidth, failureHeight;
        FailReason failureReason = FailReason.NONE;
        int failureScore = Integer.MAX_VALUE;
    }

    /** A completed member result, shared only for the current change revision. */
    private static final class CachedScan{
        final Result result;
        final int minX, minY, maxX, maxY;

        CachedScan(Result result, Dependency dependency){
            this.result = result;
            this.minX = dependency.minX;
            this.minY = dependency.minY;
            this.maxX = dependency.maxX;
            this.maxY = dependency.maxY;
        }
    }

    //Runtime-only cache: keyed by the actual building instance and valid only
    //while neither the relevant-change revision nor the world epoch moved. It
    //is cleared before a new revision is used, so no result can cross a world
    //load, a map resize or a real structure change.
    private static final java.util.IdentityHashMap<Building, CachedScan> sharedScans = new java.util.IdentityHashMap<>();
    private static long sharedRevision = Long.MIN_VALUE;
    private static int sharedEpoch = Integer.MIN_VALUE;
    private static int sharedWidth = -1, sharedHeight = -1;

    private static void syncSharedScans(){
        long revision = StructureInvalidation.revision();
        int epoch = StructureInvalidation.epoch();
        int width = world.width(), height = world.height();
        if(sharedRevision != revision || sharedEpoch != epoch
            || sharedWidth != width || sharedHeight != height){
            sharedScans.clear();
            sharedRevision = revision;
            sharedEpoch = epoch;
            sharedWidth = width;
            sharedHeight = height;
        }
    }

    /** Drops cached member results; called when the world or a relevant change moves on. */
    static void clearSharedScans(){
        sharedScans.clear();
        sharedRevision = Long.MIN_VALUE;
        sharedEpoch = Integer.MIN_VALUE;
        sharedWidth = -1;
        sharedHeight = -1;
    }

    private static Result scan(Building core, Dependency dependency, Workspace workspace){
        Tile start = core.tile;
        int mapWidth = world.width(), mapHeight = world.height();
        Dependency target = dependency != null ? dependency : new Dependency();
        //Candidates and the prefix window only read this box around the anchor,
        //including the extra anchor column/row used to find a neighbouring core.
        setBaseDependency(target, start.x, start.y, mapWidth, mapHeight);

        Candidate own = new Candidate();
        localCandidates(core, start, mapWidth, mapHeight, workspace, own);
        if(own.hasFormed){
            return new Result(true, FailReason.NONE, own.formedX, own.formedY, own.formedWidth, own.formedHeight);
        }
        return scanComponent(core, start, mapWidth, mapHeight, target, workspace, own);
    }

    private static void setBaseDependency(Dependency dependency, int coreX, int coreY,
                                          int mapWidth, int mapHeight){
        dependency.set(
            Math.max(0, coreX - maxSize), Math.max(0, coreY - maxSize),
            Math.min(mapWidth - 1, coreX + maxSize), Math.min(mapHeight - 1, coreY + maxSize));
    }

    /** Builds the local prefix tables and candidate outcome for one controller. */
    private static void localCandidates(Building core, Tile start, int mapWidth, int mapHeight,
                                        Workspace workspace, Candidate out){
        //Only rectangles that intersect the core matter, and a candidate is at
        //most maxSize wide: the prefix tables cover just that local window.
        int windowMinX = Math.max(0, start.x - maxSize + 1);
        int windowMinY = Math.max(0, start.y - maxSize + 1);
        int windowMaxX = Math.min(mapWidth - 1, start.x + maxSize);
        int windowMaxY = Math.min(mapHeight - 1, start.y + maxSize);
        int stride = buildPrefix(workspace, windowMinX, windowMinY, windowMaxX, windowMaxY);
        collectCores(workspace, Math.max(0, windowMinX - 1), Math.max(0, windowMinY - 1),
            windowMaxX, windowMaxY);
        evaluateCandidates(core, workspace, out, windowMinX, windowMinY, stride, mapWidth, mapHeight);
    }

    /** Fills the two prefix tables for the inclusive rectangle and returns its stride. */
    private static int buildPrefix(Workspace workspace, int minX, int minY, int maxX, int maxY){
        int stride = maxX - minX + 2;
        int rows = maxY - minY + 2;
        int tableSize = stride * rows;
        if(workspace.nonFrame == null || workspace.nonFrame.length < tableSize){
            workspace.nonFrame = new int[tableSize];
            workspace.shells = new int[tableSize];
        }
        int[] nonFrame = workspace.nonFrame, shells = workspace.shells;
        //The tables only grow; reset the part this window uses, including its zero
        //row and column, so a moved window or shared window sees no old sums.
        java.util.Arrays.fill(nonFrame, 0, tableSize, 0);
        java.util.Arrays.fill(shells, 0, tableSize, 0);

        for(int wy = 0; wy <= maxY - minY; wy++){
            for(int wx = 0; wx <= maxX - minX; wx++){
                Tile tile = world.tile(minX + wx, minY + wy);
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
        return stride;
    }

    /** Fills the core list with every core anchor in the inclusive rectangle. */
    private static void collectCores(Workspace workspace, int minX, int minY, int maxX, int maxY){
        //One entry per core building: the anchor tile is the only tile whose
        //tile.build.tile is itself. An anchor one tile outside the window may
        //still overlap a candidate rectangle.
        if(workspace.cores == null) workspace.cores = new Seq<>();
        Seq<Building> cores = workspace.cores;
        cores.clear();
        for(int y = minY; y <= maxY; y++){
            for(int x = minX; x <= maxX; x++){
                Tile tile = world.tile(x, y);
                if(tile.block() instanceof FactoryCore && tile.build != null && tile.build.tile == tile){
                    cores.add(tile.build);
                }
            }
        }
    }

    /** Evaluates every 6..26 rectangle overlapping {@code core} against the shared prefix tables. */
    private static void evaluateCandidates(Building core, Workspace workspace, Candidate out,
                                           int originX, int originY, int stride,
                                           int mapWidth, int mapHeight){
        int[] nonFrame = workspace.nonFrame, shells = workspace.shells;
        Seq<Building> cores = workspace.cores;
        Tile start = core.tile;
        //Only primitives are kept per candidate; the one returned Result is
        //allocated after the loop, so losing candidates create no objects.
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

                        int bandGaps = rect(nonFrame, stride, originX, originY,
                                left, bottom, right, top)
                            - rect(nonFrame, stride, originX, originY,
                                innerLeft, innerBottom, innerRight, innerTop);
                        int interiorShells = rect(shells, stride, originX, originY,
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
                                if(!out.hasFailure || betterFailure(score, FailReason.MULTIPLE_CORES,
                                    left, bottom, width, height, out.failureScore, out.failureReason,
                                    out.failureX, out.failureY, out.failureWidth, out.failureHeight)){
                                    out.hasFailure = true;
                                    out.failureReason = FailReason.MULTIPLE_CORES;
                                    out.failureX = left;
                                    out.failureY = bottom;
                                    out.failureWidth = width;
                                    out.failureHeight = height;
                                    out.failureScore = score;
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

                        if(reason == FailReason.NONE){
                            if(!out.hasFormed || preferred(left, bottom, width, height,
                                out.formedX, out.formedY, out.formedWidth, out.formedHeight)){
                                out.hasFormed = true;
                                out.formedX = left;
                                out.formedY = bottom;
                                out.formedWidth = width;
                                out.formedHeight = height;
                            }
                        }else if(!out.hasFailure || betterFailure(score, reason,
                            left, bottom, width, height, out.failureScore, out.failureReason,
                            out.failureX, out.failureY, out.failureWidth, out.failureHeight)){
                            out.hasFailure = true;
                            out.failureReason = reason;
                            out.failureX = left;
                            out.failureY = bottom;
                            out.failureWidth = width;
                            out.failureHeight = height;
                            out.failureScore = score;
                        }
                    }
                }
            }
        }
    }

    /**
     * Shared fallback for one connected frame-part component: one BFS finds the
     * component bounding box and its controller anchors, then every member's
     * candidate result is evaluated from one shared geometry view. Only the
     * BFS/topology, prefix tables and core list are shared; each member still
     * gets its own Result and its own dependency rectangle. The first controller
     * to evaluate the component owns the evaluation; the other members consume
     * the cached Result later in the same revision without repeating the BFS.
     */
    private static Result scanComponent(Building core, Tile start, int mapWidth, int mapHeight,
                                        Dependency leaderDependency, Workspace workspace,
                                        Candidate leaderCandidate){
        int mapArea = mapWidth * mapHeight;
        if(workspace.visited == null || workspace.visited.length < mapArea){
            workspace.visited = new int[mapArea];
        }
        if(workspace.queue == null) workspace.queue = new IntSeq();
        int[] visited = workspace.visited;
        IntSeq queue = workspace.queue;
        queue.clear();
        int mark = workspace.visitMark + 1;
        if(mark == 0){
            java.util.Arrays.fill(visited, 0);
            mark = 1;
        }
        workspace.visitMark = mark;

        int minX = start.x, minY = start.y, maxX = start.x, maxY = start.y;
        boolean framePartFound = false;

        visited[start.array()] = mark;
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
                if(visited[nextPosition] == mark) continue;
                visited[nextPosition] = mark;
                if(!(next.block() instanceof FactoryCore)) framePartFound = true;
                queue.add(nextPosition);
            }
        }

        if(core instanceof FactoryCore.FactoryCoreBuild leader){
            leader.componentScans++;
            leader.componentBfsVisits += queue.size;
        }

        Seq<Building> members = new Seq<>();
        for(int i = 0; i < queue.size; i++){
            int position = queue.get(i);
            Tile tile = world.tile(position % mapWidth, position / mapWidth);
            if(tile != null && tile.block() instanceof FactoryCore && tile.build != null
                && tile.build.tile == tile){
                members.add(tile.build);
            }
        }

        Result leaderResult = finish(leaderCandidate, minX, minY, maxX, maxY, framePartFound,
            leaderDependency, mapWidth, mapHeight, start.x, start.y);
        sharedScans.put(core, new CachedScan(leaderResult, leaderDependency));

        if(members.size <= 1) return leaderResult;

        //All member candidate windows lie in this one expanded component box:
        //anchors are component tiles and a candidate reads at most maxSize away.
        int unionMinX = Math.max(0, minX - maxSize + 1);
        int unionMinY = Math.max(0, minY - maxSize + 1);
        int unionMaxX = Math.min(mapWidth - 1, maxX + maxSize);
        int unionMaxY = Math.min(mapHeight - 1, maxY + maxSize);
        int stride = buildPrefix(workspace, unionMinX, unionMinY, unionMaxX, unionMaxY);
        collectCores(workspace, Math.max(0, unionMinX - 1), Math.max(0, unionMinY - 1),
            unionMaxX, unionMaxY);

        for(int i = 0; i < members.size; i++){
            Building member = members.get(i);
            if(member == core) continue;
            Candidate candidate = new Candidate();
            evaluateCandidates(member, workspace, candidate, unionMinX, unionMinY, stride,
                mapWidth, mapHeight);
            Dependency dependency = new Dependency();
            Result result;
            if(candidate.hasFormed){
                setBaseDependency(dependency, member.tile.x, member.tile.y, mapWidth, mapHeight);
                result = new Result(true, FailReason.NONE, candidate.formedX, candidate.formedY,
                    candidate.formedWidth, candidate.formedHeight);
            }else{
                result = finish(candidate, minX, minY, maxX, maxY, framePartFound, dependency,
                    mapWidth, mapHeight, member.tile.x, member.tile.y);
            }
            sharedScans.put(member, new CachedScan(result, dependency));
        }

        return leaderResult;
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
    private static boolean preferred(int left, int bottom, int width, int height,
                                     int bestX, int bestY, int bestWidth, int bestHeight){
        int area = width * height, bestArea = bestWidth * bestHeight;
        if(area != bestArea) return area < bestArea;
        if(bottom != bestY) return bottom < bestY;
        return left < bestX;
    }

    private static boolean betterFailure(int score, FailReason reason,
                                         int left, int bottom, int width, int height,
                                         int bestScore, FailReason bestReason,
                                         int bestX, int bestY, int bestWidth, int bestHeight){
        if(score != bestScore) return score < bestScore;
        int rank = failureRank(reason), bestRank = failureRank(bestReason);
        if(rank != bestRank) return rank < bestRank;
        return preferred(left, bottom, width, height, bestX, bestY, bestWidth, bestHeight);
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
     * Fallback for a core with no complete-band candidate, using the connected
     * component's already-computed bounding box. The connected frame mass keeps
     * the old out-of-range and detached-core reasons, and a missing tile inside
     * an otherwise valid-sized frame is still a frame gap. The dependency is
     * the +-maxSize candidate box plus one ring around that whole component box:
     * the BFS reads every visited frame part and all four neighbours of each
     * one, so a new frame part that could join the component is covered too.
     */
    private static Result finish(Candidate candidate, int minX, int minY, int maxX, int maxY,
                                 boolean framePartFound, Dependency dependency,
                                 int mapWidth, int mapHeight, int coreX, int coreY){
        setBaseDependency(dependency, coreX, coreY, mapWidth, mapHeight);
        dependency.include(
            Math.max(0, minX - 1), Math.max(0, minY - 1),
            Math.min(mapWidth - 1, maxX + 1), Math.min(mapHeight - 1, maxY + 1));

        int width = maxX - minX + 1, height = maxY - minY + 1;
        if(!framePartFound){
            //A complete-band candidate is meaningful even when the core is not
            //connected to that band (an interior core, or a multi-core rectangle).
            if(candidate.hasFailure && candidate.failureReason != FailReason.FRAME_GAP){
                return new Result(false, candidate.failureReason, candidate.failureX,
                    candidate.failureY, candidate.failureWidth, candidate.failureHeight);
            }
            return new Result(false, FailReason.CORE_OFF_FRAME, minX, minY, width, height);
        }
        if(width < minSize || width > maxSize || height < minSize || height > maxSize){
            return new Result(false, FailReason.SIZE_OUT_OF_RANGE, minX, minY, width, height);
        }
        if(candidate.hasFailure){
            return new Result(false, candidate.failureReason, candidate.failureX,
                candidate.failureY, candidate.failureWidth, candidate.failureHeight);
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
