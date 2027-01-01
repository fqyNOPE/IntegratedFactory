package integratedfactory.content;

import integratedfactory.world.blocks.integrated.*;
import mindustry.content.Items;
import mindustry.content.Planets;
import mindustry.content.TechTree.TechNode;
import mindustry.type.Category;
import mindustry.type.Planet;
import mindustry.world.Block;

import static mindustry.type.ItemStack.with;

public class Blocks{
    public static Block integratedShell, integratedShellLarge, factoryCore,
        itemInputPort, itemOutputPort, liquidInputPort, liquidOutputPort;

    public static void load(){
        integratedShell = new IntegratedShell("integrated-shell"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 8, Items.thorium, 8));
            health = 300;
        }};

        //four cells of the 1x1 shell: same category and unlock, four times the
        //health, and the same solid, insulated, non-logistics behavior
        integratedShellLarge = new IntegratedShell("integrated-shell-large"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 12, Items.thorium, 12));
            health = 1200;
            size = 2;
        }};

        factoryCore = new FactoryCore("factory-core"){{
            requirements(Category.crafting, with(Items.silicon, 60, Items.surgeAlloy, 60));
            health = 600;
        }};

        itemInputPort = new ItemInputPort("item-input-port"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 10, Items.thorium, 10));
            health = 200;
        }};

        itemOutputPort = new ItemOutputPort("item-output-port"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 10, Items.thorium, 10));
            health = 200;
        }};

        liquidInputPort = new LiquidInputPort("liquid-input-port"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 10, Items.thorium, 10));
            health = 200;
        }};

        liquidOutputPort = new LiquidOutputPort("liquid-output-port"){{
            requirements(Category.crafting, with(Items.surgeAlloy, 10, Items.thorium, 10));
            health = 200;
        }};

        //Visibility is normally inferred from requirements; pin both planets so
        //the build menu does not lose either one when a cost changes.
        Block[] blocks = {integratedShell, integratedShellLarge, factoryCore,
            itemInputPort, itemOutputPort, liquidInputPort, liquidOutputPort};
        for(Block block : blocks){
            block.shownPlanets.add(Planets.serpulo);
            block.shownPlanets.add(Planets.erekir);
        }

        addTechTree(Planets.serpulo, blocks);
        addTechTree(Planets.erekir, blocks);
    }

    private static void addTechTree(Planet planet, Block[] blocks){
        TechNode root = planet.techTree;
        if(root == null) throw new IllegalStateException("Missing tech tree root for " + planet.name);

        //Leave researchCost unset so TechNode uses the default formula. Inheriting
        //the root also applies Erekir's default research multipliers.
        TechNode core = new TechNode(root, factoryCore, factoryCore.researchRequirements());
        for(Block block : blocks){
            if(block != factoryCore){
                new TechNode(core, block, block.researchRequirements());
            }
        }
    }
}
