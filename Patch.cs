using System;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;
class Patch{
 static void Main(){
  var m=ModuleDefinition.ReadModule("Assembly-CSharp.dll");
  var aux=ModuleDefinition.ReadModule("LocalBoot.dll",new ReaderParameters{ReadingMode=ReadingMode.Immediate});
  var type=aux.GetType("LocalBoot");
  foreach(var fn in type.Methods){var body=fn.Body.Instructions.Count;} aux.Types.Remove(type); m.Types.Add(type);type.BaseType=m.TypeSystem.Object;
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
  // Both currency rows are populated by InitItem. Refresh the coin row as well.
  var panel=m.GetType("TankUnity.BuyPanelController").Methods.Single(x=>x.Name=="InitItem");
  var il=panel.Body.GetILProcessor();
  var refresh=panel.Body.Instructions.Single(x=>x.OpCode==OpCodes.Stfld && ((FieldReference)x.Operand).Name=="repositionNow");
  var after=refresh.Next;
  if(panel.Body.Variables[1].VariableType.Name!="UITable")throw new Exception("Unexpected currency table");
  il.InsertBefore(after,il.Create(OpCodes.Ldloc_1));
  il.InsertBefore(after,il.Create(OpCodes.Ldc_I4_1));
  il.InsertBefore(after,il.Create(OpCodes.Stfld,(FieldReference)refresh.Operand));
  il.InsertBefore(after,il.Create(OpCodes.Ldloc_1));
  il.InsertBefore(after,il.Create(OpCodes.Callvirt,m.Types.Single(t=>t.Name=="UITable").Methods.Single(x=>x.Name=="Reposition")));
  // Scene assets include a flag even in encounter battles. Skip its map marker.
  var size=m.GetType("TankUnity.MapSetSize").Methods.Single(x=>x.Name=="Start");
  var add=size.Body.Instructions.Single(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="AddSpriteFlag");
  var initMap=size.Body.Instructions.Single(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="InitMap");
  var beforeFlag=initMap.Next;
  var mapIL=size.Body.GetILProcessor();
  var fight=m.GetType("TankUnity.ArenaPlayerManager").Fields.Single(x=>x.Name=="sMapFightType");
  mapIL.InsertBefore(beforeFlag,mapIL.Create(OpCodes.Ldsfld,fight));
  mapIL.InsertBefore(beforeFlag,mapIL.Create(OpCodes.Brtrue,add.Next));
  // Only the reticle reads a map-wide lock limit. Do not stretch the flame collider.
  var reticle=m.GetType("TankUnity.Collimation");
  foreach(var name in new[]{"ShowCollimationKuan","UpdateCollimationFar"}){
   var fn=reticle.Methods.Single(x=>x.Name==name);
   var range=fn.Body.Instructions.Single(i=>i.OpCode==OpCodes.Ldfld && ((FieldReference)i.Operand).Name=="SheCheng");
   var ilAim=fn.Body.GetILProcessor();
   range.OpCode=OpCodes.Pop;range.Operand=null;
   ilAim.InsertAfter(range,ilAim.Create(OpCodes.Ldc_R4,850f));
  }
  // A completed notification has no text left to display.
  var finish=m.GetType("TankUnity.UIInformation").Methods.Single(x=>x.Name=="OnFinish");
  var bg=finish.Body.Instructions.Last(i=>i.Operand is FieldReference && ((FieldReference)i.Operand).Name=="mTextBg");
  if(bg.Next.Next.OpCode!=OpCodes.Ldc_I4_1 || ((MethodReference)bg.Next.Next.Next.Operand).Name!="SetActive")throw new Exception("Unexpected notification background");
  bg.Next.Next.OpCode=OpCodes.Ldc_I4_0;
  var lottery=m.GetType("TankUnity.LotteryUI").Methods.Single(x=>x.Name=="OpenLotteryUI").Body.Instructions;
  var goldPaths=lottery.Where(i=>object.Equals(i.Operand,"CenterAnchor/Buttons/LotteryBtn_Gold")).ToArray();
  if(goldPaths.Length!=2)throw new Exception("Unexpected lottery tabs");
  goldPaths[1].Operand="CenterAnchor/Buttons/LotteryBtn_Diamond";
  PatchCombat(m);
  PatchVisibleDamage(m);
  PatchMagazineReload(m);
  // Use the game's Roman-numeral formatter for the loading roster, as in the garage.
  var roster=m.GetType("TankUnity.LoadingUIUpdate").Methods.Single(x=>x.Name=="OnEnable");
  var formatter=m.GetType("TankUnity.DataManager").Methods.Single(x=>x.Name=="GetCurRomanEvolution");
  var numeric=roster.Body.Instructions.Single(i=>i.OpCode==OpCodes.Box &&
     i.Previous.Operand is FieldReference && ((FieldReference)i.Previous.Operand).Name=="Evolution");
  numeric.OpCode=OpCodes.Call;numeric.Operand=formatter;
  // Rebind references made by the helper against the base client to this module.
  var temp=new System.IO.MemoryStream();
  m.Write(temp);temp.Position=0;
  var linked=ModuleDefinition.ReadModule(temp);
  foreach(var tr in linked.GetTypeReferences())
   if(tr.Scope!=null && tr.Scope.Name=="Assembly-CSharp")tr.Scope=linked;
  foreach(var r in linked.AssemblyReferences.Where(x=>x.Name=="Assembly-CSharp").ToArray())linked.AssemblyReferences.Remove(r);
  linked.Write("client.dll");
  var check=ModuleDefinition.ReadModule("client.dll");
  Console.WriteLine(string.Join(",",check.AssemblyReferences.Select(x=>x.Name)));
  var start=check.GetType("LocalBoot").Methods.Single(x=>x.Name=="Start"); if(!start.IsStatic || start.ReturnType.FullName!="System.Int32" || !start.Body.Instructions.Any(x=>object.Equals(x.Operand,"exec"))) throw new Exception("Invalid entry");
 }
 static void PatchCombat(ModuleDefinition m){
  var button=m.GetType("TankUnity.OnClickFire");
  var good=m.GetType("TankUnity.ArenaGood");
  var controller=m.GetType("TankUnity.PlayerController");
  var click=button.Methods.Single(x=>x.Name=="OnClick");
  var equal=(MethodReference)click.Body.Instructions.First(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="op_Equality").Operand;
  var blocked=new MethodDefinition("IsWeaponBlocked",MethodAttributes.Private|MethodAttributes.HideBySig,m.TypeSystem.Boolean);
  button.Methods.Add(blocked);
  var il=blocked.Body.GetILProcessor();
  var no=il.Create(OpCodes.Ldc_I4_0);
  var yes=il.Create(OpCodes.Ldc_I4_1);
  var ctl=button.Fields.Single(x=>x.Name=="controller");
  var item=button.Fields.Single(x=>x.Name=="good");
  var type=button.Fields.Single(x=>x.Name=="type");
  var canFire=controller.Fields.Single(x=>x.Name=="bCanFire");
  var itemType=good.Fields.Single(x=>x.Name=="type");
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Ldfld,ctl));
  il.Append(il.Create(OpCodes.Ldnull));il.Append(il.Create(OpCodes.Call,equal));
  il.Append(il.Create(OpCodes.Brtrue,no));
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Ldfld,ctl));
  il.Append(il.Create(OpCodes.Ldfld,canFire));il.Append(il.Create(OpCodes.Brtrue,no));
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Ldfld,type));
  il.Append(il.Create(OpCodes.Ldc_I4_4));il.Append(il.Create(OpCodes.Beq,yes));
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Ldfld,item));
  il.Append(il.Create(OpCodes.Brfalse,no));
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Ldfld,item));
  il.Append(il.Create(OpCodes.Ldfld,itemType));il.Append(il.Create(OpCodes.Brfalse,yes));
  il.Append(no);il.Append(il.Create(OpCodes.Ret));il.Append(yes);il.Append(il.Create(OpCodes.Ret));
  // Refresh only the disabled weapon icons. The other tools remain usable.
  var white=button.Methods.Single(x=>x.Name=="SetWhite");
  var gray=button.Methods.Single(x=>x.Name=="SetGray");
  il=white.Body.GetILProcessor();
  var first=white.Body.Instructions[0];
  foreach(var instruction in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Call,blocked),il.Create(OpCodes.Brfalse,first),il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Call,gray),il.Create(OpCodes.Ret)})
   il.InsertBefore(first,instruction);
  // Keep the individual attempt cooldown from the client. Do not lock other tools
  // because a disabled weapon was clicked.
  var common=click.Body.Instructions.Last(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="SetAllCommonTime");
  var commonStart=common.Previous;
  if(commonStart.OpCode!=OpCodes.Ldarg_0)throw new Exception("Unexpected shared cooldown entry");
  il=click.Body.GetILProcessor();
  // Branch targets can point at the first instruction, so repurpose it.
  var afterCommon=common.Next;
  commonStart.OpCode=OpCodes.Ldarg_0;
  il.InsertAfter(commonStart,il.Create(OpCodes.Call,blocked));
  var test=commonStart.Next;
  il.InsertAfter(test,il.Create(OpCodes.Brtrue,afterCommon));
  il.InsertBefore(common,il.Create(OpCodes.Ldarg_0));
 }
 static void PatchVisibleDamage(ModuleDefinition m){
  var head=m.GetType("TankUnity.UIHead");
  var update=head.Methods.Single(x=>x.Name=="Update");
  var ops=update.Body.Instructions;
  var visible=new MethodDefinition("IsDamageVisible",MethodAttributes.Private|MethodAttributes.HideBySig,m.TypeSystem.Boolean);
  head.Methods.Add(visible);
  visible.Body.InitLocals=true;
  var viewport=new VariableDefinition(update.Body.Variables[0].VariableType);
  visible.Body.Variables.Add(viewport);
  var il=visible.Body.GetILProcessor();
  var reject=il.Create(OpCodes.Ldc_I4_0);
  var show=head.Fields.Single(x=>x.Name=="mIsShow");
  var camera=head.Fields.Single(x=>x.Name=="mGameCamera");
  var location=head.Fields.Single(x=>x.Name=="mLocation");
  var notEqual=(MethodReference)ops.First(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="op_Inequality").Operand;
  var position=(MethodReference)ops.First(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="get_position").Operand;
  var project=(MethodReference)ops.First(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="WorldToViewportPoint").Operand;
  il.Append(il.Create(OpCodes.Ldarg_0));
  il.Append(il.Create(OpCodes.Ldfld,show));
  il.Append(il.Create(OpCodes.Brfalse,reject));
  foreach(var field in new[]{camera,location}){
   il.Append(il.Create(OpCodes.Ldarg_0));
   il.Append(il.Create(OpCodes.Ldfld,field));
   il.Append(il.Create(OpCodes.Ldnull));
   il.Append(il.Create(OpCodes.Call,notEqual));
   il.Append(il.Create(OpCodes.Brfalse,reject));
  }
  il.Append(il.Create(OpCodes.Ldarg_0));
  il.Append(il.Create(OpCodes.Ldfld,camera));
  il.Append(il.Create(OpCodes.Ldarg_0));
  il.Append(il.Create(OpCodes.Ldfld,location));
  il.Append(il.Create(OpCodes.Callvirt,position));
  il.Append(il.Create(OpCodes.Callvirt,project));
  il.Append(il.Create(OpCodes.Stloc,viewport));
  // Use the same camera viewport bounds as UIHead.Update.
  foreach(var axis in new[]{"z","x","y"}){
   var coord=(FieldReference)ops.First(i=>i.OpCode==OpCodes.Ldfld && ((FieldReference)i.Operand).DeclaringType.Name=="Vector3" && ((FieldReference)i.Operand).Name==axis).Operand;
   il.Append(il.Create(OpCodes.Ldloca,viewport));
   il.Append(il.Create(OpCodes.Ldfld,coord));
   il.Append(il.Create(OpCodes.Ldc_R4,0f));
   il.Append(il.Create(OpCodes.Ble_Un,reject));
   if(axis!="z"){
    il.Append(il.Create(OpCodes.Ldloca,viewport));
    il.Append(il.Create(OpCodes.Ldfld,coord));
    il.Append(il.Create(OpCodes.Ldc_R4,1f));
    il.Append(il.Create(OpCodes.Bge_Un,reject));
   }
  }
  il.Append(il.Create(OpCodes.Ldc_I4_1));il.Append(il.Create(OpCodes.Ret));
  il.Append(reject);il.Append(il.Create(OpCodes.Ret));
  var damage=head.Methods.Single(x=>x.Name=="OnDamageMsg");
  il=damage.Body.GetILProcessor();
  var first=damage.Body.Instructions[0];
  foreach(var instruction in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Call,visible),il.Create(OpCodes.Brtrue,first),il.Create(OpCodes.Ret)})
   il.InsertBefore(first,instruction);

  // The network visibility flag can be updated before the next head UI frame.
  var remote=m.GetType("TankUnity.RemotePlayerController");
  var remoteUpdate=remote.Methods.Single(x=>x.Name=="UpdateValue");
  var numberCall=remoteUpdate.Body.Instructions.Single(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="OnDamageMsg");
  var entry=numberCall.Previous.Previous.Previous.Previous;
  if(entry.OpCode!=OpCodes.Ldarg_0)throw new Exception("Unexpected damage notification path");
  var team=remote.Fields.Single(x=>x.Name=="bIsTeam");
  var spotted=m.GetType("TankUnity.PlayerController").Fields.Single(x=>x.Name=="bCanHide");
  il=remoteUpdate.Body.GetILProcessor();
  var render=il.Create(OpCodes.Ldarg_0);
  var previous=entry;
  foreach(var instruction in new[]{il.Create(OpCodes.Ldfld,team),il.Create(OpCodes.Brtrue,render),
       il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,spotted),il.Create(OpCodes.Brtrue,render),
       il.Create(OpCodes.Ret),render}){
   il.InsertAfter(previous,instruction);
   previous=instruction;
  }

  // An inactive floating-label panel must discard queued and animated numbers.
  var father=m.GetType("TankUnity.LabelFather");
  if(father.Methods.Any(x=>x.Name=="OnDisable"))throw new Exception("Unexpected existing label disable hook");
  var oldUpdate=father.Methods.Single(x=>x.Name=="Update");
  var pending=father.Fields.Single(x=>x.Name=="mSons");
  var pool=father.Fields.Single(x=>x.Name=="mEmptieLabels");
  var started=father.Fields.Single(x=>x.Name=="isStart");
  var label=father.NestedTypes.Single(x=>x.Name=="MyLabel");
  var assigned=label.Fields.Single(x=>x.Name=="slabel");
  var clear=father.Methods.Single(x=>x.Name=="Clear");
  var references=oldUpdate.Body.Instructions.Select(x=>x.Operand).OfType<MethodReference>().ToArray();
  var count=references.First(x=>x.Name=="get_Count" && x.DeclaringType.FullName==pending.FieldType.FullName);
  var get=references.First(x=>x.Name=="get_Item" && x.DeclaringType.FullName==pending.FieldType.FullName);
  var remove=references.First(x=>x.Name=="Remove" && x.DeclaringType.FullName==pending.FieldType.FullName);
  var add=references.First(x=>x.Name=="Add" && x.DeclaringType.FullName==pool.FieldType.FullName);
  var valid=references.First(x=>x.Name=="op_Implicit" && x.DeclaringType.FullName=="UnityEngine.Object");
  var disable=new MethodDefinition("OnDisable",MethodAttributes.Private|MethodAttributes.HideBySig,m.TypeSystem.Void);
  father.Methods.Add(disable);
  disable.Body.InitLocals=true;
  var current=new VariableDefinition(label);
  disable.Body.Variables.Add(current);
  il=disable.Body.GetILProcessor();
  var again=il.Create(OpCodes.Ldarg_0);
  var finished=il.Create(OpCodes.Ldarg_0);
  var skip=il.Create(OpCodes.Ldarg_0);
  il.Append(again);
  il.Append(il.Create(OpCodes.Ldfld,pending));
  il.Append(il.Create(OpCodes.Callvirt,count));
  il.Append(il.Create(OpCodes.Brfalse,finished));
  il.Append(il.Create(OpCodes.Ldarg_0));
  il.Append(il.Create(OpCodes.Ldfld,pending));
  il.Append(il.Create(OpCodes.Ldc_I4_0));
  il.Append(il.Create(OpCodes.Callvirt,get));
  il.Append(il.Create(OpCodes.Stloc,current));
  il.Append(il.Create(OpCodes.Ldloc,current));
  il.Append(il.Create(OpCodes.Ldfld,assigned));
  il.Append(il.Create(OpCodes.Call,valid));
  il.Append(il.Create(OpCodes.Brfalse,skip));
  il.Append(il.Create(OpCodes.Ldarg_0));
  il.Append(il.Create(OpCodes.Ldloc,current));
  il.Append(il.Create(OpCodes.Call,clear));
  il.Append(il.Create(OpCodes.Ldarg_0));
  il.Append(il.Create(OpCodes.Ldfld,pool));
  il.Append(il.Create(OpCodes.Ldloc,current));
  il.Append(il.Create(OpCodes.Ldfld,assigned));
  il.Append(il.Create(OpCodes.Callvirt,add));
  il.Append(skip);
  il.Append(il.Create(OpCodes.Ldfld,pending));
  il.Append(il.Create(OpCodes.Ldloc,current));
  il.Append(il.Create(OpCodes.Callvirt,remove));
  il.Append(il.Create(OpCodes.Pop));
  il.Append(il.Create(OpCodes.Br,again));
  il.Append(finished);
  il.Append(il.Create(OpCodes.Ldc_I4_0));
  il.Append(il.Create(OpCodes.Stfld,started));
  il.Append(il.Create(OpCodes.Ret));
 }

 static void PatchMagazineReload(ModuleDefinition m){
  var player=m.GetType("TankUnity.PlayerController");
  var arena=m.GetType("TankUnity.ArenaPlayerController");
  var fire=m.GetType("TankUnity.OnClickFire");
  var data=m.GetType("TankUnity.TankDataInfo");
  var playerInfo=m.GetType("TankUnity.TankPlayerInfo");
  var clip=m.GetType("TankUnity.DanJiaControll");
  var item=m.GetType("TankUnity.ArenaGood");
  var getPlayer=player.Methods.Single(x=>x.Name=="GetCachedPlayer");
  var info=playerInfo.Fields.Single(x=>x.Name=="mTankInfo");
  var rounds=data.Fields.Single(x=>x.Name=="SimpleCurCount");
  var shortCD=data.Fields.Single(x=>x.Name=="FireCoolTime");
  var fireType=player.Fields.Single(x=>x.Name=="mFireType");
  var controller=fire.Fields.Single(x=>x.Name=="controller");
  var buttonType=fire.Fields.Single(x=>x.Name=="type");
  var good=fire.Fields.Single(x=>x.Name=="good");
  var magazine=fire.Fields.Single(x=>x.Name=="mDanJia");
  var inReload=clip.Fields.Single(x=>x.Name=="isCD");
  var currentTime=clip.Fields.Single(x=>x.Name=="curTime");
  var longCD=clip.Fields.Single(x=>x.Name=="coolTime");

  var empty=new MethodDefinition("HasEmptyMagazine",MethodAttributes.Public|MethodAttributes.HideBySig,m.TypeSystem.Boolean);
  player.Methods.Add(empty);
  var il=empty.Body.GetILProcessor();
  var falseResult=il.Create(OpCodes.Ldc_I4_0);
  var trueResult=il.Create(OpCodes.Ldc_I4_1);
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Ldfld,fireType));
  il.Append(il.Create(OpCodes.Ldc_I4_1));il.Append(il.Create(OpCodes.Bne_Un,falseResult));
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Callvirt,getPlayer));
  il.Append(il.Create(OpCodes.Ldfld,info));il.Append(il.Create(OpCodes.Ldfld,rounds));
  il.Append(il.Create(OpCodes.Ldc_R4,0f));il.Append(il.Create(OpCodes.Ble_Un,trueResult));
  il.Append(falseResult);il.Append(il.Create(OpCodes.Ret));
  il.Append(trueResult);il.Append(il.Create(OpCodes.Ret));

  // Stop both the normal fire button and direct normal-fire call at zero rounds.
  var onFire=arena.Methods.Single(x=>x.Name=="OnFire");
  il=onFire.Body.GetILProcessor();
  var start=onFire.Body.Instructions[0];
  foreach(var instruction in new[]{il.Create(OpCodes.Ldarg_1),il.Create(OpCodes.Ldc_I4_M1),il.Create(OpCodes.Bne_Un,start),
       il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Call,empty),il.Create(OpCodes.Brfalse,start),il.Create(OpCodes.Ret)})
   il.InsertBefore(start,instruction);
  var click=fire.Methods.Single(x=>x.Name=="OnClick");
  var normal=click.Body.Instructions.Last(i=>i.OpCode==OpCodes.Ldfld && ((FieldReference)i.Operand).Name=="type" && i.Next.OpCode==OpCodes.Ldc_I4_4).Previous;
  if(normal.OpCode!=OpCodes.Ldarg_0)throw new Exception("Unexpected normal fire button");
  il=click.Body.GetILProcessor();
  var continueClick=il.Create(OpCodes.Ldarg_0);
  var cursor=normal;
  foreach(var instruction in new[]{il.Create(OpCodes.Ldfld,buttonType),il.Create(OpCodes.Ldc_I4_4),il.Create(OpCodes.Bne_Un,continueClick),
       il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,controller),il.Create(OpCodes.Callvirt,empty),il.Create(OpCodes.Brfalse,continueClick),
       il.Create(OpCodes.Ret),continueClick}){
   il.InsertAfter(cursor,instruction);cursor=instruction;
  }

  // The local clip timer only animates; server count 52/133 refills the clip.
  var animation=clip.Methods.Single(x=>x.Name=="Update");
  il=animation.Body.GetILProcessor();
  var refill=animation.Body.Instructions.Single(i=>i.OpCode==OpCodes.Stfld && ((FieldReference)i.Operand).Name=="SimpleCurCount");
  var refillStart=refill;
  while(refillStart.Previous.OpCode!=OpCodes.Ble_Un)refillStart=refillStart.Previous;
  var animate=(Instruction)refillStart.Previous.Operand;
  foreach(var instruction in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,longCD),
       il.Create(OpCodes.Stfld,currentTime),il.Create(OpCodes.Ret)})
   il.InsertBefore(refillStart,instruction);
  while(refillStart!=animate){var next=refillStart.Next;il.Remove(refillStart);refillStart=next;}

  // Set the visual reload timer once even if the server repeats a zero count.
  var startCD=clip.Methods.Single(x=>x.Name=="StartCD");
  il=startCD.Body.GetILProcessor();
  start=startCD.Body.Instructions[0];
  var resetTimer=il.Create(OpCodes.Ldarg_0);
  foreach(var instruction in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,inReload),il.Create(OpCodes.Brfalse,resetTimer),
       il.Create(OpCodes.Ret),resetTimer,il.Create(OpCodes.Ldc_R4,0f),il.Create(OpCodes.Stfld,currentTime)})
   il.InsertBefore(start,instruction);

  // Clear the reload overlay only when a positive server count arrives.
  var finish=new MethodDefinition("FinishServerReload",MethodAttributes.Public|MethodAttributes.HideBySig,m.TypeSystem.Boolean);
  clip.Methods.Add(finish);
  il=finish.Body.GetILProcessor();
  var unchanged=il.Create(OpCodes.Ldc_I4_0);
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Ldfld,inReload));il.Append(il.Create(OpCodes.Brfalse,unchanged));
  il.Append(il.Create(OpCodes.Ldarg_0));il.Append(il.Create(OpCodes.Call,clip.Methods.Single(x=>x.Name=="ClearCD")));
  il.Append(il.Create(OpCodes.Ldc_I4_1));il.Append(il.Create(OpCodes.Ret));il.Append(unchanged);il.Append(il.Create(OpCodes.Ret));

  var setCount=fire.Methods.Single(x=>x.Name=="SetDanJiaCD");
  il=setCount.Body.GetILProcessor();
  var positive=(Instruction)setCount.Body.Instructions.Single(i=>i.OpCode==OpCodes.Bne_Un).Operand;
  if(positive.OpCode!=OpCodes.Ldarg_0)throw new Exception("Unexpected clip sync branch");
  var render=il.Create(OpCodes.Ldarg_0);
  cursor=positive;
  var resetFields=new[]{il.Create(OpCodes.Ldfld,magazine),il.Create(OpCodes.Callvirt,finish),il.Create(OpCodes.Brfalse,render),
   il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,good),il.Create(OpCodes.Ldc_I4_1),il.Create(OpCodes.Stfld,item.Fields.Single(x=>x.Name=="canuse")),
   il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,good),il.Create(OpCodes.Ldc_R4,0f),il.Create(OpCodes.Stfld,item.Fields.Single(x=>x.Name=="curtime")),
   il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,good),il.Create(OpCodes.Ldc_R4,0f),il.Create(OpCodes.Stfld,item.Fields.Single(x=>x.Name=="lastTime")),
   il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,good),il.Create(OpCodes.Ldloc_0),il.Create(OpCodes.Ldfld,shortCD),
   il.Create(OpCodes.Stfld,item.Fields.Single(x=>x.Name=="cooltime")),render};
  foreach(var instruction in resetFields){il.InsertAfter(cursor,instruction);cursor=instruction;}
 }

}


