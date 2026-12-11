package integratedfactory.world.blocks.integrated;

import mindustry.world.Block;

/**
 * A single-tile segment of the two-tile-thick frame around an integrated factory.
 * It is solid so it closes the structure, but it never takes part in logistics.
 */
public class IntegratedShell extends Block{

    public IntegratedShell(String name){
        super(name);
        solid = true;
        destructible = true;
    }
}
