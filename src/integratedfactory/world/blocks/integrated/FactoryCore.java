package integratedfactory.world.blocks.integrated;

import arc.graphics.Color;
import arc.graphics.g2d.Draw;
import arc.graphics.g2d.Fill;
import arc.scene.ui.layout.Table;
import arc.struct.*;
import arc.util.io.Reads;
import mindustry.game.Team;
import mindustry.gen.Building;
import mindustry.graphics.Layer;
import mindustry.graphics.Pal;
import mindustry.type.*;
import mindustry.ui.Bar;
import mindustry.world.Block;
import mindustry.world.Tile;
import mindustry.world.blocks.ConstructBlock;
import mindustry.world.blocks.production.GenericCrafter;

import static mindustry.Vars.*;

/**
 * The 2x2 core of an integrated factory. It owns the structure state, the power
 * graph and logistics; the scans themselves live in {@link FactoryStructure}
 * and {@link FactoryPower}, the item rules in {@link FactoryItemRouter} and the
 * liquid rules in {@link FactoryLiquidRouter}. Its client-only visuals — the
 * transfer effects, the link lines, the structure dome and the ambient motes —
 * live in {@link TransferFx}, {@link StructureDome} and
 * {@code integratedfactory.content.Fx}.
 */
public class FactoryCore extends Block{
    /** Most cores allowed on one map, across every team. */
    public static final int maxPerMap = 8;

    public FactoryCore(String name){
        super(name);
        size = 2;
        destructible = true;
        update = true;
        //Four-way orientation is functional structure state, so keep the same
        //rotated sprite and placement/hover arrow behavior as vanilla rotatable blocks.
        rotate = true;

        hasItems = true;
        //the capacity counts each item kind, not the total: see FactoryItemRouter
        itemCapacity = 100;
        hasLiquids = true;
        //the capacity counts each liquid kind, not the total: see FactoryLiquidRouter
        liquidCapacity = 200f;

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

    @Override
    public boolean canPlaceOn(Tile tile, Team team, int rotation){
        int cores = 0;
        //Read the live world so removals, loads and map switches need no counter.
        //Pending core constructions reserve their slot too: a batch is accepted
        //up to eight in total, and completing it can never create a ninth core.
        for(Tile current : world.tiles){
            Building build = current.build;
            if(build == null || build.tile != current) continue;
            if(build.block instanceof FactoryCore){
                if(++cores >= maxPerMap) return false;
            }else if(build instanceof ConstructBlock.ConstructBuild construction
                && construction.current instanceof FactoryCore
                && (construction.wasConstructing || construction.previous != construction.current
                    || construction.progress < 1f)){
                //The saved current/previous/progress fields also identify a pending
                //construction after a reload; a deconstruction has previous == current
                //and progress 1, so starting a break releases the slot at once.
                if(++cores >= maxPerMap) return false;
            }
        }
        return true;
    }

    @Override
    public void setBars(){
        super.setBars();

        //the generic "liquid" bar follows liquids.current(), so it could only
        //ever show one kind; the core holds up to 200 units of each kind and
        //adds one bar per liquid in displayBars() instead (see FactoryCoreBuild)
        removeBar("liquid");
    }

    /**
     * The core building. Its structure state is recomputed on the first tick
     * after a tile change inside the dependency range reported by its last
     * {@link FactoryStructure#scan} (or after a world load, a map size change,
     * or a new core's first scan), instead of after any tile change in the
     * world, and is exposed as plain fields so later tasks and the headless
     * fixture can read it.
     */
    public class FactoryCoreBuild extends Building{
        /** Whether the last scan found a formed structure. */
        public boolean formed;
        /** Why the last scan failed; {@code NONE} when {@link #formed}, including NESTED_FACTORY for a containing factory. */
        public FactoryStructure.FailReason failReason = FactoryStructure.FailReason.NONE;
        /** Bounding box of the connected structure from the last scan; zero before the first scan. */
        public int boundsX, boundsY, boundsWidth, boundsHeight;
        /** {@code world.tileChanges} of the last actual scan; -2 forces a scan on the next tick. Remote changes do not advance it. */
        public int lastChange = -2;
        /** Runtime probe counter of actual {@link #scanStructure()} calls; never saved or synced. */
        public transient int scanCount;
        /**
         * Runtime probe counter of shared component evaluations led by this
         * core: one connected-component BFS/topology pass plus the batch that
         * produces every member's Result. Other members refreshed from that
         * batch increment only {@link #scanCount}, not this counter. Never
         * saved, synced or read by game logic.
         */
        public transient int componentScans;
        /** Runtime probe counter of frame-part tiles visited by this core's shared component BFSes; runtime only. */
        public transient int componentBfsVisits;
        /**
         * Runtime-only snapshot of the latest component scan's work, published
         * once when that scan ends. The core that led the shared component
         * scan carries the totals; other members of the same component carry
         * zero. These are never saved, synced or read by game logic.
         */
        public transient int geometryCandidatesChecked;
        public transient int prefixCellsBuilt;
        public transient int ringObjectsCreated;
        public transient int nestingTilesRead;
        public transient int crossComponentScans;
        /** Tracker revision of the last scan or box check; separate from {@link #lastChange}, which only advances on a scan. */
        private transient long seenRevision = -1;
        /** World-load epoch last observed by this core. */
        private transient int seenEpoch = -1;
        /** Map size last observed by this core; a size change forces a scan. */
        private transient int seenWidth = -1, seenHeight = -1;
        /**
         * Inclusive dependency rectangle from the last scan; invalid before the
         * first scan. It is the +-maxSize candidate box, widened to the connected
         * fallback search's bounding box plus one ring when no candidate formed.
         */
        private transient int dependencyMinX, dependencyMinY, dependencyMaxX = -1, dependencyMaxY;
        private final transient FactoryStructure.Dependency scanDependency = new FactoryStructure.Dependency();
        /** Per-core scan scratch; allocated on the first scan and reused afterwards. */
        transient FactoryStructure.Workspace scanWorkspace;
        /** Whether the last scan merged the interior's powered buildings into this graph. */
        public boolean powerMerged;
        /** The interior's powered buildings seen by the last scan, in tile order. */
        public Seq<Building> powerInside = new Seq<>();
        //Two buffers: the next scan fills the other one, so a caller still
        //holding the previous powerInside list keeps reading its old members.
        private final transient Seq<Building> powerBufferA = new Seq<>(), powerBufferB = new Seq<>();
        private transient boolean powerBufferAIsNext = true;
        //Membership follows the scan, including buildings that may change teams in place.
        final transient Seq<Building> routingInterior = new Seq<>();
        final transient Seq<ItemInputPort.ItemInputPortBuild> itemInputs = new Seq<>();
        final transient Seq<ItemOutputPort.ItemOutputPortBuild> itemOutputs = new Seq<>();
        final transient Seq<LiquidInputPort.LiquidInputPortBuild> liquidInputs = new Seq<>();
        final transient Seq<LiquidOutputPort.LiquidOutputPortBuild> liquidOutputs = new Seq<>();
        private final transient ObjectSet<Building> routingSeen = new ObjectSet<>();
        private final transient ObjectSet<Building> portsSeen = new ObjectSet<>();
        final transient Seq<Building> liquidTargets = new Seq<>();
        transient float[] liquidTaken = new float[0];
        //Allocated only when a client opens the panel. Rows capture the liquid,
        //so the next panel can reuse this scratch space without changing them.
        private boolean[] liquidRoles;
        /** Runtime probe counter, independent of logistics and serialization. */
        public transient int barRebuilds;
        /**
         * Visual-only counters of the effects this core emitted, one per
         * transfer direction plus the ambient motes. They exist for the
         * verification fixture and the client probe, are never saved or synced,
         * and take no part in routing.
         */
        public int feedFxEmissions, collectFxEmissions, ambientFxEmissions;
        /**
         * Throttle state of the two transfer directions and the two content
         * kinds. It lives in the core so that a rescan can drop it together
         * with the structure state; nothing here is persisted.
         *
         * <p>Items and liquids keep separate logs on purpose: a mixed factory
         * (a press that eats items and water, or a smelter that turns items
         * into a liquid output) keeps moving items while its liquid moves, so
         * the item effect window is 8 ticks and the liquid one 30. Sharing one
         * key per direction would let the item move keep
         * refreshing {@code last}, so the liquid window would never elapse and
         * the liquid effect would be suppressed instead of merely rarer.
         */
        public TransferFx.Log feedFxLog = new TransferFx.Log(), collectFxLog = new TransferFx.Log();
        /** Throttle state of the liquid feed and collect directions; see {@link #feedFxLog}. */
        public TransferFx.Log feedLiquidFxLog = new TransferFx.Log(), collectLiquidFxLog = new TransferFx.Log();
        /**
         * Live transfer-effect slots of this core, one independent pool per
         * direction. Feed holds at most {@link TransferFx#maxActive} effects
         * across items and liquids, and collect holds at most that many in its
         * own pool. Both belong to this building object and are runtime only: a
         * new object starts empty, nothing is saved or synced, and the
         * structure rescan clears only the throttle logs above, never these
         * live slots in either direction.
         */
        public final transient TransferFx.Active feedFxActive = new TransferFx.Active();
        public final transient TransferFx.Active collectFxActive = new TransferFx.Active();
        /**
         * Ticks this building has updated, counted here instead of using
         * {@code Time.time}. {@code Time.time} is scaled by {@code Time.delta},
         * so its unit depends on the delta provider (Arc's default multiplies
         * the frame time by 60, but a paused or hitched frame is not one tick);
         * the effect windows are specified in ticks, so they count the core's
         * own ticks. One {@code updateTile} adds one here whatever
         * {@code timeScale} an overdrive boost gives this building, which is
         * what keeps the item effect window independent of overdrive. Runtime
         * only: not saved, not synced.
         */
        public long fxTick;
        public transient float satelliteAge;
        public transient float flight, domeAlpha, landingTime;
        transient float destinationX, destinationY;

        @Override
        public void updateTile(){
            //one updateTile is one tick; the transfer and ambient windows below
            //compare against this counter, never against the scaled clock
            fxTick++;
            //An existing core can be rotated in place without any tile change
            //event, so compare live rotations before the normal dependency check.
            //The tracker records a change at the rotated core's tile and advances
            //the shared revision, which makes every affected core rescan on this
            //same tick regardless of building update order.
            StructureInvalidation.registerCore(this);
            StructureInvalidation.pollCoreRotations();
            if(lastChange == -2 || seenEpoch != StructureInvalidation.epoch()
                || seenWidth != world.width() || seenHeight != world.height()
                || StructureInvalidation.changedWithin(seenRevision, tile.x, tile.y)
                || StructureInvalidation.changedWithinBox(seenRevision,
                    dependencyMinX, dependencyMinY, dependencyMaxX, dependencyMaxY)){
                scanStructure();
            }else{
                //The world changed only outside this core's dependency range:
                //remember how far the tracker was checked so the next tick does
                //not re-examine the same remote events, but do not touch lastChange.
                markInvalidationObserved();
            }

            if(!mindustry.Vars.headless){
                StructureDome.update(this);
            }
            //The first tick after formation already has the new routing lists.
            if(formed){
                //the core is the single cache of the structure, so one tick always
                //runs the same order: deposit the ports into the cache, feed the
                //factories from the cache, collect production into the cache, then
                //drain the cache into the ports. Every move takes as much as the
                //live stock, room and acceptance allow; there is no per-tick cap.
                FactoryItemRouter.depositInputs(this);
                FactoryLiquidRouter.depositInputs(this);

                FactoryItemRouter.feedFactories(this);
                FactoryLiquidRouter.feedFactories(this);

                FactoryLiquidRouter.collectOutputs(this);
                FactoryItemRouter.collectOutputs(this);

                FactoryItemRouter.routeOutputs(this);
                FactoryLiquidRouter.routeOutputs(this);
            }

            //only a formed core has anything to show; the interval is counted in
            //the core's own ticks and TransferFx.ambient drops the mote while the
            //effects setting is off
            if(formed && fxTick % TransferFx.ambientInterval == 0){
                TransferFx.ambient(this, stateColor());
            }
        }

        @Override
        public void displayBars(Table table){
            if(headless) return;
            super.displayBars(table);

            //Building.display builds a fresh table on hover. Read roles here so
            //filter changes and empty role liquids are visible on reopening.
            barRebuilds++;
            if(liquidRoles == null || liquidRoles.length != content.liquids().size){
                liquidRoles = new boolean[content.liquids().size];
            }else{
                java.util.Arrays.fill(liquidRoles, false);
            }

            if(formed && boundsWidth > 0 && boundsHeight > 0){
                for(int x = boundsX; x < boundsX + boundsWidth; x++){
                    for(int y = boundsY; y < boundsY + boundsHeight; y++){
                        Tile tile = world.tile(x, y);
                        if(tile != null && tile.build instanceof LiquidOutputPort.LiquidOutputPortBuild port
                            && port.filter != null){
                            liquidRoles[port.filter.id] = true;
                        }
                    }
                }

                for(Building factory : FactoryItemRouter.interior(this)){
                    if(factory.liquids == null) continue;
                    for(Liquid liquid : content.liquids()){
                        if(factory.block.consumesLiquid(liquid)) liquidRoles[liquid.id] = true;
                    }
                    if(factory.block instanceof GenericCrafter crafter){
                        if(crafter.outputLiquids != null){
                            for(LiquidStack stack : crafter.outputLiquids) liquidRoles[stack.liquid.id] = true;
                        }else if(crafter.outputLiquid != null){
                            liquidRoles[crafter.outputLiquid.liquid.id] = true;
                        }
                    }
                }
            }

            //Content order also deduplicates roles shared by factories and ports.
            for(Liquid liquid : content.liquids()){
                if(!liquidRoles[liquid.id] && liquids.get(liquid) <= 0.001f) continue;
                //each row is its own kind against the per-kind capacity, not the
                //total cache against a single 200-unit pool
                table.add(new Bar(() -> liquid.localizedName, liquid::barColor,
                    () -> liquids.get(liquid) / FactoryCore.this.liquidCapacity)).growX();
                table.row();
            }
        }

        /** Rescans the structure and merges or splits the power graph when its connection set changed. */
        public void scanStructure(){
            scanCount++;
            lastChange = world.tileChanges;
            markInvalidationObserved();
            FactoryStructure.Result result = FactoryStructure.scan(this, scanDependency);
            dependencyMinX = scanDependency.minX;
            dependencyMinY = scanDependency.minY;
            dependencyMaxX = scanDependency.maxX;
            dependencyMaxY = scanDependency.maxY;
            Seq<Building> inside = powerBufferAIsNext ? powerBufferA : powerBufferB;
            if(result.formed){
                FactoryPower.inside(inside, this, result.x, result.y, result.width, result.height);
            }else{
                inside.clear();
            }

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
            powerBufferAIsNext = !powerBufferAIsNext;
            rebuildRouting();
            //the throttle keys name buildings of the previous scan, so the new
            //structure starts with a clean window; the counters keep counting.
            //All four logs are dropped together, items and liquids alike; the
            //two active-slot pools are deliberately left untouched
            feedFxLog.clear();
            collectFxLog.clear();
            feedLiquidFxLog.clear();
            collectLiquidFxLog.clear();

            if(changed || cleared){
                FactoryPower.reflow(this);
            }
        }

        /** Records the tracker revision, epoch and map size this core has now observed. */
        private void markInvalidationObserved(){
            seenRevision = StructureInvalidation.revision();
            seenEpoch = StructureInvalidation.epoch();
            seenWidth = world.width();
            seenHeight = world.height();
        }

        private void clearRouting(){
            routingInterior.clear();
            itemInputs.clear();
            itemOutputs.clear();
            liquidInputs.clear();
            liquidOutputs.clear();
            liquidTargets.clear();
        }

        private void rebuildRouting(){
            clearRouting();
            if(!formed) return;

            int edge = FactoryStructure.thickness;
            int endX = boundsX + boundsWidth, endY = boundsY + boundsHeight;
            for(int x = boundsX; x < endX; x++){
                for(int y = boundsY; y < endY; y++){
                    Tile tile = world.tile(x, y);
                    if(tile == null || tile.build == null || tile.build == this) continue;
                    Building build = tile.build;
                    //Interior order depends on the first interior tile, even for a footprint crossing the frame.
                    if(x >= boundsX + edge && x < endX - edge && y >= boundsY + edge && y < endY - edge
                        && routingSeen.add(build)) routingInterior.add(build);

                    if(build instanceof ItemInputPort.ItemInputPortBuild port && portsSeen.add(port)) itemInputs.add(port);
                    else if(build instanceof ItemOutputPort.ItemOutputPortBuild port && portsSeen.add(port)) itemOutputs.add(port);
                    else if(build instanceof LiquidInputPort.LiquidInputPortBuild port && portsSeen.add(port)) liquidInputs.add(port);
                    else if(build instanceof LiquidOutputPort.LiquidOutputPortBuild port && portsSeen.add(port)) liquidOutputs.add(port);
                }
            }
            routingSeen.clear();
            portsSeen.clear();
            if(liquidTaken.length < routingInterior.size) liquidTaken = new float[routingInterior.size];
        }

        @Override
        public void read(Reads read, byte revision){
            super.read(read, revision);
            //a deserialized core is a fresh runtime object for both visual pools
            feedFxActive.clear();
            collectFxActive.clear();
            clearRouting();
            //formation, including whether another formed factory is nested inside,
            //is rebuilt from the loaded world on the next scan rather than saved
            lastChange = -2;
            seenRevision = -1;
            seenEpoch = -1;
            seenWidth = -1;
            seenHeight = -1;
            dependencyMinX = 0;
            dependencyMinY = 0;
            dependencyMaxX = -1;
            dependencyMaxY = 0;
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

            //the dome is drawn before the bar so the bar stays on top of it; the
            //client-only and effects checks live in StructureDome, because the
            //dome is drawn here instead of being created as an Effect
            StructureDome.draw(this);

            //the block sprite is opaque, so the state is a bar over its bottom edge;
            //the dark backing keeps the colour readable on every sprite
            float previousZ = Draw.z();
            float barWidth = size * tilesize - 4f;
            float barY = y - size * tilesize / 2f + 4f;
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
