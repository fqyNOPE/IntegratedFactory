package integratedfactory.verification;

import arc.*;
import arc.backend.headless.*;
import arc.files.*;
import arc.math.Mathf;
import arc.util.*;
import arc.util.serialization.*;
import mindustry.*;
import mindustry.content.*;
import mindustry.core.*;
import mindustry.core.GameState.*;
import mindustry.ctype.*;
import mindustry.game.*;
import mindustry.gen.*;
import mindustry.io.*;
import mindustry.mod.*;
import mindustry.net.*;
import mindustry.type.*;
import mindustry.ui.*;
import mindustry.world.*;
import mindustry.world.blocks.ConstructBlock;
import mindustry.world.meta.*;

import java.io.*;
import java.lang.reflect.*;
import java.nio.charset.StandardCharsets;

/**
 * Headless verification server for the Integrated Factory mod.
 *
 * <p>Boots the real Mindustry server runtime (Arc headless backend) with this
 * mod loaded from {@code <cwd>/config/mods/}, then serves newline-delimited JSON
 * commands on stdin and answers them on stdout. The Python fixture in
 * {@code verification/lib/fixture.py} is the only client; one process serves
 * every case of one fixture run, so cases do not start their own game process.
 *
 * <p>Commands: {@code blocks}, {@code content}, {@code reset}, {@code place},
 * {@code canPlace}, {@code beginPlace}, {@code finishPlace}, {@code remove},
 * {@code tick}, {@code read}, {@code set}, {@code config}, {@code boost},
 * {@code rotate}, {@code decideStructure}, {@code structureProbe},
 * {@code structureReference}, {@code structureProduction}, {@code collectCandidates},
 * {@code save}, {@code load}, {@code quit}.
 * Responses are one line prefixed with {@code @@RSP@@ }; the one-time boot line
 * is prefixed with {@code @@READY@@ }.
 */
public class HeadlessServer implements ApplicationListener{
    static final String READY_PREFIX = "@@READY@@ ";
    static final String RESPONSE_PREFIX = "@@RSP@@ ";

    static BufferedReader input;
    static PrintStream output;
    static boolean running = true;
    static long totalTicks = 0;

    public static void main(String[] args){
        Log.useColors = false;
        Vars.loadLogger();
        try{
            input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
            output = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
            new HeadlessApplication(new HeadlessServer(), throwable -> {
                throwable.printStackTrace();
                System.exit(1);
            });
        }catch(Throwable throwable){
            throwable.printStackTrace();
            System.exit(1);
        }
    }

    @Override
    public void init(){
        try{
            bootstrap();
            emitReady();
            serve();
            System.exit(0);
        }catch(Throwable throwable){
            throwable.printStackTrace();
            System.exit(1);
        }
    }

    @Override
    public void update(){
        //ticks are driven synchronously by the "tick" command, not by the app loop
    }

    /** Boots content and mods; mirrors the order documented in mindustry-verify/references/headless.md. */
    static void bootstrap(){
        Core.settings.setDataDirectory(Core.files.local("config"));
        Vars.loadLocales = false;
        Vars.headless = true;

        Vars.loadSettings();
        Vars.init();
        Vars.net = new Net(null);

        UI.loadColors();
        Fonts.loadContentIconsHeadless();

        Vars.content.createBaseContent();
        Vars.mods.loadScripts();
        Vars.content.createModContent();
        Vars.content.init();
        Vars.mods.loadModPatches();

        if(Vars.mods.hasContentErrors()){
            throw new IllegalStateException("mod content loading reported errors");
        }

        //same order as the dedicated server: create the logic loop, then let mods register
        //their listeners in Mod.init(); later tasks hook structure/power updates there
        Vars.logic = new Logic();
        Time.setDeltaProvider(() -> 1f);
        Vars.mods.eachClass(Mod::init);
    }

    static void emitReady(){
        Jval ready = Jval.newObject();
        ready.put("modCount", modBlockCount());
        ready.put("modBlocks", modBlockNames());
        ready.put("totalBlocks", Vars.content.blocks().size);
        ready.put("version", Version.buildString());
        output.println(READY_PREFIX + ready);
        output.flush();
    }

    static void serve(){
        while(running){
            String line;
            try{
                line = input.readLine();
            }catch(IOException error){
                break;
            }
            if(line == null) break;
            line = line.trim();
            if(line.isEmpty()) continue;
            handle(line);
            output.flush();
        }
    }

    static void handle(String line){
        JsonValue request;
        try{
            request = new JsonReader().parse(line);
        }catch(Throwable error){
            respondError(0, "malformed json: " + error.getMessage());
            return;
        }

        long id = request.get("id") == null ? 0L : request.get("id").asLong();
        String command = request.getString("cmd", "");
        try{
            Jval response = dispatch(command, request);
            response.put("id", id);
            response.put("ok", true);
            output.println(RESPONSE_PREFIX + response);
        }catch(Throwable error){
            respondError(id, error.getClass().getSimpleName() + ": " + error.getMessage());
        }
    }

    static void respondError(long id, String message){
        Jval response = Jval.newObject();
        response.put("id", id);
        response.put("ok", false);
        response.put("error", message);
        output.println(RESPONSE_PREFIX + response);
        output.flush();
    }

    static Jval dispatch(String command, JsonValue request){
        switch(command){
            case "blocks" -> {
                Jval response = Jval.newObject();
                response.put("modCount", modBlockCount());
                response.put("modBlocks", modBlockNames());
                response.put("totalBlocks", Vars.content.blocks().size);
                response.put("contentErrors", Vars.mods.hasContentErrors());
                return response;
            }
            case "content" -> {
                return lookupContent(request);
            }
            case "techTree" -> {
                return techTree();
            }
            case "reset" -> {
                return reset(request);
            }
            case "place" -> {
                return place(request);
            }
            case "canPlace" -> {
                return canPlace(request);
            }
            case "beginPlace" -> {
                return beginPlace(request);
            }
            case "finishPlace" -> {
                return finishPlace(request);
            }
            case "remove" -> {
                return remove(request);
            }
            case "tick" -> {
                return tick(request);
            }
            case "read" -> {
                return read(request);
            }
            case "set" -> {
                return set(request);
            }
            case "config" -> {
                return configure(request);
            }
            case "boost" -> {
                return boost(request);
            }
            case "rotate" -> {
                return rotate(request);
            }
            case "decideStructure" -> {
                return decideStructure(request);
            }
            case "structureProbe" -> {
                return structureProbe(request);
            }
            case "structureReference" -> {
                return structureCandidates(request, true);
            }
            case "structureProduction" -> {
                return structureCandidates(request, false);
            }
            case "collectCandidates" -> {
                return collectCandidates(request);
            }
            case "save" -> {
                return save(request);
            }
            case "load" -> {
                return loadSave(request);
            }
            case "quit" -> {
                running = false;
                return Jval.newObject();
            }
            default -> throw new IllegalArgumentException("unknown command: " + command);
        }
    }

    /** Replaces the world with a blank map and puts the state into play. */
    static Jval reset(JsonValue request){
        int width = request.getInt("width", 48);
        int height = request.getInt("height", 48);
        if(width <= 0 || height <= 0 || width > 1024 || height > 1024){
            throw new IllegalArgumentException("invalid map size: " + width + "x" + height);
        }

        Vars.logic.reset();
        Vars.world.resize(width, height);
        Vars.world.beginMapLoad();
        Vars.world.tiles.fill();
        Vars.world.endMapLoad();

        Vars.state.set(State.playing);
        Vars.state.rules.canGameOver = false;
        Vars.state.rules.waves = false;
        Vars.state.rules.infiniteResources = true;
        Vars.state.rules.limitMapArea = false;
        Vars.state.rules.borderDarkness = false;
        Time.setDeltaProvider(() -> 1f);

        Jval response = Jval.newObject();
        response.put("width", width);
        response.put("height", height);
        return response;
    }

    static Jval place(JsonValue request){
        int x = request.getInt("x", -1);
        int y = request.getInt("y", -1);
        String name = request.getString("block", null);
        if(name == null) throw new IllegalArgumentException("place needs a block name");
        Block block = Vars.content.block(name);
        if(block == null) throw new IllegalArgumentException("unknown block: " + name);

        Tile tile = tile(x, y);
        tile.setBlock(block, team(request.getString("team", "sharded")), request.getInt("rotation", 0));

        Jval response = Jval.newObject();
        response.put("block", block.name);
        response.put("size", block.size);
        if(tile.build != null){
            response.put("centerX", tile.build.tile.x);
            response.put("centerY", tile.build.tile.y);
        }
        return response;
    }

    /** Reads the same public placement validation a player, builder or schematic plan uses. */
    static Jval canPlace(JsonValue request){
        Block block = requiredBlock(request);
        Team team = team(request.getString("team", "sharded"));
        int x = request.getInt("x", -1);
        int y = request.getInt("y", -1);
        int rotation = request.getInt("rotation", 0);
        boolean valid = Build.validPlace(block, team, x, y, rotation);

        Jval response = Jval.newObject();
        response.put("valid", valid);
        response.put("block", block.name);
        response.put("team", team.name);
        return response;
    }

    /**
     * Starts a normal placement through {@link Build#beginPlace}, which runs
     * {@link Build#validPlace} and creates the real ConstructBlock. With
     * {@code finish} set, completes that already-started construction through
     * the vanilla ConstructBlock completion method.
     */
    static Jval beginPlace(JsonValue request){
        Block block = requiredBlock(request);
        Team team = team(request.getString("team", "sharded"));
        int x = request.getInt("x", -1);
        int y = request.getInt("y", -1);
        int rotation = request.getInt("rotation", 0);
        Tile tile = tile(x, y);
        Build.beginPlace(null, block, team, x, y, rotation, null);
        boolean started = tile.build instanceof ConstructBlock.ConstructBuild build && build.current == block;
        boolean finish = request.get("finish") != null && request.get("finish").asBoolean();

        Jval response = placementResult(tile, block, team);
        response.put("started", started);
        if(started && finish){
            response.put("finished", finishPlace(tile, block));
        }
        return response;
    }

    /** Completes a pending ConstructBlock the game already accepted, as its builder would on progress reaching 1. */
    static Jval finishPlace(JsonValue request){
        Block block = requiredBlock(request);
        Team team = team(request.getString("team", "sharded"));
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        boolean finished = finishPlace(tile, block);

        Jval response = placementResult(tile, block, team);
        response.put("finished", finished);
        return response;
    }

    static boolean finishPlace(Tile tile, Block block){
        if(!(tile.build instanceof ConstructBlock.ConstructBuild build)
            || build.current != block
            || !(build.wasConstructing || build.previous != build.current || build.progress < 1f)) return false;
        int rotation = tile.build.rotation;
        Team team = tile.team();
        ConstructBlock.constructFinish(tile, block, null, (byte)rotation, team, null);
        if(tile.build == null || tile.build.block != block) return false;
        tile.build.placed();
        return true;
    }

    static Jval placementResult(Tile tile, Block block, Team team){
        Jval response = Jval.newObject();
        response.put("block", block.name);
        response.put("team", team.name);
        response.put("tileBlock", tile.block().name);
        response.put("hasBuilding", tile.build != null);
        return response;
    }

    static Block requiredBlock(JsonValue request){
        String name = request.getString("block", null);
        if(name == null) throw new IllegalArgumentException("placement needs a block name");
        Block block = Vars.content.block(name);
        if(block == null) throw new IllegalArgumentException("unknown block: " + name);
        return block;
    }

    static Jval remove(JsonValue request){
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        String previous = tile.block().name;
        boolean hadBuilding = tile.build != null;
        tile.remove();

        Jval response = Jval.newObject();
        response.put("previousBlock", previous);
        response.put("hadBuilding", hadBuilding);
        return response;
    }

    static Jval tick(JsonValue request){
        int count = request.getInt("count", 1);
        if(count < 0 || count > 100000){
            throw new IllegalArgumentException("invalid tick count: " + count);
        }
        for(int i = 0; i < count; i++){
            Vars.logic.update();
        }
        totalTicks += count;

        Jval response = Jval.newObject();
        response.put("ticks", count);
        response.put("totalTicks", totalTicks);
        return response;
    }

    static Jval read(JsonValue request){
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        Jval response = Jval.newObject();
        response.put("block", tile.block().name);
        response.put("hasBuilding", tile.build != null);
        if(tile.build != null){
            response.put("centerX", tile.build.tile.x);
            response.put("centerY", tile.build.tile.y);
            JsonValue fieldsValue = request.get("fields");
            String[] fields = fieldsValue == null ? new String[0] : fieldsValue.asStringArray();
            response.put("building", BuildingState.read(tile.build, fields));
        }
        return response;
    }

    static Jval set(JsonValue request){
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        Building build = tile.build;
        if(build == null){
            throw new IllegalArgumentException("no building at (" + tile.x + "," + tile.y + ")");
        }
        BuildingState.write(build, request);
        return Jval.newObject();
    }

    static Jval configure(JsonValue request){
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        Building build = tile.build;
        if(build == null){
            throw new IllegalArgumentException("no building at (" + tile.x + "," + tile.y + ")");
        }
        Object value = BuildingState.configValue(request);
        build.configureAny(value);
        return Jval.newObject();
    }

    /**
     * Applies the game's real overdrive entry point to one building, exactly as
     * an overdrive projector would: {@link Building#applyBoost(float, float)}.
     * The verification harness never writes the private time fields itself; it
     * only asks for a boost and reports the live scale the game then exposes.
     */
    static Jval boost(JsonValue request){
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        Building build = tile.build;
        if(build == null){
            throw new IllegalArgumentException("no building at (" + tile.x + "," + tile.y + ")");
        }
        float intensity = request.get("intensity") == null ? 2f : request.get("intensity").asFloat();
        float duration = request.get("duration") == null ? 60f : request.get("duration").asFloat();
        float before = build.timeScale();
        build.applyBoost(intensity, duration);

        Jval response = Jval.newObject();
        response.put("block", build.block.name);
        response.put("intensity", intensity);
        response.put("duration", duration);
        response.put("timeScaleBefore", before);
        response.put("timeScale", build.timeScale());
        return response;
    }

    /**
     * Changes the live rotation of an existing building in place. No tile is
     * replaced and no block is re-placed; the mod observes the new rotation
     * through its normal update and invalidation path.
     */
    static Jval rotate(JsonValue request){
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        Building build = tile.build;
        if(build == null){
            throw new IllegalArgumentException("no building at (" + tile.x + "," + tile.y + ")");
        }
        int rotation = Mathf.mod(request.getInt("rotation", 0), 4);
        int before = build.rotation;
        build.rotation = rotation;

        Jval response = Jval.newObject();
        response.put("block", build.block.name);
        response.put("previousRotation", before);
        response.put("rotation", build.rotation);
        return response;
    }

    /**
     * Evaluates the candidate ownership decision without constructing a world.
     * Each candidate carries a legal ring count, a preferred legal ring and the
     * rings its arrow side faces into; the production decision code resolves
     * ambiguity, ownership conflicts and non-facing results from those inputs.
     */
    static Jval decideStructure(JsonValue request){
        JsonValue candidates = request.get("candidates");
        if(candidates == null) throw new IllegalArgumentException("decideStructure needs candidates");
        try{
            //The mod JAR is loaded by the mod class loader, not the harness class
            //path; resolve the production decision class through a real loaded
            //mod block so both copies cannot diverge.
            ClassLoader loader = Vars.content.block("integrated-factory-factory-core")
                .getClass().getClassLoader();
            Class<?> structureClass = loader.loadClass(
                "integratedfactory.world.blocks.integrated.FactoryStructure");
            Class<?> ringClass = loader.loadClass(
                "integratedfactory.world.blocks.integrated.FactoryStructure$Ring");
            Class<?> infoClass = loader.loadClass(
                "integratedfactory.world.blocks.integrated.FactoryStructure$CandidateInfo");
            Constructor<?> ringConstructor = ringClass.getConstructor(
                int.class, int.class, int.class, int.class);
            Class<?> ringArrayClass = Array.newInstance(ringClass, 0).getClass();
            Class<?> infoArrayClass = Array.newInstance(infoClass, 0).getClass();
            Method makeCandidates = structureClass.getMethod(
                "candidates", int.class, ringClass, ringArrayClass);
            Method decideAll = structureClass.getMethod("decideAll", infoArrayClass);

            int count = 0;
            for(JsonValue ignored = candidates.child; ignored != null; ignored = ignored.next) count++;
            Object infos = Array.newInstance(infoClass, count);
            int index = 0;
            for(JsonValue candidate = candidates.child; candidate != null; candidate = candidate.next){
                int legalCount = candidate.getInt("legalCount", 0);
                int[] preferred = ringValues(candidate.get("preferredLegal"));
                Object preferredRing = preferred == null ? null : ringConstructor.newInstance(
                    preferred[0], preferred[1], preferred[2], preferred[3]);
                JsonValue facing = candidate.get("facing");
                int facingCount = 0;
                if(facing != null){
                    for(JsonValue ignored = facing.child; ignored != null; ignored = ignored.next) facingCount++;
                }
                Object rings = Array.newInstance(ringClass, facingCount);
                int ringIndex = 0;
                if(facing != null){
                    for(JsonValue ring = facing.child; ring != null; ring = ring.next){
                        int[] values = ringValues(ring);
                        if(values == null) throw new IllegalArgumentException("ring needs [x,y,width,height]");
                        Array.set(rings, ringIndex++, ringConstructor.newInstance(
                            values[0], values[1], values[2], values[3]));
                    }
                }
                Array.set(infos, index++, makeCandidates.invoke(null, legalCount, preferredRing, rings));
            }

            Object results = decideAll.invoke(null, infos);
            Jval response = Jval.newObject();
            Jval out = Jval.newArray();
            int resultCount = Array.getLength(results);
            for(int i = 0; i < resultCount; i++){
                Object result = Array.get(results, i);
                Jval entry = Jval.newObject();
                entry.put("decided", result != null);
                if(result != null){
                    Class<?> resultClass = result.getClass();
                    entry.put("formed", resultClass.getField("formed").getBoolean(result));
                    entry.put("failReason", String.valueOf(resultClass.getField("reason").get(result)));
                    entry.put("x", resultClass.getField("x").getInt(result));
                    entry.put("y", resultClass.getField("y").getInt(result));
                    entry.put("width", resultClass.getField("width").getInt(result));
                    entry.put("height", resultClass.getField("height").getInt(result));
                }
                out.add(entry);
            }
            response.put("results", out);
            return response;
        }catch(ReflectiveOperationException error){
            throw new IllegalStateException("cannot run FactoryStructure decision", error);
        }
    }

    /**
     * Reads the runtime-only structure counters of one core through the mod's
     * read-only test bridge. This command changes no game state.
     */
    static Jval structureProbe(JsonValue request){
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        Building build = tile.build;
        if(build == null){
            throw new IllegalArgumentException("no building at (" + tile.x + "," + tile.y + ")");
        }
        try{
            //The mod JAR is loaded by the mod class loader, not the harness class
            //path; resolve the production bridge through a real loaded mod block.
            ClassLoader loader = Vars.content.block("integrated-factory-factory-core")
                .getClass().getClassLoader();
            Class<?> bridgeClass = loader.loadClass(
                "integratedfactory.world.blocks.integrated.StructureProbeBridge");
            Method countersMethod = bridgeClass.getMethod("counters", Building.class);
            int[] values = (int[])countersMethod.invoke(null, build);
            String[] names = {
                "scanCount", "componentScans", "componentBfsVisits",
                "geometryCandidatesChecked", "prefixCellsBuilt",
                "ringObjectsCreated", "nestingTilesRead", "crossComponentScans",
                "facingGeometryChecked", "otherLegalGeometryChecked",
                "failureGeometryChecked", "workspacePrefixCapacity"
            };
            if(values == null || values.length != names.length){
                throw new IllegalStateException("structure probe bridge returned an unexpected shape");
            }
            Jval counters = Jval.newObject();
            for(int i = 0; i < names.length; i++){
                counters.put(names[i], values[i]);
            }
            Jval response = Jval.newObject();
            response.put("counters", counters);
            return response;
        }catch(ReflectiveOperationException error){
            throw new IllegalStateException("cannot read structure probe bridge", error);
        }
    }

    /**
     * Reads one candidate snapshot (complete reference or production tiered)
     * through the mod's read-only bridge. This command changes no game state.
     */
    static Jval structureCandidates(JsonValue request, boolean reference){
        Tile tile = tile(request.getInt("x", -1), request.getInt("y", -1));
        Building build = tile.build;
        if(build == null){
            throw new IllegalArgumentException("no building at (" + tile.x + "," + tile.y + ")");
        }
        try{
            ClassLoader loader = Vars.content.block("integrated-factory-factory-core")
                .getClass().getClassLoader();
            Class<?> bridgeClass = loader.loadClass(
                "integratedfactory.world.blocks.integrated.StructureProbeBridge");
            Method candidateMethod = bridgeClass.getMethod(
                reference ? "referenceCandidates" : "productionCandidates", Building.class);
            int[] values = (int[])candidateMethod.invoke(null, build);
            if(values == null || values.length != 30){
                throw new IllegalStateException("structure candidate bridge returned an unexpected shape");
            }
            return candidateResponse(values);
        }catch(ReflectiveOperationException error){
            throw new IllegalStateException("cannot read structure candidate bridge", error);
        }
    }

    /**
     * Feeds synthetic candidate rows through the production collector and
     * returns the same candidate shape as the read-only snapshots. This tests
     * the collector's allocation behavior without constructing a world.
     */
    static Jval collectCandidates(JsonValue request){
        JsonValue candidates = request.get("candidates");
        int count = 0;
        if(candidates != null){
            for(JsonValue ignored = candidates.child; ignored != null; ignored = ignored.next) count++;
        }
        int[][] rows = new int[count][5];
        int index = 0;
        if(candidates != null){
            for(JsonValue candidate = candidates.child; candidate != null; candidate = candidate.next){
                rows[index][0] = candidate.getInt("x", 0);
                rows[index][1] = candidate.getInt("y", 0);
                rows[index][2] = candidate.getInt("width", 0);
                rows[index][3] = candidate.getInt("height", 0);
                String mode = candidate.getString("mode", "legal");
                rows[index][4] = switch(mode){
                    case "legal" -> 0;
                    case "facing" -> 1;
                    case "facing-domain" -> 2;
                    case "other-legal" -> 3;
                    default -> throw new IllegalArgumentException("unknown candidate collection mode: " + mode);
                };
                index++;
            }
        }
        try{
            ClassLoader loader = Vars.content.block("integrated-factory-factory-core")
                .getClass().getClassLoader();
            Class<?> bridgeClass = loader.loadClass(
                "integratedfactory.world.blocks.integrated.StructureProbeBridge");
            Method collectMethod = bridgeClass.getMethod("collectCandidates", int[][].class);
            int[] values = (int[])collectMethod.invoke(null, (Object)rows);
            if(values == null || values.length != 30){
                throw new IllegalStateException("structure candidate bridge returned an unexpected shape");
            }
            return candidateResponse(values);
        }catch(ReflectiveOperationException error){
            throw new IllegalStateException("cannot run structure candidate collector", error);
        }
    }

    static Jval candidateResponse(int[] values){
        Jval candidate = Jval.newObject();
        candidate.put("legalCount", values[0]);
        candidate.put("facingCount", values[1]);
        int index = 2;
        String[] ringNames = {"preferredLegal", "preferredFacing", "firstFacing", "secondFacing"};
        for(String name : ringNames){
            if(values[index] != 0){
                Jval ring = Jval.newArray();
                ring.add(values[index + 1]);
                ring.add(values[index + 2]);
                ring.add(values[index + 3]);
                ring.add(values[index + 4]);
                candidate.put(name, ring);
            }else{
                candidate.put(name, Jval.NULL);
            }
            index += 5;
        }
        boolean hasFailure = values[index] != 0;
        candidate.put("hasFailure", hasFailure);
        String[] reasons = {
            "NONE", "SIZE_OUT_OF_RANGE", "FRAME_GAP", "MULTIPLE_CORES",
            "INTERIOR_BLOCK", "CORE_OFF_FRAME", "NOT_FACING_INSIDE",
            "AMBIGUOUS_SPACE", "NESTED_FACTORY"
        };
        int reason = values[index + 1];
        if(hasFailure && reason >= 0 && reason < reasons.length){
            candidate.put("failureReason", reasons[reason]);
        }else{
            candidate.put("failureReason", Jval.NULL);
        }
        candidate.put("failureX", values[index + 2]);
        candidate.put("failureY", values[index + 3]);
        candidate.put("failureWidth", values[index + 4]);
        candidate.put("failureHeight", values[index + 5]);
        candidate.put("failureScore", values[index + 6]);
        candidate.put("ringsCreated", values[index + 7]);
        Jval response = Jval.newObject();
        response.put("candidate", candidate);
        return response;
    }

    static int[] ringValues(JsonValue value){
        if(value == null || value.isNull()) return null;
        JsonValue x = value.child;
        if(x == null || x.next == null || x.next.next == null || x.next.next.next == null){
            throw new IllegalArgumentException("ring needs [x,y,width,height]");
        }
        return new int[]{x.asInt(), x.next.asInt(), x.next.next.asInt(), x.next.next.next.asInt()};
    }

    /** Resolves a content name without throwing, so a case can assert a lookup is null. */
    static Jval lookupContent(JsonValue request){
        String kind = request.getString("kind", "block");
        String name = request.getString("name", null);
        if(name == null) throw new IllegalArgumentException("content needs a name");
        ContentType type = switch(kind){
            case "block" -> ContentType.block;
            case "item" -> ContentType.item;
            case "liquid" -> ContentType.liquid;
            case "unit" -> ContentType.unit;
            default -> throw new IllegalArgumentException("unknown content kind: " + kind);
        };

        MappableContent found = Vars.content.getByName(type, name);
        Jval response = Jval.newObject();
        response.put("kind", type.name());
        response.put("name", name);
        response.put("found", found != null);
        if(found != null){
            response.put("resolved", found.name);
            if(found instanceof UnlockableContent content){
                Jval shownPlanets = Jval.newArray();
                for(Planet planet : content.shownPlanets){
                    shownPlanets.add(planet.name);
                }
                response.put("shownPlanets", shownPlanets);
                response.put("onSerpulo", content.isOnPlanet(Planets.serpulo));
                response.put("onErekir", content.isOnPlanet(Planets.erekir));
            }
            if(found instanceof Block block){
                response.put("rotate", block.rotate);
                response.put("rotateDraw", block.rotateDraw);
                response.put("rotateDrawEditor", block.rotateDrawEditor);
                response.put("drawArrow", block.drawArrow);
                response.put("quickRotate", block.quickRotate);
                response.put("buildVisibility", block.buildVisibility == BuildVisibility.shown ? "shown" : "other");
                response.put("alwaysUnlocked", block.alwaysUnlocked);
                response.put("researchCost", block.researchCost == null ? Jval.NULL : itemStacks(block.researchCost));
                response.put("researchCostMultiplier", block.researchCostMultiplier);
                Jval researchCostMultipliers = Jval.newObject();
                for(Item item : block.researchCostMultipliers.keys()){
                    researchCostMultipliers.put(item.name, block.researchCostMultipliers.get(item, 1f));
                }
                response.put("researchCostMultipliers", researchCostMultipliers);
                response.put("researchRequirements", itemStacks(block.researchRequirements()));
                Jval requirements = Jval.newArray();
                for(ItemStack stack : block.requirements){
                    Jval requirement = Jval.newObject();
                    requirement.put("item", stack.item.name);
                    requirement.put("amount", stack.amount);
                    requirement.put("onSerpulo", stack.item.isOnPlanet(Planets.serpulo));
                    requirement.put("onErekir", stack.item.isOnPlanet(Planets.erekir));
                    requirements.add(requirement);
                }
                response.put("requirements", requirements);
            }
        }
        return response;
    }

    static Jval itemStacks(ItemStack[] stacks){
        Jval out = Jval.newArray();
        for(ItemStack stack : stacks){
            Jval entry = Jval.newObject();
            entry.put("item", stack.item.name);
            entry.put("amount", stack.amount);
            out.add(entry);
        }
        return out;
    }

    /** Snapshots every tech node so cases can assert parent links and effective costs. */
    static Jval techTree(){
        Jval nodes = Jval.newArray();
        for(TechTree.TechNode node : TechTree.all){
            Jval entry = Jval.newObject();
            entry.put("content", node.content.name);
            if(node.parent == null) entry.put("parent", Jval.NULL);
            else entry.put("parent", node.parent.content.name);
            if(node.rootNode == null) entry.put("root", Jval.NULL);
            else entry.put("root", node.rootNode.content.name);
            if(node.rootNode == null || node.rootNode.name == null) entry.put("rootName", Jval.NULL);
            else entry.put("rootName", node.rootNode.name);
            if(node.planet == null) entry.put("planet", Jval.NULL);
            else entry.put("planet", node.planet.name);
            Jval researchCostMultipliers = Jval.newObject();
            if(node.researchCostMultipliers != null){
                for(Item item : node.researchCostMultipliers.keys()){
                    researchCostMultipliers.put(item.name, node.researchCostMultipliers.get(item, 1f));
                }
            }
            entry.put("researchCostMultipliers", researchCostMultipliers);
            entry.put("requirements", itemStacks(node.requirements));
            nodes.add(entry);
        }
        Jval response = Jval.newObject();
        response.put("nodes", nodes);
        return response;
    }

    /**
     * Writes the current world to {@code <cwd>/<name>.msav} with the game's own
     * save writer. The file stays on disk so a case can reload it in the same
     * process and compare the observable state before and after.
     */
    static Jval save(JsonValue request){
        String name = request.getString("name", "verification");
        Fi file = Core.files.local(name + ".msav");
        SaveIO.write(file);

        Jval response = Jval.newObject();
        response.put("name", name);
        response.put("path", file.file().getAbsolutePath());
        response.put("size", file.length());
        return response;
    }

    /**
     * Reloads the save written by {@link #save(JsonValue)} through the game's own
     * save reader, then starts play. Reloading replaces every building, so the
     * case must read state again instead of keeping old snapshots.
     */
    static Jval loadSave(JsonValue request){
        String name = request.getString("name", "verification");
        Fi file = Core.files.local(name + ".msav");
        if(!file.exists()) throw new IllegalArgumentException("no save file: " + file.file().getAbsolutePath());

        SaveIO.load(file);
        //SaveIO.load resets the game state to menu; start play again so updateTile runs
        Vars.logic.play();

        Jval response = Jval.newObject();
        response.put("name", name);
        response.put("width", Vars.world.width());
        response.put("height", Vars.world.height());
        response.put("state", Vars.state.getState().name());
        return response;
    }

    static Tile tile(int x, int y){
        Tile tile = Vars.world.tile(x, y);
        if(tile == null) throw new IllegalArgumentException("tile out of bounds: (" + x + "," + y + ")");
        return tile;
    }

    static Team team(String name){
        for(Team team : Team.all){
            if(team.name.equalsIgnoreCase(name)) return team;
        }
        throw new IllegalArgumentException("unknown team: " + name);
    }

    static int modBlockCount(){
        int count = 0;
        for(Block block : Vars.content.blocks()){
            if(block.minfo.mod != null) count++;
        }
        return count;
    }

    static Jval modBlockNames(){
        Jval names = Jval.newArray();
        for(Block block : Vars.content.blocks()){
            if(block.minfo.mod != null) names.add(block.name);
        }
        return names;
    }
}
