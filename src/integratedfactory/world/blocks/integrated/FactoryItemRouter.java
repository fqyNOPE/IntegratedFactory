package integratedfactory.world.blocks.integrated;

import arc.struct.*;
import mindustry.gen.Building;
import mindustry.type.*;
import mindustry.world.Tile;
import mindustry.world.blocks.production.GenericCrafter;
import mindustry.world.modules.ItemModule;

import static mindustry.Vars.*;

/**
 * Item routing for one formed integrated factory.
 *
 * <p>The core owns no conveyor-like buffer of its own: it moves items between
 * the ports and the factories of the structure it scanned. Three rules are
 * applied here and nowhere else:
 *
 * <ul>
 * <li>{@link #takeInputs(FactoryCore.FactoryCoreBuild)} pulls from every item
 * input port of the rectangle (frame or interior) and hands the item to an
 * interior factory whose {@code block.consumesItem(item)} is true. When no
 * factory consumes it the item stays in the port: an item that nobody wants is
 * never dropped.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputItems} (or the single {@code outputItem}) of every
 * {@link GenericCrafter} in the interior and takes what that factory actually
 * holds. A port whose filter matches the item wins, an unfiltered port wins
 * next, and the core cache is the fallback; when the cache is full the item
 * stays in the factory.</li>
 * <li>Nothing here pushes items out of the structure. An item output port does
 * that itself, in its own {@code updateTile()}.</li>
 * </ul>
 *
 * <p>Both directions depend on the scan, so a caller only routes while
 * {@link FactoryCore.FactoryCoreBuild#formed} is true, and nothing is cached
 * between ticks: a structure that just formed or lost a factory is routed by
 * the next tick.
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

    /** Moves at most one item per input port to a factory that consumes it. */
    public static void takeInputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = interior(core);
        if(factories.isEmpty()) return;

        for(int x = core.boundsX; x < core.boundsX + core.boundsWidth; x++){
            for(int y = core.boundsY; y < core.boundsY + core.boundsHeight; y++){
                Tile tile = world.tile(x, y);
                if(tile == null || !(tile.build instanceof ItemInputPort.ItemInputPortBuild port)) continue;

                Item item = firstItem(port.items);
                if(item == null) continue;

                Building target = acceptingFactory(core, factories, item);
                if(target == null) continue;

                port.removeStack(item, 1);
                target.handleItem(port, item);
            }
        }
    }

    /** Moves one produced item per factory into a port, or into the core cache. */
    public static void collectOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = interior(core);
        if(factories.isEmpty()) return;

        Seq<ItemOutputPort.ItemOutputPortBuild> ports = outputPorts(core);

        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(!(factory.block instanceof GenericCrafter crafter) || factory.items == null) continue;

            if(crafter.outputItems != null){
                for(ItemStack output : crafter.outputItems){
                    //at most one item per factory per tick; the next tick reaches the next stack
                    if(collect(core, ports, factory, output.item)) break;
                }
            }else if(crafter.outputItem != null){
                collect(core, ports, factory, crafter.outputItem.item);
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

    /** The first item held by the module, in content order; {@code null} when it is empty. */
    private static Item firstItem(ItemModule items){
        if(items == null) return null;
        for(Item item : content.items()){
            if(items.get(item) > 0) return item;
        }
        return null;
    }

    /** The first factory that consumes the item and still has room for it. */
    private static Building acceptingFactory(Building core, Seq<Building> factories, Item item){
        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(factory.block.consumesItem(item) && factory.acceptItem(core, item)) return factory;
        }
        return null;
    }

    /** Puts one item into a matching port, an unfiltered port or the core cache, in that order. */
    private static boolean collect(FactoryCore.FactoryCoreBuild core, Seq<ItemOutputPort.ItemOutputPortBuild> ports, Building factory, Item item){
        if(factory.items.get(item) <= 0) return false;

        for(int i = 0; i < ports.size; i++){
            ItemOutputPort.ItemOutputPortBuild port = ports.get(i);
            if(port.filter == item && port.acceptItem(core, item)){
                port.handleItem(core, item);
                factory.removeStack(item, 1);
                return true;
            }
        }

        for(int i = 0; i < ports.size; i++){
            ItemOutputPort.ItemOutputPortBuild port = ports.get(i);
            if(port.filter == null && port.acceptItem(core, item)){
                port.handleItem(core, item);
                factory.removeStack(item, 1);
                return true;
            }
        }

        //no port can take it, so it waits in the core; if that is full it waits in the factory.
        //The core counts each item kind, not its total, so one kind cannot fill the cache
        if(core.items.get(item) < core.block.itemCapacity){
            core.items.add(item, 1);
            factory.removeStack(item, 1);
            return true;
        }

        return false;
    }
}
