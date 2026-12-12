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
 * <li>{@link #takeInputs(FactoryCore.FactoryCoreBuild)} pulls every liquid held
 * by a liquid input port of the rectangle (frame or interior) and hands each one
 * to the interior factories whose {@code block.consumesLiquid(liquid)} is true,
 * sharing the port's five units per tick between every factory that still has
 * room. A liquid no factory wants stays in the port and does not stop the other
 * liquids of the same port: a liquid that nobody wants is never dropped.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputLiquids} (or the single {@code outputLiquid}) of every
 * {@link GenericCrafter} in the interior and moves what that factory holds into
 * the core cache. The cache holds 500 units of each liquid, so one kind cannot
 * fill it; when that kind is full the liquid stays in the factory.</li>
 * <li>{@link #routeOutputs(FactoryCore.FactoryCoreBuild)} moves up to five units
 * of every held liquid per output port per tick out of the core cache: a port
 * whose filter names the liquid wins, an unfiltered port takes every liquid
 * next. A liquid no port accepts stays in the core, which is what makes the
 * filtered ports a whitelist instead of a sink.</li>
 * <li>Nothing here pushes liquid out of the structure. A liquid output port
 * does that itself, in its own {@code updateTile()}.</li>
 * </ul>
 *
 * <p>The spec asks for 300 liquid per second per liquid and port, which at 60
 * ticks per second is five units per tick; all three directions therefore run
 * every tick instead of on a timer. The caller drains the core into the ports before it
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

    /** Moves up to {@code liquidPerTick} units of every held liquid per input port, shared by the factories that want it. */
    public static void takeInputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = FactoryItemRouter.interior(core);
        if(factories.isEmpty()) return;

        for(int x = core.boundsX; x < core.boundsX + core.boundsWidth; x++){
            for(int y = core.boundsY; y < core.boundsY + core.boundsHeight; y++){
                Tile tile = world.tile(x, y);
                if(tile == null || !(tile.build instanceof LiquidInputPort.LiquidInputPortBuild port)) continue;

                //every liquid of the port gets its own five-unit move: a liquid
                //without a target must not starve the liquids behind it
                for(Liquid liquid : content.liquids()){
                    float available = Math.min(liquidPerTick, port.liquids.get(liquid));
                    if(available <= 0f) continue;

                    Seq<Building> targets = acceptingFactories(core, factories, liquid);
                    if(targets.isEmpty()) continue;

                    //an even share first: a factory that is producing frees a
                    //little room every tick, so giving the whole move to the
                    //first factory in tile order would permanently starve the
                    //ones behind it. The port's rate is fixed; only the split
                    //between the factories changes
                    float remaining = available;
                    float share = available / targets.size;
                    for(int i = 0; i < targets.size && remaining > 0f; i++){
                        remaining -= move(core, port, targets.get(i), liquid, share);
                    }

                    //a share a full factory could not take goes to the ones that
                    //still have room, in the same fixed order, until it is gone
                    for(int i = 0; i < targets.size && remaining > 0f; i++){
                        remaining -= move(core, port, targets.get(i), liquid, remaining);
                    }
                }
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
     * Moves up to one tick's worth of every held liquid per output port out of
     * the core cache. A filtered port only receives the liquid its filter names;
     * an unfiltered port receives every liquid the core holds, each at its own
     * rate. A liquid no port accepts waits in the core.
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

            //one push per liquid, not one push per port: the first liquid to
            //succeed must not starve the others
            for(Liquid liquid : content.liquids()){
                push(core, port, liquid);
            }
        }
    }

    /**
     * The total amount of liquid held by the module; every liquid counts towards
     * the capacity. The ports use this for their 500-unit total, while the core
     * limits each liquid kind separately.
     */
    public static float total(LiquidModule liquids){
        if(liquids == null) return 0f;

        float sum = 0f;
        for(Liquid liquid : content.liquids()){
            sum += liquids.get(liquid);
        }
        return sum;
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

    /** The factories that consume the liquid and still have room for it, in tile order and once each. */
    private static Seq<Building> acceptingFactories(Building core, Seq<Building> factories, Liquid liquid){
        Seq<Building> out = new Seq<>();
        ObjectSet<Building> seen = new ObjectSet<>();

        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(factory.liquids == null) continue;
            if(!factory.block.consumesLiquid(liquid) || !factory.acceptLiquid(core, liquid)) continue;
            if(factory.block.liquidCapacity - factory.liquids.get(liquid) <= 0f) continue;
            //the interior scan lists a multi-tile factory once per tile; a 3x3
            //factory must count once in the share, not nine times
            if(seen.add(factory)) out.add(factory);
        }
        return out;
    }

    /** Moves up to {@code amount} of the liquid into one factory, capped by its room; returns the amount moved. */
    private static float move(FactoryCore.FactoryCoreBuild core, Building port, Building factory, Liquid liquid, float amount){
        //the default acceptLiquid() ignores capacity, so cap the move here
        float room = factory.block.liquidCapacity - factory.liquids.get(liquid);
        float flow = Math.min(amount, room);
        if(flow <= 0f) return 0f;

        port.liquids.remove(liquid, flow);
        factory.handleLiquid(core, liquid, flow);
        return flow;
    }

    /** Puts up to one tick's worth into the core cache; the ports drain it from there. */
    private static void collect(FactoryCore.FactoryCoreBuild core, Building factory, Liquid liquid){
        float available = Math.min(liquidPerTick, factory.liquids.get(liquid));
        if(available <= 0f) return;

        //the core's capacity counts each liquid kind, so one kind cannot fill it
        float flow = Math.min(available, core.block.liquidCapacity - core.liquids.get(liquid));
        if(flow <= 0f) return;

        core.handleLiquid(factory, liquid, flow);
        factory.liquids.remove(liquid, flow);
    }

    /** Moves up to one tick's worth from the core cache into the port, if its filter accepts it. */
    private static boolean push(FactoryCore.FactoryCoreBuild core, LiquidOutputPort.LiquidOutputPortBuild port, Liquid liquid){
        if(core.liquids.get(liquid) <= 0f) return false;
        if(!port.acceptLiquid(core, liquid)) return false;

        float flow = Math.min(liquidPerTick, core.liquids.get(liquid));
        //the port's 500-unit capacity counts every liquid together, so cap the
        //move by the port's remaining total, not by this liquid's own slot
        flow = Math.min(flow, port.block.liquidCapacity - total(port.liquids));
        if(flow <= 0f) return false;

        port.handleLiquid(core, liquid, flow);
        core.liquids.remove(liquid, flow);
        return true;
    }
}
