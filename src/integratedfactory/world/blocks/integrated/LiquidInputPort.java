package integratedfactory.world.blocks.integrated;

import mindustry.gen.Building;
import mindustry.type.Liquid;
import mindustry.world.Block;

/**
 * A 1x1 port that accepts liquids from neighbouring pipes and buffers them for
 * the core to collect.
 *
 * <p>The port never pulls anything and never pushes anything, so it does not
 * need a tick: the core of the structure visits it every tick and moves as much
 * of each held liquid out as the core's remaining room allows. Its only rule is
 * the capacity, which counts each liquid kind (50 units of each liquid, not 50
 * units in total), so a busy line backs up in the port instead of losing liquid.
 */
public class LiquidInputPort extends Block{

    public LiquidInputPort(String name){
        super(name);
        destructible = true;
        hasLiquids = true;
        liquidCapacity = 50f;
        //the core drains this port; the port itself has nothing to do every tick
        update = false;
    }

    public class LiquidInputPortBuild extends Building{
        @Override
        public boolean acceptLiquid(Building source, Liquid liquid){
            //only a neighbour that actually handed the liquid over may push into the port;
            //the core moves liquid out on its own, so the port never accepts without a source
            return source != null && liquids.get(liquid) < liquidCapacity;
        }
    }
}
