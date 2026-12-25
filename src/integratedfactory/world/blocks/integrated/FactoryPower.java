package integratedfactory.world.blocks.integrated;

import arc.struct.*;
import mindustry.gen.Building;
import mindustry.world.Tile;
import mindustry.world.blocks.power.PowerGraph;

import static mindustry.Vars.*;

/**
 * Power-graph glue for a formed integrated factory.
 *
 * <p>The vanilla proximity rule only connects buildings that touch each other.
 * A factory in the interior of a structure is separated from the core by at
 * least one tile of air and the two-tile-thick shell band, so the core's
 * {@link FactoryCore.FactoryCoreBuild#getPowerConnections(Seq)} adds every
 * powered building inside the scanned rectangle on top of the vanilla list.
 *
 * <p>Merging and splitting are done by rebuilding the core's graph. Detaching
 * splits the previous graph first, while the previous connection set is still
 * visible, so every factory that leaves the structure gets its own valid graph
 * whose updater pushes its status back to zero. The reflow then walks the
 * current connection set into one new graph. Callers only rebuild when the set
 * changed, so a repeated scan does not add the same factories twice.
 *
 * <p>Only calling {@link Building#updatePowerGraph()} is not enough here: it
 * merges graphs but never splits one, and the old graph object still lists the
 * buildings that a split moved elsewhere, so merging it back would resurrect
 * the factories that just left the structure.
 */
public class FactoryPower{
    private FactoryPower(){
    }

    /** Adds every powered building inside the rectangle to {@code out}, without duplicates. */
    public static void addInside(Seq<Building> out, Building core, int x, int y, int width, int height){
        int minX = x + FactoryStructure.thickness, minY = y + FactoryStructure.thickness;
        int maxX = x + width - FactoryStructure.thickness - 1;
        int maxY = y + height - FactoryStructure.thickness - 1;

        for(int tx = minX; tx <= maxX; tx++){
            for(int ty = minY; ty <= maxY; ty++){
                Tile tile = world.tile(tx, ty);
                if(tile == null || tile.build == null || tile.build == core) continue;

                Building other = tile.build;
                if(other.power == null || other.team != core.team || out.contains(other, true)) continue;
                out.add(other);
            }
        }
    }

    /**
     * Fills {@code out} with the powered buildings inside the rectangle, in
     * tile order, after clearing it. The caller owns {@code out}; the core
     * alternates two buffers so the previous membership list stays readable.
     */
    public static Seq<Building> inside(Seq<Building> out, Building core, int x, int y, int width, int height){
        out.clear();
        addInside(out, core, x, y, width, height);
        return out;
    }

    /**
     * Whether two connection sets hold the same buildings. The sets are built in
     * tile order, so identity per index is enough; comparing tile positions
     * instead would miss a factory that was removed and rebuilt in one step,
     * because the second building would sit on the old position but be a
     * different object that still has to join the graph.
     */
    public static boolean sameSet(Seq<Building> a, Seq<Building> b){
        if(a.size != b.size) return false;
        for(int i = 0; i < a.size; i++){
            if(a.get(i) != b.get(i)) return false;
        }
        return true;
    }

    /**
     * Removes every power link that leaves the scanned rectangle from the
     * interior factories, in both directions, and reports whether a link was cut.
     * A power node added while the frame was open, or one whose laser passed
     * through the core's own tiles instead of the insulated shell, leaves such a
     * link behind; without this, external power would reach a factory inside the
     * structure without passing through the core.
     */
    public static boolean clearOutsideLinks(Seq<Building> inside, int x, int y, int width, int height){
        boolean cleared = false;

        for(int i = 0; i < inside.size; i++){
            Building building = inside.get(i);
            if(building.power == null || building.power.links.size == 0) continue;

            //walk backwards so the link at index j is the one removeValue() drops
            for(int j = building.power.links.size - 1; j >= 0; j--){
                int pos = building.power.links.get(j);
                Tile tile = world.tile(pos);
                if(tile != null && tile.x >= x && tile.x < x + width && tile.y >= y && tile.y < y + height) continue;

                building.power.links.removeValue(pos);
                //keep the other end from listing a link that no longer exists
                if(tile != null && tile.build != null && tile.build.power != null){
                    tile.build.power.links.removeValue(building.pos());
                }
                cleared = true;
            }
        }

        return cleared;
    }

    /**
     * Splits the core's current graph so every connected branch gets its own
     * graph. {@link PowerGraph#remove(Building)} also removes the old graph's
     * updater and updates each branch, so a factory that just left a structure
     * loses its power immediately.
     */
    public static void detach(Building core){
        if(core.power == null || core.power.graph == null) return;
        core.power.graph.remove(core);
    }

    /** Builds one fresh graph around the core from its current power connections. */
    public static void reflow(Building core){
        if(core.power == null) return;

        PowerGraph graph = new PowerGraph();
        graph.reflow(core);
        //set the status of every member now, so a scan is observable on the same frame
        graph.update();
    }
}
