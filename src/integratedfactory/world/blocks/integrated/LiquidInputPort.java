package integratedfactory.world.blocks.integrated;

import mindustry.world.Block;

/**
 * A 1x1 port that accepts liquids from neighbouring pipes and buffers them for
 * the core to collect.
 */
public class LiquidInputPort extends Block{

    public LiquidInputPort(String name){
        super(name);
        destructible = true;
        hasLiquids = true;
        liquidCapacity = 60f;
    }
}
