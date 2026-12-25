using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using System.Reflection.Emit;
using HarmonyLib;
using MelonLoader;
using UnityEngine;
using UnityEngine.UI;
using CameraManager=Manager.CameraManager;
using CameraParameter=Manager.CameraParameter;

[assembly: MelonInfo(typeof(AirmaiCameraBridge), "Airmai Camera Bridge", "0.1.0", "AirmaiDX")]
public sealed class AirmaiCameraBridge : MelonMod {
    // The manager stores WebCamTexture references, but Unity's pixel and state
    // accessors are native internal calls. Redirect only the game's consumers.
    // Each handle identifies a live output from a host camera. It must
    // never open a second device via WebCamTexture.Play() under Wine.
    sealed class Output {
        internal readonly WebCamTexture Handle;
        internal readonly Texture2D Preview;
        internal readonly Color32[] Pixels;
        internal readonly AirmaiCameraStream Source;
        internal volatile bool Playing,Live;
        internal bool Visible,Reported;
        internal int UpdatedFrame=-1;
        internal bool Fresh { get { return Live && Source.DeliveredFresh; } }
        internal Output(AirmaiCameraStream source,int width,int height) {
            Source=source;
            Pixels=new Color32[width*height];
            Handle=new WebCamTexture(width,height);
            Preview=new Texture2D(width,height,TextureFormat.RGBA32,false);
        }
        internal void Upload() {
            Preview.SetPixels32(Pixels);
            Preview.Apply(false);
        }
        internal void Update(bool received) {
            if(!Source.DeliveredFresh) {
                if(Live) {
                    Live=false;
                    UpdatedFrame=-1;
                    Array.Clear(Pixels,0,Pixels.Length);
                    if(Visible) Upload();
                }
            } else if(received) {
                if(!Live || (Visible && Playing)) Upload();
                UpdatedFrame=Time.frameCount;
                Live=true;
            }
        }
        internal void Dispose() {
            UnityEngine.Object.Destroy(Preview);
            UnityEngine.Object.Destroy(Handle);
        }
    }

    const int Width=AirmaiCameraStream.Width, Height=AirmaiCameraStream.Height;
    const BindingFlags Members=BindingFlags.Instance|BindingFlags.Static|BindingFlags.NonPublic|BindingFlags.Public;
    static readonly Type ManagerType=typeof(CameraManager);
    static readonly FieldInfo Devices=ManagerType.GetField("_webcamtex",Members);
    static readonly object PixelLock=new object();
    static CameraManager manager;
    static WebCamTexture[] slots;
    static Output photo,scanner;
    static int photoIndex,polledFrame=-1;
    static bool started;
    static int generation;
    static CameraManager.CameraTypeEnum noCamera;

    static MethodInfo Method(Type type,string name) {
        return type.GetMethod(name,Members) ?? throw new MissingMethodException(type.Name,name);
    }
    static HarmonyMethod Hook(string name) {
        return new HarmonyMethod(Method(typeof(AirmaiCameraBridge),name));
    }
    static void Redirect(HarmonyLib.Harmony harmony,string typeName,params string[] methods) {
        Type type=ManagerType.Assembly.GetType(typeName,true);
        foreach(string name in methods)
            harmony.Patch(Method(type,name),transpiler:Hook(nameof(ReplaceCalls)));
    }

    public override void OnInitializeMelon() {
        HarmonyLib.Harmony harmony=null;
        try {
            // Photo is slot 0 on photo-only builds and slot 1 on scanner builds.
            // Resolve this at runtime so either set of compiler references works.
            Type role=typeof(CameraManager.CameraTypeEnum);
            photoIndex=(int)Enum.Parse(role,"Photo");
            noCamera=(CameraManager.CameraTypeEnum)Enum.Parse(role,"None");
            if(Devices==null || Devices.FieldType!=typeof(WebCamTexture[]) ||
               CameraManager.DeviceId.Length!=photoIndex+1 || (photoIndex!=0 && photoIndex!=1) ||
               CameraManager.GameCameraParam.Width!=Width || CameraManager.GameCameraParam.Height!=Height)
                throw new NotSupportedException();
            if(!AirmaiCameraStream.Start(photoIndex==1)) return;
            started=true;
            harmony=new HarmonyLib.Harmony("airmai.camera");
            if(photoIndex==1) {
                var size=(CameraParameter)ManagerType.GetField("QrCameraParam",Members).GetValue(null);
                if((int)Enum.Parse(role,"Chime")!=0 || size.Width!=Width/2 || size.Height!=Height/2)
                    throw new NotSupportedException();
                Redirect(harmony,"Manager.ChimeReaderManager","IsPlaying","Play","PlayOnly","Pause","Stop");
                Redirect(harmony,"Manager.ChimeDevice","BeginScan","EndScan","GetDecodeStrings");
                Redirect(harmony,"Monitor.Entry.Parts.InfoWindow","StateUpdate");
                Type device=ManagerType.Assembly.GetType("Manager.ChimeDevice",true);
                harmony.Patch(Method(device,"IsReady"),postfix:Hook(nameof(CheckReady)));
                harmony.Patch(Method(device,"HasError"),postfix:Hook(nameof(CheckError)));
            }
            Redirect(harmony,"Manager.CameraManager","IsPlayingPhotoCamera","PlayPhotoCamera","PlayPhotoOnly","PausePhoto","StopPhoto","Get");
            Redirect(harmony,"Manager.WebCamManager","IsPlaying","Play","PlayOnly","Pause","Stop","TakeGamePicture");
            Redirect(harmony,"Manager.GamePhotoConteiner","CopyColor");
            Redirect(harmony,"PhotographingController","Initialize","UpdatePreview","ViewUpdate");
            Redirect(harmony,"Monitor.TestMode.SubSequence.TestModePageCameraTest","SetCameraTextures");
            harmony.Patch(Method(ManagerType,"Reset"),prefix:Hook(nameof(Release)));
            harmony.Patch(Method(ManagerType,"CameraInitialize"),prefix:Hook(nameof(Begin)));
            MelonLogger.Msg("Host camera adapter installed, waiting for frames.");
        } catch(Exception error) {
            try { harmony?.UnpatchSelf(); }
            finally { OnApplicationQuit(); }
            MelonLogger.Warning("Host camera adapter unavailable: "+error.GetType().Name);
        }
    }

    public static IEnumerable<CodeInstruction> ReplaceCalls(IEnumerable<CodeInstruction> instructions) {
        bool found=false;
        foreach(var instruction in instructions) {
            MethodInfo target=instruction.operand as MethodInfo;
            if(target!=null && (instruction.opcode==OpCodes.Callvirt || instruction.opcode==OpCodes.Call)) {
                string redirect=null;
                if(target.DeclaringType==typeof(WebCamTexture)) {
                    switch(target.Name) {
                        case "Play": redirect=nameof(Play); break;
                        case "Pause": redirect=nameof(Pause); break;
                        case "Stop": redirect=nameof(Stop); break;
                        case "get_isPlaying": redirect=nameof(Playing); break;
                        case "get_didUpdateThisFrame": redirect=nameof(Updated); break;
                        case "GetPixels32": redirect=target.GetParameters().Length==0 ? nameof(Snapshot) : nameof(Copy); break;
                    }
                } else if(target.DeclaringType==typeof(RawImage) && target.Name=="set_texture") {
                    redirect=nameof(Show);
                }
                if(redirect!=null) {
                    // Mutate in place so branch labels and exception regions survive.
                    instruction.opcode=OpCodes.Call;
                    instruction.operand=Method(typeof(AirmaiCameraBridge),redirect);
                    found=true;
                }
            }
            yield return instruction;
        }
        if(!found) throw new NotSupportedException("Missing camera consumer");
    }

    public static bool Begin(CameraManager __instance,ref IEnumerator __result) {
        if(!started) return true;
        __result=Initialize(__instance);
        return false;
    }

    static IEnumerator Initialize(CameraManager owner) {
        int session=generation;
        float deadline=Time.realtimeSinceStartup+8f;
        manager=owner;
        slots=(WebCamTexture[])Devices.GetValue(owner);
        CameraManager.IsReady=false;
        Publish(true);
        while(true) {
            if(session!=generation) yield break;
            Poll();
            if(session!=generation) yield break;
            if(photo.Fresh && (scanner==null || scanner.Fresh)) break;
            if(Time.realtimeSinceStartup>=deadline) {
                // A slow or missing device must not unregister the working one.
                if(!photo.Fresh && (scanner==null || !scanner.Fresh)) Release();
                MelonLogger.Warning("Timed out waiting for host camera frames.");
                break;
            }
            yield return null;
        }
        // Ready means detection has finished. Missing slots retain their errors.
        CameraManager.IsReady=true;
    }

    static void Publish(bool waiting=false) {
        int count=0;
        for(int i=0;i<slots.Length;i++) {
            Output output=i==photoIndex ? photo : scanner;
            bool available=output!=null && output.Live;
            if(available) count++;
            slots[i]=available ? output.Handle : null;
            CameraManager.DeviceId[i]=available ? i : -1;
            CameraManager.DeviceName[i]=available ? (i==photoIndex ? "Host Camera (Photo)" : "Host Camera (QR)") : "";
            CameraManager.CameraTypes[i]=available ? (CameraManager.CameraTypeEnum)i : noCamera;
            manager.isAvailableCamera[i]=available;
            manager.cameraProcMode[i]=available ? CameraManager.CameraProcEnum.Good : CameraManager.CameraProcEnum.Bad;
        }
        manager.Message=waiting ? "Waiting for host camera" : count==0 ? "Host camera unavailable" :
            count==slots.Length ? "Host camera streaming" : "One host camera unavailable";
        MelonLogger.Msg(manager.Message);
    }

    public override void OnUpdate() { Poll(); }

    static void Poll() {
        if(manager==null || polledFrame==Time.frameCount) return;
        polledFrame=Time.frameCount;
        try {
            if(photo==null) photo=new Output(AirmaiCameraStream.Photo,Width,Height);
            if(photoIndex==1 && scanner==null) scanner=new Output(AirmaiCameraStream.Scanner,Width/2,Height/2);
            bool photoLive=photo.Live,scannerLive=scanner!=null && scanner.Live;
            // A background scanner must not see a new shared timestamp before
            // its corresponding pixels have been downsampled.
            lock(PixelLock) {
                bool received=photo.Source.TryRead(photo.Pixels);
                photo.Update(received);
                if(scanner!=null) {
                    if(scanner.Source==photo.Source) {
                        if(received) {
                            for(int y=0,dst=0;y<Height;y+=2)
                                for(int x=0;x<Width;x+=2) scanner.Pixels[dst++]=photo.Pixels[y*Width+x];
                        }
                        scanner.Update(received);
                    } else scanner.Update(scanner.Source.TryRead(scanner.Pixels));
                }
            }
            if(photo.Live!=photoLive || (scanner!=null && scanner.Live!=scannerLive)) Publish();
        } catch(Exception error) {
            MelonLogger.Warning("Host camera frame unavailable: "+error.GetType().Name);
            Release();
            CameraManager.IsReady=true;
        }
    }

    static Output Find(WebCamTexture texture) {
        if(photo!=null && ReferenceEquals(photo.Handle,texture)) return photo;
        if(scanner!=null && ReferenceEquals(scanner.Handle,texture)) return scanner;
        return null;
    }
    public static void CheckReady(WebCamTexture ____texture,ref bool __result) {
        Output output=Find(____texture);
        if(output!=null) __result &= output.Fresh;
    }
    public static void CheckError(WebCamTexture ____texture,ref bool __result) {
        Output output=Find(____texture);
        if(output!=null) __result |= !output.Fresh;
    }
    public static void Play(WebCamTexture texture) {
        Output output=Find(texture);
        if(output==null) texture.Play(); else output.Playing=true;
    }
    public static void Pause(WebCamTexture texture) {
        Output output=Find(texture);
        if(output==null) texture.Pause(); else output.Playing=false;
    }
    public static void Stop(WebCamTexture texture) {
        Output output=Find(texture);
        if(output==null) texture.Stop(); else output.Playing=false;
    }
    public static bool Playing(WebCamTexture texture) {
        Output output=Find(texture);
        return output==null ? texture.isPlaying : output.Playing && output.Fresh;
    }
    public static bool Updated(WebCamTexture texture) {
        Output output=Find(texture);
        if(output==null) return texture.didUpdateThisFrame;
        Poll();
        return output.Playing && output.Fresh && output.UpdatedFrame==Time.frameCount;
    }
    public static Color32[] Snapshot(WebCamTexture texture) { return Copy(texture,null); }
    public static Color32[] Copy(WebCamTexture texture,Color32[] destination) {
        Output output=Find(texture);
        if(output==null) return texture.GetPixels32(destination);
        if(destination==null || destination.Length!=output.Pixels.Length)
            destination=new Color32[output.Pixels.Length];
        lock(PixelLock) {
            if(output.Fresh) {
                Array.Copy(output.Pixels,destination,destination.Length);
                if(!output.Reported) {
                    output.Reported=true;
                    MelonLogger.Msg(output==photo ? "Photo consumer received pixels." : "QR consumer received pixels.");
                }
            } else Array.Clear(destination,0,destination.Length);
        }
        return destination;
    }
    public static void Show(RawImage image,Texture texture) {
        Output output=Find(texture as WebCamTexture);
        if(output!=null) output.Visible=true;
        image.texture=output==null ? texture : output.Preview;
    }

    public static void Release() {
        generation++;
        if(photo!=null) photo.Live=false;
        if(scanner!=null) scanner.Live=false;
        if(slots!=null) Publish();
        manager=null;
        slots=null;
        polledFrame=-1;
        if(photo!=null) photo.Dispose();
        if(scanner!=null) scanner.Dispose();
        photo=scanner=null;
    }
    public override void OnApplicationQuit() {
        if(!started) return;
        started=false;
        Release();
        AirmaiCameraStream.Stop();
    }
}
