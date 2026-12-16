package integratedfactory.world.blocks.integrated;

import arc.struct.*;
import mindustry.gen.Building;
import mindustry.type.*;
import mindustry.world.Tile;
import mindustry.world.blocks.production.GenericCrafter;

import static mindustry.Vars.*;

/**
 * Liquid routing for one formed integrated factory.
 *
 * <p>The core is the single cache of the structure: it moves liquid between the
 * ports and the factories of the structure it scanned, and the ports only ever
 * forward what the core hands them. These rules are applied here and nowhere
 * else:
 *
 * <ul>
 * <li>{@link #depositInputs(FactoryCore.FactoryCoreBuild)} moves up to five units
 * of every liquid held by a liquid input port of the rectangle (frame or
 * interior) into the core cache. A liquid the cache cannot hold stays in the
 * port and does not stop the other liquids of the same port: a liquid that
 * nobody wants is never dropped.</li>
 * <li>{@link #feedFactories(FactoryCore.FactoryCoreBuild)} moves up to five
 * units of every liquid in the core cache to each interior factory whose
 * {@code block.consumesLiquid(liquid)} is true. When the cache holds less than
 * the factories could take, what it holds is shared between them instead of all
 * going to the first one in tile order.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputLiquids} (or the single {@code outputLiquid}) of every
 * {@link GenericCrafter} in the interior and moves what that factory holds into
 * the core cache. The cache holds 500 units of each liquid, so one kind cannot
 * fill it; when that kind is full the liquid stays in the factory.</li>
 * <li>{@link #routeOutputs(FactoryCore.FactoryCoreBuild)} moves up to five units
 * of every held liquid per output port per tick out of the core cache, but only
 * into a port whose filter names that liquid. A liquid no port accepts stays in
 * the core, which is what makes the filtered ports a whitelist instead of a
 * sink; an unconfigured liquid output port accepts nothing at all.</li>
 * <li>Nothing here pushes liquid out of the structure. A liquid output port
 * does that itself, in its own {@code updateTile()}.</li>
 * </ul>
 *
 * <p>The spec asks for 300 liquid per second per liquid and port, which at 60
 * ticks per second is five units per tick; all three directions therefore run
 * every tick instead of on a timer. The core is the single cache, so the caller
 * deposits the ports into it and then feeds the factories from it in the same
 * tick. Production is collected before the ports drain the cache, so a freshly
 * produced liquid is always visible in the core first. Everything depends on the
 * scan, so a caller only routes while
 * {@link FactoryCore.FactoryCoreBuild#formed} is true, and nothing is cached
 * between ticks: a structure that just formed or lost a factory is routed by
 * the next tick. Every move also compares the live building's team with the
 * core's team, so an in-place team change is respected by the next move
 * without a rescan or a rebuild.
 */
public class FactoryLiquidRouter{
    /** Five units per tick equals the spec's 300 liquid per second. */
    public static final float liquidPerTick = 5f;

    private FactoryLiquidRouter(){
    }

    /**
     * Moves up to {@code liquidPerTick} units of every held liquid per input
     * port into the core cache. The cache counts each kind, so a full kind only
     * blocks its own moves; the liquid stays in the port until it has room.
     */
    public static void depositInputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        for(int x = core.boundsX; x < core.boundsX + core.boundsWidth; x++){
            for(int y = core.boundsY; y < core.boundsY + core.boundsHeight; y++){
                Tile tile = world.tile(x, y);
                if(tile == null || !(tile.build instanceof LiquidInputPort.LiquidInputPortBuild port)) continue;
                //the port belongs to the core's logistics only while it holds the core's team
                if(port.team != core.team) continue;

                //every liquid of the port gets its own five-unit move: a liquid
                //the cache cannot hold must not starve the liquids behind it
                for(Liquid liquid : content.liquids()){
                    float flow = Math.min(liquidPerTick, port.liquids.get(liquid));
                    flow = Math.min(flow, core.block.liquidCapacity - core.liquids.get(liquid));
                    if(flow <= 0f) continue;

                    core.handleLiquid(port, liquid, flow);
                    port.liquids.remove(liquid, flow);
                }
            }
        }
    }

    /**
     * Moves up to {@code liquidPerTick} units of every held liquid from the core
     * cache to each interior factory that consumes it and still has room. When
     * the cache holds less than all factories could take, the liquid is split
     * evenly between them first and what a full factory could not take goes to
     * the ones that still have room.
     */
    public static void feedFactories(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = FactoryItemRouter.interior(core);
        if(factories.isEmpty()) return;

        for(Liquid liquid : content.liquids()){
            float stored = core.liquids.get(liquid);
            if(stored <= 0f) continue;

            Seq<Building> targets = acceptingFactories(core, factories, liquid);
            if(targets.isEmpty()) continue;

            //an even share first: a factory that is producing frees a little
            //room every tick, so giving the whole budget to the first factory in
            //tile order would permanently starve the ones behind it. The budget
            //is capped per factory; when the cache holds less, only the share
            //between the factories changes
            float available = Math.min(stored, liquidPerTick * targets.size);
            float remaining = available;
            float share = available / targets.size;
            //what each factory took in the first round, so the second round can
            //only top it up to one factory's per-tick budget
            float[] taken = new float[targets.size];
            for(int i = 0; i < targets.size && remaining > 0f; i++){
                float flow = move(core, targets.get(i), liquid, share);
                taken[i] += flow;
                remaining -= flow;
            }

            //a share a full factory could not take goes to the ones that still
            //have room, in the same fixed order, until it is gone; a factory may
            //still receive at most {@code liquidPerTick} in this tick overall
            for(int i = 0; i < targets.size && remaining > 0f; i++){
                float topUp = Math.min(remaining, liquidPerTick - taken[i]);
                if(topUp <= 0f) continue;
                remaining -= move(core, targets.get(i), liquid, topUp);
            }
        }
    }

    /** Moves up to one tick's worth per output liquid per factory into the core cache. */
    public static void collectOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = FactoryItemRouter.interior(core);
        if(factories.isEmpty()) return;

        //the interior scan lists a multi-tile factory once per tile. Letting each
        //tile entry collect would move nine ticks' worth out of a 3x3 factory in
        //one tick, so each factory collects once per tick like FactoryItemRouter
        //does for items.
        ObjectSet<Building> seen = new ObjectSet<>();

        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(factory.team != core.team) continue;
            if(!seen.add(factory)) continue;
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
     * the core cache. Only a port whose filter names the liquid accepts it; an
     * unconfigured port accepts nothing, so a liquid no port names waits in the
     * core.
     */
    public static void routeOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<LiquidOutputPort.LiquidOutputPortBuild> ports = outputPorts(core);
        if(ports.isEmpty()) return;

        for(int i = 0; i < ports.size; i++){
            LiquidOutputPort.LiquidOutputPortBuild port = ports.get(i);
            if(port.filter != null) push(core, port, port.filter);
        }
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
            if(factory.team != core.team) continue;
            if(factory.liquids == null) continue;
            if(!factory.block.consumesLiquid(liquid) || !factory.acceptLiquid(core, liquid)) continue;
            if(factory.block.liquidCapacity - factory.liquids.get(liquid) <= 0f) continue;
            //the interior scan lists a multi-tile factory once per tile; a 3x3
            //factory must count once in the share, not nine times
            if(seen.add(factory)) out.add(factory);
        }
        return out;
    }

    /** Moves up to {@code amount} of the liquid from the core into one factory, capped by its room. */
    private static float move(FactoryCore.FactoryCoreBuild core, Building factory, Liquid liquid, float amount){
        //the default acceptLiquid() ignores capacity, so cap the move here
        float room = factory.block.liquidCapacity - factory.liquids.get(liquid);
        float flow = Math.min(amount, room);
        if(flow <= 0f) return 0f;

        core.liquids.remove(liquid, flow);
        factory.handleLiquid(core, liquid, flow);
        //visual only: the flow above is what the factory received, the effect
        //cannot change it and is skipped while the effects setting is off
        TransferFx.feedLiquid(core, factory, liquid.color);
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
        //one direction of the visual layer only; the collected amount stays exactly one tick's worth
        TransferFx.collectLiquid(core, factory, liquid.color);
    }

    /** Moves up to one tick's worth from the core cache into the port, if its filter accepts it. */
    private static boolean push(FactoryCore.FactoryCoreBuild core, LiquidOutputPort.LiquidOutputPortBuild port, Liquid liquid){
        //read the live team on every move; no port relationship is cached across ticks
        if(port.team != core.team) return false;
        if(core.liquids.get(liquid) <= 0f) return false;
        if(!port.acceptLiquid(core, liquid)) return false;

        float flow = Math.min(liquidPerTick, core.liquids.get(liquid));
        //the port's capacity counts each liquid kind, so cap the move by this
        //liquid's own room, not by the total of every liquid in the port
        flow = Math.min(flow, port.block.liquidCapacity - port.liquids.get(liquid));
        if(flow <= 0f) return false;

        port.handleLiquid(core, liquid, flow);
        core.liquids.remove(liquid, flow);
        return true;
    }
}
