package integratedfactory.world.blocks.integrated;

import arc.struct.*;
import mindustry.gen.Building;
import mindustry.type.*;
import mindustry.world.blocks.production.GenericCrafter;

import static mindustry.Vars.*;

/**
 * Liquid routing for one formed integrated factory.
 *
 * <p>The core is the single cache of the structure: it moves liquid between the
 * ports and the factories of the structure it scanned, and the ports only ever
 * forward what the core hands them. There is no fixed per-tick amount: every
 * move is as large as the live source stock, target room, acceptance and filter
 * allow, and a blocked kind never stops the others.
 *
 * <ul>
 * <li>{@link #depositInputs(FactoryCore.FactoryCoreBuild)} moves every liquid
 * held by a liquid input port of the rectangle (frame or interior) into the core
 * cache, up to the core's remaining per-liquid room. A liquid the cache cannot
 * hold stays in the port and does not stop the other liquids of the same port.</li>
 * <li>{@link #feedFactories(FactoryCore.FactoryCoreBuild)} moves liquid from
 * the core cache to each interior factory whose
 * {@code block.consumesLiquid(liquid)} is true and that still has room. When
 * the cache holds less than the factories could take, what it holds is shared
 * evenly between them instead of all going to the first one in tile order; a
 * share a full or refusing factory cannot take is passed to the others. When the
 * cache has enough, one tick fills every room.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputLiquids} (or the single {@code outputLiquid}) of every
 * {@link GenericCrafter} in the interior and moves what that factory holds into
 * the core cache, up to its remaining per-liquid room. The cache holds 200 units
 * of each liquid, so one kind cannot fill it; when that kind is full the liquid
 * stays in the factory.</li>
 * <li>{@link #routeOutputs(FactoryCore.FactoryCoreBuild)} moves liquid from the
 * core cache into each output port whose filter names that liquid, up to that
 * port's remaining per-liquid room, and only while the live core stock of that
 * liquid is at least half of the core's per-liquid capacity ({@code
 * liquidCapacity * 0.5f}, 100). The check is made afresh before each port: from
 * exactly 100 an empty port takes its 50 and leaves the core at 50, so no later
 * port of the same tick can take that liquid. A liquid no port accepts, or one
 * below the threshold, stays in the core, which is what makes the filtered
 * ports a whitelist instead of a sink; an unconfigured liquid output port
 * accepts nothing at all.</li>
 * <li>Nothing here pushes liquid out of the structure. A liquid output port
 * does that itself, in its own {@code updateTile()}.</li>
 * </ul>
 *
 * <p>The core is the single cache of the structure, so the caller deposits the
 * ports into it and then feeds the factories from it in the same tick. Production
 * is collected before the ports drain the cache, so a freshly produced liquid
 * is always visible in the core first. Everything depends on the scan, so a
 * caller only routes while
 * {@link FactoryCore.FactoryCoreBuild#formed} is true. Only membership is
 * cached. Every move compares the live building's team with the core's team, so
 * an in-place team change is respected by the next move without a rescan or a
 * rebuild.
 */
public class FactoryLiquidRouter{
    private FactoryLiquidRouter(){
    }

    /**
     * Moves every held liquid from each same-team liquid input port into the core
     * cache, up to the core's remaining per-liquid room. The cache counts each
     * kind, so a full kind only blocks its own moves; the liquid stays in the
     * port until it has room.
     */
    public static void depositInputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        for(int i = 0; i < core.liquidInputs.size; i++){
            LiquidInputPort.LiquidInputPortBuild port = core.liquidInputs.get(i);
            if(port.team != core.team) continue;

            for(Liquid liquid : content.liquids()){
                float room = core.block.liquidCapacity - core.liquids.get(liquid);
                float flow = Math.min(port.liquids.get(liquid), room);
                if(flow <= 0f) continue;

                core.handleLiquid(port, liquid, flow);
                port.liquids.remove(liquid, flow);
            }
        }
    }

    /**
     * Moves liquid from the core cache to each interior factory that consumes it
     * and still has room. When the cache holds enough, one tick fills every
     * factory; otherwise the stored amount is split evenly between the targets
     * and whatever a target cannot take is passed to the others that still have
     * room, in the same fixed tile order.
     */
    public static void feedFactories(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        if(core.routingInterior.isEmpty()) return;
        Seq<Building> targets = core.liquidTargets;

        for(Liquid liquid : content.liquids()){
            float stored = core.liquids.get(liquid);
            if(stored <= 0f) continue;

            findTargets(core, liquid);
            if(targets.isEmpty()) continue;

            float remaining = stored;
            while(remaining > 0.0001f){
                int active = 0;
                for(int i = 0; i < targets.size; i++){
                    if(canTake(core, targets.get(i), liquid)) active++;
                }
                if(active == 0) break;

                float share = remaining / active;
                float moved = 0f;
                for(int i = 0; i < targets.size; i++){
                    Building target = targets.get(i);
                    if(!canTake(core, target, liquid)) continue;
                    float flow = move(core, target, liquid, share);
                    remaining -= flow;
                    moved += flow;
                }
                if(moved <= 0.00001f) break;
            }
            targets.clear();
        }
    }

    /** Moves every produced amount of every output liquid per factory into the core cache, up to its remaining room. */
    public static void collectOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = core.routingInterior;
        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(factory.team != core.team) continue;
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
     * Moves each eligible liquid out of the core cache into each output port, up
     * to that port's remaining per-liquid room. A liquid is eligible only while
     * its live core stock is at least half of its per-liquid capacity. Only a
     * port whose filter names the liquid accepts it; an unconfigured port accepts
     * nothing, so a liquid no port names, or one below the threshold, waits in the
     * core.
     */
    public static void routeOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<LiquidOutputPort.LiquidOutputPortBuild> ports = core.liquidOutputs;
        if(ports.isEmpty()) return;

        for(int i = 0; i < ports.size; i++){
            LiquidOutputPort.LiquidOutputPortBuild port = ports.get(i);
            if(port.filter != null) push(core, port, port.filter);
        }
    }

    /** The factories that consume the liquid and still have room for it, in tile order and once each. */
    private static void findTargets(FactoryCore.FactoryCoreBuild core, Liquid liquid){
        Seq<Building> factories = core.routingInterior;
        core.liquidTargets.clear();
        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(canTake(core, factory, liquid)){
                core.liquidTargets.add(factory);
            }
        }
    }

    /** Whether this target still consumes the liquid, belongs to the core's team and has room for it. */
    private static boolean canTake(FactoryCore.FactoryCoreBuild core, Building factory, Liquid liquid){
        if(factory.team != core.team || factory.liquids == null) return false;
        if(!factory.block.consumesLiquid(liquid) || !factory.acceptLiquid(core, liquid)) return false;
        return factory.block.liquidCapacity - factory.liquids.get(liquid) > 0f;
    }

    /** Moves up to {@code amount} of the liquid from the core into one factory, capped by its room. */
    private static float move(FactoryCore.FactoryCoreBuild core, Building factory, Liquid liquid, float amount){
        if(factory.team != core.team || !factory.acceptLiquid(core, liquid)) return 0f;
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

    /** Moves every produced liquid the core can hold into the cache; the ports drain it from there. */
    private static void collect(FactoryCore.FactoryCoreBuild core, Building factory, Liquid liquid){
        float available = factory.liquids.get(liquid);
        if(available <= 0f) return;

        //the core's capacity counts each liquid kind, so one kind cannot fill it
        float flow = Math.min(available, core.block.liquidCapacity - core.liquids.get(liquid));
        if(flow <= 0f) return;

        core.handleLiquid(factory, liquid, flow);
        factory.liquids.remove(liquid, flow);
        //one direction of the visual layer only; the visual throttle decides how often it is drawn
        TransferFx.collectLiquid(core, factory, liquid.color);
    }

    /**
     * Moves the whole allowed batch from the core cache into the port, up to the
     * port's remaining per-liquid room, if its filter accepts it and the core
     * still holds at least half of that liquid's per-liquid capacity. The stock
     * is read again for every port, so a batch that leaves the core below the
     * threshold stops the remaining ports of this tick.
     */
    private static boolean push(FactoryCore.FactoryCoreBuild core, LiquidOutputPort.LiquidOutputPortBuild port, Liquid liquid){
        //Membership does not imply team ownership.
        if(port.team != core.team) return false;
        //only a liquid at half of its own capacity may leave the core; the live
        //read before every port is what stops the later ports once the stock
        //has dropped below the threshold
        float stock = core.liquids.get(liquid);
        if(stock < core.block.liquidCapacity * 0.5f) return false;
        if(!port.acceptLiquid(core, liquid)) return false;

        //the port's capacity counts each liquid kind, so cap the move by this
        //liquid's own room, not by the total of every liquid in the port
        float room = port.block.liquidCapacity - port.liquids.get(liquid);
        float flow = Math.min(stock, room);
        if(flow <= 0f) return false;

        port.handleLiquid(core, liquid, flow);
        core.liquids.remove(liquid, flow);
        return true;
    }
}
