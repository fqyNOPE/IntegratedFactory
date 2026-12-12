package integratedfactory.world.blocks.integrated;

import arc.Core;
import arc.graphics.g2d.Draw;
import arc.graphics.g2d.Fill;
import arc.scene.ui.layout.Table;
import arc.util.*;
import arc.util.io.*;
import mindustry.gen.Building;
import mindustry.graphics.Pal;
import mindustry.type.Liquid;
import mindustry.world.Block;
import mindustry.world.blocks.ItemSelection;

import static mindustry.Vars.*;

/**
 * A 1x1 port that buffers the liquids the core hands over and pushes them to
 * neighbouring blocks through an optional liquid filter.
 *
 * <p>The core owns the structure's cache and feeds this port from there (see
 * {@link FactoryLiquidRouter#routeOutputs}); the port never reads a factory
 * directly. A filter that does not name a liquid keeps that liquid in the core,
 * so the port can only forward what the filter allows.
 *
 * <p>The filter is a single-liquid whitelist, the same shape as the vanilla
 * {@link mindustry.world.blocks.sandbox.LiquidSource LiquidSource}:
 * {@code config(Liquid)} sets it, a clear sets it back to {@code null}, and
 * {@code null} lets every liquid through. The value is saved with the building
 * and travels over the vanilla config channel, so no extra sync field is
 * needed.
 *
 * <p>The port pushes five units of every liquid it holds every tick (300
 * liquid/s per kind), only into a neighbour that accepts the liquid. A liquid
 * that no neighbour accepts stays in the port; the port does not void it.
 */
public class LiquidOutputPort extends Block{

    public LiquidOutputPort(String name){
        super(name);
        destructible = true;
        hasLiquids = true;
        liquidCapacity = 500f;
        //pushing one unit per tick needs an update of its own
        update = true;
        configurable = true;
        saveConfig = true;
        clearOnDoubleTap = true;

        config(Liquid.class, (LiquidOutputPortBuild build, Liquid liquid) -> build.filter = liquid);
        configClear((LiquidOutputPortBuild build) -> build.filter = null);
    }

    public class LiquidOutputPortBuild extends Building{
        /** The only liquid this port lets through; {@code null} means no filter. */
        public @Nullable Liquid filter;

        @Override
        public boolean acceptLiquid(Building source, Liquid liquid){
            return (filter == null || filter == liquid) && FactoryLiquidRouter.total(liquids) < liquidCapacity;
        }

        @Override
        public void updateTile(){
            //every allowed liquid gets its own five-unit push, so a second kind
            //is not left waiting behind the first one forever
            for(Liquid liquid : content.liquids()){
                if(liquids.get(liquid) > 0f && (filter == null || filter == liquid)){
                    push(liquid);
                }
            }
        }

        /** Pushes up to five units of this liquid to the neighbours that accept it. */
        private void push(Liquid liquid){
            //the port pushes a fixed five units per liquid per tick, so its rate
            //is exactly 300 liquid/s per kind
            float remaining = Math.min(FactoryLiquidRouter.liquidPerTick, liquids.get(liquid));

            for(int i = 0; i < proximity.size && remaining > 0.0001f; i++){
                Building other = proximity.get(i);
                if(other == this || other.team != team) continue;

                //follow the vanilla liquid path, so bridges and junctions are handled
                Building dest = other.getLiquidDestination(self(), liquid);
                if(dest == null || dest == this || dest.team != team || dest.liquids == null) continue;

                float space = dest.block.liquidCapacity - dest.liquids.get(liquid);
                if(space <= 0.0001f || !dest.acceptLiquid(self(), liquid)) continue;

                float flow = Math.min(remaining, space);
                dest.handleLiquid(self(), liquid, flow);
                liquids.remove(liquid, flow);
                remaining -= flow;
            }
        }

        @Override
        public Liquid config(){
            return filter;
        }

        @Override
        public void draw(){
            super.draw();

            if(filter == null){
                //the vanilla sorter marks an unset filter with the cross overlay
                Draw.rect("cross-full", x, y);
            }else{
                //an inset square keeps the port's own sprite readable around the icon
                Draw.color(Pal.darkerMetal);
                Fill.square(x, y, tilesize / 2f - 1.4f);
                Draw.color(filter.color);
                Fill.square(x, y, tilesize / 2f - 2f);
                Draw.color();
            }
        }

        @Override
        public void buildConfiguration(Table table){
            table.add(Core.bundle.get("integrated-factory-filter-liquid")).color(Pal.accent).left().padBottom(4f).row();
            ItemSelection.buildTable(LiquidOutputPort.this, table, content.liquids(), () -> filter, this::configure, selectionRows, selectionColumns);
        }

        @Override
        public void write(Writes write){
            super.write(write);
            write.s(filter == null ? -1 : filter.id);
        }

        @Override
        public void read(Reads read, byte revision){
            super.read(read, revision);
            filter = content.liquid(read.s());
        }
    }
}
