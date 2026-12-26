package integratedfactory.verification;

import arc.util.serialization.*;
import mindustry.*;
import mindustry.ctype.*;
import mindustry.game.*;
import mindustry.gen.*;
import mindustry.type.*;
import mindustry.world.*;

import java.lang.reflect.*;

/**
 * Reads and writes the observable state of a {@link Building} for the headless
 * verification fixture. The fixture drives this class from
 * {@code verification/lib/fixture.py}; every value it exposes is read from the
 * live world, never from a cached copy.
 *
 * <p>The JSON shape is the contract used by the Python cases:
 * <pre>
 * {
 *   "block": "integrated-factory-factory-core", "size": 2, "team": "sharded",
 *   "rotation": 0, "health": 600.0, "maxHealth": 600.0, "enabled": true,
 *   "hasItems": true, "items": {"copper": 7}, "itemsTotal": 7,
 *   "hasLiquids": true, "liquids": {"water": 12.5},
 *   "liquidCurrent": "water", "liquidAmount": 12.5,
 *   "hasPower": true, "power": {"status": 0.5, "graph": 123456789},
 *   "fields": {"formed": true}
 * }
 * </pre>
 */
final class BuildingState{
    private BuildingState(){
    }

    /** Serializes the building; {@code fields} are extra public fields requested by the case. */
    static Jval read(Building build, String[] fields){
        Jval out = Jval.newObject();
        out.put("block", build.block.name);
        out.put("size", build.block.size);
        out.put("team", build.team.name);
        out.put("rotation", build.rotation);
        out.put("health", build.health);
        out.put("maxHealth", build.maxHealth);
        out.put("enabled", build.enabled);

        out.put("hasItems", build.items != null);
        if(build.items != null){
            Jval items = Jval.newObject();
            for(Item item : Vars.content.items()){
                int amount = build.items.get(item);
                if(amount > 0){
                    items.put(item.name, amount);
                }
            }
            out.put("items", items);
            out.put("itemsTotal", build.items.total());
        }

        out.put("hasLiquids", build.liquids != null);
        if(build.liquids != null){
            Jval liquids = Jval.newObject();
            for(Liquid liquid : Vars.content.liquids()){
                float amount = build.liquids.get(liquid);
                if(amount > 0f){
                    liquids.put(liquid.name, amount);
                }
            }
            out.put("liquids", liquids);
            out.put("liquidCurrent", build.liquids.current() == null ? "" : build.liquids.current().name);
            out.put("liquidAmount", build.liquids.currentAmount());
        }

        out.put("hasPower", build.block.hasPower);
        if(build.power != null){
            Jval power = Jval.newObject();
            power.put("status", build.power.status);
            //identity of the graph object, so cases can compare "same graph" without shipping a graph id API
            power.put("graph", build.power.graph == null ? -1 : System.identityHashCode(build.power.graph));
            out.put("power", power);
        }

        if(fields != null && fields.length > 0){
            Jval values = Jval.newObject();
            for(String name : fields){
                Field field = field(build.getClass(), name);
                if(field == null){
                    throw new IllegalArgumentException("no field \"" + name + "\" on building " + build.block.name);
                }
                values.put(name, convert(readField(field, build)));
            }
            out.put("fields", values);
        }
        return out;
    }

    /** Applies item, liquid, power and custom-field state from the request object. */
    static void write(Building build, JsonValue request){
        JsonValue items = request.get("items");
        if(items != null){
            if(build.items == null) throw new IllegalStateException("block " + build.block.name + " has no item module");
            for(JsonValue child = items.child; child != null; child = child.next){
                Item item = requireContent(ContentType.item, child.name);
                build.items.set(item, child.asInt());
            }
        }

        JsonValue liquids = request.get("liquids");
        if(liquids != null){
            if(build.liquids == null) throw new IllegalStateException("block " + build.block.name + " has no liquid module");
            for(JsonValue child = liquids.child; child != null; child = child.next){
                Liquid liquid = requireContent(ContentType.liquid, child.name);
                build.liquids.set(liquid, child.asFloat());
            }
        }

        JsonValue power = request.get("power");
        if(power != null){
            if(build.power == null) throw new IllegalStateException("block " + build.block.name + " has no power module");
            build.power.status = power.asFloat();
        }

        JsonValue fields = request.get("fields");
        if(fields != null){
            for(JsonValue child = fields.child; child != null; child = child.next){
                writeField(build, child.name, child);
            }
        }
    }

    /** Writes one public (or otherwise reachable) field by name. */
    static void writeField(Building build, String name, JsonValue value){
        Field field = field(build.getClass(), name);
        if(field == null) throw new IllegalArgumentException("no field \"" + name + "\" on building " + build.block.name);
        Object converted = convertFor(field.getType(), value);
        try{
            field.setAccessible(true);
            field.set(build, converted);
        }catch(ReflectiveOperationException e){
            throw new IllegalArgumentException("cannot write field \"" + name + "\": " + e);
        }
    }

    static Object readField(Field field, Building build){
        try{
            field.setAccessible(true);
            return field.get(build);
        }catch(ReflectiveOperationException e){
            throw new IllegalArgumentException("cannot read field \"" + field.getName() + "\": " + e);
        }
    }

    static Field field(Class<?> type, String name){
        Class<?> current = type;
        while(current != null && current != Object.class){
            try{
                return current.getDeclaredField(name);
            }catch(NoSuchFieldException ignored){
                current = current.getSuperclass();
            }
        }
        return null;
    }

    /** Converts a field value into JSON; containers are converted element by element. */
    static Jval convert(Object value){
        if(value == null) return Jval.NULL;
        if(value instanceof Boolean bool) return bool ? Jval.TRUE : Jval.FALSE;
        if(value instanceof Byte || value instanceof Short || value instanceof Integer || value instanceof Long){
            return Jval.valueOf(((Number)value).longValue());
        }
        if(value instanceof Float || value instanceof Double){
            return Jval.valueOf(((Number)value).doubleValue());
        }
        if(value instanceof String text) return Jval.valueOf(text);
        if(value instanceof Enum<?> enumValue) return Jval.valueOf(enumValue.name());
        if(value instanceof Team team) return Jval.valueOf(team.name);
        if(value instanceof MappableContent content) return Jval.valueOf(content.name);
        if(value instanceof Building building){
            //Membership lists are exposed by tile anchor, so a case can compare
            //which building joined or left without an identity-hash guess.
            return Jval.valueOf(building.tile == null
                ? "building:" + building.block.name
                : "tile:" + building.tile.x + "," + building.tile.y);
        }
        if(value instanceof Iterable<?> iterable){
            Jval array = Jval.newArray();
            int index = 0;
            for(Object element : iterable){
                if(index++ >= 64) break;
                array.add(convert(element));
            }
            return array;
        }
        if(value.getClass().isArray()){
            Jval array = Jval.newArray();
            int length = Math.min(Array.getLength(value), 64);
            for(int i = 0; i < length; i++){
                array.add(convert(Array.get(value, i)));
            }
            return array;
        }
        return Jval.valueOf(String.valueOf(value));
    }

    /** Converts a JSON value into the Java type of the target field. */
    static Object convertFor(Class<?> type, JsonValue value){
        if(value == null || value.isNull()) return null;
        if(type == boolean.class || type == Boolean.class) return value.asBoolean();
        if(type == byte.class || type == Byte.class) return (byte)value.asLong();
        if(type == short.class || type == Short.class) return (short)value.asLong();
        if(type == int.class || type == Integer.class) return (int)value.asLong();
        if(type == long.class || type == Long.class) return value.asLong();
        if(type == float.class || type == Float.class) return value.asFloat();
        if(type == double.class || type == Double.class) return (double)value.asFloat();
        if(type == String.class) return value.asString();
        if(type.isEnum()){
            @SuppressWarnings({"unchecked", "rawtypes"})
            Object result = Enum.valueOf((Class<? extends Enum>)type, value.asString());
            return result;
        }
        Content content = contentForType(type, value.asString());
        if(content != null) return content;
        if(type == Team.class){
            for(Team team : Team.all){
                if(team.name.equals(value.asString())) return team;
            }
            throw new IllegalArgumentException("unknown team: " + value.asString());
        }
        throw new IllegalArgumentException("cannot write a value of type " + type.getName());
    }

    static Content contentForType(Class<?> type, String name){
        if(type == Item.class) return requireContent(ContentType.item, name);
        if(type == Liquid.class) return requireContent(ContentType.liquid, name);
        if(type == Block.class) return requireContent(ContentType.block, name);
        if(type == UnitType.class) return requireContent(ContentType.unit, name);
        if(type == StatusEffect.class) return requireContent(ContentType.status, name);
        return null;
    }

    static <T extends MappableContent> T requireContent(ContentType type, String name){
        T content = Vars.content.getByName(type, name);
        if(content == null) throw new IllegalArgumentException("unknown " + type.name() + ": " + name);
        return content;
    }

    /** Resolves a config value for {@code Building.configureAny}: a named item, liquid or block. */
    static Object configValue(JsonValue request){
        String kind = request.getString("kind", "item");
        String name = request.getString("name", null);
        if(name == null) throw new IllegalArgumentException("config needs a name");
        ContentType type = switch(kind){
            case "item" -> ContentType.item;
            case "liquid" -> ContentType.liquid;
            case "block" -> ContentType.block;
            case "unit" -> ContentType.unit;
            case "status" -> ContentType.status;
            default -> throw new IllegalArgumentException("unknown content kind: " + kind);
        };
        return requireContent(type, name);
    }
}
