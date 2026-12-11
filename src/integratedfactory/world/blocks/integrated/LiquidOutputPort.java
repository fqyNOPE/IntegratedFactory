package integratedfactory.world.blocks.integrated;

import mindustry.world.Block;

/**
 * A 1x1 port that buffers liquids produced by the structure and pushes them to
 * neighbouring pipes through an optional liquid filter.
 */
public class LiquidOutputPort extends Block{

    public LiquidOutputPort(String name){
        super(name);
        destructible = true;
        hasLiquids = true;
        liquidCapacity = 60f;
    }
}
