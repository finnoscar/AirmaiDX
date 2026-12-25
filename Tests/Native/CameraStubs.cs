// Minimal API doubles for the camera adapter. No device, game or engine needed.
using System;
using System.Collections.Generic;
using System.Reflection;
using System.Reflection.Emit;
using UnityEngine;

namespace MelonLoader {
    [AttributeUsage(AttributeTargets.Assembly)]
    public class MelonInfoAttribute:Attribute { public MelonInfoAttribute(Type t,string n,string v,string a){} }
    public class MelonMod {
        public virtual void OnInitializeMelon(){}
        public virtual void OnUpdate(){}
        public virtual void OnApplicationQuit(){}
    }
    public static class MelonLogger {
        public static void Msg(string text){}
        public static void Warning(string text){ Console.WriteLine(text); }
    }
}
namespace HarmonyLib {
    public class CodeInstruction { public OpCode opcode; public object operand; }
    public class HarmonyMethod { public HarmonyMethod(MethodInfo method){} }
    public class Harmony {
        public static readonly List<string> Targets=new List<string>();
        public static string Fail;
        public Harmony(string id){}
        public void Patch(MethodInfo target,HarmonyMethod prefix=null,HarmonyMethod postfix=null,HarmonyMethod transpiler=null) {
            if(target.Name==Fail) throw new NotSupportedException();
            Targets.Add(target.DeclaringType.Name+"."+target.Name);
        }
        public void UnpatchSelf(){ Targets.Clear(); }
    }
}
namespace UnityEngine {
    public class Object { public bool destroyed; public static void Destroy(Object value){ value.destroyed=true; } }
    public class Texture:Object {}
    public struct Color32 { public byte r,g,b,a; }
    public enum TextureFormat { RGBA32 }
    public class Texture2D:Texture {
        public Color32[] pixels;
        public Texture2D(int width,int height,TextureFormat format,bool mipMaps){ pixels=new Color32[width*height]; }
        public void SetPixels32(Color32[] data){ Array.Copy(data,pixels,pixels.Length); }
        public void Apply(bool mipMaps){}
    }
    public class WebCamTexture:Texture {
        public WebCamTexture(int width,int height){}
        public bool isPlaying {get;private set;}
        public bool didUpdateThisFrame {get {return isPlaying;}}
        public void Play(){ isPlaying=true; }
        public void Pause(){ isPlaying=false; }
        public void Stop(){ isPlaying=false; }
        public Color32[] GetPixels32(Color32[] target){ return target; }
        public Color32[] GetPixels32(){ return null; }
    }
    public static class Time { public static int frameCount; public static float realtimeSinceStartup; }
}
namespace UnityEngine.UI { public class RawImage { public Texture texture {get;set;} } }

namespace Manager {
    public struct CameraParameter { public int Width,Height; }
    public class CameraManager {
#if SCANNER
        public enum CameraTypeEnum { Chime,Photo,None }
        public static CameraParameter QrCameraParam=new CameraParameter{Width=640,Height=480};
#else
        public enum CameraTypeEnum { Photo,None }
#endif
        public enum CameraProcEnum { None,Bad,Good }
        public static CameraParameter GameCameraParam=new CameraParameter{Width=1280,Height=960};
        const int Count=(int)CameraTypeEnum.None;
        readonly WebCamTexture[] _webcamtex=new WebCamTexture[Count];
        public WebCamTexture[] Outputs {get {return _webcamtex;}}
        public static int[] DeviceId=new int[Count];
        public static string[] DeviceName=new string[Count];
        public static CameraTypeEnum[] CameraTypes=new CameraTypeEnum[Count];
        public bool[] isAvailableCamera=new bool[Count];
        public CameraProcEnum[] cameraProcMode=new CameraProcEnum[Count];
        public static bool IsReady;
        public string Message;
        void Reset(){} void CameraInitialize(){} void IsPlayingPhotoCamera(){} void PlayPhotoCamera(){}
        void PlayPhotoOnly(){} void PausePhoto(){} void StopPhoto(){} void Get(){}
    }
    public class WebCamManager {
        void IsPlaying(){} void Play(){} void PlayOnly(){} void Pause(){} void Stop(){} void TakeGamePicture(){}
    }
    public struct GamePhotoConteiner { void CopyColor(){} }
#if SCANNER
    public class ChimeDevice { void BeginScan(){} void EndScan(){} void GetDecodeStrings(){} void IsReady(){} void HasError(){} }
    public class ChimeReaderManager { void IsPlaying(){} void Play(){} void PlayOnly(){} void Pause(){} void Stop(){} }
#endif
}
#if SCANNER
namespace Monitor.Entry.Parts { public class InfoWindow { void StateUpdate(){} } }
#endif
namespace Monitor.TestMode.SubSequence { public class TestModePageCameraTest { void SetCameraTextures(){} } }
public class PhotographingController { void Initialize(){} void UpdatePreview(){} void ViewUpdate(){} }
