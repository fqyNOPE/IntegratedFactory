package integratedfactory.world.blocks.integrated;

import arc.Core;
import arc.graphics.g2d.Draw;
import arc.graphics.g2d.Fill;
import arc.scene.ui.layout.Table;
import arc.util.*;
import arc.util.io.*;
import mindustry.gen.Building;
import mindustry.graphics.Pal;
import mindustry.type.Item;
import mindustry.world.Block;
import mindustry.world.blocks.ItemSelection;

import static mindustry.Vars.*;

/**
 * A 1x1 port that buffers the items the core hands over and pushes them to
 * neighbouring blocks through an optional item filter.
 *
 * <p>The core owns the structure's cache and feeds this port from there (see
 * {@link FactoryItemRouter#routeOutputs}); the port never reads a factory
 * directly. A filter that does not name an item keeps that item in the core, so
 * the port can only forward what the filter allows.
 *
 * <p>The filter is a single-item whitelist, the same shape as the vanilla
 * {@link mindustry.world.blocks.distribution.Sorter Sorter}: {@code config(Item)}
 * sets it, a clear sets it back to {@code null}, and {@code null} lets every
 * item through. The value is saved with the building and travels over the
 * vanilla config channel, so no extra sync field is needed.
 *
 * <p>Every tick the port pushes every item of each kind it holds, one item per
 * {@code dump} call, only into a neighbour that accepts it, until the port is
 * empty or every neighbour is full or refuses. An item that no neighbour accepts
 * stays in the port; the port does not void it. The capacity counts each item
 * kind (20 of each), so one kind cannot fill the whole port.
 */
public class ItemOutputPort extends Block{

    public ItemOutputPort(String name){
        super(name);
        destructible = true;
        hasItems = true;
        itemCapacity = 20;
        //pushing the cached stock needs an update of its own
        update = true;
        configurable = true;
        saveConfig = true;
        clearOnDoubleTap = true;

        config(Item.class, (ItemOutputPortBuild build, Item item) -> build.filter = item);
        configClear((ItemOutputPortBuild build) -> build.filter = null);
    }

    public class ItemOutputPortBuild extends Building{
        /** The only item this port lets through; {@code null} means no filter. */
        public @Nullable Item filter;

        @Override
        public boolean acceptItem(Building source, Item item){
            return (filter == null || filter == item) && items.get(item) < itemCapacity;
        }

        @Override
        public void updateTile(){
            //One dump per held kind: each successful dump(item) pushes one item to
            //a neighbour that accepts it, so repeat it for this kind until the
            //port is empty or no neighbour accepts any more. Doing a whole kind
            //at a time lets the first kind not starve the others. Check the live
            //filter before each kind so a filter change also applies to items
            //already cached here.
            if(items.total() <= 0) return;

            for(Item item : content.items()){
                if(filter != null && filter != item) continue;
                while(items.get(item) > 0 && dump(item)){
                    //keep pushing this kind until it is empty or refused
                }
            }
        }

        @Override
        public Item config(){
            return filter;
        }

        @Override
        public void draw(){
            if(filter == null){
                //the vanilla sorter marks an unset filter with the cross overlay
                Draw.rect("cross-full", x, y);
            }else{
                //fill the whole tile behind the sprite, as vanilla Sorter does
                Draw.color(filter.color);
                Fill.square(x, y, tilesize / 2f - 0.00001f);
                Draw.color();
            }

            //the sprite's transparent centre reveals the fill; drawing it last
            //keeps its shaded frame on top instead of covering it with an inset box
            super.draw();
        }

        @Override
        public void buildConfiguration(Table table){
            table.add(Core.bundle.get("integrated-factory-filter-item")).color(Pal.accent).left().padBottom(4f).row();
            ItemSelection.buildTable(ItemOutputPort.this, table, content.items(), () -> filter, this::configure, selectionRows, selectionColumns);
        }

        @Override
        public void write(Writes write){
            super.write(write);
            write.s(filter == null ? -1 : filter.id);
        }

        @Override
        public void read(Reads read, byte revision){
            super.read(read, revision);
            filter = content.item(read.s());
        }
    }
}
