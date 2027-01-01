package integratedfactory.clientprobe;

import arc.*;
import arc.func.Floatp;
import arc.scene.*;
import arc.scene.ui.*;
import arc.scene.ui.layout.*;
import arc.struct.OrderedMap;
import arc.struct.Seq;
import arc.util.*;
import integratedfactory.world.blocks.integrated.*;
import mindustry.ClientLauncher;
import mindustry.Vars;
import mindustry.content.*;
import mindustry.ctype.UnlockableContent;
import mindustry.game.EventType.Trigger;
import mindustry.game.*;
import mindustry.entities.Effect;
import mindustry.gen.Building;
import mindustry.gen.Groups;
import mindustry.graphics.Pal;
import mindustry.type.*;
import mindustry.ui.Bar;
import mindustry.ui.fragments.BlockConfigFragment;
import mindustry.world.*;
import mindustry.world.blocks.ConstructBlock;

import java.lang.reflect.Field;

/**
 * Client-side probe for the visual behaviour of an integrated factory.
 *
 * <p>The headless fixture cannot see these interfaces: the core's state bar and
 * the ports' filter icons only exist while the client renders, and the filter
 * selection panel is an Arc scene table that only exists in the client process.
 * This class therefore builds one deterministic scene in the real desktop
 * client, writes the assertions as {@code [probe] CHECK <label> PASS ...} log
 * lines, takes the in-game screenshots through
 * {@link mindustry.core.Renderer#takeMapScreenshot()} and finishes with the
 * {@code state=COMPLETE} marker. The runner
 * ({@code verification/lib/client_visual.py}) only starts the process, waits
 * for the markers and validates the PNGs; all scene logic lives here.
 *
 * <p>{@link #install()} is a no-op unless the {@code mod.probe.scenario}
 * system property is set, so a normal game and the headless harness never run
 * this class. The scenario is {@code visual}.
 *
 * <p>Scene: three 14x14 integrated factories side by side on a 64x40 map, plus
 * a fourth 14x14 factory below the left one that holds a second core. The left
 * one is formed and has a vanilla {@code power-source} against the core, the
 * middle one is formed but has no power source, the right one has a missing
 * shell tile in its band. Each of the first three holds the four port types and
 * one vanilla {@code multi-press} in its interior. A lone core above them
 * belongs to no frame, which is the fourth core state of the spec.
 *
 * <p>The fourth factory is the AC-16 scene: two cores facing the same interior make the whole structure
 * unformed, so its interior {@code multi-press} loses the core's power graph;
 * the probe proves the stall, removes the second core and proves the recovery
 * before taking a second screenshot. That second screenshot is the visual
 * evidence that the structure comes back after the extra core is gone.
 *
 * <p>A fifth, unpowered structure carries the power-node scene: the probe
 * places a vanilla {@code power-node} three tiles away from its core, outside
 * the shell band, through the player's own build path, and asserts that the
 * node and the core end up in one power graph. That is the only way to observe
 * the auto-link, because it runs inside {@code placed()}.
 *
 * <p>A sixth structure is the transfer scene of task #27: a formed core that
 * feeds one idle {@code surge-smelter} and collects its output, so both
 * transfer directions have live effects. The probe asserts that the vanilla
 * {@code itemTransfer} and the custom link exist and that the three counters are non-zero, takes the
 * effects-on screenshot, then switches the game's {@code effects} setting off,
 * waits out every effect lifetime, asserts that nothing of this task is left
 * alive and that the counters stopped, and takes the effects-off screenshot.
 * It logs the two building centres as {@code [probe] GEOMETRY}, because the
 * runner compares the two frames pixel by pixel and has to place its regions.
 *
 * <p>A seventh structure is the dome scene of task #28: a 16x16 structure with
 * a two-tile shell band, a core inside the band, a
 * vanilla {@code multi-press} in its 12x12 interior and a {@code power-source}
 * against the core so the dome is drawn powered (the state of the
 * player-reported screenshot). The probe logs that structure's bounds as
 * {@code [probe] DOME}; {@code verification/lib/client_visual.py} measures the
 * rendered frame and graticule of that structure in the same two screenshots
 * against its own shell sprites.
 */
public final class VisualProbe{
    public static final String SCENARIO = "visual";

    private static final String SCENARIO_PROPERTY = "mod.probe.scenario";
    private static final String SCREENSHOT_PROPERTY = "mod.probe.screenshot";

    private static final int MAP_WIDTH = 72, MAP_HEIGHT = 40;
    /** Mindustry four-way rotation values used by the scene. */
    private static final int NORTH = 1;
    /** Outer size of each structure; the spec allows 6..16 tiles. */
    private static final int STRUCTURE_SIZE = 14;
    /** Lower-left tile of each structure, left to right. */
    private static final int[][] ORIGINS = {{2, 2}, {18, 2}, {34, 2}};
    /** Port offsets inside a structure, on its bottom band. */
    private static final int OFFSET_ITEM_INPUT = 4, OFFSET_ITEM_OUTPUT = 5,
        OFFSET_LIQUID_INPUT = 6, OFFSET_LIQUID_OUTPUT = 7;
    /** Lower-left tile of the AC-16 structure, below the left one. */
    private static final int DUAL_X = 2, DUAL_Y = 22;
    /**
     * Offsets inside the AC-16 structure: a 2x2 second core on the top band,
     * facing south into the same interior as the first core, and the press.
     */
    private static final int DUAL_SECOND_CORE_X = 6, DUAL_SECOND_CORE_Y = STRUCTURE_SIZE - 2;
    private static final int DUAL_PRESS_X = 6, DUAL_PRESS_Y = 6;
    /** The lone core that belongs to no structure. */
    private static final int DETACHED_CORE_X = 2, DETACHED_CORE_Y = MAP_HEIGHT - 22;
    /** Lower-left tile of the structure that carries the power-node scene. */
    private static final int NODE_STRUCTURE_X = 24, NODE_STRUCTURE_Y = 26, NODE_STRUCTURE_SIZE = 8;
    /**
     * The dome scene: the 16x16 reference shape from task #28 (two-tile
     * shell band, core inside the band, one vanilla factory in the interior,
     * powered so the dome is drawn in its normal state). This is the shape of
     * the player-reported screenshot, and the pixel assertion in
     * {@code verification/lib/client_visual.py} measures this structure's
     * rendered dome against its own shell sprites.
     */
    private static final int DOME_X = 48, DOME_Y = 18, DOME_SIZE = 16;
    /** A vanilla factory in the dome scene's 12x12 interior, and its power source. */
    private static final int DOME_FACTORY_X = 7, DOME_FACTORY_Y = 7;
    /**
     * The node is placed three tiles diagonally away from the core, outside the
     * structure's two-tile shell band, so a laser has to cross empty ground to
     * reach the core. Nothing is adjacent, which is the case the vanilla
     * proximity rule cannot connect on its own.
     */
    private static final int NODE_X = 27, NODE_Y = 23;

    /**
     * The transfer scene: a tenth 10x10 structure whose core feeds one interior
     * {@code surge-smelter} and collects its output. The smelter has no power
     * source, so it neither crafts nor animates: everything that changes between
     * the effects-on and effects-off screenshots is a transfer effect, a link,
     * or an ambient mote.
     */
    private static final int FX_X = 34, FX_Y = 22, FX_SIZE = 10;
    /** Anchor offsets of the 3x3 smelter inside the FX structure's 6x6 interior. */
    private static final int FX_FACTORY_OFFSET_X = 5, FX_FACTORY_OFFSET_Y = 4;

    // The scene is static, so the ticks are only chosen to leave the client
    // enough frames for the core scan, the power graph update and the
    // asynchronous screenshot write between two screenshots.
    private static final int TICK_DUAL_FORMED = 20;
    private static final int TICK_DUAL_CORE = 40;
    private static final int TICK_DUAL_REMOVE = 55;
    private static final int TICK_DUAL_RECOVERED = 90;
    private static final int TICK_NODE_PLACE = 110;
    private static final int TICK_NODE_SETTLED = 130;
    // the dynamic liquid bars of the hover panel are seeded between the two, so
    // the core has one tick to rebuild its list before the probe counts the rows
    private static final int TICK_BARS_SEED = 120;
    private static final int TICK_BARS_CHECK = 122;
    private static final int TICK_FIRST_SCREENSHOT = 140;
    private static final int TICK_CONFIGURE = 160;
    private static final int TICK_SECOND_SCREENSHOT = 220;
    // the transfer scene after the filter screenshots: seed both directions just
    // before the check, while both are still moving, let the 8-tick throttle
    // emit a few effects, shoot the on frame, switch the game's effects setting
    // off, wait out every lifetime (the longest is the 90-tick ambient mote) and
    // shoot the off frame. The seed is close to the check on purpose: the idle
    // smelter's copper slot fills after about ten feeds, so a longer gap leaves
    // the feed direction idle and only the collect direction live.
    private static final int TICK_FX_SEED = 270;
    private static final int TICK_FX_ON = 280;
    private static final int TICK_FX_OFF = 300;
    private static final int TICK_FX_OFF_CLEAN = 420;
    private static final int TICK_BAR_SETUP = 440;
    private static final int TICK_BAR_START = TICK_BAR_SETUP + 60;
    private static final int TICK_BAR_END = TICK_BAR_START + 600;
    private static long startTick;
    private static Bar slagBar;
    private static int rebuilds;
    private static final int TICK_TIMEOUT = 1800;
    /** Accepted difference between a dome edge and the structure's own geometry, in pixels. */
    private static final float GEOMETRY_TOLERANCE = 0.01f;

    private static boolean installed, running, finished;
    private static String scenario;
    private static int tick;
    /** Counters at the moment the effects setting was switched off; they must not move afterwards. */
    private static int fxOffFeed, fxOffCollect, fxOffAmbient;

    private VisualProbe(){
    }

    /** Installs the probe when a scenario was requested; safe to call in headless mode. */
    public static void install(){
        scenario = System.getProperty(SCENARIO_PROPERTY);
        if(scenario == null || installed) return;
        installed = true;

        if(Vars.headless){
            //the headless harness asserts the same logic through its own command channel
            Log.info("[probe] scenario=@ skipped=headless", scenario);
            return;
        }

        ClientLauncher.runOnClientLoad(() -> Core.app.post(() -> {
            try{
                require(SCENARIO.equals(scenario), "known-scenario", scenario);
                setupWorld();
                Time.setDeltaProvider(() -> 1f);
                running = true;
                Log.info("[probe] scenario=@ state=READY", scenario);
            }catch(Throwable error){
                fail(error);
            }
        }));

        Events.run(Trigger.update, () -> {
            if(!running || finished) return;
            try{
                if(!Vars.state.isPlaying()) throw new AssertionError("playing actual=" + Vars.state.getState());
                if(Boolean.getBoolean("prototype.satellite")){
                    satellitePreview(++tick % 480);
                    return;
                }
                if(++tick > TICK_TIMEOUT) throw new AssertionError("scenario timeout tick=" + tick);
                updateScenario();
            }catch(Throwable error){
                fail(error);
            }
        });
    }

    // PROTOTYPE / 一次性. Toggle the actual sandbox source once per cycle.
    private static int initialUnits;
    private static void satellitePreview(int frame){
        FactoryCore.FactoryCoreBuild core = (FactoryCore.FactoryCoreBuild)Vars.world.tile(DOME_X + 2, DOME_Y).build;
        Core.camera.position.set(core.x + 60f, core.y + 60f);
        Vars.renderer.setScale(4f);
        Tile source = Vars.world.tile(DOME_X + 2, DOME_Y - 1);
        if(frame == 1){
            source.remove();
            Team owner = tick % 960 < 480 ? Team.sharded : Team.crux;
            for(int x = DOME_X; x < DOME_X + DOME_SIZE; x++){
                for(int y = DOME_Y; y < DOME_Y + DOME_SIZE; y++){
                    Tile tile = Vars.world.tile(x, y);
                    if(tile.build != null && tile.build.team != owner) tile.build.changeTeam(owner);
                }
            }
        }
        if(frame == 30){
            require(core.formed && core.satelliteAge == 0f, "satellite-off", core.satelliteAge);
            if(tick == 30) initialUnits = Groups.unit.size();
            require(Core.atlas.find("integrated-factory-target-dummy-unit-full").found(), "satellite-sprite", true);
            float previous = -1f, lastStep = -1f;
            for(int i = 0; i <= 100; i++){
                float progress = StructureDome.travel(i / 100f);
                if(i > 0) require(progress > previous, "satellite-monotonic-flight", i);
                if(i > 0){
                    float step = progress - previous;
                    if(i <= 50) require(step >= lastStep - 1e-5f, "satellite-accelerating", i);
                    else require(step <= lastStep + 1e-5f, "satellite-decelerating", i);
                    lastStep = step;
                }
                previous = progress;
            }
            require(previous == 1f, "satellite-centre-arrival", previous);
        }
        Tile corner = Vars.world.tile(DOME_X + DOME_SIZE - 1, DOME_Y + DOME_SIZE - 1);
        if(frame == 48 || frame == 240) source.setBlock(Blocks.powerSource, core.team);
        if(frame == 195 || frame == 380) source.remove();
        if(frame == 300 || frame == 380) corner.remove();
        if(frame == 330 || frame == 460) corner.setBlock(requireBlock("integrated-factory-integrated-shell"), core.team);
        if(frame == 80 || frame == 144) require(core.flight < 1f && core.domeAlpha == 0f, "flight-no-frame", core.domeAlpha);
        if(frame == 174 || frame == 213) require(core.domeAlpha > 0.3f && core.domeAlpha < 0.7f, "fade", core.domeAlpha);
        if(frame == 194 || frame == 285) require(core.domeAlpha > 0.99f, "full-frame", core.domeAlpha);
        if(frame == 235) require(core.flight == 1f && core.domeAlpha == 0f, "unpowered-hover", core.flight);
        if(frame == 325 || frame == 345 || frame == 415) require(!core.formed == (frame != 345) && core.flight > 0.2f && core.flight < 0.95f, "return-flight", core.flight);
        if(frame == 378) require(core.flight == 1f, "recovered-flight", core.flight);
        if(frame == 345 || frame == 220 || frame == 30) require(core.landingTime == 0f, "no-false-impact", core.landingTime);
        if(frame == 455) require(core.flight == 0f && core.landingTime > 0f, "docked-impact", core.landingTime);
        if(frame == 80 || frame == 160 || frame == 220){
            require(frame == 80 ? core.flight > 0f && core.flight < 1f : core.flight == 1f,
                "satellite-phase", core.satelliteAge);
            require(initialUnits == Groups.unit.size(), "satellite-units", Groups.unit.size());
        }
        if(frame == 30 || frame == 80 || frame == 160 || frame == 220){
            Log.info("SAT frame=@ power=@ age=@ flight=@ progress=@ units=@", frame, StructureDome.powerFraction(core),
                core.satelliteAge, core.flight, StructureDome.travel(core.flight), Groups.unit.size());
        }
        if(Boolean.getBoolean(SCREENSHOT_PROPERTY)){
            if((tick >= 36 && tick <= 468 && tick % 6 == 0) || tick == 600 || tick == 648) screenshot("sat-" + tick);
            if(tick == 945) Core.app.exit();
        }
    }

    // -- scene ------------------------------------------------------------

    private static void setupWorld(){
        Vars.logic.reset();

        Rules rules = new Rules();
        Gamemode.sandbox.apply(rules);
        rules.waves = false;
        rules.waveTimer = false;
        rules.canGameOver = false;
        rules.fog = false;
        rules.defaultTeam = Team.sharded;
        Vars.state.rules = rules;

        Vars.world.loadGenerator(MAP_WIDTH, MAP_HEIGHT, VisualProbe::buildWorld);
        Vars.logic.play();

        require(Vars.state.isPlaying(), "playing", Vars.state.getState());
        require(Vars.world.width() == MAP_WIDTH && Vars.world.height() == MAP_HEIGHT, "map-size",
            Vars.world.width() + "x" + Vars.world.height());
    }

    private static void buildWorld(Tiles tiles){
        Block shell = requireBlock("integrated-factory-integrated-shell");
        Block core = requireBlock("integrated-factory-factory-core");
        Block itemInput = requireBlock("integrated-factory-item-input-port");
        Block itemOutput = requireBlock("integrated-factory-item-output-port");
        Block liquidInput = requireBlock("integrated-factory-liquid-input-port");
        Block liquidOutput = requireBlock("integrated-factory-liquid-output-port");
        Block factory = Vars.content.block("multi-press");
        Block source = Vars.content.block("power-source");
        Block smelter = Vars.content.block("surge-smelter");
        require(factory != null && source != null && smelter != null, "vanilla-blocks",
            factory == null ? "multi-press" : source == null ? "power-source" : "surge-smelter");

        for(int y = 0; y < MAP_HEIGHT; y++){
            for(int x = 0; x < MAP_WIDTH; x++){
                tiles.set(x, y, new Tile(x, y, Blocks.stone, Blocks.air, Blocks.air));
            }
        }

        for(int[] origin : ORIGINS){
            int ox = origin[0], oy = origin[1];
            for(int dx = 0; dx < STRUCTURE_SIZE; dx++){
                for(int dy = 0; dy < STRUCTURE_SIZE; dy++){
                    if(dx < 2 || dy < 2 || dx >= STRUCTURE_SIZE - 2 || dy >= STRUCTURE_SIZE - 2){
                        place(tiles, ox + dx, oy + dy, shell);
                    }
                }
            }

            //the core sits on the bottom band, 2x2 on its lower-left tile, facing north into it
            place(tiles, ox + 2, oy, core, NORTH);
            place(tiles, ox + OFFSET_ITEM_INPUT, oy, itemInput);
            place(tiles, ox + OFFSET_ITEM_OUTPUT, oy, itemOutput);
            place(tiles, ox + OFFSET_LIQUID_INPUT, oy, liquidInput);
            place(tiles, ox + OFFSET_LIQUID_OUTPUT, oy, liquidOutput);
            //a vanilla 3x3 factory in the interior proves the frame is a real structure
            place(tiles, ox + 6, oy + 6, factory);
        }

        //the right structure has one band tile missing, so its core reports a frame gap
        tiles.get(ORIGINS[2][0] + STRUCTURE_SIZE - 1, ORIGINS[2][1]).setBlock(Blocks.air);
        //only the left structure gets a power source, so the middle core stays unpowered
        place(tiles, ORIGINS[0][0] + 2, ORIGINS[0][1] - 1, source);

        //AC-16 structure: one core and a powered press first, so the probe can
        //show that adding a second core stalls it and removing it recovers it
        for(int dx = 0; dx < STRUCTURE_SIZE; dx++){
            for(int dy = 0; dy < STRUCTURE_SIZE; dy++){
                if(dx < 2 || dy < 2 || dx >= STRUCTURE_SIZE - 2 || dy >= STRUCTURE_SIZE - 2){
                    place(tiles, DUAL_X + dx, DUAL_Y + dy, shell);
                }
            }
        }
        place(tiles, DUAL_X + 2, DUAL_Y, core, NORTH);
        place(tiles, DUAL_X + DUAL_PRESS_X, DUAL_Y + DUAL_PRESS_Y, factory);
        place(tiles, DUAL_X + 2, DUAL_Y - 1, source);

        //a lone core above the structures is the fourth display state: no frame at all
        place(tiles, DETACHED_CORE_X, DETACHED_CORE_Y, core);

        //the power-node scene: a formed structure with no power of its own. The
        //node is not placed here; the probe places it through the player's own
        //build path, which is the only path that runs placed()
        for(int dx = 0; dx < NODE_STRUCTURE_SIZE; dx++){
            for(int dy = 0; dy < NODE_STRUCTURE_SIZE; dy++){
                if(dx < 2 || dy < 2 || dx >= NODE_STRUCTURE_SIZE - 2 || dy >= NODE_STRUCTURE_SIZE - 2){
                    place(tiles, NODE_STRUCTURE_X + dx, NODE_STRUCTURE_Y + dy, shell);
                }
            }
        }
        place(tiles, NODE_STRUCTURE_X + 2, NODE_STRUCTURE_Y, core, NORTH);

        //the transfer scene: a formed structure with a core and one idle factory,
        //so the core can hand items over and collect the output in the same run
        for(int dx = 0; dx < FX_SIZE; dx++){
            for(int dy = 0; dy < FX_SIZE; dy++){
                if(dx < 2 || dy < 2 || dx >= FX_SIZE - 2 || dy >= FX_SIZE - 2){
                    place(tiles, FX_X + dx, FX_Y + dy, shell);
                }
            }
        }
        place(tiles, FX_X + 2, FX_Y, core, NORTH);
        place(tiles, FX_X + FX_FACTORY_OFFSET_X, FX_Y + FX_FACTORY_OFFSET_Y, smelter);

        //the dome scene: the 16x16 reference shape from task #28, powered so its
        //dome is drawn in the normal state the player reported, with one vanilla
        //factory in the interior so the top face has something under it
        for(int dx = 0; dx < DOME_SIZE; dx++){
            for(int dy = 0; dy < DOME_SIZE; dy++){
                if(dx < 2 || dy < 2 || dx >= DOME_SIZE - 2 || dy >= DOME_SIZE - 2){
                    place(tiles, DOME_X + dx, DOME_Y + dy, shell);
                }
            }
        }
        place(tiles, DOME_X + 2, DOME_Y, core, NORTH);
        place(tiles, DOME_X + DOME_FACTORY_X, DOME_Y + DOME_FACTORY_Y, factory);
        place(tiles, DOME_X + 2, DOME_Y - 1, source);
    }

    private static void place(Tiles tiles, int x, int y, Block block){
        place(tiles, x, y, block, 0);
    }

    private static void place(Tiles tiles, int x, int y, Block block, int rotation){
        tiles.get(x, y).setBlock(block, Team.sharded, rotation);
    }

    private static Block requireBlock(String name){
        Block block = Vars.content.block(name);
        require(block != null, "mod-block", name);
        return block;
    }

    // -- assertions -------------------------------------------------------

    private static void updateScenario(){
        if(tick == TICK_DUAL_FORMED){
            checkDualFormed();
            addSecondCore();
        }else if(tick == TICK_DUAL_CORE){
            checkDualCoreFailed();
            screenshot("visual-dual-core-failed");
        }else if(tick == TICK_DUAL_REMOVE){
            removeSecondCore();
        }else if(tick == TICK_DUAL_RECOVERED){
            checkDualCoreRecovered();
            screenshot("visual-dual-core-recovered");
        }else if(tick == TICK_NODE_PLACE){
            checkNodeScene();
        }else if(tick == TICK_NODE_SETTLED){
            checkNodeSettled();
        }else if(tick == TICK_BARS_SEED){
            seedLiquidBars();
        }else if(tick == TICK_BARS_CHECK){
            checkLiquidBars();
        }else if(tick == TICK_FIRST_SCREENSHOT){
            checkCoreStates();
            checkFiltersCleared();
            screenshot("visual-status-empty-filter");
        }else if(tick == TICK_CONFIGURE){
            checkFilterPanels();
            applyFilters();
        }else if(tick == TICK_SECOND_SCREENSHOT){
            checkFiltersApplied();
            screenshot("visual-status-filtered");
        }else if(tick == TICK_FX_SEED){
            seedTransferScene();
        }else if(tick == TICK_FX_ON){
            checkDomeAlignment();
            checkDomePower();
            checkTransferFx();
            screenshot("visual-transfer-fx-on");
        }else if(tick == TICK_FX_OFF){
            disableEffects();
        }else if(tick == TICK_FX_OFF_CLEAN){
            checkEffectsOff();
            screenshot("visual-transfer-fx-off");
        }else if(tick == TICK_BAR_SETUP){
            Tile tile = Vars.world.tile(DOME_X + 4, DOME_Y);
            tile.setBlock(requireBlock("integrated-factory-liquid-output-port"), Team.sharded);
            tile.build.configureAny(Liquids.ozone);
            domeCore().liquids.set(Liquids.slag, 200f);
        }else if(tick == TICK_BAR_START){
            var core = domeCore();
            slagBar = checkPanel(core, "stable", Liquids.water, Liquids.slag, Liquids.ozone).get(2);
            startTick = core.fxTick;
            rebuilds = core.barRebuilds;
        }else if(tick == TICK_BAR_END){
            var core = domeCore();
            require(core.formed && core.fxTick - startTick == 600 && core.barRebuilds == rebuilds,
                "bars-stable", "ticks=" + (core.fxTick - startTick) + " rebuilds=" + (core.barRebuilds - rebuilds));
            core.liquids.set(Liquids.slag, 100f);
            //the core divides its bar by the live per-liquid capacity, so derive
            //the expected fraction from the block instead of repeating 500-era numbers
            float expected = 100f / core.block.liquidCapacity;
            float actual = fraction(slagBar);
            require(Math.abs(actual - expected) < 0.0001f, "bars-live",
                "actual=" + actual + " expected=" + expected);
            slagBar = null;
            Vars.world.tile(DOME_X + 4, DOME_Y).build.configureAny(Liquids.oil);
        }else if(tick > TICK_BAR_END){
            checkBarChanges(tick - TICK_BAR_END);
        }
    }

    private static void checkBarChanges(int step){
        var core = domeCore();
        Tile port = Vars.world.tile(DOME_X + 4, DOME_Y);
        Tile press = Vars.world.tile(DOME_X + DOME_FACTORY_X, DOME_Y + DOME_FACTORY_Y);
        Tile factory = Vars.world.tile(DOME_X + 3, DOME_Y + 3);
        Tile corner = Vars.world.tile(DOME_X + DOME_SIZE - 1, DOME_Y + DOME_SIZE - 1);
        if(step == 1){
            checkPanel(core, "filter", Liquids.water, Liquids.slag, Liquids.oil);
            factory.setBlock(Blocks.electrolyzer, Team.sharded);
        }else if(step == 2){
            checkPanel(core, "added", Liquids.water, Liquids.slag, Liquids.oil, Liquids.ozone, Liquids.hydrogen);
            port.build.configureAny(null);
            core.liquids.set(Liquids.slag, 0f);
            core.liquids.set(Liquids.ozone, 10f);
        }else if(step == 3){
            checkPanel(core, "roles", Liquids.water, Liquids.ozone, Liquids.hydrogen);
            core.liquids.clear();
        }else if(step == 4){
            checkPanel(core, "cleared", Liquids.water, Liquids.ozone, Liquids.hydrogen);
            factory.remove();
            press.remove();
        }else if(step == 5){
            checkPanel(core, "removed");
            core.liquids.set(Liquids.slag, 200f);
        }else if(step == 6){
            checkPanel(core, "stock", Liquids.slag);
            core.liquids.clear();
            port.build.configureAny(Liquids.oil);
        }else if(step == 7){
            checkPanel(core, "empty", Liquids.oil);
            corner.remove();
        }else if(step == 8){
            require(!core.formed, "bars-gap", core.formed);
            checkPanel(core, "broken");
            corner.setBlock(requireBlock("integrated-factory-integrated-shell"), Team.sharded);
        }else if(step == 9){
            require(core.formed, "bars-reformed", core.formed);
            checkPanel(core, "restored", Liquids.oil);
            pass();
        }
    }

    /** Asserts the four core states the bar distinguishes and their reasons. */
    private static void checkCoreStates(){
        FactoryCore.FactoryCoreBuild powered = core(0);
        FactoryCore.FactoryCoreBuild unpowered = core(1);
        FactoryCore.FactoryCoreBuild failed = core(2);

        require(powered.formed && powered.powered(), "core-formed-powered",
            "formed=" + powered.formed + " powered=" + powered.powered());
        require(unpowered.formed && !unpowered.powered(), "core-formed-unpowered",
            "formed=" + unpowered.formed + " powered=" + unpowered.powered());
        require(!failed.formed && failed.failReason == FactoryStructure.FailReason.FRAME_GAP, "core-unformed",
            "formed=" + failed.formed + " reason=" + failed.failReason);

        //the fourth state of the spec: a core that belongs to no frame at all
        FactoryCore.FactoryCoreBuild detached = buildAt(DETACHED_CORE_X, DETACHED_CORE_Y,
            FactoryCore.FactoryCoreBuild.class, "factory-core-detached");
        require(!detached.formed && detached.failReason == FactoryStructure.FailReason.CORE_OFF_FRAME,
            "core-detached", "formed=" + detached.formed + " reason=" + detached.failReason);
    }

    /** The AC-16 structure with one core: its interior press must be powered. */
    private static void checkDualFormed(){
        FactoryCore.FactoryCoreBuild core = dualCore();
        require(core.formed && core.powered(), "dual-core-formed",
            "formed=" + core.formed + " powered=" + core.powered());
        require(pressStatus() > 0.001f, "dual-core-press-powered", "status=" + pressStatus());
    }

    /** Adding the second core: both cores are unformed and the press loses power. */
    private static void checkDualCoreFailed(){
        FactoryCore.FactoryCoreBuild first = dualCore();
        FactoryCore.FactoryCoreBuild second = dualSecondCore();
        require(!first.formed && first.failReason == FactoryStructure.FailReason.MULTIPLE_CORES,
            "dual-core-first-unformed", "formed=" + first.formed + " reason=" + first.failReason);
        require(!second.formed && second.failReason == FactoryStructure.FailReason.MULTIPLE_CORES,
            "dual-core-second-unformed", "formed=" + second.formed + " reason=" + second.failReason);
        require(pressStatus() <= 0.001f, "dual-core-press-stalled", "status=" + pressStatus());
    }

    /** Removing the second core: the first core forms again and the press is powered. */
    private static void checkDualCoreRecovered(){
        FactoryCore.FactoryCoreBuild core = dualCore();
        require(core.formed && core.failReason == FactoryStructure.FailReason.NONE, "dual-core-recovered",
            "formed=" + core.formed + " reason=" + core.failReason);
        require(core.powered(), "dual-core-recovered-powered", "powered=" + core.powered());
        require(pressStatus() > 0.001f, "dual-core-press-restored", "status=" + pressStatus());
    }

    /** Places the second core on the AC-16 structure's top band, facing the same interior. */
    private static void addSecondCore(){
        Block core = requireBlock("integrated-factory-factory-core");
        Vars.world.tile(DUAL_X + DUAL_SECOND_CORE_X, DUAL_Y + DUAL_SECOND_CORE_Y)
            .setBlock(core, Team.sharded, 3);
    }

    /** Removes the second core, including the whole 2x2 building. */
    private static void removeSecondCore(){
        int x = DUAL_X + DUAL_SECOND_CORE_X, y = DUAL_Y + DUAL_SECOND_CORE_Y;
        Vars.world.tile(x, y).remove();
        //The second core replaced four cells of the top shell band when placed.
        //Restore all four, otherwise the first core correctly reports FRAME_GAP.
        Block shell = requireBlock("integrated-factory-integrated-shell");
        for(int dx = 0; dx < 2; dx++){
            for(int dy = 0; dy < 2; dy++){
                place(Vars.world.tiles, x + dx, y + dy, shell);
            }
        }
    }

    /**
     * The power-node scene: a node placed outside the shell band must auto-link
     * to the core, exactly as it does for a vanilla powered factory.
     *
     * <p>The node is deliberately not placed with {@code Tile.setBlock}: that
     * path creates the building but never calls {@code Building.placed()}, and
     * the auto-link of a power node lives entirely inside
     * {@code PowerNodeBuild.placed()}. The probe therefore starts the place
     * through {@link Build#beginPlace} (the player's entry point) and finishes
     * it with {@link ConstructBlock#constructed} (the call every finished
     * construction makes). Both run the server-side code on this client,
     * because a singleplayer client is its own server.
     */
    private static void checkNodeScene(){
        FactoryCore.FactoryCoreBuild core = nodeCore();
        require(core.formed, "node-core-formed", "formed=" + core.formed);
        require(core.power != null, "node-core-power", core.power == null ? "null" : "power-module");
        require(Vars.world.build(NODE_X, NODE_Y) == null, "node-absent-before", NODE_X + "," + NODE_Y);

        placeByPlayer(requireBlock("power-node"), NODE_X, NODE_Y, Team.sharded);

        Building node = Vars.world.build(NODE_X, NODE_Y);
        require(node != null && node.power != null, "node-placed", NODE_X + "," + NODE_Y);
        require("power-node".equals(node.block.name), "node-block", node.block.name);
        checkNodeLink(core, node, "node-autolink");
    }

    /** The auto-link must survive the core's own power graph rebuild on later frames. */
    private static void checkNodeSettled(){
        FactoryCore.FactoryCoreBuild core = nodeCore();
        Building node = buildAt(NODE_X, NODE_Y, Building.class, "power-node");
        require("power-node".equals(node.block.name), "node-settled-block", node.block.name);
        checkNodeLink(core, node, "node-autolink-settled");
    }

    /** Both ends must name the other and share one graph; the core must stay at zero output. */
    private static void checkNodeLink(FactoryCore.FactoryCoreBuild core, Building node, String label){
        require(node.power.links.contains(core.pos()), label + "-link", "links=" + node.power.links);
        require(core.power.links.contains(node.pos()), label + "-back-link", "links=" + core.power.links);
        require(node.power.graph == core.power.graph, label,
            "core=" + System.identityHashCode(core.power.graph) + " node=" + System.identityHashCode(node.power.graph));
        require(core.power.graph.getLastPowerProduced() <= 0.001f, label + "-neutral",
            "produced=" + core.power.graph.getLastPowerProduced());
    }

    /** The core of the power-node scene. */
    private static FactoryCore.FactoryCoreBuild nodeCore(){
        return buildAt(NODE_STRUCTURE_X + 2, NODE_STRUCTURE_Y,
            FactoryCore.FactoryCoreBuild.class, "factory-core-node");
    }

    /**
     * Seeds two liquids of different amounts into the formed core. Unequal
     * amounts are the point: each bar has to show its own kind against the
     * per-kind capacity, which differs from the total against that capacity.
     */
    private static void seedLiquidBars(){
        FactoryCore.FactoryCoreBuild core = core(0);
        require(core.formed, "core-bars-formed", core.formed);
        core.liquids.set(Liquids.ozone, 300f);
        core.liquids.set(Liquids.hydrogen, 100f);
    }

    /** Inspect the actual labels after Arc has updated the dynamic bar names. */
    private static Seq<Bar> checkPanel(FactoryCore.FactoryCoreBuild core, String stage, Liquid... expected){
        Table table = new Table();
        core.displayBars(table);
        table.act(0f);
        Seq<Bar> rows = bars(table);
        String label = "panel-" + stage;
        boolean matches = rows.size == expected.length + 1;
        StringBuilder actual = new StringBuilder("rows=" + rows.size);
        try{
            Field name = Bar.class.getDeclaredField("name");
            name.setAccessible(true);
            for(int i = 0; i < expected.length && i + 1 < rows.size; i++){
                Liquid liquid = expected[i];
                Bar row = rows.get(i + 1);
                float ratio = fraction(row);
                actual.append(' ').append(name.get(row)).append('=').append(ratio);
                float target = core.liquids.get(liquid) / core.block.liquidCapacity;
                matches &= liquid.localizedName.equals(name.get(row)) && Math.abs(ratio - target) < 0.0001f;
            }
        }catch(ReflectiveOperationException error){
            throw new AssertionError("cannot read Bar.name", error);
        }
        require(matches, label, actual);
        return rows;
    }

    private static void checkLiquidBars(){
        FactoryCore.FactoryCoreBuild core = core(0);

        Seq<String> keys = barKeys(core.block);
        require(!keys.contains("liquid"), "core-bars-no-generic-liquid", keys);
        require(keys.contains("health"), "core-bars-health", keys);

        Seq<Bar> bars = checkPanel(core, "original", Liquids.water, Liquids.ozone, Liquids.hydrogen);
        float total = core.liquids.get(Liquids.water) + core.liquids.get(Liquids.ozone) + core.liquids.get(Liquids.hydrogen);

        //unequal kinds: no per-kind bar can be showing the total ratio instead
        float totalRatio = total / core.block.liquidCapacity;
        float largestGap = 0f;
        for(int i = 1; i < bars.size; i++){
            largestGap = Math.max(largestGap, Math.abs(fraction(bars.get(i)) - totalRatio));
        }
        require(largestGap > 0.05f, "core-bars-not-total",
            "largest-gap=" + largestGap + " total=" + totalRatio);
    }

    /** The block's registered bar keys, read from the protected map so the key name itself is observable. */
    private static Seq<String> barKeys(Block block){
        try{
            Field field = Block.class.getDeclaredField("barMap");
            field.setAccessible(true);
            OrderedMap<?, ?> map = (OrderedMap<?, ?>)field.get(block);
            Seq<String> keys = new Seq<>();
            for(Object key : map.orderedKeys()){
                keys.add(String.valueOf(key));
            }
            return keys;
        }catch(ReflectiveOperationException error){
            throw new AssertionError("cannot read barMap actual=" + error);
        }
    }

    /** The bars of a table and its nested groups, in insertion order. */
    private static Seq<Bar> bars(Element element){
        Seq<Bar> out = new Seq<>();
        collectBars(element, out);
        return out;
    }

    private static void collectBars(Element element, Seq<Bar> out){
        if(element instanceof Bar bar) out.add(bar);
        if(element instanceof Group group){
            for(Element child : group.getChildren()){
                collectBars(child, out);
            }
        }
    }

    /** The ratio a bar draws; the panel asserts per-liquid ratios through it. */
    private static float fraction(Bar bar){
        try{
            Field field = Bar.class.getDeclaredField("fraction");
            field.setAccessible(true);
            return ((Floatp)field.get(bar)).get();
        }catch(ReflectiveOperationException error){
            throw new AssertionError("cannot read Bar.fraction actual=" + error);
        }
    }

    /**
     * Places a block through the game's own placement path, so that
     * {@code placed()} runs. The probe must not call {@code placed()} by hand,
     * and {@code Tile.setBlock} does not call it at all.
     */
    private static void placeByPlayer(Block block, int x, int y, Team team){
        require(!Vars.headless, "placement-client", Vars.headless);
        require(Vars.net.server() || !Vars.net.active(), "placement-local-server", "active=" + Vars.net.active());
        require(Build.validPlace(block, team, x, y, 0), "placement-valid", block.name + "@" + x + "," + y);

        //the player's entry point: starts a construction on the tile
        Build.beginPlace(null, block, team, x, y, 0, null);
        Tile tile = Vars.world.tile(x, y);
        require(tile.build instanceof ConstructBlock.ConstructBuild, "placement-construct",
            tile.build == null ? "null" : tile.build.block.name);

        //the call a finished construction makes: it fires the build event and
        //runs placed() on the real building
        ConstructBlock.constructed(tile, block, null, (byte)0, team, null);
        require(tile.build != null && tile.build.block == block, "placement-finished",
            tile.build == null ? "null" : tile.build.block.name);
    }

    private static float pressStatus(){
        Building press = buildAt(DUAL_X + DUAL_PRESS_X, DUAL_Y + DUAL_PRESS_Y, Building.class,
            "multi-press-dual");
        require("multi-press".equals(press.block.name), "multi-press-dual-block", press.block.name);
        require(press.power != null, "multi-press-dual-power", "null");
        return press.power.status;
    }

    /** An unconfigured output port must show the cross marker. */
    private static void checkFiltersCleared(){
        require(itemOutput(0).filter == null, "filter-icons-empty",
            "item=" + name(itemOutput(0).filter) + " liquid=" + name(liquidOutput(0).filter));
        require(liquidOutput(0).filter == null, "filter-icons-empty-liquid", name(liquidOutput(0).filter));
    }

    /**
     * The port panel lists what the vanilla selection table offers in this
     * world: every unlocked item of the current planet, except the ones the
     * game hides from content selection. Counting the panel's item buttons is
     * the only way to observe the table, because it never enters a stage here.
     */
    private static void checkFilterPanels(){
        ItemOutputPort.ItemOutputPortBuild itemPort = itemOutput(0);
        LiquidOutputPort.LiquidOutputPortBuild liquidPort = liquidOutput(0);

        //opening the panel is what a player does by tapping the port; the fragment
        //calls buildConfiguration, so this is the same entry point as the count below
        BlockConfigFragment config = Vars.control.input.config;
        config.showConfig(itemPort);
        require(config.isShown() && config.getSelected() == itemPort, "filter-panel-items",
            config.isShown() ? "shown" : "hidden");
        config.hideConfig();
        config.showConfig(liquidPort);
        require(config.isShown() && config.getSelected() == liquidPort, "filter-panel-liquids",
            config.isShown() ? "shown" : "hidden");
        config.hideConfig();

        Table itemTable = new Table();
        itemPort.buildConfiguration(itemTable);
        int itemRows = countButtons(itemTable);
        int itemTotal = Vars.content.items().size;
        int itemHidden = Vars.content.items().count(Item::isHidden);
        int itemOffPlanet = Vars.content.items().count(
            entry -> !entry.isHidden() && !entry.isOnPlanet(Vars.state.getPlanet()));
        int itemExpected = selectableCount(Vars.content.items());
        requireRows(itemRows == itemExpected, "filter-ui-items", itemRows, itemExpected, itemTotal, itemHidden,
            itemOffPlanet);
        //the vanilla table skips hidden content and content of other planets; the
        //accounting keeps that difference visible instead of hiding it in the count
        require(itemRows + itemHidden + itemOffPlanet == itemTotal, "filter-ui-items-accounted",
            itemRows + "+" + itemHidden + "+" + itemOffPlanet + " total=" + itemTotal);

        Table liquidTable = new Table();
        liquidPort.buildConfiguration(liquidTable);
        int liquidRows = countButtons(liquidTable);
        int liquidTotal = Vars.content.liquids().size;
        int liquidHidden = Vars.content.liquids().count(Liquid::isHidden);
        int liquidOffPlanet = Vars.content.liquids().count(
            entry -> !entry.isHidden() && !entry.isOnPlanet(Vars.state.getPlanet()));
        int liquidExpected = selectableCount(Vars.content.liquids());
        requireRows(liquidRows == liquidExpected, "filter-ui-liquids", liquidRows, liquidExpected, liquidTotal,
            liquidHidden, liquidOffPlanet);
        require(liquidRows + liquidHidden + liquidOffPlanet == liquidTotal, "filter-ui-liquids-accounted",
            liquidRows + "+" + liquidHidden + "+" + liquidOffPlanet + " total=" + liquidTotal);
    }

    /** Applies a selection over the same config channel the panel uses, then clears it again. */
    private static void applyFilters(){
        ItemOutputPort.ItemOutputPortBuild itemPort = itemOutput(0);
        LiquidOutputPort.LiquidOutputPortBuild liquidPort = liquidOutput(0);

        itemPort.configureAny(Items.copper);
        require(itemPort.config() == Items.copper, "filter-applied", name(itemPort.config()));
        liquidPort.configureAny(Liquids.water);
        require(liquidPort.config() == Liquids.water, "filter-applied-liquid", name(liquidPort.config()));

        //a cleared filter is the second filter state the icon code has to draw
        itemPort.configureAny(null);
        require(itemPort.config() == null, "filter-cleared", name(itemPort.config()));
        itemPort.configureAny(Items.copper);
        require(itemPort.config() == Items.copper, "filter-reapplied", name(itemPort.config()));

        //the runner compares the rendered tile outlines in the two status
        //screenshots: the filter must only change the transparent centre
        Log.info("[probe] FILTER_PORTS item=@,@ liquid=@,@",
            itemPort.x, itemPort.y, liquidPort.x, liquidPort.y);
    }

    /** The configured icons are the ones the second screenshot must render. */
    private static void checkFiltersApplied(){
        require(itemOutput(0).filter == Items.copper, "filter-icons-configured", name(itemOutput(0).filter));
        require(liquidOutput(0).filter == Liquids.water, "filter-icons-configured-liquid",
            name(liquidOutput(0).filter));
    }

    // -- transfer effects -------------------------------------------------

    /**
     * Fills the transfer scene so both directions have a real move: the core
     * hands copper to the idle smelter, and the smelter hands its alloy back.
     * The effects setting is switched on here through the game's own setting,
     * because {@code Renderer.update()} re-reads it every frame.
     */
    private static void seedTransferScene(){
        FactoryCore.FactoryCoreBuild core = fxCore();
        require(core.formed, "transfer-fx-formed", "formed=" + core.formed + " reason=" + core.failReason);

        core.items.set(Items.copper, 200);
        fxFactory().items.set(Items.surgeAlloy, 300);

        Core.settings.put("effects", true);
        Vars.renderer.enableEffects = true;

        //Effect.create clips against the camera, so the scene has to be in view
        if(Core.camera != null){
            Core.camera.position.set(core.x, core.y);
        }
    }

    /**
     * The transfer effects themselves: task #28 splits the two directions, so
     * the feed is proven by live vanilla {@code itemTransfer} particles and the
     * collect by live {@code collectRay} beams, both in the same client process.
     * The three counters have to be non-zero too.
     */
    private static void checkTransferFx(){
        FactoryCore.FactoryCoreBuild core = fxCore();
        int transfers = countEffects(mindustry.content.Fx.itemTransfer);
        int rays = countEffects(integratedfactory.content.Fx.collectRay);
        require(Vars.renderer.enableEffects && transfers > 0 && rays > 0, "transfer-fx-present",
            "effects=" + Vars.renderer.enableEffects + " itemTransfer=" + transfers + " ray=" + rays);

        require(core.feedFxEmissions > 0 && core.collectFxEmissions > 0 && core.ambientFxEmissions > 0,
            "transfer-fx-counter", "feed=" + core.feedFxEmissions + " collect=" + core.collectFxEmissions
                + " ambient=" + core.ambientFxEmissions);

        //the runner turns these world-pixel centres into the two regions it compares
        logGeometry(core, fxFactory());
    }

    /**
     * The dome's two rectangles have to sit exactly on the structure: the outer
     * one on the shell band's outer edge, the inner one on the interior's
     * boundary (the frame is {@link FactoryStructure#thickness} tiles thick).
     *
     * <p>The expected numbers are the <em>visible</em> tile edges, not the tile
     * coordinate: Mindustry draws a tile's sprite centred on
     * {@code (tile.x * tilesize, tile.y * tilesize)} — {@code Block.offset} is
     * zero for odd sizes, {@code Tile.drawx()} adds it to {@code x * tilesize},
     * and {@code Tile.getBounds()} spans {@code x * tilesize - tilesize / 2}.
     * The shell band's outer visible edge is therefore
     * {@code (boundsX - 0.5f) * tilesize}. Both sets of numbers are read from
     * {@link StructureDome}'s own geometry methods, so the probe and the
     * renderer cannot drift apart, and the same bounds are logged as
     * {@code [probe] DOME} so the runner can compare them with the rendered
     * pixels (the pixel assertion lives in
     * {@code verification/lib/client_visual.py}).
     */
    private static void checkDomeAlignment(){
        FactoryCore.FactoryCoreBuild core = domeCore();
        require(core.formed, "dome-align-formed", "formed=" + core.formed);

        float ts = Vars.tilesize;
        int x = core.boundsX, y = core.boundsY, w = core.boundsWidth, h = core.boundsHeight;
        int thickness = FactoryStructure.thickness;

        //the runner measures the rendered frame against the shell sprites of
        //this scene; it needs the bounds in tiles and the world-pixel rectangle
        //the renderer actually used
        Log.info("[probe] DOME tilesize=@ bounds=@,@,@,@ thickness=@ outer=@,@,@,@ inner=@,@,@,@",
            ts, x, y, w, h, thickness,
            StructureDome.outerLeft(core), StructureDome.outerBottom(core),
            StructureDome.outerRight(core), StructureDome.outerTop(core),
            StructureDome.innerLeft(core), StructureDome.innerBottom(core),
            StructureDome.innerRight(core), StructureDome.innerTop(core));

        requireGeometry("dome-align-outer",
            new float[]{StructureDome.outerLeft(core), StructureDome.outerBottom(core),
                StructureDome.outerRight(core), StructureDome.outerTop(core)},
            new float[]{(x - 0.5f) * ts, (y - 0.5f) * ts,
                (x + w - 0.5f) * ts, (y + h - 0.5f) * ts});

        requireGeometry("dome-align-inner",
            new float[]{StructureDome.innerLeft(core), StructureDome.innerBottom(core),
                StructureDome.innerRight(core), StructureDome.innerTop(core)},
            new float[]{(x - 0.5f + thickness) * ts, (y - 0.5f + thickness) * ts,
                (x + w - 0.5f - thickness) * ts, (y + h - 0.5f - thickness) * ts});
    }

    /**
     * The dome's power contract: a fully powered scene draws at full alpha, an
     * unpowered formed scene draws nothing, and the alpha multiplier is the
     * satisfaction itself. The pixel half of the contract (the yellow hue) is
     * checked by the runner on the effects-on frame.
     */
    private static void checkDomePower(){
        FactoryCore.FactoryCoreBuild powered = domeCore();
        FactoryCore.FactoryCoreBuild unpowered = core(1);
        float full = StructureDome.powerFraction(powered);
        float none = StructureDome.powerFraction(unpowered);

        require(full > 0.99f, "dome-power-full", "fraction=" + full);
        require(StructureDome.visible(powered), "dome-visible-powered", "fraction=" + full);
        require(none <= 0.001f, "dome-power-none", "fraction=" + none);
        require(!StructureDome.visible(unpowered), "dome-hidden-unpowered", "fraction=" + none);
        require(Math.abs(StructureDome.intensity(0f)) < 0.001f
                && Math.abs(StructureDome.intensity(0.5f) - 0.5f) < 0.001f
                && Math.abs(StructureDome.intensity(1f) - 1f) < 0.001f,
            "dome-power-scale", "intensity(0/0.5/1)=" + StructureDome.intensity(0f) + "/"
                + StructureDome.intensity(0.5f) + "/" + StructureDome.intensity(1f));

        Log.info("[probe] DOME power full=@ none=@ colour=@", full, none, Pal.accent);
    }

    /**
     * Compares the four edges of one dome rectangle with the structure's own
     * geometry. A pass prints both sides; a failure names every edge that is
     * off by more than the tolerance instead of only the first one.
     */
    private static void requireGeometry(String label, float[] actual, float[] expected){
        String[] edges = {"left", "bottom", "right", "top"};
        StringBuilder mismatch = new StringBuilder();
        boolean fits = true;

        for(int i = 0; i < edges.length; i++){
            if(Math.abs(actual[i] - expected[i]) > GEOMETRY_TOLERANCE){
                fits = false;
                mismatch.append(edges[i]).append(" actual=").append(actual[i])
                    .append(" expected=").append(expected[i]).append("; ");
            }
        }

        if(!fits) throw new AssertionError(label + " " + mismatch);

        Log.info("[probe] CHECK @ PASS actual=@ expected=@", label, edgeList(actual), edgeList(expected));
    }

    /** Formats the four edges of a rectangle for a probe log line. */
    private static String edgeList(float[] values){
        return "left=" + values[0] + " bottom=" + values[1] + " right=" + values[2] + " top=" + values[3];
    }

    /** Logs the world-pixel centres the runner's pixel regions are built from. */
    private static void logGeometry(Building core, Building factory){
        Log.info("[probe] GEOMETRY map=@x@ tilesize=@ core=@,@ factory=@,@",
            Vars.world.width(), Vars.world.height(), Vars.tilesize,
            Math.round(core.x), Math.round(core.y), Math.round(factory.x), Math.round(factory.y));
    }

    /** Switches the game's effects setting off and snapshots the counters. */
    private static void disableEffects(){
        //both the setting and the field: the setting is what stays off across
        //frames, the field is what the draw code of this frame reads
        Core.settings.put("effects", false);
        Vars.renderer.enableEffects = false;

        FactoryCore.FactoryCoreBuild core = fxCore();
        fxOffFeed = core.feedFxEmissions;
        fxOffCollect = core.collectFxEmissions;
        fxOffAmbient = core.ambientFxEmissions;
    }

    /**
     * After the effects setting is off and every lifetime has run out, no
     * transfer, ray or ambient effect may be alive and the counters may not
     * have moved. Together with the runner's pixel comparison this is the
     * "switch effects off and everything new disappears" assertion.
     */
    private static void checkEffectsOff(){
        FactoryCore.FactoryCoreBuild core = fxCore();
        int alive = countEffects(mindustry.content.Fx.itemTransfer)
            + countEffects(integratedfactory.content.Fx.collectRay)
            + countEffects(integratedfactory.content.Fx.coreAmbient);

        require(!Vars.renderer.enableEffects && alive == 0, "transfer-fx-off-clean",
            "effects=" + Vars.renderer.enableEffects + " alive=" + alive);
        require(core.feedFxEmissions == fxOffFeed && core.collectFxEmissions == fxOffCollect
                && core.ambientFxEmissions == fxOffAmbient, "transfer-fx-off-counter",
            "feed=" + core.feedFxEmissions + "/" + fxOffFeed + " collect=" + core.collectFxEmissions + "/"
                + fxOffCollect + " ambient=" + core.ambientFxEmissions + "/" + fxOffAmbient);
    }

    /** How many live effect states of one effect the client currently holds. */
    private static int countEffects(Effect effect){
        int[] count = {0};
        Groups.effect.each(state -> {
            if(state.effect == effect) count[0]++;
        });
        return count[0];
    }

    /** The core of the transfer scene. */
    private static FactoryCore.FactoryCoreBuild fxCore(){
        return buildAt(FX_X + 2, FX_Y, FactoryCore.FactoryCoreBuild.class, "factory-core-transfer");
    }

    /** The idle smelter inside the transfer scene. */
    private static Building fxFactory(){
        return buildAt(FX_X + FX_FACTORY_OFFSET_X, FX_Y + FX_FACTORY_OFFSET_Y, Building.class, "smelter-transfer");
    }

    /** The core of the 16x16 dome scene. */
    private static FactoryCore.FactoryCoreBuild domeCore(){
        return buildAt(DOME_X + 2, DOME_Y, FactoryCore.FactoryCoreBuild.class, "factory-core-dome");
    }

    // -- helpers ----------------------------------------------------------

    private static FactoryCore.FactoryCoreBuild core(int index){
        return buildAt(ORIGINS[index][0] + 2, ORIGINS[index][1],
            FactoryCore.FactoryCoreBuild.class, "factory-core");
    }

    private static FactoryCore.FactoryCoreBuild dualCore(){
        return buildAt(DUAL_X + 2, DUAL_Y, FactoryCore.FactoryCoreBuild.class, "factory-core-dual");
    }

    private static FactoryCore.FactoryCoreBuild dualSecondCore(){
        return buildAt(DUAL_X + DUAL_SECOND_CORE_X, DUAL_Y + DUAL_SECOND_CORE_Y,
            FactoryCore.FactoryCoreBuild.class, "factory-core-dual-second");
    }

    private static ItemOutputPort.ItemOutputPortBuild itemOutput(int index){
        return buildAt(ORIGINS[index][0] + OFFSET_ITEM_OUTPUT, ORIGINS[index][1],
            ItemOutputPort.ItemOutputPortBuild.class, "item-output-port");
    }

    private static LiquidOutputPort.LiquidOutputPortBuild liquidOutput(int index){
        return buildAt(ORIGINS[index][0] + OFFSET_LIQUID_OUTPUT, ORIGINS[index][1],
            LiquidOutputPort.LiquidOutputPortBuild.class, "liquid-output-port");
    }

    private static <T extends Building> T buildAt(int x, int y, Class<T> type, String label){
        Building build = Vars.world.build(x, y);
        require(build != null, label + "-exists", x + "," + y);
        require(type.isInstance(build), label + "-type", build.block.name);
        return type.cast(build);
    }

    private static int selectableCount(Seq<? extends UnlockableContent> entries){
        int count = 0;
        for(UnlockableContent entry : entries){
            if(entry.unlockedNow() && entry.isOnPlanet(Vars.state.getPlanet()) && !entry.isHidden()){
                count++;
            }
        }
        return count;
    }

    private static int countButtons(Element element){
        int count = element instanceof ImageButton ? 1 : 0;
        if(element instanceof Group group){
            for(Element child : group.getChildren()){
                count += countButtons(child);
            }
        }
        return count;
    }

    private static void screenshot(String label){
        require(!Vars.headless && Vars.renderer != null, "renderer", Vars.renderer);
        require(Boolean.getBoolean(SCREENSHOT_PROPERTY), "screenshot-enabled", SCREENSHOT_PROPERTY);
        Log.info("[probe] ACTION screenshot=@ tick=@", label, tick);
        //the PNG write is asynchronous; the runner waits for the file before it accepts it
        Vars.renderer.takeMapScreenshot();
    }

    private static void pass(){
        finished = true;
        running = false;
        Log.info("[probe] scenario=@ state=COMPLETE tick=@", scenario, tick);
        //the client stays alive for the asynchronous screenshot write; the runner owns shutdown
    }

    private static void fail(Throwable error){
        finished = true;
        running = false;
        Log.err("[probe] state=FAILED scenario=" + scenario + " tick=" + tick, error);
    }

    private static String name(UnlockableContent content){
        return content == null ? "null" : content.name;
    }

    private static void require(boolean condition, String label, Object actual){
        if(!condition) throw new AssertionError(label + " actual=" + actual);
        Log.info("[probe] CHECK @ PASS actual=@", label, actual);
    }

    private static void requireRows(boolean condition, String label, int rows, int expected, int total, int hidden,
        int offPlanet){
        if(!condition) throw new AssertionError(label + " actual=" + rows + " expected=" + expected);
        Log.info("[probe] CHECK @ PASS actual=@ expected=@ content-total=@ hidden=@ off-planet=@",
            label, rows, expected, total, hidden, offPlanet);
    }
}
