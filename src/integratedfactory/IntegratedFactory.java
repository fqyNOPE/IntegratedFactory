package integratedfactory;

import arc.util.Log;
import integratedfactory.clientprobe.VisualProbe;
import integratedfactory.content.Blocks;
import integratedfactory.world.blocks.integrated.StructureInvalidation;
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

    @Override
    public void init(){
        StructureInvalidation.install();
        //no-op unless -Dmod.probe.scenario is set, so a normal game and the
        //headless harness never start the client probe
        VisualProbe.install();
    }
}
