package integratedfactory.content;

import integratedfactory.world.blocks.integrated.*;
import mindustry.content.Items;
import mindustry.content.Planets;
import mindustry.type.Category;
import mindustry.world.Block;

import static mindustry.type.ItemStack.with;

public class Blocks{
    public static Block integratedShell, integratedShellLarge, factoryCore,
        itemInputPort, itemOutputPort, liquidInputPort, liquidOutputPort;

    public static void load(){
        integratedShell = new IntegratedShell("integrated-shell"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 8, Items.thorium, 8));
            health = 300;
            alwaysUnlocked = true;
        }};

        //four cells of the 1x1 shell: same category and unlock, four times the
        //health, and the same solid, insulated, non-logistics behavior
        integratedShellLarge = new IntegratedShell("integrated-shell-large"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 12, Items.thorium, 12));
            health = 1200;
            alwaysUnlocked = true;
            size = 2;
        }};

        factoryCore = new FactoryCore("factory-core"){{
            requirements(Category.crafting, with(Items.silicon, 60, Items.surgeAlloy, 60));
            health = 600;
            alwaysUnlocked = true;
        }};

        itemInputPort = new ItemInputPort("item-input-port"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 10, Items.thorium, 10));
            health = 200;
            alwaysUnlocked = true;
        }};

        itemOutputPort = new ItemOutputPort("item-output-port"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 10, Items.thorium, 10));
            health = 200;
            alwaysUnlocked = true;
        }};

        liquidInputPort = new LiquidInputPort("liquid-input-port"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 10, Items.thorium, 10));
            health = 200;
            alwaysUnlocked = true;
        }};

        liquidOutputPort = new LiquidOutputPort("liquid-output-port"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 10, Items.thorium, 10));
            health = 200;
            alwaysUnlocked = true;
        }};

        //Visibility is normally inferred from requirements; pin both planets so
        //the build menu does not lose either one when a cost changes.
        Block[] blocks = {integratedShell, integratedShellLarge, factoryCore,
            itemInputPort, itemOutputPort, liquidInputPort, liquidOutputPort};
        for(Block block : blocks){
            block.shownPlanets.add(Planets.serpulo);
            block.shownPlanets.add(Planets.erekir);
        }
    }
}
