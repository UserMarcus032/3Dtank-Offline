using System;
using System.IO;
using System.Threading;
using UnityEngine;
using ICSharpCode.SharpZipLib.Zip;
public static partial class LocalBoot {
 static AndroidJavaObject process;
 static int port;
 static long paintPanelClosedAt;

 public static void MarkPaintPanelClosed(){
    paintPanelClosedAt=DateTime.UtcNow.Ticks;
 }

 public static void RefreshPaintCountdown(){
    long closedAt=paintPanelClosedAt;
    paintPanelClosedAt=0;
    UpdatePaintCountdown(closedAt,DateTime.UtcNow.Ticks);
 }

 static void UpdatePaintCountdown(long closedAt,long now){
    var items=TankUnity.OnPaintUpdateDate.sPaintItemData;
    if(items==null || closedAt<=0 || now<=closedAt)return;
    long seconds=(now-closedAt)/TimeSpan.TicksPerSecond;
    foreach(var item in items){
      if(item.time<=0)continue; // Permanent and unowned entries are sentinels.
      if(seconds>=item.time){
        item.time=-1;
        item.buytype=0;
      }else{
        item.time-=(int)seconds;
      }
    }
 }
 static void Unpack(string dir,string apk){
    string marker=dir+"/build-arm-alpha20";
    if(File.Exists(marker)&&File.Exists(dir+"/bin/python3.13"))return;
    Directory.CreateDirectory(dir);
    ZipFile z=new ZipFile(apk);
    try {
      byte[] buf=new byte[131072];
      foreach(ZipEntry entry in z) {
        string n=entry.Name;
        if(!n.StartsWith("assets/local/")||entry.IsDirectory)continue;
        string rel=n.Substring(13);
        if(rel.Contains("..")||rel.StartsWith("/"))throw new Exception("Bad local file");
        string dest=dir+"/"+rel;
        Directory.CreateDirectory(Path.GetDirectoryName(dest));
        using(Stream input=z.GetInputStream(entry))
        using(Stream output=File.Create(dest)){
            int len;
            while((len=input.Read(buf,0,buf.Length))>0) output.Write(buf,0,len);
        }
      }
    }finally{z.Close();}
    AndroidJavaObject bin=new AndroidJavaObject("java.io.File",dir+"/bin/python3.13");
    if(!bin.Call<bool>("setExecutable",true,true))throw new Exception("Cannot set runtime executable");
    File.WriteAllText(marker,"1");
 }
 public static int Start(){
   try{
    if(process!=null && port>0){
      try{process.Call<int>("exitValue");process=null;}catch(Exception){if(port>0)return port;}
    }
    AndroidJavaObject act=new AndroidJavaClass("com.unity3d.player.UnityPlayer").GetStatic<AndroidJavaObject>("currentActivity");
    string dir=act.Call<AndroidJavaObject>("getFilesDir").Call<string>("getAbsolutePath")+"/local";
    port=0; Unpack(dir,act.Call<string>("getPackageCodePath"));
    string ready=dir+"/ready";
    if(File.Exists(ready)) File.Delete(ready);
    int pid=new AndroidJavaClass("android.os.Process").CallStatic<int>("myPid");
    AndroidJavaObject rt=new AndroidJavaClass("java.lang.Runtime").CallStatic<AndroidJavaObject>("getRuntime");
    process=rt.Call<AndroidJavaObject>("exec",dir+"/bin/python3.13 -B -S "+dir+"/boot.py "+pid);
    for(int i=0;i<320;i++){
      if(File.Exists(ready)){port=int.Parse(File.ReadAllText(ready));if(port>0)return port;}
      Thread.Sleep(30);
    }
    process.Call("destroy"); process=null; throw new Exception("Local server timed out");
   }catch(Exception ex){Debug.LogError("Offline boot: "+ex);return 0;}
 }
}



