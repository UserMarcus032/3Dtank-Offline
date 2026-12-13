using System;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;
class Patch{
 static void Main(){
  var m=ModuleDefinition.ReadModule("Assembly-CSharp.dll");
  var aux=ModuleDefinition.ReadModule("LocalBoot.dll");
  var type=aux.GetType("LocalBoot");
  aux.Types.Remove(type); m.Types.Add(type);type.BaseType=m.TypeSystem.Object;
  foreach(var f in type.Fields)f.FieldType=m.ImportReference(f.FieldType);
  foreach(var method in type.Methods){
   method.ReturnType=m.ImportReference(method.ReturnType);
   foreach(var par in method.Parameters)par.ParameterType=m.ImportReference(par.ParameterType);
   foreach(var v in method.Body.Variables)v.VariableType=m.ImportReference(v.VariableType);
   foreach(var h in method.Body.ExceptionHandlers)if(h.CatchType!=null)h.CatchType=m.ImportReference(h.CatchType);
   foreach(var i in method.Body.Instructions){
    if(i.Operand is TypeReference)i.Operand=m.ImportReference((TypeReference)i.Operand);
    if(i.Operand is MethodReference && !(i.Operand is MethodDefinition))i.Operand=m.ImportReference((MethodReference)i.Operand);
    if(i.Operand is FieldReference && !(i.Operand is FieldDefinition))i.Operand=m.ImportReference((FieldReference)i.Operand);
   }
  }
  var gm=m.GetType("TankUnity.GameManager");
  foreach(var method in gm.Methods.Where(x=>x.HasBody))foreach(var i in method.Body.Instructions)
   if(i.Operand is string && ((string)i.Operand).Contains("gamebean.net"))i.Operand=((string)i.Operand).StartsWith("http")?"http://127.0.0.1:1/DataList.asset":"127.0.0.1";
  var init=gm.Methods.Single(x=>x.Name=="InitConnection");
  var read=init.Body.Instructions.Single(x=>x.OpCode==OpCodes.Ldsfld&&((FieldReference)x.Operand).Name=="SERVER_PORT");
  read.OpCode=OpCodes.Call;read.Operand=type.Methods.Single(x=>x.Name=="Start");
  m.Write("client.dll");
  var check=ModuleDefinition.ReadModule("client.dll");
  Console.WriteLine(string.Join(",",check.AssemblyReferences.Select(x=>x.Name)));
  Console.WriteLine(check.GetType("LocalBoot").Methods.Last().Body.Instructions.Count);
 }
}
