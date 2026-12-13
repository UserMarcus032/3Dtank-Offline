using System;using System.IO;using System.Linq;using Mono.Cecil;using ICSharpCode.SharpZipLib.Zip;
class Verify{
 static void Main(string[] args){
 var z=new ZipFile(args[0]);int count=0;long size=0;
 foreach(ZipEntry entry in z){
  if(!entry.Name.StartsWith("assets/local/"))continue;
  using(var f=z.GetInputStream(entry)){byte[] buf=new byte[131072];int n=0;long total=0;while((n=f.Read(buf,0,buf.Length))>0)total+=n;if(total!=entry.Size)throw new Exception();size+=total;count++;}
 }
 z.Close();Console.WriteLine("Unpack "+count+" "+size);
 var m=ModuleDefinition.ReadModule("client.dll");Console.WriteLine(string.Join("\n",m.AssemblyReferences.Where(x=>x.Name=="mscorlib").Select(x=>x.ToString())));
 foreach(var method in m.GetType("LocalBoot").Methods)foreach(var i in method.Body.Instructions){
 var r=i.Operand as MethodReference;
 if(r!=null && r.Resolve()==null)Console.WriteLine("missing "+r);
 }
 }}
