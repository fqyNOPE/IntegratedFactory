package integratedfactory.world.blocks.integrated;

import arc.struct.*;
import mindustry.gen.Building;
import mindustry.type.*;
import mindustry.world.Tile;
import mindustry.world.blocks.production.GenericCrafter;
import mindustry.world.modules.LiquidModule;

import static mindustry.Vars.*;

/**
 * Liquid routing for one formed integrated factory.
 *
 * <p>The core is the single cache of the structure: it moves liquid between the
 * ports and the factories of the structure it scanned, and the ports only ever
 * forward what the core hands them. Four rules are applied here and nowhere
 * else:
 *
 * <ul>
 * <li>{@link #takeInputs(FactoryCore.FactoryCoreBuild)} pulls from every liquid
 * input port of the rectangle (frame or interior) and hands the liquid to an
 * interior factory whose {@code block.consumesLiquid(liquid)} is true. When no
 * factory consumes it the liquid stays in the port: a liquid that nobody wants
 * is never dropped.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputLiquids} (or the single {@code outputLiquid}) of every
 * {@link GenericCrafter} in the interior and moves what that factory holds into
 * the core cache. When the cache is full the liquid stays in the factory.</li>
 * <li>{@link #routeOutputs(FactoryCore.FactoryCoreBuild)} moves up to five units
 * per output port per tick out of the core cache: a port whose filter names the
 * liquid wins, an unfiltered port wins next. A liquid no port accepts stays in
 * the core, which is what makes the filtered ports a whitelist instead of a
 * sink.</li>
 * <li>Nothing here pushes liquid out of the structure. A liquid output port
 * does that itself, in its own {@code updateTile()}.</li>
 * </ul>
 *
 * <p>The spec asks for 300 liquid per second per port, which at 60 ticks per
 * second is five units per tick; all three directions therefore run every tick
 * instead of on a timer. The caller drains the core into the ports before it
 * collects new production, so a freshly produced liquid is always visible in
 * the core first. Everything depends on the scan, so a caller only routes while
 * {@link FactoryCore.FactoryCoreBuild#formed} is true, and nothing is cached
 * between ticks: a structure that just formed or lost a factory is routed by
 * the next tick.
 */
public class FactoryLiquidRouter{
    /** Five units per tick equals the spec's 300 liquid per second. */
    public static final float liquidPerTick = 5f;

    private FactoryLiquidRouter(){
    }

    /** Moves up to {@code liquidPerTick} units per input port to a factory that consumes it. */
    public static void takeInputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = FactoryItemRouter.interior(core);
        if(factories.isEmpty()) return;

        for(int x = core.boundsX; x < core.boundsX + core.boundsWidth; x++){
            for(int y = core.boundsY; y < core.boundsY + core.boundsHeight; y++){
                Tile tile = world.tile(x, y);
                if(tile == null || !(tile.build instanceof LiquidInputPort.LiquidInputPortBuild port)) continue;

                Liquid liquid = firstLiquid(port.liquids);
                if(liquid == null) continue;

                float available = Math.min(liquidPerTick, port.liquids.get(liquid));
                Building target = acceptingFactory(core, factories, liquid);
                if(target == null) continue;

                //the default acceptLiquid() ignores capacity, so cap the move here
                float flow = Math.min(available, target.block.liquidCapacity - target.liquids.get(liquid));
                if(flow <= 0f) continue;

                port.liquids.remove(liquid, flow);
                target.handleLiquid(core, liquid, flow);
            }
        }
    }

    /** Moves up to one tick's worth per output liquid per factory into the core cache. */
    public static void collectOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = FactoryItemRouter.interior(core);
        if(factories.isEmpty()) return;

        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(!(factory.block instanceof GenericCrafter crafter) || factory.liquids == null) continue;

            if(crafter.outputLiquids != null){
                for(LiquidStack output : crafter.outputLiquids){
                    collect(core, factory, output.liquid);
                }
            }else if(crafter.outputLiquid != null){
                collect(core, factory, crafter.outputLiquid.liquid);
            }
        }
    }

    /**
     * Moves up to one tick's worth per output port out of the core cache. A port
     * only receives a liquid its filter allows, so a filtered port is a whitelist
     * for what leaves the core, and the liquid waits in the core otherwise.
     */
    public static void routeOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<LiquidOutputPort.LiquidOutputPortBuild> ports = outputPorts(core);
        if(ports.isEmpty()) return;

        //the filtered ports first: a matching filter must win over an unfiltered
        //port even when that unfiltered port comes first in tile order
        for(int i = 0; i < ports.size; i++){
            LiquidOutputPort.LiquidOutputPortBuild port = ports.get(i);
            if(port.filter != null) push(core, port, port.filter);
        }

        for(int i = 0; i < ports.size; i++){
            LiquidOutputPort.LiquidOutputPortBuild port = ports.get(i);
            if(port.filter != null) continue;

            for(Liquid liquid : content.liquids()){
                if(push(core, port, liquid)) break;
            }
        }
    }

    /** The total amount of liquid held by the module; every liquid counts towards the capacity. */
    public static float total(LiquidModule liquids){
        if(liquids == null) return 0f;

        float sum = 0f;
        for(Liquid liquid : content.liquids()){
            sum += liquids.get(liquid);
        }
        return sum;
    }

    /** The first liquid held by the module, in content order; {@code null} when it is empty. */
    public static Liquid firstLiquid(LiquidModule liquids){
        if(liquids == null) return null;

        for(Liquid liquid : content.liquids()){
            if(liquids.get(liquid) > 0f) return liquid;
        }
        return null;
    }

    /** The liquid output ports of the whole rectangle, frame and interior alike, in tile order. */
    private static Seq<LiquidOutputPort.LiquidOutputPortBuild> outputPorts(FactoryCore.FactoryCoreBuild core){
        Seq<LiquidOutputPort.LiquidOutputPortBuild> out = new Seq<>();

        for(int x = core.boundsX; x < core.boundsX + core.boundsWidth; x++){
            for(int y = core.boundsY; y < core.boundsY + core.boundsHeight; y++){
                Tile tile = world.tile(x, y);
                if(tile != null && tile.build instanceof LiquidOutputPort.LiquidOutputPortBuild port){
                    out.add(port);
                }
            }
        }
        return out;
    }

    /** The first factory that consumes the liquid and still has room for it. */
    private static Building acceptingFactory(Building core, Seq<Building> factories, Liquid liquid){
        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(factory.liquids == null) continue;
            if(!factory.block.consumesLiquid(liquid) || !factory.acceptLiquid(core, liquid)) continue;
            if(factory.block.liquidCapacity - factory.liquids.get(liquid) > 0f) return factory;
        }
        return null;
    }

    /** Puts up to one tick's worth into the core cache; the ports drain it from there. */
    private static void collect(FactoryCore.FactoryCoreBuild core, Building factory, Liquid liquid){
        float available = Math.min(liquidPerTick, factory.liquids.get(liquid));
        if(available <= 0f) return;

        //the core's capacity counts every liquid together, so cap the move here
        float flow = Math.min(available, core.block.liquidCapacity - total(core.liquids));
        if(flow <= 0f) return;

        core.handleLiquid(factory, liquid, flow);
        factory.liquids.remove(liquid, flow);
    }

    /** Moves up to one tick's worth from the core cache into the port, if its filter accepts it. */
    private static boolean push(FactoryCore.FactoryCoreBuild core, LiquidOutputPort.LiquidOutputPortBuild port, Liquid liquid){
        if(core.liquids.get(liquid) <= 0f) return false;
        if(!port.acceptLiquid(core, liquid)) return false;

        float flow = Math.min(liquidPerTick, core.liquids.get(liquid));
        flow = Math.min(flow, port.block.liquidCapacity - port.liquids.get(liquid));
        if(flow <= 0f) return false;

        port.handleLiquid(core, liquid, flow);
        core.liquids.remove(liquid, flow);
        return true;
    }
}
