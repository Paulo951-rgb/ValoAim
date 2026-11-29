using UnrealBuildTool;

public class ValoAimBridge : ModuleRules
{
    public ValoAimBridge(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new string[]
        {
            "Core", "CoreUObject", "Engine", "InputCore", "NetCore",
            "HTTPServer", "Json", "JsonUtilities", "DeveloperSettings"
        });
    }
}
