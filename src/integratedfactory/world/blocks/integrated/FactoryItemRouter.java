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
 * forward what the core hands them. There is no fixed per-tick amount: every
 * move is as large as the live source stock, target room, acceptance and filter
 * allow, and a blocked kind never stops the others.
 *
 * <ul>
 * <li>{@link #depositInputs(FactoryCore.FactoryCoreBuild)} moves every kind
 * held by an item input port of the rectangle (frame or interior) into the core
 * cache, but only up to the live input ceiling of {@code itemCapacity / 2 - 1}
 * (49 of 100). One deposit fills whatever room is left below 49, so an empty
 * core can take a full 20-item port at once and a core at 48 takes only one,
 * never reaching the 50 output gate. A kind at or above that ceiling stays in
 * the port and does not stop the other kinds or ports. Factory collection does
 * not use this ceiling.</li>
 * <li>{@link #feedFactories(FactoryCore.FactoryCoreBuild)} hands each kind in
 * the core cache to every interior factory that consumes it and still accepts
 * it. The available stock is split into equal shares between the targets; the
 * integer remainder goes to the first targets in fixed tile order, and a share
 * a target cannot take goes to the others that still have room. A factory that
 * is full or refuses is not a target, and one tick fills every room when the
 * core has enough.</li>
 * <li>{@link #collectOutputs(FactoryCore.FactoryCoreBuild)} reads the
 * {@code outputItems} (or the single {@code outputItem}) of every
 * {@link GenericCrafter} and the weighted {@code results} of every
 * {@link Separator} in the interior and moves what that factory holds into the
 * core cache, up to the core's remaining per-kind room. A multi-tile factory is
 * visited once per building; when the cache is full for that kind the item
 * stays in the factory.</li>
 * <li>{@link #routeOutputs(FactoryCore.FactoryCoreBuild)} moves each held kind
 * out of the core cache into the output ports while the live core stock of that
 * kind is at least half of the core's per-kind capacity ({@code itemCapacity /
 * 2}, 50). One delivery is as large as that port's remaining per-kind room.
 * A port whose filter names the item wins, an unfiltered port takes every item
 * next. The check is made afresh before each port: from exactly 50 an empty
 * port takes its 20 and leaves the core at 30, so no later port of the same
 * tick can take that kind. An item no port accepts, or one below the threshold,
 * stays in the core, which is what makes the filtered ports a whitelist instead
 * of a sink.</li>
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
    private FactoryItemRouter(){
    }

    /**
     * Moves every held kind from each same-team item input port into the core
     * cache, filling the live room below {@code itemCapacity / 2 - 1}. With the
     * core's 100-item capacity that ceiling is 49: input alone can never reach
     * the 50 output gate. Each kind is checked afresh before its move, so a
     * blocked kind does not stop the others and two ports cannot both fill the
     * last slot. The item stays in the port until the core is low enough again.
     */
    public static void depositInputs(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        int ceiling = core.block.itemCapacity / 2 - 1;
        for(int i = 0; i < core.itemInputs.size; i++){
            ItemInputPort.ItemInputPortBuild port = core.itemInputs.get(i);
            if(port.team != core.team) continue;

            for(Item item : content.items()){
                int stock = port.items.get(item);
                if(stock <= 0) continue;
                //the room below 49: one deposit fills it and a core at 48 accepts only one
                int room = ceiling - core.items.get(item);
                if(room <= 0) continue;

                int flow = Math.min(stock, room);
                port.removeStack(item, flow);
                core.items.add(item, flow);
            }
        }
    }

    /**
     * Hands each kind from the core cache to every interior factory that consumes
     * and accepts it, splitting a short stock evenly. When the cache holds enough,
     * one tick fills every factory's room; otherwise each target gets an equal
     * share, the integer remainder goes to the first targets in fixed tile order,
     * and a share a target cannot take is passed to the others.
     */
    public static void feedFactories(FactoryCore.FactoryCoreBuild core){
        if(core.boundsWidth <= 0 || core.boundsHeight <= 0) return;

        Seq<Building> factories = core.routingInterior;
        int count = factories.size;
        if(count == 0) return;
        int[] rooms = new int[count];

        for(Item item : content.items()){
            int stock = core.items.get(item);
            if(stock <= 0) continue;

            int active = 0;
            for(int i = 0; i < count; i++){
                Building factory = factories.get(i);
                rooms[i] = 0;
                if(factory.team != core.team || factory.items == null) continue;
                if(!factory.block.consumesItem(item) || !factory.acceptItem(core, item)) continue;
                int room = factory.block.itemCapacity - factory.items.get(item);
                if(room <= 0) continue;
                rooms[i] = room;
                active++;
            }

            int remaining = stock;
            while(remaining > 0 && active > 0){
                int share = remaining / active;
                int extra = remaining % active;
                int seen = 0;
                int movedThisPass = 0;

                for(int i = 0; i < count; i++){
                    if(rooms[i] <= 0) continue;
                    int want = share + (seen < extra ? 1 : 0);
                    seen++;
                    if(want <= 0) continue;

                    int flow = Math.min(want, rooms[i]);
                    Building factory = factories.get(i);
                    if(!factory.acceptItem(core, item)){
                        rooms[i] = 0;
                        active--;
                        continue;
                    }
                    for(int k = 0; k < flow; k++){
                        core.items.remove(item, 1);
                        factory.handleItem(core, item);
                    }
                    //visual only: the move above already happened, the effect cannot
                    //change it and is skipped while the effects setting is off
                    TransferFx.feedItem(core, factory, item.color);
                    rooms[i] -= flow;
                    remaining -= flow;
                    movedThisPass += flow;
                    if(rooms[i] <= 0) active--;
                }
                if(movedThisPass == 0) break;
            }
        }
    }

    /** Moves every produced item of every output kind per factory into the core cache, up to its remaining per-kind room. */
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
                    for(ItemStack output : crafter.outputItems){
                        collect(core, factory, output.item);
                    }
                }else if(crafter.outputItem != null){
                    collect(core, factory, crafter.outputItem.item);
                }
            }else if(factory.block instanceof Separator separator){
                //results is a weighted table of possible products, not an
                //inventory: only kinds the recipe actually placed in the factory
                //are collected, and each kind only once per building. Input items
                //such as a disassembler's scrap are not in this table and never move.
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
     * Moves each eligible kind out of the core cache into each output port, up to
     * that port's remaining per-kind room. A kind is eligible only while its live
     * core stock is at least half of its per-kind capacity. A filtered port only
     * receives the item its filter names; an unfiltered port receives every
     * eligible item. A port that is full or refuses is skipped, and an item below
     * the threshold stays in the core.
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

    /** Moves every produced item of this kind the core can hold from the factory into the cache. */
    private static void collect(FactoryCore.FactoryCoreBuild core, Building factory, Item item){
        int available = factory.items.get(item);
        if(available <= 0) return;

        //the core counts each item kind, not its total, so one kind cannot fill the cache
        int room = core.block.itemCapacity - core.items.get(item);
        int flow = Math.min(available, room);
        if(flow <= 0) return;

        core.items.add(item, flow);
        factory.removeStack(item, flow);
        //one direction of the visual layer only; the visual throttle decides how often it is drawn
        TransferFx.collectItem(core, factory, item.color);
    }

    /**
     * Moves the whole allowed batch from the core cache into the port: as large
     * as the core stock, the port's remaining per-kind room and acceptance allow,
     * and only while the core still holds at least half of that kind's capacity.
     * The stock is read again for every port, so a batch that leaves the core
     * below the threshold stops the remaining ports of this tick.
     */
    private static boolean push(FactoryCore.FactoryCoreBuild core, ItemOutputPort.ItemOutputPortBuild port, Item item){
        //Membership does not imply team ownership.
        if(port.team != core.team) return false;
        //only a kind at half of its own capacity may leave the core; the live
        //read before every port is what stops the later ports once the stock
        //has dropped below the threshold
        int stock = core.items.get(item);
        if(stock < core.block.itemCapacity / 2) return false;
        if(!port.acceptItem(core, item)) return false;

        //the port counts each item kind, so cap the move by this kind's own room
        int flow = Math.min(stock, port.block.itemCapacity - port.items.get(item));
        if(flow <= 0) return false;

        core.items.remove(item, flow);
        for(int k = 0; k < flow; k++){
            port.handleItem(core, item);
        }
        return true;
    }
}
