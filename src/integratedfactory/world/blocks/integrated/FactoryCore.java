package integratedfactory.world.blocks.integrated;

import mindustry.gen.Building;
import mindustry.world.Block;

import static mindustry.Vars.*;

/**
 * The 2x2 core of an integrated factory. It owns the structure state, the power
 * graph and the routing caches; those behaviours arrive in later tasks.
 */
public class FactoryCore extends Block{

    public FactoryCore(String name){
        super(name);
        size = 2;
        destructible = true;
        update = true;

        hasItems = true;
        itemCapacity = 200;
        hasLiquids = true;
        liquidCapacity = 200f;

        //the core itself neither consumes nor produces power; it only merges the
        //power graphs of the factories inside the structure
        hasPower = true;
        consumesPower = false;
        outputsPower = false;
    }

    /**
     * The core building. Its structure state is recomputed on the first tick
     * after a tile change, using the same {@code world.tileChanges} hook as the
     * vanilla BeamNode, and is exposed as plain fields so later tasks and the
     * headless fixture can read it.
     */
    public class FactoryCoreBuild extends Building{
        /** Whether the last scan found a formed structure. */
        public boolean formed;
        /** Why the last scan failed; {@code NONE} when {@link #formed}. */
        public FactoryStructure.FailReason failReason = FactoryStructure.FailReason.NONE;
        /** Bounding box of the connected structure from the last scan; zero before the first scan. */
        public int boundsX, boundsY, boundsWidth, boundsHeight;
        /** {@code world.tileChanges} of the last scan; -2 forces a scan on the next tick. */
        public int lastChange = -2;

        @Override
        public void updateTile(){
            if(lastChange != world.tileChanges){
                lastChange = world.tileChanges;
                scanStructure();
            }
        }

        /** Rescans the structure and stores the result for display and later tasks. */
        public void scanStructure(){
            FactoryStructure.Result result = FactoryStructure.scan(this);
            formed = result.formed;
            failReason = result.reason;
            boundsX = result.x;
            boundsY = result.y;
            boundsWidth = result.width;
            boundsHeight = result.height;
            //later tasks update the power graph and clear the routing caches here on a state change
        }
    }
}
