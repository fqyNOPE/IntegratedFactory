package integratedfactory.verification;

import arc.*;
import arc.backend.headless.*;
import arc.files.*;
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
import mindustry.ui.*;
import mindustry.world.*;
import mindustry.world.blocks.ConstructBlock;

import java.io.*;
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
        }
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
