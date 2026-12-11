package integratedfactory;

import arc.util.Log;
import integratedfactory.content.Blocks;
import mindustry.mod.Mod;

public class IntegratedFactory extends Mod{

    public IntegratedFactory(){
        Log.info("Loaded IntegratedFactory constructor.");
    }

    @Override
    public void loadContent(){
        Blocks.load();
        Log.info("Loaded Integrated Factory content.");
    }
}
