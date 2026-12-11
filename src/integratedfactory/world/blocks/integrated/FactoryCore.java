package integratedfactory.world.blocks.integrated;

import mindustry.world.Block;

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
}
