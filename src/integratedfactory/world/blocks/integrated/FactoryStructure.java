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
        int[] nonFrame, shells, cover;
        Seq<Building> cores;
        int[] visited;
        int visitMark;
        IntSeq queue;
        /** Reusable per-scan bookkeeping; cleared or fully overwritten before each use. */
        int[] order, updateCounts;
        boolean[] staleUsed;
        IntSeq stale, cluster;
        Candidate[] candidateSlots;
        Dependency scratchDependency;
        /** Latest candidate outcome for this controller and the local window it was read from. */
        Candidate candidate;
        long candidateRevision = Long.MIN_VALUE;
        int candidateEpoch = Integer.MIN_VALUE;
        int candidateWidth = -1, candidateHeight = -1;
        boolean candidateValid;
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
    private static Workspace workspaceOf(Building core){
        if(core instanceof FactoryCore.FactoryCoreBuild build){
            Workspace workspace = build.scanWorkspace;
            if(workspace == null){
                workspace = new Workspace();
                build.scanWorkspace = workspace;
            }
            return workspace;
        }
        return new Workspace();
    }

    private static Workspace acquire(Building core){
        if(core instanceof FactoryCore.FactoryCoreBuild){
            Workspace workspace = workspaceOf(core);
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
     * Per-controller candidate outcome. Both the ordinary loop and the shared
     * batch fill it through the same {@link #consider} decision table.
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

        Candidate own = cachedCandidate(core, workspace, mapWidth, mapHeight);
        if(own != null && own.hasFormed){
            return new Result(true, FailReason.NONE, own.formedX, own.formedY, own.formedWidth, own.formedHeight);
        }
        return scanComponent(core, start, mapWidth, mapHeight, target, workspace, own);
    }

    /**
     * Returns the cached candidate outcome only while every tile that outcome
     * read is unchanged. Candidate evaluation reads the prefix window
     * {@code [x-maxSize+1, x+maxSize] x [y-maxSize+1, y+maxSize]} and core
     * anchors one tile further out, i.e. exactly the base +-maxSize box. The
     * tracker records only changes that can alter frame membership (and thus
     * the prefix/band classification) or the set of cores; an unrelated wall
     * change leaves both the candidate and this revision untouched.
     */
    private static Candidate cachedCandidate(Building core, Workspace workspace, int mapWidth, int mapHeight){
        if(!workspace.candidateValid || workspace.candidate == null) return null;
        if(workspace.candidateEpoch != StructureInvalidation.epoch()
            || workspace.candidateWidth != mapWidth || workspace.candidateHeight != mapHeight){
            return null;
        }
        Tile start = core.tile;
        if(StructureInvalidation.changedWithinBox(workspace.candidateRevision,
            start.x - maxSize, start.y - maxSize, start.x + maxSize, start.y + maxSize)){
            return null;
        }
        return workspace.candidate;
    }

    /** Stores a candidate outcome together with the revision it was evaluated at. */
    private static void storeCandidate(Workspace workspace, Candidate candidate, int mapWidth, int mapHeight){
        workspace.candidate = candidate;
        workspace.candidateRevision = StructureInvalidation.revision();
        workspace.candidateEpoch = StructureInvalidation.epoch();
        workspace.candidateWidth = mapWidth;
        workspace.candidateHeight = mapHeight;
        workspace.candidateValid = true;
    }

    /** Resets this controller's old candidate for a fresh evaluation, allocating only on first use. */
    private static Candidate reusableCandidate(Workspace workspace){
        Candidate candidate = workspace.candidate;
        if(candidate == null){
            candidate = new Candidate();
            workspace.candidate = candidate;
        }
        candidate.hasFormed = false;
        candidate.hasFailure = false;
        candidate.failureReason = FailReason.NONE;
        candidate.failureScore = Integer.MAX_VALUE;
        return candidate;
    }

    private static void setBaseDependency(Dependency dependency, int coreX, int coreY,
                                          int mapWidth, int mapHeight){
        dependency.set(
            Math.max(0, coreX - maxSize), Math.max(0, coreY - maxSize),
            Math.min(mapWidth - 1, coreX + maxSize), Math.min(mapHeight - 1, coreY + maxSize));
    }

    /** Builds the local prefix tables and candidate outcome for one controller. */
    private static void evaluateLocal(Building core, int mapWidth, int mapHeight,
                                      Workspace workspace, Candidate out){
        Tile start = core.tile;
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
        FactoryCore.FactoryCoreBuild probe = core instanceof FactoryCore.FactoryCoreBuild build ? build : null;
        long localPositions = 0;
        //Count scored positions in closed form so the ordinary single-controller
        //loop carries no per-position probe increment.
        for(int width = minSize; width <= maxSize; width++){
            int lmin = Math.max(0, start.x + 1 - width), lmax = Math.min(start.x + 1, mapWidth - width);
            if(lmax < lmin) continue;
            int leftCount = lmax - lmin + 1;
            for(int height = minSize; height <= maxSize; height++){
                int bmin = Math.max(0, start.y + 1 - height), bmax = Math.min(start.y + 1, mapHeight - height);
                if(bmax >= bmin) localPositions += (long)leftCount * (bmax - bmin + 1);
            }
        }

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
                                consider(out, FailReason.MULTIPLE_CORES, score, left, bottom, width, height);
                            }
                            continue;
                        }

                        FailReason reason;
                        if(bandGaps > 0){
                            reason = FailReason.FRAME_GAP;
                        }else{
                            //Any tile of another core inside the rectangle counts that
                            //building once, whether it is fully or only partly inside.
                            reason = classify(coreCount(cores, left, bottom, right, top),
                                coreInBand(start.x, start.y, coreSize, left, bottom, right, top),
                                interiorShells);
                        }
                        consider(out, reason, score, left, bottom, width, height);
                    }
                }
            }
        }
        if(probe != null) probe.localCandidatePositions += localPositions;
    }

    /** The single decision table shared by the ordinary and the shared candidate loops. */
    private static FailReason classify(int coreCount, boolean inBand, int interiorShells){
        if(coreCount > 1) return FailReason.MULTIPLE_CORES;
        if(!inBand) return FailReason.CORE_OFF_FRAME;
        if(interiorShells > 0) return FailReason.INTERIOR_BLOCK;
        return FailReason.NONE;
    }

    /** Applies one scored rectangle to one controller's best formed/failure candidate; true when it changed. */
    private static boolean consider(Candidate out, FailReason reason, int score,
                                    int left, int bottom, int width, int height){
        if(reason == FailReason.NONE){
            if(!out.hasFormed || preferred(left, bottom, width, height,
                out.formedX, out.formedY, out.formedWidth, out.formedHeight)){
                out.hasFormed = true;
                out.formedX = left;
                out.formedY = bottom;
                out.formedWidth = width;
                out.formedHeight = height;
                return true;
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
            return true;
        }
        return false;
    }

    /**
     * Fallback for one connected frame-part component: one BFS finds the
     * component bounding box and its controller anchors. Each member's own
     * candidate is reused while its local window is unchanged; the stale
     * members are evaluated together by {@link #evaluateStale}. Every member
     * still gets its own Result and its own dependency rectangle, and the first
     * controller to evaluate the component publishes all results for the rest
     * of the same revision.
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

        //A lone controller uses the ordinary per-controller loop, exactly like
        //a candidate scan that never needs the connected fallback.
        if(members.size <= 1){
            Candidate candidate = leaderCandidate;
            if(candidate == null){
                candidate = reusableCandidate(workspace);
                evaluateLocal(core, mapWidth, mapHeight, workspace, candidate);
                storeCandidate(workspace, candidate, mapWidth, mapHeight);
                countCandidateRecompute(core);
            }
            Result result = resultFor(candidate, core, minX, minY, maxX, maxY, framePartFound,
                leaderDependency, mapWidth, mapHeight);
            sharedScans.put(core, new CachedScan(result, leaderDependency));
            return result;
        }

        Candidate[] candidates = workspace.candidateSlots;
        if(candidates == null || candidates.length < members.size){
            candidates = workspace.candidateSlots = new Candidate[members.size];
        }
        for(int i = 0; i < members.size; i++){
            Building member = members.get(i);
            Workspace memberWorkspace = member == core ? workspace : workspaceOf(member);
            candidates[i] = member == core ? leaderCandidate
                : cachedCandidate(member, memberWorkspace, mapWidth, mapHeight);
        }

        IntSeq stale = workspace.stale;
        if(stale == null) stale = workspace.stale = new IntSeq();
        stale.clear();
        for(int i = 0; i < members.size; i++){
            if(candidates[i] == null){
                stale.add(i);
                candidates[i] = reusableCandidate(workspaceOf(members.get(i)));
            }
        }

        if(stale.size == 1){
            int index = stale.get(0);
            Building member = members.get(index);
            Workspace memberWorkspace = workspaceOf(member);
            Candidate candidate = reusableCandidate(memberWorkspace);
            evaluateLocal(member, mapWidth, mapHeight, workspace, candidate);
            candidates[index] = candidate;
            storeCandidate(memberWorkspace, candidate, mapWidth, mapHeight);
            countCandidateRecompute(member);
        }else if(stale.size > 1){
            evaluateStale(members, stale, candidates, workspace, mapWidth, mapHeight);
        }

        Result leaderResult = null;
        for(int i = 0; i < members.size; i++){
            Building member = members.get(i);
            Dependency dependency = member == core ? leaderDependency : workspace.scratchDependency;
            if(dependency == null) dependency = workspace.scratchDependency = new Dependency();
            Result result = resultFor(candidates[i], member, minX, minY, maxX, maxY,
                framePartFound, dependency, mapWidth, mapHeight);
            if(member == core) leaderResult = result;
            sharedScans.put(member, new CachedScan(result, dependency));
        }
        return leaderResult;
    }

    /** Builds the Result for one controller from its candidate outcome and the component box. */
    private static Result resultFor(Candidate candidate, Building member, int minX, int minY,
                                    int maxX, int maxY, boolean framePartFound,
                                    Dependency dependency, int mapWidth, int mapHeight){
        if(candidate.hasFormed){
            setBaseDependency(dependency, member.tile.x, member.tile.y, mapWidth, mapHeight);
            return new Result(true, FailReason.NONE, candidate.formedX, candidate.formedY,
                candidate.formedWidth, candidate.formedHeight);
        }
        return finish(candidate, minX, minY, maxX, maxY, framePartFound, dependency,
            mapWidth, mapHeight, member.tile.x, member.tile.y);
    }

    private static void countCandidateRecompute(Building member){
        if(member instanceof FactoryCore.FactoryCoreBuild build) build.candidateRecomputes++;
    }

    /**
     * Groups stale members into clusters whose candidate rectangles can
     * overlap (anchors within maxSize on both axes), then evaluates each cluster
     * in one shared rectangle loop. Members in different clusters can never
     * share a candidate rectangle, so their unions are evaluated separately
     * without inflating the rectangle space between distant changes.
     */
    private static void evaluateStale(Seq<Building> members, IntSeq stale, Candidate[] candidates,
                                      Workspace scratch, int mapWidth, int mapHeight){
        boolean[] used = scratch.staleUsed;
        if(used == null || used.length < stale.size){
            used = scratch.staleUsed = new boolean[stale.size];
        }
        java.util.Arrays.fill(used, 0, stale.size, false);
        IntSeq cluster = scratch.cluster;
        if(cluster == null) cluster = scratch.cluster = new IntSeq();
        for(int i = 0; i < stale.size; i++){
            if(used[i]) continue;
            used[i] = true;
            cluster.clear();
            cluster.add(stale.get(i));
            for(int head = 0; head < cluster.size; head++){
                Tile a = members.get(cluster.get(head)).tile;
                for(int j = 0; j < stale.size; j++){
                    if(used[j]) continue;
                    Tile b = members.get(stale.get(j)).tile;
                    if(Math.abs(a.x - b.x) <= maxSize && Math.abs(a.y - b.y) <= maxSize){
                        used[j] = true;
                        cluster.add(stale.get(j));
                    }
                }
            }
            evaluateCandidatesShared(cluster, members, candidates, scratch,
                mapWidth, mapHeight);
        }
    }

    /**
     * Scores each rectangle position in the union of one stale cluster once
     * (prefix scores and core count), then applies that result only to cluster
     * members whose footprint the rectangle overlaps. The per-member best
     * formed/failure update is the same {@link #consider} used by the ordinary
     * loop, so both paths have one decision table.
     */
    private static void evaluateCandidatesShared(IntSeq cluster, Seq<Building> members,
                                                 Candidate[] candidates, Workspace scratch,
                                                 int mapWidth, int mapHeight){
        int minAnchorX = Integer.MAX_VALUE, minAnchorY = Integer.MAX_VALUE;
        int maxAnchorX = Integer.MIN_VALUE, maxAnchorY = Integer.MIN_VALUE;
        for(int k = 0; k < cluster.size; k++){
            Tile tile = members.get(cluster.get(k)).tile;
            minAnchorX = Math.min(minAnchorX, tile.x);
            minAnchorY = Math.min(minAnchorY, tile.y);
            maxAnchorX = Math.max(maxAnchorX, tile.x);
            maxAnchorY = Math.max(maxAnchorY, tile.y);
        }
        int unionMinX = Math.max(0, minAnchorX - maxSize + 1);
        int unionMinY = Math.max(0, minAnchorY - maxSize + 1);
        int unionMaxX = Math.min(mapWidth - 1, maxAnchorX + maxSize);
        int unionMaxY = Math.min(mapHeight - 1, maxAnchorY + maxSize);
        int stride = buildPrefix(scratch, unionMinX, unionMinY, unionMaxX, unionMaxY);
        collectCores(scratch, Math.max(0, unionMinX - 1), Math.max(0, unionMinY - 1),
            unionMaxX, unionMaxY);

        //Only members whose x range overlaps the rectangle can be in its
        //domain; a sorted anchor order avoids touching every stale member for
        //every rectangle (the common row layout then touches exactly the
        //overlapping controllers).
        int[] order = scratch.order;
        if(order == null || order.length < cluster.size){
            order = scratch.order = new int[cluster.size];
        }
        int maxCoreSize = 1;
        for(int k = 0; k < cluster.size; k++){
            order[k] = cluster.get(k);
            maxCoreSize = Math.max(maxCoreSize, members.get(order[k]).block.size);
        }
        for(int i = 1; i < cluster.size; i++){
            int value = order[i];
            int x = members.get(value).tile.x;
            int j = i - 1;
            while(j >= 0 && members.get(order[j]).tile.x > x){
                order[j + 1] = order[j];
                j--;
            }
            order[j + 1] = value;
        }

        //A single contiguous row covers the whole loop rectangle space: every
        //position in these bounds overlaps at least one stale controller, so
        //the occupancy prefix is unnecessary. Other shapes build the cover.
        boolean dense = true;
        int rowY = members.get(order[0]).tile.y;
        for(int k = 0; k < cluster.size; k++){
            Building member = members.get(order[k]);
            if(member.tile.y != rowY) dense = false;
            if(k > 0){
                Building previous = members.get(order[k - 1]);
                if(previous.tile.x + previous.block.size < member.tile.x) dense = false;
            }
        }
        if(!dense){
            buildStaleCover(scratch, cluster, members, unionMinX, unionMinY, unionMaxX, unionMaxY, stride);
        }

        int[] nonFrame = scratch.nonFrame, shells = scratch.shells, cover = scratch.cover;
        Seq<Building> cores = scratch.cores;
        //Shared geometry is charged to the cluster's first stale controller, not
        //to the scan leader: a far controller may lead the component BFS while
        //keeping its own candidate cached, and must not show candidate work.
        FactoryCore.FactoryCoreBuild sharedProbe =
            members.get(cluster.get(0)) instanceof FactoryCore.FactoryCoreBuild build ? build : null;
        int[] updateCounts = scratch.updateCounts;
        if(updateCounts == null || updateCounts.length < members.size){
            updateCounts = scratch.updateCounts = new int[members.size];
        }
        java.util.Arrays.fill(updateCounts, 0, members.size, 0);
        long sharedPositions = runSharedRectangles(members, candidates, cores,
            nonFrame, shells, cover, stride, unionMinX, unionMinY,
            minAnchorX, minAnchorY, maxAnchorX, maxAnchorY, mapWidth, mapHeight,
            order, cluster.size, maxCoreSize, dense, updateCounts);

        if(sharedProbe != null) sharedProbe.sharedCandidatePositions += sharedPositions;
        for(int k = 0; k < cluster.size; k++){
            int index = cluster.get(k);
            if(updateCounts[index] != 0 && members.get(index) instanceof FactoryCore.FactoryCoreBuild build){
                build.candidateUpdates += updateCounts[index];
            }
            storeCandidate(workspaceOf(members.get(index)), candidates[index], mapWidth, mapHeight);
            countCandidateRecompute(members.get(index));
        }
    }

    /**
     * Hot shared rectangle loop, kept in its own small method so the JIT can
     * optimize it independently of the cluster setup. A rectangle whose score
     * is worse than the worst current best failure cannot improve any member
     * (score is compared before reason and bounds), and only a score-0
     * rectangle can form. The cut only holds while every member has a best
     * failure (failureScore starts at Integer.MAX_VALUE), so nothing that
     * could change a result is skipped.
     */
    private static long runSharedRectangles(Seq<Building> members, Candidate[] candidates,
                                            Seq<Building> cores, int[] nonFrame, int[] shells,
                                            int[] cover, int stride, int originX, int originY,
                                            int minAnchorX, int minAnchorY, int maxAnchorX,
                                            int maxAnchorY, int mapWidth, int mapHeight,
                                            int[] order, int orderCount, int maxCoreSize, boolean dense,
                                            int[] updateCounts){
        long sharedPositions = 0;
        int clusterMaxFailure = Integer.MAX_VALUE;
        for(int width = minSize; width <= maxSize; width++){
            int leftMin = Math.max(0, minAnchorX + 1 - width);
            int leftMax = Math.min(mapWidth - width, maxAnchorX + 1);
            if(leftMin > leftMax) continue;
            for(int height = minSize; height <= maxSize; height++){
                int bottomMin = Math.max(0, minAnchorY + 1 - height);
                int bottomMax = Math.min(mapHeight - height, maxAnchorY + 1);
                if(bottomMin > bottomMax) continue;
                for(int left = leftMin; left <= leftMax; left++){
                    int right = left + width - 1;
                    int first = lowerBoundX(order, orderCount, members, left - (maxCoreSize - 1));
                    int firstContained = lowerBoundX(order, orderCount, members, left);
                    for(int bottom = bottomMin; bottom <= bottomMax; bottom++){
                        int top = bottom + height - 1;
                        if(!dense && rect(cover, stride, originX, originY, left, bottom, right, top) == 0) continue;
                        sharedPositions++;

                        //Inline the prefix lookups here: this is the shared hot
                        //path, and keeping the arithmetic local lets even the
                        //tier-3 JIT run it without per-position calls.
                        int x1 = left - originX, x2 = right - originX;
                        int y1 = bottom - originY, y2 = top - originY;
                        int ix1 = x1 + thickness, ix2 = x2 - thickness;
                        int iy1 = y1 + thickness, iy2 = y2 - thickness;
                        int x2p = x2 + 1, ix2p = ix2 + 1;
                        int y2p = (y2 + 1) * stride, y1r = y1 * stride;
                        int iy2p = (iy2 + 1) * stride, iy1r = iy1 * stride;
                        int bandGaps = nonFrame[y2p + x2p] - nonFrame[y1r + x2p]
                            - nonFrame[y2p + x1] + nonFrame[y1r + x1]
                            - nonFrame[iy2p + ix2p] + nonFrame[iy1r + ix2p]
                            + nonFrame[iy2p + ix1] - nonFrame[iy1r + ix1];
                        int interiorShells = shells[iy2p + ix2p] - shells[iy1r + ix2p]
                            - shells[iy2p + ix1] + shells[iy1r + ix1];
                        int score = bandGaps + interiorShells;
                        if(score > clusterMaxFailure) continue;
                        if(applySharedRectangle(order, orderCount, members, candidates, updateCounts, cores,
                            bandGaps, interiorShells, score, left, bottom, width, height,
                            first, firstContained)){
                            int maxFailure = 0;
                            for(int k = 0; k < orderCount; k++){
                                maxFailure = Math.max(maxFailure, candidates[order[k]].failureScore);
                            }
                            clusterMaxFailure = maxFailure;
                        }
                    }
                }
            }
        }
        return sharedPositions;
    }

    /**
     * Applies one scored rectangle to the controllers whose footprint it
     * overlaps. Only called for a rectangle that can still beat some member's
     * best failure (or has score 0 and can form), so this member work is rare.
     * Returns whether any member's best candidate changed.
     */
    private static boolean applySharedRectangle(int[] order, int orderCount, Seq<Building> members, Candidate[] candidates,
                                                int[] updateCounts, Seq<Building> cores,
                                                int bandGaps, int interiorShells, int score,
                                                int left, int bottom, int width, int height,
                                                int first, int firstContained){
        int right = left + width - 1, top = bottom + height - 1;
        int coreCount = -1;
        boolean changed = false;
        //With a band gap only a rectangle that fully contains the controller
        //is a candidate (FRAME_GAP); clipped controllers never update from it.
        for(int p = bandGaps > 0 ? firstContained : first; p < orderCount; p++){
            int index = order[p];
            Building member = members.get(index);
            Tile memberStart = member.tile;
            int memberSize = member.block.size;
            if(memberStart.x > right) break;
            if(bandGaps > 0){
                if(memberStart.x < left || memberStart.x + memberSize - 1 > right
                    || memberStart.y < bottom || memberStart.y + memberSize - 1 > top) continue;
                if(consider(candidates[index], FailReason.FRAME_GAP, score,
                    left, bottom, width, height)){
                    changed = true;
                    updateCounts[index]++;
                }
            }else{
                if(memberStart.x + memberSize - 1 < left
                    || memberStart.y > top || memberStart.y + memberSize - 1 < bottom) continue;
                boolean containsCore = left <= memberStart.x
                    && right >= memberStart.x + memberSize - 1
                    && bottom <= memberStart.y && top >= memberStart.y + memberSize - 1;
                if(!containsCore){
                    if(coreCount < 0) coreCount = coreCount(cores, left, bottom, right, top);
                    if(coreCount > 1){
                        if(consider(candidates[index], FailReason.MULTIPLE_CORES, score,
                            left, bottom, width, height)){
                            changed = true;
                            updateCounts[index]++;
                        }
                    }
                }else{
                    if(coreCount < 0) coreCount = coreCount(cores, left, bottom, right, top);
                    FailReason reason = classify(coreCount,
                        coreInBand(memberStart.x, memberStart.y, memberSize,
                            left, bottom, right, top),
                        interiorShells);
                    if(consider(candidates[index], reason, score, left, bottom, width, height)){
                        changed = true;
                        updateCounts[index]++;
                    }
                }
            }
        }
        return changed;
    }

    /** First position in the anchor-x sorted order whose anchor is at least {@code minX}. */
    private static int lowerBoundX(int[] order, int orderCount, Seq<Building> members, int minX){
        int low = 0, high = orderCount;
        while(low < high){
            int mid = (low + high) >>> 1;
            if(members.get(order[mid]).tile.x < minX){
                low = mid + 1;
            }else{
                high = mid;
            }
        }
        return low;
    }

    /** Marks the footprint cells of one stale cluster so the shared loop skips unrelated rectangles. */
    private static void buildStaleCover(Workspace workspace, IntSeq cluster, Seq<Building> members,
                                         int originX, int originY, int maxX, int maxY, int stride){
        int rows = maxY - originY + 2;
        int tableSize = stride * rows;
        if(workspace.cover == null || workspace.cover.length < tableSize){
            workspace.cover = new int[tableSize];
        }
        int[] cover = workspace.cover;
        java.util.Arrays.fill(cover, 0, tableSize, 0);
        for(int k = 0; k < cluster.size; k++){
            Building member = members.get(cluster.get(k));
            Tile start = member.tile;
            int size = member.block.size;
            for(int dx = 0; dx < size; dx++){
                for(int dy = 0; dy < size; dy++){
                    int x = start.x + dx, y = start.y + dy;
                    cover[(y - originY + 1) * stride + (x - originX + 1)] = 1;
                }
            }
        }
        for(int wy = 0; wy <= maxY - originY; wy++){
            for(int wx = 0; wx <= maxX - originX; wx++){
                int index = (wy + 1) * stride + (wx + 1);
                cover[index] += cover[index - stride] + cover[index - 1] - cover[index - stride - 1];
            }
        }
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
