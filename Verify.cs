using System;using System.IO;using System.Linq;using Mono.Cecil;using ICSharpCode.SharpZipLib.Zip;
class Verify{
 static void Main(string[] args){
 var z=new ZipFile(args[0]);int count=0;long size=0;
 foreach(ZipEntry entry in z){
  if(!entry.Name.StartsWith("assets/local/"))continue;
  using(var f=z.GetInputStream(entry)){byte[] buf=new byte[131072];int n=0;long total=0;while((n=f.Read(buf,0,buf.Length))>0)total+=n;if(total!=entry.Size)throw new Exception();size+=total;count++;}
 }
 var stream=new MemoryStream();
 using(var f=z.GetInputStream(z.GetEntry("assets/bin/Data/Managed/Assembly-CSharp.dll"))){f.CopyTo(stream);}
 stream.Position=0;
 z.Close();Console.WriteLine("Unpack "+count+" "+size);
 var m=ModuleDefinition.ReadModule(stream);
 var ui=m.GetType("TankUnity.LotteryUI");
 foreach(var hookName in new[]{"RangeInit","RangeMessage","RangeClose"})
  if(ui.Methods.Where(x=>x.HasBody).SelectMany(x=>x.Body.Instructions).Any(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name==hookName))throw new Exception(hookName);
 if(m.AssemblyReferences.Any(x=>x.Name=="Assembly-CSharp"||x.Name=="LocalBoot"))throw new Exception("External client reference");
 Console.WriteLine("PASS APK no activity range hooks");
 var tabs=m.GetType("TankUnity.LotteryUI").Methods.Single(x=>x.Name=="OpenLotteryUI").Body.Instructions;
 foreach(var tab in new[]{"Silver","Gold","Diamond"})
  if(tabs.Count(i=>object.Equals(i.Operand,"CenterAnchor/Buttons/LotteryBtn_"+tab))!=1)throw new Exception("Lottery "+tab);
 Console.WriteLine("PASS APK lottery tabs");
 var shop=m.GetType("TankUnity.BuyPanelController").Methods.Single(x=>x.Name=="InitItem").Body.Instructions;
 if(shop.Count(i=>i.Operand is FieldReference && ((FieldReference)i.Operand).Name=="repositionNow")!=2 ||
    !shop.Any(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="Reposition"))throw new Exception("Currency rows");
 Console.WriteLine("PASS APK currency panel refresh");
 var map=m.GetType("TankUnity.MapSetSize").Methods.Single(x=>x.Name=="Start").Body.Instructions;
 var add=map.Single(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="AddSpriteFlag");
 if(!map.Any(i=>i.Operand is FieldReference && ((FieldReference)i.Operand).Name=="sMapFightType" && i.Next.Operand==add.Next))throw new Exception("Encounter flag");
 foreach(var name in new[]{"ShowCollimationKuan","UpdateCollimationFar"}){
  var code=m.GetType("TankUnity.Collimation").Methods.Single(x=>x.Name==name).Body.Instructions;
  if(!code.Any(i=>object.Equals(i.Operand,850f))||code.Any(i=>i.Operand is FieldReference && ((FieldReference)i.Operand).Name=="SheCheng"))throw new Exception(name);
 }
 Console.WriteLine("PASS encounter marker and visible target lock");
 var boot=m.GetType("LocalBoot");
 var start=boot.Methods.Single(x=>x.Name=="Start");
 var init=m.GetType("TankUnity.GameManager").Methods.Single(x=>x.Name=="InitConnection").Body.Instructions;
 var call=init.Single(x=>x.Operand==start);
 if(!start.IsStatic||start.ReturnType.FullName!="System.Int32"||((MethodReference)call.Next.Operand).Name!="SetUpConnection")throw new Exception("Login entry invalid");
 foreach(string s in new[]{"exec","/ready","/boot.py "})if(!start.Body.Instructions.Any(i=>object.Equals(i.Operand,s)))throw new Exception(s);
 if(!start.Body.Instructions.Any(i=>i.Operand==boot.Methods.Single(x=>x.Name=="Unpack")))throw new Exception("Missing unpack");
 Console.WriteLine("PASS APK login -> "+start+" -> SetUpConnection");Console.WriteLine(string.Join("\n",m.AssemblyReferences.Where(x=>x.Name=="mscorlib").Select(x=>x.ToString())));
 foreach(var method in m.GetType("LocalBoot").Methods)foreach(var i in method.Body.Instructions){
 var r=i.Operand as MethodReference;
 if(r!=null && r.Resolve()==null)throw new Exception("missing "+r);
 }
 }}



