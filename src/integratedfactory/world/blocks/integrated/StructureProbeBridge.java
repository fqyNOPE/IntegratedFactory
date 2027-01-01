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
     * {@code crossComponentScans}.
     */
    public static int[] counters(Building build){
        if(!(build instanceof FactoryCore.FactoryCoreBuild core)){
            throw new IllegalArgumentException("not a factory core");
        }
        return new int[]{
            core.scanCount,
            core.componentScans,
            core.componentBfsVisits,
            core.geometryCandidatesChecked,
            core.prefixCellsBuilt,
            core.ringObjectsCreated,
            core.nestingTilesRead,
            core.crossComponentScans
        };
    }
}
