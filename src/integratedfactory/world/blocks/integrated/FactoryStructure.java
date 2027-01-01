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
 * <p>A structural ring is a 6..26 tile rectangle whose two-tile-thick band
 * consists only of shells, ports or cores and whose interior contains no shell
 * of either size. The ring is legal for a core only when the core's whole 2x2
 * footprint lies in that band. Several rings may share band cells, and several
 * cores may share one ring.
 *
 * <p>A core manages the interior of a ring only when its arrow side is the one
 * side that touches that interior: the two tiles adjacent to that side must both
 * lie inside the ring. A core with exactly one such facing ring is a candidate
 * manager of that space. If two or more candidates face the same space, all of
 * them fail with {@link FailReason#MULTIPLE_CORES}. A core that faces into two
 * or more legal rings fails with {@link FailReason#AMBIGUOUS_SPACE} and is not a
 * manager of any of them, so it does not take part in their ownership conflict.
 * A core with legal rings but none facing inside reports
 * {@link FailReason#NOT_FACING_INSIDE}.
 *
 * <p>Once a core owns its single facing ring, the ring still fails with
 * {@link FailReason#NESTED_FACTORY} when any actually formed factory has its
 * complete outer rectangle, including both tiles of its own band, inside this
 * ring's interior. Only the containing factory fails; the contained factory
 * keeps its own result. A structurally broken, undersized, misoriented or
 * multiply-owned inner factory does not block the outer ring, and a factory
 * that only shares a boundary or band with another is not nested. The check
 * inspects every core inside the interior, so a formed factory deeper than an
 * unformed middle ring still blocks the outermost one. Smaller candidate rings
 * are resolved before larger ones, and components not belonging to the current
 * scan go through {@link #scan(Building)} so their result is the same one the
 * game reports for them.
 *
 * <p>The scan only reads the world; its scratch buffers belong to one core and
 * are never saved or synced. {@link FactoryCore.FactoryCoreBuild} copies the
 * result onto itself and decides when to scan again.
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
        /** Two or more cores face into the same ring's interior; none of them is trusted. */
        MULTIPLE_CORES,
        /** The frame encloses a shell in its interior space. */
        INTERIOR_BLOCK,
        /** The core is not fully inside the band, or is attached to no frame at all. */
        CORE_OFF_FRAME,
        /** Structurally legal ring(s) exist for this core, but its arrow side faces no interior. */
        NOT_FACING_INSIDE,
        /** This core faces into two or more structurally legal rings at once. */
        AMBIGUOUS_SPACE,
        /** The otherwise valid ring contains the complete outer rectangle of another formed factory. */
        NESTED_FACTORY
    }

    /** One closed structure ring, in tile coordinates. */
    public static final class Ring{
        public final int x, y, width, height;

        public Ring(int x, int y, int width, int height){
            this.x = x;
            this.y = y;
            this.width = width;
            this.height = height;
        }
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
     * Per-core candidate outcome. It records how many structurally legal rings
     * contain this core in their band, which of them the core faces into, and
     * the best failure rectangle for the fallback when no legal ring exists.
     */
    public static final class CandidateInfo{
        public int legalCount;
        public int facingCount;
        public Ring preferredLegal;
        public Ring preferredFacing;
        public Ring firstFacing, secondFacing;
        /** Ring objects actually created when this outcome was adapted to the public Ring form. */
        int ringsCreated;

        boolean hasFailure;
        FailReason failureReason = FailReason.NONE;
        int failureX, failureY, failureWidth, failureHeight;
        int failureScore = Integer.MAX_VALUE;
    }

    /**
     * Per-core facts collected during a scan. Bounds stay in plain int fields
     * so a better legal or facing candidate updates them without allocating a
     * Ring; {@link #toCandidateInfo} materializes Rings only when the facts
     * enter the public decision adapter or a test snapshot.
     */
    private static final class CandidateFacts{
        int legalCount;
        int facingCount;
        boolean hasPreferredLegal;
        int preferredLegalX, preferredLegalY, preferredLegalWidth, preferredLegalHeight;
        boolean hasPreferredFacing;
        int preferredFacingX, preferredFacingY, preferredFacingWidth, preferredFacingHeight;
        boolean hasFirstFacing;
        int firstFacingX, firstFacingY, firstFacingWidth, firstFacingHeight;
        boolean hasSecondFacing;
        int secondFacingX, secondFacingY, secondFacingWidth, secondFacingHeight;

        boolean hasFailure;
        FailReason failureReason = FailReason.NONE;
        int failureX, failureY, failureWidth, failureHeight;
        int failureScore = Integer.MAX_VALUE;

        void addLegal(int x, int y, int width, int height, boolean facing){
            legalCount++;
            if(!hasPreferredLegal || preferred(x, y, width, height,
                preferredLegalX, preferredLegalY, preferredLegalWidth, preferredLegalHeight)){
                hasPreferredLegal = true;
                preferredLegalX = x;
                preferredLegalY = y;
                preferredLegalWidth = width;
                preferredLegalHeight = height;
            }
            if(!facing) return;
            facingCount++;
            if(!hasFirstFacing){
                hasFirstFacing = true;
                firstFacingX = x;
                firstFacingY = y;
                firstFacingWidth = width;
                firstFacingHeight = height;
            }else if(!hasSecondFacing){
                hasSecondFacing = true;
                secondFacingX = x;
                secondFacingY = y;
                secondFacingWidth = width;
                secondFacingHeight = height;
            }
            if(!hasPreferredFacing || preferred(x, y, width, height,
                preferredFacingX, preferredFacingY, preferredFacingWidth, preferredFacingHeight)){
                hasPreferredFacing = true;
                preferredFacingX = x;
                preferredFacingY = y;
                preferredFacingWidth = width;
                preferredFacingHeight = height;
            }
        }

        /**
         * Accumulates one legal ring in the core's current facing domain. The
         * tiered scan stops after this domain when any such ring exists, so it
         * only records the facts the decision needs and never claims that
         * {@link #legalCount} is the complete legal-ring total.
         */
        void addFacing(int x, int y, int width, int height){
            legalCount++;
            facingCount++;
            if(!hasFirstFacing){
                hasFirstFacing = true;
                firstFacingX = x;
                firstFacingY = y;
                firstFacingWidth = width;
                firstFacingHeight = height;
            }else if(!hasSecondFacing){
                hasSecondFacing = true;
                secondFacingX = x;
                secondFacingY = y;
                secondFacingWidth = width;
                secondFacingHeight = height;
            }
            if(!hasPreferredFacing || preferred(x, y, width, height,
                preferredFacingX, preferredFacingY, preferredFacingWidth, preferredFacingHeight)){
                hasPreferredFacing = true;
                preferredFacingX = x;
                preferredFacingY = y;
                preferredFacingWidth = width;
                preferredFacingHeight = height;
            }
        }

        /** Accumulates one legal ring outside the current facing domain. */
        void addOtherLegal(int x, int y, int width, int height){
            legalCount++;
            if(!hasPreferredLegal || preferred(x, y, width, height,
                preferredLegalX, preferredLegalY, preferredLegalWidth, preferredLegalHeight)){
                hasPreferredLegal = true;
                preferredLegalX = x;
                preferredLegalY = y;
                preferredLegalWidth = width;
                preferredLegalHeight = height;
            }
        }
    }

    /**
     * Adapts collected primitive facts to the public Ring-based form. The
     * production decision only needs the rings it reads; a test snapshot asks
     * for every recorded ring. Every Ring created here increments the outcome's
     * creation counter at the allocation site.
     */
    private static CandidateInfo toCandidateInfo(CandidateFacts facts, boolean fullSnapshot){
        CandidateInfo info = new CandidateInfo();
        info.legalCount = facts.legalCount;
        info.facingCount = facts.facingCount;
        info.hasFailure = facts.hasFailure;
        info.failureReason = facts.failureReason;
        info.failureX = facts.failureX;
        info.failureY = facts.failureY;
        info.failureWidth = facts.failureWidth;
        info.failureHeight = facts.failureHeight;
        info.failureScore = facts.failureScore;
        if(fullSnapshot){
            if(facts.hasPreferredLegal){
                info.preferredLegal = createRing(info, facts.preferredLegalX,
                    facts.preferredLegalY, facts.preferredLegalWidth, facts.preferredLegalHeight);
            }
            if(facts.hasFirstFacing){
                info.firstFacing = createRing(info, facts.firstFacingX,
                    facts.firstFacingY, facts.firstFacingWidth, facts.firstFacingHeight);
            }
            if(facts.hasSecondFacing){
                info.secondFacing = createRing(info, facts.secondFacingX,
                    facts.secondFacingY, facts.secondFacingWidth, facts.secondFacingHeight);
            }
            if(facts.hasPreferredFacing){
                info.preferredFacing = createRing(info, facts.preferredFacingX,
                    facts.preferredFacingY, facts.preferredFacingWidth, facts.preferredFacingHeight);
            }
        }else if(facts.facingCount > 0){
            if(facts.hasFirstFacing){
                info.firstFacing = createRing(info, facts.firstFacingX,
                    facts.firstFacingY, facts.firstFacingWidth, facts.firstFacingHeight);
            }
            if(facts.hasPreferredFacing){
                info.preferredFacing = createRing(info, facts.preferredFacingX,
                    facts.preferredFacingY, facts.preferredFacingWidth, facts.preferredFacingHeight);
            }
        }else if(facts.legalCount > 0 && facts.hasPreferredLegal){
            info.preferredLegal = createRing(info, facts.preferredLegalX,
                facts.preferredLegalY, facts.preferredLegalWidth, facts.preferredLegalHeight);
        }
        return info;
    }

    private static Ring createRing(CandidateInfo info, int x, int y, int width, int height){
        info.ringsCreated++;
        return new Ring(x, y, width, height);
    }

    /**
     * Builds one candidate outcome from already-decided values, without reading
     * the world. The headless decision assertions use this to exercise the
     * ownership rules that real geometry cannot construct.
     */
    public static CandidateInfo candidates(int legalCount, Ring preferredLegal, Ring... facingRings){
        CandidateInfo info = new CandidateInfo();
        info.legalCount = legalCount;
        info.preferredLegal = preferredLegal;
        if(facingRings != null){
            for(Ring ring : facingRings){
                if(ring == null) continue;
                info.facingCount++;
                if(info.firstFacing == null){
                    info.firstFacing = ring;
                }else if(info.secondFacing == null){
                    info.secondFacing = ring;
                }
                if(info.preferredFacing == null || preferred(ring.x, ring.y, ring.width, ring.height,
                    info.preferredFacing.x, info.preferredFacing.y,
                    info.preferredFacing.width, info.preferredFacing.height)){
                    info.preferredFacing = ring;
                }
            }
        }
        return info;
    }

    /**
     * Decides one core from its candidate outcome and the number of cores that
     * would manage the same space (including this one when it faces exactly one
     * ring). Returns {@code null} when the core has no structurally legal ring,
     * leaving the caller to apply the existing fallback failure rules.
     */
    public static Result decide(CandidateInfo info, int sameSpaceManagers){
        if(info == null) return null;
        if(info.facingCount >= 2){
            Ring ring = info.preferredFacing != null ? info.preferredFacing : info.firstFacing;
            return new Result(false, FailReason.AMBIGUOUS_SPACE, ring.x, ring.y, ring.width, ring.height);
        }
        if(info.facingCount == 1){
            Ring ring = info.firstFacing;
            if(sameSpaceManagers > 1){
                return new Result(false, FailReason.MULTIPLE_CORES, ring.x, ring.y, ring.width, ring.height);
            }
            return new Result(true, FailReason.NONE, ring.x, ring.y, ring.width, ring.height);
        }
        if(info.legalCount > 0 && info.preferredLegal != null){
            Ring ring = info.preferredLegal;
            return new Result(false, FailReason.NOT_FACING_INSIDE, ring.x, ring.y, ring.width, ring.height);
        }
        return null;
    }

    /**
     * Resolves a set of cores that share a connected structure. Only cores with
     * exactly one facing ring are managers; an ambiguous or non-facing core
     * never contributes to a space's owner count. The returned array is
     * positionally aligned with {@code members}; an entry is {@code null} when
     * that member still needs the fallback failure rules.
     */
    public static Result[] decideAll(CandidateInfo[] members){
        Result[] results = new Result[members.length];
        for(int i = 0; i < members.length; i++){
            CandidateInfo info = members[i];
            int managers = 0;
            if(info.facingCount == 1){
                Ring space = info.firstFacing;
                for(int j = 0; j < members.length; j++){
                    CandidateInfo other = members[j];
                    if(other.facingCount == 1 && sameSpace(other.firstFacing, space)) managers++;
                }
            }
            results[i] = decide(info, managers);
        }
        return results;
    }

    private static boolean sameSpace(Ring a, Ring b){
        return a != null && b != null && a.x == b.x && a.y == b.y
            && a.width == b.width && a.height == b.height;
    }

    /**
     * Inclusive tile rectangle the latest scan actually depended on.
     * Filled by {@link #scan}; never saved or synced.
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
     * overwriting the outer scan's tables, visited marks or queue.
     */
    static final class Workspace{
        boolean busy;
        int[] nonFrame, shells;
        int[] visited;
        int visitMark;
        IntSeq queue;
        /** Runtime-only snapshot of the latest scan's three tier counters; never saved or synced. */
        int facingGeometryChecked, otherLegalGeometryChecked, failureGeometryChecked;
    }

    /** Per-scan work counters accumulated locally and published once when the scan finishes. */
    private static final class ScanCounts{
        int geometryCandidatesChecked;
        int facingGeometryChecked;
        int otherLegalGeometryChecked;
        int failureGeometryChecked;
        int prefixCellsBuilt;
        int ringObjectsCreated;
        int nestingTilesRead;
        int crossComponentScans;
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
            return scanComponent(core, core.tile, world.width(), world.height(), dependency, workspace);
        }finally{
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

    /**
     * Evaluates the connected frame-part component once for every controller
     * member, then resolves each member's ownership from the same candidate
     * snapshot. A ring always belongs to one connected component because the
     * core on its band is itself a frame part.
     */
    private static Result scanComponent(Building core, Tile start, int mapWidth, int mapHeight,
                                        Dependency leaderDependency, Workspace workspace){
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

        //Every member evaluates only the candidates around its own anchor, so
        //each one gets a local prefix window clipped to the map. No component-
        //wide union window is built; the reused workspace only grows to the
        //fixed maximum local window instead of the component span.
        ScanCounts counts = new ScanCounts();
        CandidateFacts[] facts = new CandidateFacts[members.size];
        for(int i = 0; i < members.size; i++){
            Building member = members.get(i);
            int coreX = member.tile.x, coreY = member.tile.y;
            int windowMinX = Math.max(0, coreX - maxSize + 1);
            int windowMinY = Math.max(0, coreY - maxSize + 1);
            int windowMaxX = Math.min(mapWidth - 1, coreX + maxSize);
            int windowMaxY = Math.min(mapHeight - 1, coreY + maxSize);
            int stride = buildPrefix(workspace, windowMinX, windowMinY,
                windowMaxX, windowMaxY, counts);
            CandidateFacts fact = new CandidateFacts();
            evaluateCandidatesTiered(member, workspace, fact, windowMinX, windowMinY, stride,
                mapWidth, mapHeight, counts);
            facts[i] = fact;
        }
        CandidateInfo[] infos = new CandidateInfo[members.size];
        for(int i = 0; i < members.size; i++){
            CandidateInfo info = toCandidateInfo(facts[i], false);
            counts.ringObjectsCreated += info.ringsCreated;
            infos[i] = info;
        }
        Result[] results = decideAll(infos);
        applyNesting(results, members, mapWidth, mapHeight, counts);
        publishCounts(core, members, counts, workspace);

        Result leaderResult = null;
        for(int i = 0; i < members.size; i++){
            Building member = members.get(i);
            CandidateInfo info = infos[i];
            Result result = results[i];
            Dependency dependency = new Dependency();
            if(result == null){
                result = finish(info, minX, minY, maxX, maxY, framePartFound, dependency,
                    mapWidth, mapHeight, member.tile.x, member.tile.y);
            }else{
                setBaseDependency(dependency, member.tile.x, member.tile.y, mapWidth, mapHeight);
            }
            sharedScans.put(member, new CachedScan(result, dependency));
            if(member == core){
                leaderResult = result;
                if(leaderDependency != null){
                    leaderDependency.set(dependency.minX, dependency.minY,
                        dependency.maxX, dependency.maxY);
                }
            }
        }

        if(leaderResult == null){
            //The starting core is always an anchor in its own component, so this
            //is defensive only; keep a deterministic fallback result.
            leaderResult = finish(new CandidateInfo(), minX, minY, maxX, maxY, framePartFound,
                leaderDependency != null ? leaderDependency : new Dependency(),
                mapWidth, mapHeight, start.x, start.y);
        }
        return leaderResult;
    }

    /**
     * Publishes one component scan's work snapshot once. The initiating core
     * (the one that also reports {@code componentScans}) carries the totals;
     * other members of that component carry zero, so summing the counters never
     * double-counts one shared scan.
     */
    private static void publishCounts(Building leader, Seq<Building> members, ScanCounts counts,
                                      Workspace scanWorkspace){
        for(int i = 0; i < members.size; i++){
            Building member = members.get(i);
            if(!(member instanceof FactoryCore.FactoryCoreBuild build)) continue;
            boolean isLeader = member == leader;
            build.geometryCandidatesChecked = isLeader ? counts.geometryCandidatesChecked : 0;
            build.prefixCellsBuilt = isLeader ? counts.prefixCellsBuilt : 0;
            build.ringObjectsCreated = isLeader ? counts.ringObjectsCreated : 0;
            build.nestingTilesRead = isLeader ? counts.nestingTilesRead : 0;
            build.crossComponentScans = isLeader ? counts.crossComponentScans : 0;
            Workspace target = isLeader ? scanWorkspace : build.scanWorkspace;
            if(target != null){
                target.facingGeometryChecked = isLeader ? counts.facingGeometryChecked : 0;
                target.otherLegalGeometryChecked = isLeader ? counts.otherLegalGeometryChecked : 0;
                target.failureGeometryChecked = isLeader ? counts.failureGeometryChecked : 0;
            }
        }
    }

    /**
     * Rejects only the containing members of a component and leaves the
     * contained ones untouched. Candidate rings are resolved from smallest to
     * largest because containment always gives the inner factory a smaller
     * area, so an inner result is final before an outer ring reads it.
     */
    private static void applyNesting(Result[] results, Seq<Building> members,
                                     int mapWidth, int mapHeight, ScanCounts counts){
        java.util.IdentityHashMap<Building, Result> componentResults =
            new java.util.IdentityHashMap<>();
        java.util.ArrayList<Integer> order = new java.util.ArrayList<>();
        for(int i = 0; i < members.size; i++){
            componentResults.put(members.get(i), results[i]);
            Result result = results[i];
            if(result != null && result.formed) order.add(i);
        }
        order.sort((a, b) -> {
            Result first = results[a], second = results[b];
            int compared = Integer.compare(first.width * first.height, second.width * second.height);
            if(compared != 0) return compared;
            compared = Integer.compare(first.x, second.x);
            return compared != 0 ? compared : Integer.compare(first.y, second.y);
        });
        for(int index : order){
            Result ring = results[index];
            if(!containsFormedFactory(ring, componentResults, mapWidth, mapHeight, counts)) continue;
            results[index] = new Result(false, FailReason.NESTED_FACTORY,
                ring.x, ring.y, ring.width, ring.height);
            componentResults.put(members.get(index), results[index]);
        }
    }

    /**
     * Whether any actually formed factory has its complete outer rectangle in
     * {@code ring}'s interior. Cores of this component use the already resolved
     * results; any other core is evaluated through the normal scan, which is
     * safe because a disconnected component inside the interior cannot contain
     * the current ring, so recursion only moves to strictly smaller factories.
     */
    private static boolean containsFormedFactory(Result ring,
                                                 java.util.IdentityHashMap<Building, Result> componentResults,
                                                 int mapWidth, int mapHeight, ScanCounts counts){
        int innerLeft = ring.x + thickness, innerBottom = ring.y + thickness;
        int innerRight = ring.x + ring.width - thickness - 1;
        int innerTop = ring.y + ring.height - thickness - 1;
        if(innerLeft > innerRight || innerBottom > innerTop) return false;

        ObjectSet<Building> seen = new ObjectSet<>();
        for(int y = Math.max(0, innerBottom); y <= Math.min(mapHeight - 1, innerTop); y++){
            for(int x = Math.max(0, innerLeft); x <= Math.min(mapWidth - 1, innerRight); x++){
                Tile tile = world.tile(x, y);
                counts.nestingTilesRead++;
                if(tile == null) continue;
                Building candidate = tile.build;
                if(candidate == null || candidate.tile != tile
                    || !(candidate.block instanceof FactoryCore) || !seen.add(candidate)) continue;

                int size = candidate.block.size;
                if(candidate.tile.x < innerLeft || candidate.tile.y < innerBottom
                    || candidate.tile.x + size - 1 > innerRight
                    || candidate.tile.y + size - 1 > innerTop) continue;

                Result inner;
                if(componentResults.containsKey(candidate)){
                    inner = componentResults.get(candidate);
                }else{
                    counts.crossComponentScans++;
                    inner = scan(candidate);
                }
                if(inner == null || !inner.formed) continue;
                if(inner.x >= innerLeft && inner.y >= innerBottom
                    && inner.x + inner.width - 1 <= innerRight
                    && inner.y + inner.height - 1 <= innerTop){
                    return true;
                }
            }
        }
        return false;
    }

    private static void setBaseDependency(Dependency dependency, int coreX, int coreY,
                                          int mapWidth, int mapHeight){
        dependency.set(
            Math.max(0, coreX - maxSize), Math.max(0, coreY - maxSize),
            Math.min(mapWidth - 1, coreX + maxSize), Math.min(mapHeight - 1, coreY + maxSize));
    }

    /** Fills the two prefix tables for one local inclusive window and returns its stride. */
    private static int buildPrefix(Workspace workspace, int minX, int minY, int maxX, int maxY,
                                   ScanCounts counts){
        int stride = maxX - minX + 2;
        int rows = maxY - minY + 2;
        int tableSize = stride * rows;
        if(workspace.nonFrame == null || workspace.nonFrame.length < tableSize){
            workspace.nonFrame = new int[tableSize];
            workspace.shells = new int[tableSize];
        }
        int[] nonFrame = workspace.nonFrame, shells = workspace.shells;
        //The tables only grow to the largest local window; reset the part this
        //window uses, including its zero row and column, so the next member
        //never sees the previous member's sums.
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
        //The loops above call world.tile once for every cell of this inclusive window.
        counts.prefixCellsBuilt += (maxX - minX + 1) * (maxY - minY + 1);
        return stride;
    }

    /**
     * Read-only reference path: the complete pre-tier candidate evaluation,
     * kept only for the test bridge to compare fields. It uses a private
     * workspace and never writes the shared cache or publishes counters.
     */
    public static CandidateInfo referenceCandidates(Building core){
        return candidateSnapshot(core, true);
    }

    /**
     * Read-only snapshot through the production tiered evaluator. The test
     * bridge uses it to compare fields with {@link #referenceCandidates}; it
     * never writes the shared cache or publishes counters.
     */
    public static CandidateInfo productionCandidates(Building core){
        return candidateSnapshot(core, false);
    }

    /**
     * Test-only entry point: feeds synthetic candidates through the same
     * collector methods the scans use, then returns the resulting outcome.
     * Each row is {@code {x, y, width, height, mode}} where mode 0 adds a
     * non-facing legal ring, 1 a facing legal ring, 2 a facing-domain ring and
     * 3 a non-facing legal ring from the other-legal tier.
     */
    static CandidateInfo collectCandidates(int[][] entries){
        CandidateFacts facts = new CandidateFacts();
        if(entries != null){
            for(int[] entry : entries){
                int mode = entry.length > 4 ? entry[4] : 0;
                switch(mode){
                    case 0 -> facts.addLegal(entry[0], entry[1], entry[2], entry[3], false);
                    case 1 -> facts.addLegal(entry[0], entry[1], entry[2], entry[3], true);
                    case 2 -> facts.addFacing(entry[0], entry[1], entry[2], entry[3]);
                    case 3 -> facts.addOtherLegal(entry[0], entry[1], entry[2], entry[3]);
                    default -> throw new IllegalArgumentException("unknown candidate collection mode: " + mode);
                }
            }
        }
        return toCandidateInfo(facts, true);
    }

    private static CandidateInfo candidateSnapshot(Building core, boolean reference){
        if(core == null || core.tile == null || !(core.block instanceof FactoryCore)){
            throw new IllegalArgumentException("not a factory core");
        }
        int mapWidth = world.width(), mapHeight = world.height();
        int x = core.tile.x, y = core.tile.y;
        int minX = Math.max(0, x - maxSize + 1), minY = Math.max(0, y - maxSize + 1);
        int maxX = Math.min(mapWidth - 1, x + maxSize);
        int maxY = Math.min(mapHeight - 1, y + maxSize);
        Workspace workspace = new Workspace();
        ScanCounts ignored = new ScanCounts();
        int stride = buildPrefix(workspace, minX, minY, maxX, maxY, ignored);
        CandidateFacts facts = new CandidateFacts();
        if(reference){
            evaluateReferenceCandidates(core, workspace, facts, minX, minY, stride,
                mapWidth, mapHeight, ignored);
        }else{
            evaluateCandidatesTiered(core, workspace, facts, minX, minY, stride,
                mapWidth, mapHeight, ignored);
        }
        return toCandidateInfo(facts, true);
    }

    /**
     * Evaluates candidates in three tiers: the core's facing domain while there
     * is any facing ring, all remaining core-in-band positions only while no
     * facing ring exists, and the old complete failure search only when no
     * legal ring exists at all.
     */
    private static void evaluateCandidatesTiered(Building core, Workspace workspace, CandidateFacts out,
                                                 int originX, int originY, int stride,
                                                 int mapWidth, int mapHeight, ScanCounts counts){
        int[] nonFrame = workspace.nonFrame, shells = workspace.shells;
        Tile start = core.tile;
        int x = start.x, y = start.y;
        int coreSize = core.block.size;
        int rotation = core.rotation & 3;

        //Tier 1: only positions from which this fixed rotation can face into
        //the interior. Those positions already put the whole core in the band
        //and both arrow tiles in the interior, so only frame/ interior checks remain.
        for(int width = minSize; width <= maxSize; width++){
            for(int height = minSize; height <= maxSize; height++){
                if(rotation == 0 || rotation == 2){
                    int left = rotation == 0 ? x : x + coreSize - width;
                    int bottomMin = y + coreSize + thickness - height;
                    int bottomMax = y - thickness;
                    for(int bottom = bottomMin; bottom <= bottomMax; bottom++){
                        if(!insideMap(left, bottom, width, height, mapWidth, mapHeight)) continue;
                        counts.facingGeometryChecked++;
                        counts.geometryCandidatesChecked++;
                        if(ringClear(nonFrame, shells, stride, originX, originY,
                            left, bottom, width, height)){
                            out.addFacing(left, bottom, width, height);
                        }
                    }
                }else{
                    int bottom = rotation == 1 ? y : y + coreSize - height;
                    int leftMin = x + coreSize + thickness - width;
                    int leftMax = x - thickness;
                    for(int left = leftMin; left <= leftMax; left++){
                        if(!insideMap(left, bottom, width, height, mapWidth, mapHeight)) continue;
                        counts.facingGeometryChecked++;
                        counts.geometryCandidatesChecked++;
                        if(ringClear(nonFrame, shells, stride, originX, originY,
                            left, bottom, width, height)){
                            out.addFacing(left, bottom, width, height);
                        }
                    }
                }
            }
        }
        if(out.facingCount > 0) return;

        //Tier 2: every other position whose whole core can lie in the band.
        //Facing-domain positions are skipped, and the corners that belong to
        //two bands are visited only once by their left/right-band side.
        for(int width = minSize; width <= maxSize; width++){
            for(int height = minSize; height <= maxSize; height++){
                int bottomMin = y + coreSize - height;
                int left = x;
                for(int bottom = bottomMin; bottom <= y; bottom++){
                    if(isFacingDomain(rotation, left, bottom, width, height, x, y, coreSize)) continue;
                    checkOtherCandidate(left, bottom, width, height, nonFrame, shells, stride,
                        originX, originY, mapWidth, mapHeight, counts, out);
                }
                left = x + coreSize - width;
                for(int bottom = bottomMin; bottom <= y; bottom++){
                    if(isFacingDomain(rotation, left, bottom, width, height, x, y, coreSize)) continue;
                    checkOtherCandidate(left, bottom, width, height, nonFrame, shells, stride,
                        originX, originY, mapWidth, mapHeight, counts, out);
                }
                int leftMin = x + coreSize - width + 1;
                int leftMax = x - 1;
                int topBottom = y + coreSize - height;
                for(int l = leftMin; l <= leftMax; l++){
                    if(isFacingDomain(rotation, l, y, width, height, x, y, coreSize)) continue;
                    checkOtherCandidate(l, y, width, height, nonFrame, shells, stride,
                        originX, originY, mapWidth, mapHeight, counts, out);
                }
                for(int l = leftMin; l <= leftMax; l++){
                    if(isFacingDomain(rotation, l, topBottom, width, height, x, y, coreSize)) continue;
                    checkOtherCandidate(l, topBottom, width, height, nonFrame, shells, stride,
                        originX, originY, mapWidth, mapHeight, counts, out);
                }
            }
        }
        if(out.legalCount > 0) return;

        //Tier 3: no legal ring exists, so run the complete failure search.
        evaluateFailureCandidates(core, workspace, out, originX, originY, stride,
            mapWidth, mapHeight, counts);
    }

    private static void checkOtherCandidate(int left, int bottom, int width, int height,
                                            int[] nonFrame, int[] shells, int stride,
                                            int originX, int originY, int mapWidth, int mapHeight,
                                            ScanCounts counts, CandidateFacts out){
        if(!insideMap(left, bottom, width, height, mapWidth, mapHeight)) return;
        counts.otherLegalGeometryChecked++;
        counts.geometryCandidatesChecked++;
        if(ringClear(nonFrame, shells, stride, originX, originY, left, bottom, width, height)){
            out.addOtherLegal(left, bottom, width, height);
        }
    }

    private static boolean insideMap(int left, int bottom, int width, int height,
                                     int mapWidth, int mapHeight){
        return left >= 0 && bottom >= 0
            && left + width <= mapWidth && bottom + height <= mapHeight;
    }

    private static boolean ringClear(int[] nonFrame, int[] shells, int stride,
                                     int originX, int originY,
                                     int left, int bottom, int width, int height){
        int right = left + width - 1, top = bottom + height - 1;
        int innerLeft = left + thickness, innerBottom = bottom + thickness;
        int innerRight = right - thickness, innerTop = top - thickness;
        int bandGaps = rect(nonFrame, stride, originX, originY, left, bottom, right, top)
            - rect(nonFrame, stride, originX, originY,
                innerLeft, innerBottom, innerRight, innerTop);
        int interiorShells = rect(shells, stride, originX, originY,
            innerLeft, innerBottom, innerRight, innerTop);
        return bandGaps == 0 && interiorShells == 0;
    }

    private static boolean isFacingDomain(int rotation, int left, int bottom,
                                          int width, int height, int coreX, int coreY, int coreSize){
        if(rotation == 0){
            return left == coreX
                && bottom >= coreY + coreSize + thickness - height
                && bottom <= coreY - thickness;
        }
        if(rotation == 2){
            return left == coreX + coreSize - width
                && bottom >= coreY + coreSize + thickness - height
                && bottom <= coreY - thickness;
        }
        if(rotation == 1){
            return bottom == coreY
                && left >= coreX + coreSize + thickness - width
                && left <= coreX - thickness;
        }
        return bottom == coreY + coreSize - height
            && left >= coreX + coreSize + thickness - width
            && left <= coreX - thickness;
    }

    /** Complete old failure scoring, run only after tiers 1 and 2 found no legal ring. */
    private static void evaluateFailureCandidates(Building core, Workspace workspace, CandidateFacts out,
                                                  int originX, int originY, int stride,
                                                  int mapWidth, int mapHeight, ScanCounts counts){
        int[] nonFrame = workspace.nonFrame, shells = workspace.shells;
        Tile start = core.tile;
        int coreSize = core.block.size;

        for(int width = minSize; width <= maxSize; width++){
            int leftMin = start.x + 1 - width;
            int leftMax = start.x + 1;
            for(int height = minSize; height <= maxSize; height++){
                int bottomMin = start.y + 1 - height;
                int bottomMax = start.y + 1;
                for(int left = leftMin; left <= leftMax; left++){
                    int right = left + width - 1;
                    if(left < 0 || right >= mapWidth) continue;
                    if(left > start.x || right < start.x + coreSize - 1) continue;
                    for(int bottom = bottomMin; bottom <= bottomMax; bottom++){
                        int top = bottom + height - 1;
                        if(bottom < 0 || top >= mapHeight) continue;
                        if(bottom > start.y || top < start.y + coreSize - 1) continue;

                        counts.failureGeometryChecked++;
                        counts.geometryCandidatesChecked++;
                        int innerLeft = left + thickness, innerBottom = bottom + thickness;
                        int innerRight = right - thickness, innerTop = top - thickness;
                        int bandGaps = rect(nonFrame, stride, originX, originY,
                                left, bottom, right, top)
                            - rect(nonFrame, stride, originX, originY,
                                innerLeft, innerBottom, innerRight, innerTop);
                        int interiorShells = rect(shells, stride, originX, originY,
                            innerLeft, innerBottom, innerRight, innerTop);
                        boolean inBand = coreInBand(start.x, start.y, coreSize,
                            left, bottom, right, top);

                        FailReason reason;
                        if(bandGaps > 0){
                            reason = FailReason.FRAME_GAP;
                        }else if(!inBand){
                            reason = FailReason.CORE_OFF_FRAME;
                        }else if(interiorShells > 0){
                            reason = FailReason.INTERIOR_BLOCK;
                        }else{
                            reason = FailReason.NONE;
                        }
                        int score = bandGaps + interiorShells;
                        if(reason != FailReason.NONE && (!out.hasFailure || betterFailure(score, reason,
                            left, bottom, width, height, out.failureScore, out.failureReason,
                            out.failureX, out.failureY, out.failureWidth, out.failureHeight))){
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

    /** Evaluates every 6..26 rectangle that fully contains {@code core} against the prefix tables. */
    private static void evaluateReferenceCandidates(Building core, Workspace workspace, CandidateFacts out,
                                                    int originX, int originY, int stride,
                                                    int mapWidth, int mapHeight, ScanCounts counts){
        int[] nonFrame = workspace.nonFrame, shells = workspace.shells;
        Tile start = core.tile;
        int coreSize = core.block.size;
        int coreRotation = core.rotation;

        for(int width = minSize; width <= maxSize; width++){
            int leftMin = start.x + 1 - width;
            int leftMax = start.x + 1;
            for(int height = minSize; height <= maxSize; height++){
                int bottomMin = start.y + 1 - height;
                int bottomMax = start.y + 1;
                for(int left = leftMin; left <= leftMax; left++){
                    int right = left + width - 1;
                    if(left < 0 || right >= mapWidth) continue;
                    if(left > start.x || right < start.x + coreSize - 1) continue;
                    for(int bottom = bottomMin; bottom <= bottomMax; bottom++){
                        int top = bottom + height - 1;
                        if(bottom < 0 || top >= mapHeight) continue;
                        if(bottom > start.y || top < start.y + coreSize - 1) continue;

                        counts.geometryCandidatesChecked++;
                        int innerLeft = left + thickness, innerBottom = bottom + thickness;
                        int innerRight = right - thickness, innerTop = top - thickness;

                        int bandGaps = rect(nonFrame, stride, originX, originY,
                                left, bottom, right, top)
                            - rect(nonFrame, stride, originX, originY,
                                innerLeft, innerBottom, innerRight, innerTop);
                        int interiorShells = rect(shells, stride, originX, originY,
                            innerLeft, innerBottom, innerRight, innerTop);

                        boolean inBand = coreInBand(start.x, start.y, coreSize,
                            left, bottom, right, top);
                        if(bandGaps == 0 && inBand && interiorShells == 0){
                            //A structurally legal ring for this core: other cores
                            //on its band or in its interior do not make it illegal.
                            boolean facing = facesInside(start.x, start.y, coreSize, coreRotation,
                                innerLeft, innerBottom, innerRight, innerTop);
                            out.addLegal(left, bottom, width, height, facing);
                        }else{
                            FailReason reason;
                            if(bandGaps > 0){
                                reason = FailReason.FRAME_GAP;
                            }else if(!inBand){
                                reason = FailReason.CORE_OFF_FRAME;
                            }else if(interiorShells > 0){
                                reason = FailReason.INTERIOR_BLOCK;
                            }else{
                                reason = FailReason.NONE;
                            }
                            int score = bandGaps + interiorShells;
                            if(reason != FailReason.NONE && (!out.hasFailure || betterFailure(score, reason,
                                left, bottom, width, height, out.failureScore, out.failureReason,
                                out.failureX, out.failureY, out.failureWidth, out.failureHeight))){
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

    /** Whether the two tiles adjacent to the core's arrow side both lie in the interior. */
    private static boolean facesInside(int coreX, int coreY, int coreSize, int rotation,
                                       int innerLeft, int innerBottom, int innerRight, int innerTop){
        if(innerLeft > innerRight || innerBottom > innerTop) return false;
        int ax, ay, bx, by;
        switch(rotation & 3){
            case 0 -> {
                ax = coreX + coreSize;
                ay = coreY;
                bx = coreX + coreSize;
                by = coreY + 1;
            }
            case 1 -> {
                ax = coreX;
                ay = coreY + coreSize;
                bx = coreX + 1;
                by = coreY + coreSize;
            }
            case 2 -> {
                ax = coreX - 1;
                ay = coreY;
                bx = coreX - 1;
                by = coreY + 1;
            }
            default -> {
                ax = coreX;
                ay = coreY - 1;
                bx = coreX + 1;
                by = coreY - 1;
            }
        }
        return inside(ax, ay, innerLeft, innerBottom, innerRight, innerTop)
            && inside(bx, by, innerLeft, innerBottom, innerRight, innerTop);
    }

    private static boolean inside(int x, int y, int left, int bottom, int right, int top){
        return x >= left && x <= right && y >= bottom && y <= top;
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
     * Fallback for a core with no structurally legal ring, using the connected
     * component's already-computed bounding box. The connected frame mass keeps
     * the old out-of-range and detached-core reasons, and a missing tile inside
     * an otherwise valid-sized frame is still a frame gap. The dependency is
     * the +-maxSize candidate box plus one ring around that whole component box:
     * the BFS reads every visited frame part and all four neighbours of each
     * one, so a new frame part that could join the component is covered too.
     */
    private static Result finish(CandidateInfo candidate, int minX, int minY, int maxX, int maxY,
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
