package integratedfactory.world.blocks.integrated;

import arc.struct.*;
import mindustry.gen.Building;
import mindustry.type.*;
import mindustry.world.Tile;
import mindustry.world.blocks.production.GenericCrafter;
import mindustry.world.blocks.production.Separator;

import static mindustry.Vars.*;

/**
 * Item routing for one formed integrated factory.
 *
 * <p>The core is the single cache of the structure: it moves items between the
 * ports and the factories of the structure it scanned, and the ports only ever
 * forward what the core hands them. These rules are applied here and nowhere
 * else:
 *
 * <ul>
 * <li>{@link #depositInputs(FactoryCore.FactoryCoreBuild)} moves one item of
 * every kind held by an item input port of the rectangle (frame or interior)
 * into the core cache, but only while the live core stock of that kind is below
 * {@code itemCapacity / 2 - 1} (below 49 of 100). One move therefore reaches at
 * most 49, strictly below the output threshold of 50. A kind at or above that
 * input ceiling stays in the port and does not stop the other kinds or ports,
 * and the stock is read again before every move: an item that nobody wants is
 * never dropped. Factory collection does not use this ceiling.</li>
 * <li>{@link #feedFactories(FactoryCore.FactoryCoreBuild)} moves one item of
 * every kind in the core cache to each interior factory that consumes it and
 * still accepts it. An item no factory wants waits in the core.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputItems} (or the single {@code outputItem}) of every
 * {@link GenericCrafter} and the weighted {@code results} of every
 * {@link Separator} in the interior and moves what that factory holds into the
 * core cache, one item per output kind per tick. When that kind is full the
 * item stays in the factory.</li>
 * <li>{@link #routeOutputs(FactoryCore.FactoryCoreBuild)} moves one item of
 * every held kind per output port per tick out of the core cache, but only
 * while the live core stock of that kind is at least half of the core's
 * per-kind capacity ({@code itemCapacity / 2}, 50). A port whose filter names
 * the item wins, an unfiltered port takes every item next. The check is made
 * afresh before each move: one move from exactly 50 leaves 49, so no later
 * port of the same tick can take that kind. An item no port accepts, or one
 * below the threshold, stays in the core, which is what makes the filtered
 * ports a whitelist instead of a sink.</li>
 * <li>Nothing here pushes items out of the structure. An item output port does
 * that itself, in its own {@code updateTile()}.</li>
 * </ul>
 *
 * <p>The core is the single cache of the structure, so the caller deposits the
 * ports into it and then feeds the factories from it in the same tick. Production
 * is collected before the ports drain the cache, so a freshly produced item is
 * always visible in the core first and only leaves it on the next tick. Every
 * direction depends on the scan, so a caller only routes while
 * {@link FactoryCore.FactoryCoreBuild#formed} is true. Only membership is
 * cached. Every move compares the live building's team with the core's
 * team, so an in-place team change is respected by the next move without a
 * rescan or a rebuild.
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

    /**
     * Moves at most one item of every held kind per input port into the core
     * cache, and only while the live core stock of that kind is less than
     * {@code itemCapacity / 2 - 1}. With the core's 100-item capacity that means
     * below 49: a move can raise the core to 49 at most, one below the unchanged
     * 50 output threshold, so input alone never reaches the output gate. Each
     * kind is checked afresh before its move, so a blocked kind does not stop
     * the others and two ports cannot both fill the last slot. The item stays
     * in the port until the core is low enough again.
     */
    public static void depositInputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        for(int i = 0; i < core.itemInputs.size; i++){
            ItemInputPort.ItemInputPortBuild port = core.itemInputs.get(i);
            if(port.team != core.team) continue;

            for(Item item : content.items()){
                if(port.items.get(item) <= 0) continue;
                //one move from 48 reaches 49, still strictly below the 50 output gate
                if(core.items.get(item) >= core.block.itemCapacity / 2 - 1) continue;

                port.removeStack(item, 1);
                core.items.add(item, 1);
            }
        }
    }

    /**
     * Moves at most one item of every kind from the core cache to each interior
     * factory that consumes it and still accepts it, once per building.
     */
    public static void feedFactories(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = core.routingInterior;
        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(factory.team != core.team || factory.items == null) continue;

            //one move per kind per factory: a kind the factory took must not
            //starve the kinds behind it
            for(Item item : content.items()){
                if(core.items.get(item) <= 0) continue;
                if(!factory.block.consumesItem(item) || !factory.acceptItem(core, item)) continue;

                core.items.remove(item, 1);
                factory.handleItem(core, item);
                //visual only: the move above already happened, the effect cannot
                //change it and is skipped while the effects setting is off
                TransferFx.feedItem(core, factory, item.color);
            }
        }
    }

    /** Moves one produced item of every output kind per factory into the core cache; the ports drain it from there. */
    public static void collectOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = core.routingInterior;
        ObjectSet<Item> seen = new ObjectSet<>();
        for(int i = 0; i < factories.size; i++){
            Building factory = factories.get(i);
            if(factory.team != core.team) continue;
            if(factory.items == null) continue;

            if(factory.block instanceof GenericCrafter crafter){
                if(crafter.outputItems != null){
                    //one item per output kind per tick: a successful kind must not
                    //starve the kinds behind it
                    for(ItemStack output : crafter.outputItems){
                        collect(core, factory, output.item);
                    }
                }else if(crafter.outputItem != null){
                    collect(core, factory, crafter.outputItem.item);
                }
            }else if(factory.block instanceof Separator separator){
                //results is a weighted table of possible products, not an
                //inventory: only kinds the recipe actually placed in the factory
                //are collected, and only once per kind per tick. Input items such
                //as a disassembler's scrap are not in this table and never move.
                seen.clear();
                if(separator.results != null){
                    for(ItemStack result : separator.results){
                        if(seen.add(result.item)){
                            collect(core, factory, result.item);
                        }
                    }
                }
            }
        }
    }

    /**
     * Moves one item of every eligible kind per output port per tick out of the
     * core cache. A kind is eligible only while its live core stock is at least
     * half of its per-kind capacity. A filtered port only receives the item its
     * filter names; an unfiltered port receives every eligible item, each at its
     * own rate. An item no port accepts, or one below the threshold, waits in
     * the core.
     */
    public static void routeOutputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<ItemOutputPort.ItemOutputPortBuild> ports = core.itemOutputs;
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

    /** Live tile snapshot for the panel, which can open before the next routing scan. */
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

    /** Puts one item from the factory into the core cache; {@code false} when the cache is full. */
    private static boolean collect(FactoryCore.FactoryCoreBuild core, Building factory, Item item){
        if(factory.items.get(item) <= 0) return false;

        //the core counts each item kind, not its total, so one kind cannot fill the cache
        if(core.items.get(item) >= core.block.itemCapacity) return false;

        core.items.add(item, 1);
        factory.removeStack(item, 1);
        //one direction of the visual layer only; the collected amount stays exactly one
        TransferFx.collectItem(core, factory, item.color);
        return true;
    }

    /**
     * Moves one item from the core cache into the port, if that port's filter
     * accepts it and the core still holds at least half of the item's per-kind
     * capacity. The stock is read again for every move, so a move that leaves
     * the core below the threshold stops the remaining ports of this tick.
     */
    private static boolean push(FactoryCore.FactoryCoreBuild core, ItemOutputPort.ItemOutputPortBuild port, Item item){
        //Membership does not imply team ownership.
        if(port.team != core.team) return false;
        //only a kind at half of its own capacity may leave the core; the live
        //read before every move is what stops the later ports once the stock
        //has dropped below the threshold
        if(core.items.get(item) < core.block.itemCapacity / 2) return false;
        if(core.items.get(item) <= 0) return false;
        if(!port.acceptItem(core, item)) return false;

        core.items.remove(item, 1);
        port.handleItem(core, item);
        return true;
    }
}
