package integratedfactory.world.blocks.integrated;

import mindustry.world.Block;

/**
 * A 1x1 port that accepts items from neighbouring blocks and buffers them for
 * the core to collect.
 */
public class ItemInputPort extends Block{

    public ItemInputPort(String name){
        super(name);
        destructible = true;
        hasItems = true;
        itemCapacity = 20;
    }
}
