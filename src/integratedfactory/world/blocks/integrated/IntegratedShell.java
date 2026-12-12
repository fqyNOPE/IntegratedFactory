package integratedfactory.world.blocks.integrated;

import mindustry.world.Block;

/**
 * A single-tile segment of the two-tile-thick frame around an integrated factory.
 * It is solid so it closes the structure, but it never takes part in logistics.
 *
 * <p>It is also insulated: a power node or a beam node outside the frame must not
 * hand power to a factory inside. Only the core may pass power on, so the shell
 * has to stop their lasers (PowerNode.insulated() raycasts for exactly this flag).
 */
public class IntegratedShell extends Block{

    public IntegratedShell(String name){
        super(name);
        solid = true;
        destructible = true;
        insulated = true;
    }
}
