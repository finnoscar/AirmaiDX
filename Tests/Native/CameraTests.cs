using System;
using System.Collections;
using System.Linq;
using System.Reflection.Emit;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using HarmonyLib;
using Manager;
using UnityEngine;
using UnityEngine.UI;
using Bridge=AirmaiCameraBridge;
using Stream=AirmaiCameraStream;

static class CameraTests {
    static void Check(bool condition,string message) {
        if(!condition) throw new Exception(message);
    }
    static void CheckRedirects() {
        var methods=typeof(WebCamTexture).GetMethods().Where(m=>m.DeclaringType==typeof(WebCamTexture))
                    .Concat(new[]{typeof(RawImage).GetProperty("texture").SetMethod});
        foreach(var method in methods) {
            var call=new CodeInstruction{opcode=OpCodes.Callvirt,operand=method};
            var result=Bridge.ReplaceCalls(new[]{call}).Single();
            var target=(System.Reflection.MethodInfo)result.operand;
            var parameters=method.GetParameters().Select(p=>p.ParameterType).Prepend(method.DeclaringType);
            Check(call==result && call.opcode==OpCodes.Call && target.DeclaringType==typeof(Bridge) &&
                  target.IsStatic && target.ReturnType==method.ReturnType &&
                  parameters.SequenceEqual(target.GetParameters().Select(p=>p.ParameterType)),method.Name);
        }
    }
    const string Session="AIRMAIDX_CAMERA_SESSION";
    // Real AC01 transport against synthetic host frames. Each ACK synchronizes
    // the test with its receiver without depending on Unity's update cadence.
    sealed class Host:IDisposable {
        readonly TcpListener listener=new TcpListener(IPAddress.Loopback,0);
        readonly string token=Guid.NewGuid().ToString("N");
        TcpClient client;
        internal Host(){ listener.Start(); }
        internal string Endpoint { get { return ((IPEndPoint)listener.LocalEndpoint).Port+":"+token; } }
        internal bool Pending { get { return listener.Pending(); } }
        internal void Accept() {
            client=listener.AcceptTcpClient();
            client.ReceiveTimeout=client.SendTimeout=3000;
            byte[] hello=new byte[36];
            client.GetStream().ReadExactly(hello);
            Check(Encoding.ASCII.GetString(hello)=="AC01"+token,"endpoint handshake");
        }
        internal void Send(byte value,bool qr=false) {
            int width=qr ? 640 : 1280,step=qr ? 1 : 2;
            var bytes=new byte[width*(qr ? 480 : 960)*4];
            bytes[0]=bytes[step*4+1]=bytes[step*width*4+2]=bytes[bytes.Length-1]=value;
            var wire=client.GetStream();
            wire.Write(bytes,0,bytes.Length);
            Check(wire.ReadByte()==1,"frame acknowledgement");
        }
        public void Dispose(){ client?.Close(); listener.Stop(); }
    }
    static void Main() {
        CheckRedirects();
        var bridge=new Bridge();
        var manager=new CameraManager();
        IEnumerator scan=null;
        Environment.SetEnvironmentVariable(Session,null);
        bridge.OnInitializeMelon();
        Check(Bridge.Begin(manager,ref scan) && Harmony.Targets.Count==0,"disabled adapter");
        using(var host=new Host()) {
            foreach(string suffix in new[]{",",",invalid",","+host.Endpoint,","+host.Endpoint+",extra"}) {
                Environment.SetEnvironmentVariable(Session,host.Endpoint+suffix);
                bridge.OnInitializeMelon();
                Check(Stream.Photo==null && Harmony.Targets.Count==0 && !host.Pending &&
                      Environment.GetEnvironmentVariable(Session)==null,"reject malformed session");
            }
            Environment.SetEnvironmentVariable(Session,host.Endpoint);
            Harmony.Fail="UpdatePreview";
            bridge.OnInitializeMelon();
            Check(Stream.Photo==null && Stream.Scanner==null && Harmony.Targets.Count==0,"partial patch rollback");
            Harmony.Fail=null;
        }
        using var source=new Host();
        Environment.SetEnvironmentVariable(Session,source.Endpoint);
        bridge.OnInitializeMelon();
        source.Accept();
        Check(Harmony.Targets.Contains("GamePhotoConteiner.CopyColor") &&
              !Harmony.Targets.Any(t=>t.Contains("ErrorNo")),"camera hooks");
        Check(!Bridge.Begin(manager,ref scan) && scan.MoveNext() && !CameraManager.IsReady,"waiting");
        Time.realtimeSinceStartup=9;
        Check(!scan.MoveNext() && CameraManager.IsReady && manager.Outputs.All(t=>t==null) &&
              manager.isAvailableCamera.All(x=>!x),"no video cannot register an output");
        Bridge.Release();
        CameraManager.IsReady=false;
        source.Send(37);
        Check(!Bridge.Begin(manager,ref scan) && !scan.MoveNext() && CameraManager.IsReady,"startup");
        Check(manager.isAvailableCamera.All(x=>x) && manager.Outputs.All(t=>t!=null),"live outputs");
        var photo=manager.Outputs[(int)CameraManager.CameraTypeEnum.Photo];
        Check(!Bridge.Playing(photo),"photo starts paused");
        Bridge.Play(photo);
        Check(!photo.isPlaying && Bridge.Playing(photo) && Bridge.Updated(photo),"no physical device playback");
        var picture=Bridge.Snapshot(photo);
        Check(picture.Length==1280*960 && picture[0].r==37 && picture[picture.Length-1].a==37,"photo corners");
        var image=new RawImage();
        Bridge.Show(image,photo);
        var preview=(Texture2D)image.texture;
        Check(preview.pixels[0].r==37,"preview initialized");
#if SCANNER
        Check(Harmony.Targets.Contains("ChimeDevice.GetDecodeStrings"),"scanner binding");
        var qr=manager.Outputs[0];
        Bridge.Play(qr);
        var pixels=new Color32[640*480];
        Check(qr!=photo && Bridge.Copy(qr,pixels)==pixels && pixels[0].r==37 && pixels[1].g==37 &&
              pixels[640].b==37,"QR stride and orientation");
        Bridge.Pause(qr);
        Check(!Bridge.Playing(qr) && Bridge.Playing(photo),"independent playback");
#else
        Check(!Harmony.Targets.Any(t=>t.Contains("Chime")),"no scanner on photo-only profile");
#endif
        Time.frameCount++;
        bridge.OnUpdate();
        Check(!Bridge.Updated(photo),"no duplicate update");
        Time.frameCount++;
        source.Send(42);
        Check(Bridge.Updated(photo) && picture[0].r==37 && preview.pixels[0].r==42,"new frame, independent snapshot");
#if SCANNER
        Bridge.Play(qr);
        Check(Bridge.Copy(qr,pixels)[0].r==42,"no previous scan after resume");
#endif
        Time.frameCount++;
        Check(SpinWait.SpinUntil(()=>!Stream.Photo.Fresh,3000),"shared feed expiry");
        bridge.OnUpdate();
        Check(!Bridge.Playing(photo) && !Bridge.Updated(photo) && manager.Outputs.All(t=>t==null) &&
              manager.isAvailableCamera.All(x=>!x) && preview.pixels[0].r==0,"disconnect");
#if SCANNER
        bool ready=true,error=false;
        Bridge.CheckReady(qr,ref ready);
        Bridge.CheckError(qr,ref error);
        Check(!ready && error,"cached scanner loses readiness");
#endif
        source.Send(44);
        Time.frameCount++;
        bridge.OnUpdate();
        Check(Bridge.Playing(photo) && manager.Outputs.Contains(photo),"recover with the same handles");
        var unrelated=new WebCamTexture(1,1);
        Bridge.Play(unrelated);
        Bridge.Show(image,unrelated);
        Check(unrelated.isPlaying && image.texture==unrelated,"other devices untouched");
        bridge.OnApplicationQuit();
        Check(photo.destroyed && preview.destroyed && Stream.Photo==null && Stream.Scanner==null,"cleanup");
        CheckPair();
#if SCANNER
        CheckScannerFirst();
#endif
        Console.WriteLine("Camera checks passed");
    }

#if SCANNER
    static void CheckScannerFirst() {
        using var photos=new Host();
        using var codes=new Host();
        Environment.SetEnvironmentVariable(Session,photos.Endpoint+","+codes.Endpoint);
        var bridge=new Bridge();
        var manager=new CameraManager();
        bridge.OnInitializeMelon();
        photos.Accept();
        codes.Accept();
        codes.Send(25,true);
        IEnumerator scan=null;
        Check(!Bridge.Begin(manager,ref scan) && scan.MoveNext() && !CameraManager.IsReady &&
              manager.Outputs[1]==null && manager.isAvailableCamera[0],"scanner first, waiting for photo");
        photos.Send(77);
        Time.frameCount++;
        Check(!scan.MoveNext() && CameraManager.IsReady && Bridge.Snapshot(manager.Outputs[0])[0].r==25 &&
              Bridge.Snapshot(manager.Outputs[1])[0].r==77,"both endpoints ready before timeout");
        bridge.OnApplicationQuit();
    }
#endif

    static void CheckPair() {
        using var photos=new Host();
        using var codes=new Host();
        Environment.SetEnvironmentVariable(Session,photos.Endpoint+","+codes.Endpoint);
        var bridge=new Bridge();
        var manager=new CameraManager();
        bridge.OnInitializeMelon();
        photos.Accept();
        photos.Send(56);
        IEnumerator scan=null;
        Check(!Bridge.Begin(manager,ref scan),"paired session");
#if SCANNER
        codes.Accept();
        Check(scan.MoveNext() && !CameraManager.IsReady && manager.Outputs[0]==null &&
              manager.Outputs[1]!=null && !manager.isAvailableCamera[0] && CameraManager.DeviceId[0]==-1,
              "wait for separate QR without falling back");
        Time.realtimeSinceStartup+=9;
        Time.frameCount++;
        Check(!scan.MoveNext() && CameraManager.IsReady && manager.Outputs[0]==null &&
              manager.isAvailableCamera[1],"timeout preserves photo");
        var photo=manager.Outputs[1];
        Bridge.Play(photo);
        codes.Send(91,true);
        Time.frameCount++;
        bridge.OnUpdate();
        var qr=manager.Outputs[0];
        Check(qr!=null && manager.isAvailableCamera.All(x=>x),"late scanner joins");
        Bridge.Play(qr);
        var pixels=Bridge.Snapshot(qr);
        Check(Bridge.Updated(qr) && !Bridge.Updated(photo) && pixels.Length==640*480 &&
              pixels[0].r==91 && pixels[1].g==91 && pixels[640].b==91 && pixels[pixels.Length-1].a==91 &&
              Bridge.Snapshot(photo)[0].r==56,"separate QR stride, pixels and timestamp");
        var image=new RawImage();
        Bridge.Show(image,qr);
        var preview=(Texture2D)image.texture;
        photos.Send(63);
        Time.frameCount++;
        Check(Bridge.Updated(photo) && !Bridge.Updated(qr) && preview.pixels[0].r==91 &&
              Bridge.Snapshot(qr)[0].r==91,"photo cannot overwrite QR");
        Check(SpinWait.SpinUntil(()=>!Stream.Scanner.Fresh,3000),"QR expiry");
        codes.Send(94,true);
        Check(!Bridge.Playing(qr) && Bridge.Snapshot(qr)[0].r==0,"pending frame must not revive stale QR pixels");
        Time.frameCount++;
        Check(Bridge.Updated(qr) && Bridge.Snapshot(qr)[0].r==94,"new frame consumed");
        Check(SpinWait.SpinUntil(()=>!Stream.Scanner.Fresh,3000),"second QR expiry");
        photos.Send(64);
        Time.frameCount++;
        bridge.OnUpdate();
        bool ready=true,error=false;
        Bridge.CheckReady(qr,ref ready);
        Bridge.CheckError(qr,ref error);
        Check(manager.Outputs[0]==null && manager.Outputs[1]==photo && Bridge.Playing(photo) &&
              !ready && error && preview.pixels[0].r==0 && Bridge.Snapshot(qr)[0].r==0,
              "stale QR clears only QR");
        codes.Send(92,true);
        Time.frameCount++;
        Check(Bridge.Updated(qr) && manager.Outputs[0]==qr && preview.pixels[0].r==92,"QR recovery");
        photos.Dispose();
        Check(SpinWait.SpinUntil(()=>!Stream.Photo.Fresh,3000),"photo disconnect");
        codes.Send(93,true);
        Time.frameCount++;
        bridge.OnUpdate();
        Check(manager.Outputs[1]==null && !Bridge.Playing(photo) && manager.Outputs[0]==qr &&
              Bridge.Playing(qr) && Bridge.Snapshot(qr)[0].r==93,"scanner survives photo disconnect");
#else
        Check(!scan.MoveNext() && CameraManager.IsReady && Bridge.Snapshot(manager.Outputs[0])[0].r==56,
              "photo-only game starts with paired configuration");
        Check(Stream.Scanner==null && !codes.Pending,"photo-only game never connects to QR");
#endif
        bridge.OnApplicationQuit();
        bridge.OnApplicationQuit();
        Check(Stream.Photo==null && Stream.Scanner==null && manager.Outputs.All(t=>t==null),"paired cleanup");
    }
}
