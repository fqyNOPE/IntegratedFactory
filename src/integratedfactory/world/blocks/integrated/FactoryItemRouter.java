package integratedfactory.world.blocks.integrated;

import arc.struct.*;
import mindustry.gen.Building;
import mindustry.type.*;
import mindustry.world.Tile;
import mindustry.world.blocks.production.GenericCrafter;

import static mindustry.Vars.*;

/**
 * Item routing for one formed integrated factory.
 *
 * <p>The core is the single cache of the structure: it moves items between the
 * ports and the factories of the structure it scanned, and the ports only ever
 * forward what the core hands them. Four rules are applied here and nowhere
 * else:
 *
 * <ul>
 * <li>{@link #takeInputs(FactoryCore.FactoryCoreBuild)} pulls every item held by
 * an item input port of the rectangle (frame or interior) and hands each one to
 * an interior factory whose {@code block.consumesItem(item)} is true. An item no
 * factory wants stays in the port and does not stop the other items of the same
 * port: an item that nobody wants is never dropped.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputItems} (or the single {@code outputItem}) of every
 * {@link GenericCrafter} in the interior and moves what that factory holds into
 * the core cache, one item per output kind per tick. When that kind is full the
 * item stays in the factory.</li>
 * <li>{@link #routeOutputs(FactoryCore.FactoryCoreBuild)} moves one item of every
 * held kind per output port per tick out of the core cache: a port whose filter
 * names the item wins, an unfiltered port takes every item next. An item no port
 * accepts stays in the core, which is what makes the filtered ports a whitelist
 * instead of a sink.</li>
 * <li>Nothing here pushes items out of the structure. An item output port does
 * that itself, in its own {@code updateTile()}.</li>
 * </ul>
 *
 * <p>The caller drains the core into the ports before it collects new
 * production, so a freshly produced item is always visible in the core first
 * and only leaves it on the next tick. Both directions depend on the scan, so a
 * caller only routes while {@link FactoryCore.FactoryCoreBuild#formed} is true,
 * and nothing is cached between ticks: a structure that just formed or lost a
 * factory is routed by the next tick.
 */
public class FactoryItemRouter{
    /**
     * Ticks between two moves through one port. The spec asks for 60 items per
     * second per port, so at 60 ticks per second one item moves every tick; the
     * ports use the same interval for pushing items out.
     */
    public static final float ticksPerItem = 1f;

    private FactoryItemRouter(){
    }

    /** Moves at most one item of every held kind per input port to a factory that consumes it. */
    public static void takeInputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = interior(core);
        if(factories.isEmpty()) return;

        for(int x = core.boundsX; x < core.boundsX + core.boundsWidth; x++){
            for(int y = core.boundsY; y < core.boundsY + core.boundsHeight; y++){
                Tile tile = world.tile(x, y);
                if(tile == null || !(tile.build instanceof ItemInputPort.ItemInputPortBuild port)) continue;

                //every item of the port gets its own move: an item without a
                //target must not starve the items behind it
                for(Item item : content.items()){
                    if(port.items.get(item) <= 0) continue;

                    Building target = acceptingFactory(core, factories, item);
                    if(target == null) continue;

                    port.removeStack(item, 1);
                    target.handleItem(port, item);
                }
            }
        }
    }

    /** Moves one produced item of every output kind per factory into the core cache; the ports drain it from there. */
    public static void collectOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = interior(core);
        if(factories.isEmpty()) return;

        //the interior scan lists a multi-tile factory once per tile. Letting each
        //tile entry collect would spend the core's last free slots of a kind on the
        //first factory in tile order: a 2x2 factory would move two items in one
        //tick while the factory behind it moved none. Each factory therefore
        //collects once per tick, so the same remaining room reaches every factory
        //that still holds the item.
        ObjectSet<Building> seen = new ObjectSet<>();

        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(!seen.add(factory)) continue;
            if(!(factory.block instanceof GenericCrafter crafter) || factory.items == null) continue;

            if(crafter.outputItems != null){
                //one item per output kind per tick: a successful kind must not
                //starve the kinds behind it
                for(ItemStack output : crafter.outputItems){
                    collect(core, factory, output.item);
                }
            }else if(crafter.outputItem != null){
                collect(core, factory, crafter.outputItem.item);
            }
        }
    }

    /**
     * Moves one item of every held kind per output port per tick out of the core
     * cache. A filtered port only receives the item its filter names; an
     * unfiltered port receives every item the core holds, each at its own rate.
     * An item no port accepts waits in the core.
     */
    public static void routeOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<ItemOutputPort.ItemOutputPortBuild> ports = outputPorts(core);
        if(ports.isEmpty()) return;

        //the filtered ports first: a matching filter must win over an unfiltered
        //port even when that unfiltered port comes first in tile order
        for(int i = 0; i < ports.size; i++){
            ItemOutputPort.ItemOutputPortBuild port = ports.get(i);
            if(port.filter != null) push(core, port, port.filter);
        }

        for(int i = 0; i < ports.size; i++){
            ItemOutputPort.ItemOutputPortBuild port = ports.get(i);
            if(port.filter != null) continue;

            //one push per item, not one push per port: the first item to
            //succeed must not starve the others
            for(Item item : content.items()){
                push(core, port, item);
            }
        }
    }

    /** The interior buildings of the structure, in tile order; the core itself is left out. */
    public static Seq<Building> interior(FactoryCore.FactoryCoreBuild core){
        Seq<Building> out = new Seq<>();
        int minX = core.boundsX + FactoryStructure.thickness;
        int minY = core.boundsY + FactoryStructure.thickness;
        int maxX = core.boundsX + core.boundsWidth - FactoryStructure.thickness - 1;
        int maxY = core.boundsY + core.boundsHeight - FactoryStructure.thickness - 1;

        for(int x = minX; x <= maxX; x++){
            for(int y = minY; y <= maxY; y++){
                Tile tile = world.tile(x, y);
                if(tile == null || tile.build == null || tile.build == core) continue;
                out.add(tile.build);
            }
        }
        return out;
    }

    /** The item output ports of the whole rectangle, frame and interior alike, in tile order. */
    private static Seq<ItemOutputPort.ItemOutputPortBuild> outputPorts(FactoryCore.FactoryCoreBuild core){
        Seq<ItemOutputPort.ItemOutputPortBuild> out = new Seq<>();

        for(int x = core.boundsX; x < core.boundsX + core.boundsWidth; x++){
            for(int y = core.boundsY; y < core.boundsY + core.boundsHeight; y++){
                Tile tile = world.tile(x, y);
                if(tile != null && tile.build instanceof ItemOutputPort.ItemOutputPortBuild port){
                    out.add(port);
                }
            }
        }
        return out;
    }

    /** The first factory that consumes the item and still has room for it. */
    private static Building acceptingFactory(Building core, Seq<Building> factories, Item item){
        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(factory.block.consumesItem(item) && factory.acceptItem(core, item)) return factory;
        }
        return null;
    }

    /** Puts one item from the factory into the core cache; {@code false} when the cache is full. */
    private static boolean collect(FactoryCore.FactoryCoreBuild core, Building factory, Item item){
        if(factory.items.get(item) <= 0) return false;

        //the core counts each item kind, not its total, so one kind cannot fill the cache
        if(core.items.get(item) >= core.block.itemCapacity) return false;

        core.items.add(item, 1);
        factory.removeStack(item, 1);
        return true;
    }

    /** Moves one item from the core cache into the port, if that port's filter accepts it. */
    private static boolean push(FactoryCore.FactoryCoreBuild core, ItemOutputPort.ItemOutputPortBuild port, Item item){
        if(core.items.get(item) <= 0) return false;
        if(!port.acceptItem(core, item)) return false;

        core.items.remove(item, 1);
        port.handleItem(core, item);
        return true;
    }
}
