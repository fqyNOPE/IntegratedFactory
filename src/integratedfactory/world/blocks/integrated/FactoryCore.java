package integratedfactory.world.blocks.integrated;

import arc.graphics.Color;
import arc.graphics.g2d.Draw;
import arc.graphics.g2d.Fill;
import arc.struct.*;
import mindustry.gen.Building;
import mindustry.graphics.Layer;
import mindustry.graphics.Pal;
import mindustry.world.Block;

import static mindustry.Vars.*;

/**
 * The 2x2 core of an integrated factory. It owns the structure state, the power
 * graph and logistics; the scans themselves live in {@link FactoryStructure}
 * and {@link FactoryPower}, the item rules in {@link FactoryItemRouter} and the
 * liquid rules in {@link FactoryLiquidRouter}.
 */
public class FactoryCore extends Block{
    /** Timer slot for the core's item transfer, one move per {@link FactoryItemRouter#ticksPerItem}. */
    public final int timerItemTransfer = timers++;

    public FactoryCore(String name){
        super(name);
        size = 2;
        destructible = true;
        update = true;

        hasItems = true;
        //the capacity counts each item kind, not the total: see FactoryItemRouter
        itemCapacity = 200;
        hasLiquids = true;
        //the capacity counts each liquid kind, not the total: see FactoryLiquidRouter
        liquidCapacity = 500f;

        //the core itself neither consumes nor produces power; it only merges the
        //power graphs of the factories inside the structure. It still has to
        //count as a power block that can be linked, otherwise a vanilla power
        //node placed a few tiles away never picks it as a target:
        //PowerNode.getPotentialLinks accepts only outputsPower, consumesPower or
        //PowerNode itself (v160.8 core/src/mindustry/world/blocks/power/PowerNode.java:224-225).
        //outputsPower with a zero production keeps the core neutral, while the
        //node's placed() can auto-link to it exactly as it does to a powered
        //vanilla factory
        hasPower = true;
        consumesPower = false;
        outputsPower = true;
    }

    /**
     * The core building. Its structure state is recomputed on the first tick
     * after a tile change, using the same {@code world.tileChanges} hook as the
     * vanilla BeamNode, and is exposed as plain fields so later tasks and the
     * headless fixture can read it.
     */
    public class FactoryCoreBuild extends Building{
        /** Whether the last scan found a formed structure. */
        public boolean formed;
        /** Why the last scan failed; {@code NONE} when {@link #formed}. */
        public FactoryStructure.FailReason failReason = FactoryStructure.FailReason.NONE;
        /** Bounding box of the connected structure from the last scan; zero before the first scan. */
        public int boundsX, boundsY, boundsWidth, boundsHeight;
        /** {@code world.tileChanges} of the last scan; -2 forces a scan on the next tick. */
        public int lastChange = -2;
        /** Whether the last scan merged the interior's powered buildings into this graph. */
        public boolean powerMerged;
        /** The interior's powered buildings seen by the last scan, in tile order. */
        public Seq<Building> powerInside = new Seq<>();

        @Override
        public void updateTile(){
            if(lastChange != world.tileChanges){
                lastChange = world.tileChanges;
                scanStructure();
            }

            //an unformed structure neither takes nor hands over anything, and nothing is
            //cached, so the first tick after it forms already routes
            if(formed){
                //liquids move every tick: 300 units per second is five units per tick per
                //port. Both directions drain the core into the ports before they collect
                //new production, so a produced item or liquid is observable in the core
                //cache first and only leaves it on the next tick
                FactoryLiquidRouter.takeInputs(this);
                FactoryLiquidRouter.routeOutputs(this);
                FactoryLiquidRouter.collectOutputs(this);

                //items move every tick too: 60 per second is one item per tick per port
                if(timer(timerItemTransfer, FactoryItemRouter.ticksPerItem)){
                    FactoryItemRouter.takeInputs(this);
                    FactoryItemRouter.routeOutputs(this);
                }
                FactoryItemRouter.collectOutputs(this);
            }
        }

        /** Rescans the structure and merges or splits the power graph when its connection set changed. */
        public void scanStructure(){
            FactoryStructure.Result result = FactoryStructure.scan(this);
            Seq<Building> inside = result.formed
                ? FactoryPower.inside(this, result.x, result.y, result.width, result.height)
                : new Seq<>();

            //an interior factory may still hold a power link that leaves the frame: a
            //node placed while the frame was open, or a laser that passed through the
            //core's own tiles. Cut it before the graph is rebuilt, so outside power
            //cannot reach an interior factory without going through the core.
            boolean cleared = result.formed
                && FactoryPower.clearOutsideLinks(inside, result.x, result.y, result.width, result.height);

            boolean changed = result.formed != formed || !FactoryPower.sameSet(inside, powerInside);

            //split with the previous connection set, which is still visible before the
            //fields below change; the reflow afterwards rebuilds from the new set
            if((changed || cleared) && powerMerged){
                FactoryPower.detach(this);
            }

            formed = result.formed;
            failReason = result.reason;
            boundsX = result.x;
            boundsY = result.y;
            boundsWidth = result.width;
            boundsHeight = result.height;
            powerMerged = result.formed;
            powerInside = inside;

            if(changed || cleared){
                FactoryPower.reflow(this);
            }
        }

        @Override
        public float getPowerProduction(){
            //the core is a link, not a generator: it only declares outputsPower
            //so power nodes may auto-link to it, and must add nothing to the graph
            return 0f;
        }

        @Override
        public Seq<Building> getPowerConnections(Seq<Building> out){
            super.getPowerConnections(out);
            //factories inside the structure do not touch the core, so add them explicitly
            if(powerMerged){
                FactoryPower.addInside(out, this, boundsX, boundsY, boundsWidth, boundsHeight);
            }
            return out;
        }

        /**
         * Whether this core's power graph currently carries power: a producer
         * is feeding it, or a battery holds a charge. The core itself neither
         * produces nor consumes power, so its own {@code power.status} says
         * nothing; the graph's last produced amount does.
         */
        public boolean powered(){
            return power != null && (power.graph.getLastScaledPowerIn() > 0.001f || power.graph.getLastPowerStored() > 0.001f);
        }

        /**
         * Colour of the state bar: green formed and powered, amber formed but
         * unpowered, red for a broken frame and grey for a core that is not in
         * a frame at all.
         */
        public Color stateColor(){
            if(formed) return powered() ? Pal.heal : Pal.accent;
            return failReason == FactoryStructure.FailReason.CORE_OFF_FRAME ? Pal.darkerMetal : Pal.remove;
        }

        @Override
        public void draw(){
            super.draw();

            //the block sprite is opaque, so the state is a bar over its bottom edge;
            //the dark backing keeps the colour readable on every sprite
            float barWidth = size * tilesize - 4f;
            float barY = y - size * tilesize / 2f + 4f;
            float previousZ = Draw.z();
            Draw.z(Layer.power + 1);
            Draw.color(Pal.darkestMetal);
            Fill.rect(x, barY, barWidth + 2f, 6f);
            Draw.color(stateColor());
            Fill.rect(x, barY, barWidth, 4f);
            Draw.z(previousZ);
            Draw.reset();
        }
    }
}
