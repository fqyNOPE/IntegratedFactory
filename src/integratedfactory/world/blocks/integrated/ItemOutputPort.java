package integratedfactory.world.blocks.integrated;

import mindustry.world.Block;

/**
 * A 1x1 port that buffers items produced by the structure and pushes them to
 * neighbouring blocks through an optional item filter.
 */
public class ItemOutputPort extends Block{

    public ItemOutputPort(String name){
        super(name);
        destructible = true;
        hasItems = true;
        itemCapacity = 20;
    }
}
