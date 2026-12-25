using System;
using System.Globalization;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using UnityEngine;

// One loopback connection per host camera. Handshake, then tightly packed RGBA
// frames in Unity's bottom-up order. A one-byte ACK bounds each queue separately.
internal sealed class AirmaiCameraStream {
    internal const int Width=1280,Height=960;
    internal static AirmaiCameraStream Photo { get; private set; }
    internal static AirmaiCameraStream Scanner { get; private set; }

    readonly object gate=new object();
    readonly int byteCount;
    TcpClient client;
    byte[] latest;
    bool unread;
    int received;
    int? delivered;

    AirmaiCameraStream(int width,int height) {
        byteCount=width * height * 4;
    }

    static bool Parse(string endpoint,out int port,out string token) {
        port=0;
        string[] pair=endpoint.Split(':');
        token=pair.Length==2 ? pair[1] : "";
        return token.Length==32 && Array.TrueForAll(token.ToCharArray(),
                   c => (c>='0' && c<='9') || (c>='a' && c<='f')) &&
               pair[0].Length>=4 && pair[0].Length<=5 && pair[0][0]!='0' &&
               Int32.TryParse(pair[0],NumberStyles.None,CultureInfo.InvariantCulture,out port) &&
               port>=1024 && port<=65535;
    }

    // Start and Stop run on Unity's main thread. A single endpoint explicitly
    // shares photo pixels. A second endpoint must never fall back to the first.
    internal static bool Start(bool hasScanner) {
        string session=Environment.GetEnvironmentVariable("AIRMAIDX_CAMERA_SESSION");
        if(String.IsNullOrEmpty(session)) return false;
        Environment.SetEnvironmentVariable("AIRMAIDX_CAMERA_SESSION",null);
        string[] endpoints=session.Split(',');
        int photoPort,qrPort=0;
        string photoToken,qrToken=null;
        if(Photo!=null || endpoints.Length>2 || !Parse(endpoints[0],out photoPort,out photoToken) ||
            (endpoints.Length==2 && (!Parse(endpoints[1],out qrPort,out qrToken) || qrPort==photoPort)))
            return false;
        try {
            Photo=new AirmaiCameraStream(Width,Height);
            Photo.Connect(photoPort,photoToken);
            if(hasScanner) {
                if(endpoints.Length==1) Scanner=Photo;
                else {
                    Scanner=new AirmaiCameraStream(Width / 2,Height / 2);
                    Scanner.Connect(qrPort,qrToken);
                }
            }
            return true;
        } catch {
            Stop();
            throw;
        }
    }

    void Connect(int port,string token) {
        var socket=new TcpClient(AddressFamily.InterNetwork);
        client=socket;
        var thread=new Thread(() => Receive(socket,port,token));
        thread.IsBackground=true;
        thread.Start();
    }

    void Receive(TcpClient socket,int port,string token) {
        try {
            socket.Connect(IPAddress.Loopback,port);
            socket.NoDelay=true;
            socket.ReceiveTimeout=12000;
            socket.SendTimeout=2000;
            NetworkStream stream=socket.GetStream();
            byte[] hello=Encoding.ASCII.GetBytes("AC01" + token);
            stream.Write(hello,0,hello.Length);
            byte[] buffer=new byte[byteCount],spare=new byte[byteCount];
            for(;;) {
                int offset=0;
                while(offset<byteCount) {
                    int n=stream.Read(buffer,offset,byteCount - offset);
                    if(n==0) return;
                    offset+=n;
                }
                lock(gate) {
                    if(client!=socket) return;
                    byte[] previous=latest;
                    latest=buffer;
                    buffer=previous ?? spare;
                    received=Environment.TickCount;
                    unread=true;
                }
                stream.WriteByte(1);
            }
        } catch(Exception) { /* Disconnection invalidates this source immediately. */ } finally { Close(); }
    }

    static bool Recent(int tick) { return unchecked((uint)(Environment.TickCount - tick))<1000; }

    internal bool Fresh {
        get { lock(gate) return latest!=null && Recent(received); }
    }

    // A newly queued frame cannot make the pixels still held by Unity fresh.
    internal bool DeliveredFresh {
        get { lock(gate) return delivered.HasValue && Recent(delivered.Value); }
    }

    internal bool TryRead(Color32[] pixels) {
        if(pixels==null || pixels.Length!=byteCount / 4) return false;
        lock(gate) {
            if(!unread || !Fresh) return false;
            var handle=GCHandle.Alloc(pixels,GCHandleType.Pinned);
            try { Marshal.Copy(latest,0,handle.AddrOfPinnedObject(),byteCount); } finally { handle.Free(); }
            delivered=received;
            unread=false;
            return true;
        }
    }

    void Close() {
        TcpClient socket;
        lock(gate) {
            socket=client;
            client=null;
            latest=null;
            delivered=null;
            unread=false;
        }
        if(socket!=null) socket.Close();
    }

    internal static void Stop() {
        if(Photo!=null) Photo.Close();
        if(Scanner!=null && Scanner!=Photo) Scanner.Close();
        Photo=Scanner=null;
    }
}
