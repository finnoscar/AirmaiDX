using System;
using System.IO;
using System.Runtime.InteropServices;
using MelonLoader;

[assembly: MelonInfo(typeof(AirmaiHttpBridge), "Airmai HTTP Compatibility", "0.1.0", "AirmaiDX")]
public sealed class AirmaiHttpBridge : MelonMod {
    [DllImport(@"C:\AirmaiWinHttp.dll",ExactSpelling=true)]
    static extern bool InstallHttpCompatibility();

    public override void OnInitializeMelon() {
        if(!File.Exists(@"C:\AirmaiDX\Package\Sinmai_Data\Plugins\chimelib_dll.dll")) return;
        try {
            LoggerInstance.Msg(InstallHttpCompatibility()
                ? "WinHTTP version compatibility installed" : "WinHTTP import unavailable");
        } catch(Exception error) {
            LoggerInstance.Warning("WinHTTP compatibility unavailable: " + error.GetType().Name);
        }
    }
}
