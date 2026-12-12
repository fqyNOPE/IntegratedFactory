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
 * <p>The core owns no liquid buffer of its own: it moves liquid between the
 * ports and the factories of the structure it scanned. Three rules are applied
 * here and nowhere else:
 *
 * <ul>
 * <li>{@link #takeInputs(FactoryCore.FactoryCoreBuild)} pulls from every liquid
 * input port of the rectangle (frame or interior) and hands the liquid to an
 * interior factory whose {@code block.consumesLiquid(liquid)} is true. When no
 * factory consumes it the liquid stays in the port: a liquid that nobody wants
 * is never dropped.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputLiquids} (or the single {@code outputLiquid}) of every
 * {@link GenericCrafter} in the interior and takes what that factory actually
 * holds. A port whose filter matches the liquid wins, an unfiltered port wins
 * next, and the core cache is the fallback; when the cache is full the liquid
 * stays in the factory.</li>
 * <li>Nothing here pushes liquid out of the structure. A liquid output port
 * does that itself, in its own {@code updateTile()}.</li>
 * </ul>
 *
 * <p>The spec asks for 300 liquid per second per port, which at 60 ticks per
 * second is five units per tick; both directions therefore run every tick
 * instead of on a timer. Both directions depend on the scan, so a caller only
 * routes while {@link FactoryCore.FactoryCoreBuild#formed} is true, and nothing
 * is cached between ticks: a structure that just formed or lost a factory is
 * routed by the next tick.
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

    /** Moves up to one tick's worth per output liquid per factory into a port or the core cache. */
    public static void collectOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = FactoryItemRouter.interior(core);
        if(factories.isEmpty()) return;

        Seq<LiquidOutputPort.LiquidOutputPortBuild> ports = outputPorts(core);

        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(!(factory.block instanceof GenericCrafter crafter) || factory.liquids == null) continue;

            if(crafter.outputLiquids != null){
                for(LiquidStack output : crafter.outputLiquids){
                    collect(core, ports, factory, output.liquid);
                }
            }else if(crafter.outputLiquid != null){
                collect(core, ports, factory, crafter.outputLiquid.liquid);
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

    /** Puts up to one tick's worth into a matching port, an unfiltered port or the core cache, in that order. */
    private static void collect(FactoryCore.FactoryCoreBuild core, Seq<LiquidOutputPort.LiquidOutputPortBuild> ports, Building factory, Liquid liquid){
        float available = Math.min(liquidPerTick, factory.liquids.get(liquid));
        if(available <= 0f) return;

        for(int i = 0; i < ports.size; i++){
            LiquidOutputPort.LiquidOutputPortBuild port = ports.get(i);
            if(port.filter == liquid && port.acceptLiquid(core, liquid)){
                move(core, factory, port, liquid, available);
                return;
            }
        }

        for(int i = 0; i < ports.size; i++){
            LiquidOutputPort.LiquidOutputPortBuild port = ports.get(i);
            if(port.filter == null && port.acceptLiquid(core, liquid)){
                move(core, factory, port, liquid, available);
                return;
            }
        }

        //no port can take it, so it waits in the core; if that is full it waits in the factory
        float flow = Math.min(available, core.block.liquidCapacity - total(core.liquids));
        if(flow > 0f){
            core.handleLiquid(factory, liquid, flow);
            factory.liquids.remove(liquid, flow);
        }
    }

    /** Transfers up to {@code amount} into the port, capped by its remaining capacity. */
    private static void move(Building core, Building factory, Building port, Liquid liquid, float amount){
        float flow = Math.min(amount, port.block.liquidCapacity - port.liquids.get(liquid));
        if(flow <= 0f) return;

        port.handleLiquid(core, liquid, flow);
        factory.liquids.remove(liquid, flow);
    }
}
