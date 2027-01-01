package integratedfactory;

import arc.util.Log;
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
        installClientProbe();
    }

    /**
     * Loads the test-only visual probe reflectively so release JARs can omit it.
     * The lookup is skipped unless a probe scenario was explicitly requested.
     */
    private static void installClientProbe(){
        if(System.getProperty("mod.probe.scenario") == null) return;

        try{
            Class.forName("integratedfactory.clientprobe.VisualProbe")
                    .getMethod("install")
                    .invoke(null);
        }catch(ClassNotFoundException error){
            Log.info("Skipping client probe: not bundled in this build.");
        }catch(ReflectiveOperationException error){
            throw new RuntimeException("Failed to install the client probe.", error);
        }
    }
}
