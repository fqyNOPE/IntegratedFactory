package integratedfactory.world.blocks.integrated;

import mindustry.gen.Building;
import mindustry.type.Item;
import mindustry.world.Block;

/**
 * A 1x1 port that accepts items from neighbouring blocks and buffers them for
 * the core to collect.
 *
 * <p>The port never pulls anything and never pushes anything, so it does not
 * need a tick: the core of the structure visits it every tick and moves as many
 * of each held item out as the core's input ceiling allows. Its only rule is
 * the capacity, which counts each item kind (20 of each item, not 20 items in
 * total), so a busy line backs up in the port instead of losing items while one
 * kind is full.
 */
public class ItemInputPort extends Block{

    public ItemInputPort(String name){
        super(name);
        destructible = true;
        hasItems = true;
        itemCapacity = 20;
        //the core drains this port; the port itself has nothing to do every tick
        update = false;
    }

    public class ItemInputPortBuild extends Building{
        @Override
        public boolean acceptItem(Building source, Item item){
            //only a neighbour that actually handed the item over may push into the port;
            //the core moves items out on its own, so the port never accepts without a source
            return source != null && items.get(item) < itemCapacity;
        }
    }
}
