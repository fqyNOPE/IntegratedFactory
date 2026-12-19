package integratedfactory.world.blocks.integrated;

import mindustry.world.Block;

/**
 * A segment of the two-tile-thick frame around an integrated factory. The mod
 * registers a 1x1 and a 2x2 instance of this block; both are just frame cells
 * and never take part in logistics, power production or the core logic.
 * It is solid so it closes the structure.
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
