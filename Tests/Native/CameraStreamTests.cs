using System;
using System.Threading;
using Stream=AirmaiCameraStream;

namespace UnityEngine {
    public struct Color32 { public byte r,g,b,a; }
}
class CameraStreamTests {
    static int Main() {
        bool dual=Environment.GetEnvironmentVariable("AIRMAIDX_CAMERA_SESSION").Contains(",");
        var pixels=new UnityEngine.Color32[1280 * 960];
        if(!Stream.Start(true))return 2;
        var photo=Stream.Photo;
        var qr=Stream.Scanner;
        if((photo!=qr)!=dual || Environment.GetEnvironmentVariable("AIRMAIDX_CAMERA_SESSION")!=null)return 1;
        for(int i=0; i<500 && !(photo.Fresh && qr.Fresh); i++) Thread.Sleep(10);
        if(!photo.TryRead(pixels))return 3;
        if(photo.TryRead(pixels))return 4;
        var bottom=pixels[20 * 1280 + 20];
        var top=pixels[940 * 1280 + 1250];
        var marker=pixels[940 * 1280 + 20];
        if(bottom.r>5 || bottom.b<250 || bottom.g>5 || bottom.a!=255)return 5;
        if(top.r<250 || top.b>5 || top.g>5 || top.a!=255)return 6;
        if(marker.r<250 || marker.g<250 || marker.b>5)return 7;
        if(dual) {
            var codes=new UnityEngine.Color32[640 * 480];
            if(qr.TryRead(pixels) || !qr.TryRead(codes) || qr.TryRead(codes))return 9;
            foreach(var pixel in codes)
                if(pixel.r>5 || pixel.g<250 || pixel.b>5 || pixel.a!=255)return 10;
        }
        Thread.Sleep(1100);
        if(photo.Fresh || qr.Fresh || photo.TryRead(pixels))return 8;
        Stream.Stop();
        Stream.Stop();
        return Stream.Photo==null && Stream.Scanner==null ? 0 : 11;
    }
}
