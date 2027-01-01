package integratedfactory.world.blocks.integrated;

import mindustry.gen.Building;

/**
 * Read-only verification bridge over the structure scan counters.
 *
 * <p>This is test infrastructure, not a gameplay API: no mod code calls it, it
 * writes nothing, and it is not saved, synced or used for decisions. The
 * headless server resolves it reflectively through the mod class loader so the
 * assertion reads the production counters in the loaded mod JAR.
 */
public final class StructureProbeBridge{
    private StructureProbeBridge(){
    }

    /**
     * Returns the counters in this fixed order: {@code scanCount},
     * {@code componentScans}, {@code componentBfsVisits},
     * {@code geometryCandidatesChecked}, {@code prefixCellsBuilt},
     * {@code ringObjectsCreated}, {@code nestingTilesRead},
     * {@code crossComponentScans}, {@code facingGeometryChecked},
     * {@code otherLegalGeometryChecked}, {@code failureGeometryChecked},
     * {@code workspacePrefixCapacity}.
     */
    public static int[] counters(Building build){
        if(!(build instanceof FactoryCore.FactoryCoreBuild core)){
            throw new IllegalArgumentException("not a factory core");
        }
        FactoryStructure.Workspace workspace = core.scanWorkspace;
        return new int[]{
            core.scanCount,
            core.componentScans,
            core.componentBfsVisits,
            core.geometryCandidatesChecked,
            core.prefixCellsBuilt,
            core.ringObjectsCreated,
            core.nestingTilesRead,
            core.crossComponentScans,
            workspace == null ? 0 : workspace.facingGeometryChecked,
            workspace == null ? 0 : workspace.otherLegalGeometryChecked,
            workspace == null ? 0 : workspace.failureGeometryChecked,
            //The prefix arrays are indexed as (window+1) on each axis, so their
            //allocation is bounded by 53*53 for a full 52*52 local window.
            workspace == null || workspace.nonFrame == null ? 0 : workspace.nonFrame.length
        };
    }

    /**
     * Runs the complete pre-tier candidate evaluation read-only and returns
     * its fields in a fixed int layout. No shared cache or counter is written.
     */
    public static int[] referenceCandidates(Building build){
        return candidateValues(FactoryStructure.referenceCandidates(build));
    }

    /**
     * Runs the production tiered candidate evaluation read-only and returns
     * its fields in the same layout as {@link #referenceCandidates}.
     */
    public static int[] productionCandidates(Building build){
        return candidateValues(FactoryStructure.productionCandidates(build));
    }

    /**
     * Feeds synthetic candidate rows through the production collector and
     * returns the resulting outcome in the same layout as the snapshots.
     */
    public static int[] collectCandidates(int[][] entries){
        return candidateValues(FactoryStructure.collectCandidates(entries));
    }

    private static int[] candidateValues(FactoryStructure.CandidateInfo info){
        int[] values = new int[30];
        values[0] = info.legalCount;
        values[1] = info.facingCount;
        int index = 2;
        index = putRing(values, index, info.preferredLegal);
        index = putRing(values, index, info.preferredFacing);
        index = putRing(values, index, info.firstFacing);
        index = putRing(values, index, info.secondFacing);
        values[index++] = info.hasFailure ? 1 : 0;
        values[index++] = info.hasFailure ? info.failureReason.ordinal() : -1;
        values[index++] = info.failureX;
        values[index++] = info.failureY;
        values[index++] = info.failureWidth;
        values[index++] = info.failureHeight;
        values[index++] = info.failureScore;
        values[index] = info.ringsCreated;
        return values;
    }

    private static int putRing(int[] values, int index, FactoryStructure.Ring ring){
        if(ring == null){
            values[index] = 0;
            return index + 5;
        }
        values[index] = 1;
        values[index + 1] = ring.x;
        values[index + 2] = ring.y;
        values[index + 3] = ring.width;
        values[index + 4] = ring.height;
        return index + 5;
    }
}
