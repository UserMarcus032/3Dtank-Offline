using System;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;
class Patch{
 static void Main(string[] args){
  if(args.Length==3 && args[0]=="--crew-quota"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchCrewQuota(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--magazine-launch"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchMagazineMiss(client);
    PatchMagazineLaunch(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--magazine-miss"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchMagazineMiss(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--joystick-touch"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchJoystickTouchOwnership(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--magazine-display"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchMagazineDisplay(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--bio-fire-timing"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchBioFireTiming(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--enable-bio"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    EnableBioEntry(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--warehouse-cards"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchWarehouseCards(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--rank-progress"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchRankProgress(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==3 && args[0]=="--mode-menu"){
   using(var client=ModuleDefinition.ReadModule(args[1])){
    PatchModeMenu(client);
    client.Write(args[2]);
   }
   return;
  }
  if(args.Length==2){
   using(var client=ModuleDefinition.ReadModule(args[0])){
    PatchEncounterPanel(client);
    client.Write(args[1]);
   }
   return;
  }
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
  PatchEncounterPanel(m);
  PatchModeMenu(m);
  HideBioFlagMarker(m);
  PatchBioFireTiming(m);
  PatchRankProgress(m);
  PatchWarehouseCards(m);
  PatchCrewQuota(m);
  PatchPaintCountdown(m,type);
  PatchCombat(m);
  PatchTankFireSound(m);
  PatchJoystickTouchOwnership(m);
  PatchVisibleDamage(m);
  PatchMagazineReload(m);
  PatchMagazineMiss(m);
  PatchMagazineDisplay(m);
  PatchMagazineLaunch(m);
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

 static void PatchTankFireSound(ModuleDefinition m){
  var controller=m.GetType("TankUnity.PlayerController");
  var player=m.GetType("TankUnity.TankPlayerInfo");
  var research=m.GetType("TankUnity.DataResearchData");
  var initSound=controller.Methods.Single(method=>method.Name=="InitSound");
  var tankClass=initSound.Body.Instructions.Single(instruction=>
   instruction.OpCode==OpCodes.Ldfld && instruction.Operand is FieldReference &&
   ((FieldReference)instruction.Operand).FullName=="System.Int32 TankUnity.TankDataInfo::mTankType");
  var cachedTank=tankClass.Previous;
  if(cachedTank.OpCode!=OpCodes.Ldfld || ((FieldReference)cachedTank.Operand).Name!="mTankInfo")
   throw new Exception("Unexpected cannon sound class selector");
  // The local player does not populate TankDataInfo.mTankType. Read the
  // vehicle's configured type, also used to populate the remote player field.
  cachedTank.OpCode=OpCodes.Callvirt;
  cachedTank.Operand=player.Methods.Single(method=>method.Name=="GetDataResearch" && !method.HasParameters);
  tankClass.Operand=research.Fields.Single(field=>field.Name=="m_TankType");
 }

 static void PatchJoystickTouchOwnership(ModuleDefinition m){
  var joystick=m.GetType("TankUnity.GameJoystick");
  var update=joystick.Methods.Single(x=>x.Name=="Update");
  var instructions=update.Body.Instructions;
  var phase=instructions.First(x=>x.Operand is MethodReference && ((MethodReference)x.Operand).Name=="get_phase");
  var phaseBranch=phase.Next;
  if(phaseBranch.OpCode!=OpCodes.Brtrue || phase.Previous.OpCode!=OpCodes.Ldloca_S)
   throw new Exception("Unexpected joystick touch phase check");
  // Leave the original hit test and dead zone in place. Skip the global tap debounce.
  var hitTestStart=(Instruction)phaseBranch.Operand;
  var readTouch=phase.Previous;
  var touch=(VariableDefinition)readTouch.Operand;
  readTouch.OpCode=OpCodes.Br;
  readTouch.Operand=hitTestStart;
  var il=update.Body.GetILProcessor();
  for(var obsolete=readTouch.Next;obsolete!=hitTestStart;){
   var next=obsolete.Next;
   il.Remove(obsolete);
   obsolete=next;
  }

  var owner=joystick.Fields.Single(x=>x.Name=="mLastFingerId");
  var assign=instructions.Single(x=>x.OpCode==OpCodes.Stfld && ((FieldReference)x.Operand).FullName==owner.FullName);
  var checkOwner=instructions.First(x=>x.OpCode==OpCodes.Ldfld && ((FieldReference)x.Operand).FullName==owner.FullName);
  var ownerBranch=checkOwner.Next.Next;
  if(ownerBranch.OpCode!=OpCodes.Beq || assign.Next.OpCode!=OpCodes.Ldarg_0)
   throw new Exception("Unexpected joystick finger ownership check");
  // Only a new touch may claim an unowned joystick. Other fingers cannot steal it.
  var takeOwner=(Instruction)ownerBranch.Operand;
  var useOwner=assign.Next;
  ownerBranch.OpCode=OpCodes.Bne_Un;
  ownerBranch.Operand=useOwner;
  for(var obsolete=ownerBranch.Next;obsolete!=takeOwner;){
   var next=obsolete.Next;
   il.Remove(obsolete);
   obsolete=next;
  }
  il.InsertBefore(takeOwner,il.Create(OpCodes.Ldloca_S,touch));
  il.InsertBefore(takeOwner,il.Create(OpCodes.Call,(MethodReference)phase.Operand));
  il.InsertBefore(takeOwner,il.Create(OpCodes.Brtrue,useOwner));
 }

 static void PatchPaintCountdown(ModuleDefinition m,TypeDefinition helper){
  var panel=m.GetType("TankUnity.OnPaintUpdateDate");
  var refresh=panel.Methods.Single(x=>x.Name=="RefreshListTime");
  var recalculate=helper.Methods.Single(x=>x.Name=="RefreshPaintCountdown");
  refresh.Body.Instructions.Clear();
  refresh.Body.Variables.Clear();
  var il=refresh.Body.GetILProcessor();
  il.Emit(OpCodes.Call,recalculate);
  il.Emit(OpCodes.Ret);

  var close=panel.Methods.Single(x=>x.Name=="Close");
  var stamps=close.Body.Instructions.Where(x=>x.OpCode==OpCodes.Ldsfld &&
    x.Operand is FieldReference && ((FieldReference)x.Operand).Name=="mCloseTime").ToArray();
  if(stamps.Length!=3)throw new Exception("Unexpected paint close timestamp");
  foreach(var stamp in stamps){
   var end=stamp;
   while(end!=null && end.OpCode!=OpCodes.Stelem_I4)end=end.Next;
   if(end==null)throw new Exception("Missing paint close timestamp store");
   for(var op=stamp;op!=end.Next;op=op.Next){op.OpCode=OpCodes.Nop;op.Operand=null;}
  }
  stamps[0].OpCode=OpCodes.Call;
  stamps[0].Operand=helper.Methods.Single(x=>x.Name=="MarkPaintPanelClosed");

  var card=m.GetType("TankUnity.PaintItem");
  var data=m.GetType("TankUnity.PaintItemData");
  var buyType=data.Fields.Single(x=>x.Name=="buytype");
  var itemData=card.Fields.Single(x=>x.Name=="mData");
  var expire=card.Methods.Single(x=>x.Name=="ChangeButtonTimeOver");
  var timeStore=expire.Body.Instructions.Single(x=>x.OpCode==OpCodes.Stfld &&
    x.Operand is FieldReference && ((FieldReference)x.Operand).Name=="time");
  if(timeStore.Previous.OpCode!=OpCodes.Ldc_I4_0)throw new Exception("Unexpected expired paint sentinel");
  timeStore.Previous.OpCode=OpCodes.Ldc_I4_M1;
  il=expire.Body.GetILProcessor();
  var ret=expire.Body.Instructions.Last();
  il.InsertBefore(ret,il.Create(OpCodes.Ldarg_0));
  il.InsertBefore(ret,il.Create(OpCodes.Ldfld,itemData));
  il.InsertBefore(ret,il.Create(OpCodes.Ldc_I4_0));
  il.InsertBefore(ret,il.Create(OpCodes.Stfld,buyType));

  var init=card.Methods.Single(x=>x.Name=="Init");
  var selection=init.Body.Instructions.Single(x=>x.OpCode==OpCodes.Ldsfld &&
    x.Operand is FieldReference && ((FieldReference)x.Operand).Name=="sCurItemID");
  var selectedWrite=init.Body.Instructions.SkipWhile(x=>x!=selection).First(x=>x.OpCode==OpCodes.Stfld &&
    x.Operand is FieldReference && ((FieldReference)x.Operand).Name=="buytype");
  il=init.Body.GetILProcessor();
  il.InsertBefore(selection,il.Create(OpCodes.Ldarg_1));
  il.InsertBefore(selection,il.Create(OpCodes.Ldfld,buyType));
  il.InsertBefore(selection,il.Create(OpCodes.Brfalse,selectedWrite.Next));
 }

 static void PatchCrewQuota(ModuleDefinition m){
  // These click handlers checked a calendar-day cache in PlayerPrefs.
  // The offline depot enforces the daily limits and the 06:00 Beijing reset.
  foreach(var binding in new[]{
    new{Type="MemberZhaomuItemUI", Method="OnBuyBtnPressFunc", Field="bujiOne"},
    new{Type="MemberZhaomuItemUI", Method="OnBuyBtnPressFunc", Field="bujiTen"},
    new{Type="MembersSkillXilianItem", Method="OnClickXiLian", Field="skillOne"}
  }){
   var method=m.GetType("TankUnity."+binding.Type).Methods.Single(x=>x.Name==binding.Method);
   var cachedCount=method.Body.Instructions.Single(i=>i.OpCode==OpCodes.Ldsfld &&
      i.Operand is FieldReference && ((FieldReference)i.Operand).Name==binding.Field);
   cachedCount.OpCode=OpCodes.Ldc_I4_1;
   cachedCount.Operand=null;
  }
 }

 static void PatchWarehouseCards(ModuleDefinition m){
  var item=m.GetType("TankUnity.DepotItemData");
  var useFlag=item.Fields.Single(x=>x.Name=="useFull");
  var id=m.GetType("TankUnity.ItemData").Fields.Single(x=>x.Name=="resID");
  var canUse=new MethodDefinition("CanUseOfflineWarehouseCard",
   MethodAttributes.Assembly | MethodAttributes.Static,m.TypeSystem.Boolean);
  canUse.Parameters.Add(new ParameterDefinition(item));
  item.Methods.Add(canUse);
  // These are the member, permanent tank and supported rental cards handled by the local service.
  var cardIds=Enumerable.Range(6000,60).Concat(Enumerable.Range(6501,25))
   .Concat(new[]{7000}).Concat(Enumerable.Range(7004,66))
   .Concat(new[]{11004,11005,11006,11007,11008,11010,11011,11012,11014,11016}).ToArray();
  var il=canUse.Body.GetILProcessor();
  var allowed=il.Create(OpCodes.Ldc_I4_1);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,useFlag);
  il.Emit(OpCodes.Brtrue,allowed);
  foreach(var card in cardIds){
   il.Emit(OpCodes.Ldarg_0);
   il.Emit(OpCodes.Ldfld,id);
   il.Emit(OpCodes.Ldc_I4,card);
   il.Emit(OpCodes.Beq,allowed);
  }
  il.Emit(OpCodes.Ldc_I4_0);
  il.Emit(OpCodes.Ret);
  il.Append(allowed);
  il.Emit(OpCodes.Ret);
  foreach(var panel in new[]{"TankUnity.PackageItem","TankUnity.PackageItemDetailpanel"}){
   var read=m.GetType(panel).Methods.Where(x=>x.Name=="Refresh" && x.HasBody)
    .SelectMany(x=>x.Body.Instructions).Single(x=>x.OpCode==OpCodes.Ldfld &&
     x.Operand is FieldReference && ((FieldReference)x.Operand).Name=="useFull");
   read.OpCode=OpCodes.Call;
   read.Operand=canUse;
  }
 }
 static void PatchRankProgress(ModuleDefinition m){
  var report=m.GetType("TankUnity.ZhanBaoPanelUI");
  var info=report.Methods.Single(x=>x.Name=="UpdateBattleReportPersonInfo");
  var tick=report.Methods.Single(x=>x.Name=="ZhanBaoJingYanChange");
  var refresh=report.Methods.Single(x=>x.Name=="ZhanBaoExpUpdate");
  var label=report.Methods.Single(x=>x.Name=="UpdateZhanBaoJunXian");
  var current=report.Fields.Single(x=>x.Name=="m_ResultExp");
  var target=report.Fields.Single(x=>x.Name=="m_NewExp");
  var shown=new FieldDefinition("offlineRankStage",FieldAttributes.Private,m.TypeSystem.Int32);
  report.Fields.Add(shown);

  // Emit the same rounded promotion thresholds as the server.
  var line=System.Text.RegularExpressions.Regex.Match(System.IO.File.ReadAllText("localgame.py"),
              @"(?m)^RANK_ANCHORS\s*=\s*\(([^)]*)\)").Groups[1].Value;
  var anchors=line.Split(',').Select(value=>int.Parse(value.Trim())).ToArray();
  if(anchors.Length<2 || anchors[0]!=0)throw new Exception("Rank anchors missing");
  var thresholds=Enumerable.Range(0,100).Select(step=>{
   int fraction=step*(anchors.Length-1), index=fraction/99, remainder=fraction%99;
   return anchors[index]+(remainder==0?0:((anchors[index+1]-anchors[index])*remainder+49)/99);
  }).ToArray();
  var threshold=new MethodDefinition("OfflineRankThreshold",MethodAttributes.Private|MethodAttributes.Static,m.TypeSystem.Single);
  threshold.Parameters.Add(new ParameterDefinition(m.TypeSystem.Int32));
  report.Methods.Add(threshold);
  var il=threshold.Body.GetILProcessor();
  var values=thresholds.Select(value=>il.Create(OpCodes.Ldc_R4,(float)value)).ToArray();
  il.Append(il.Create(OpCodes.Ldarg_0)); il.Append(il.Create(OpCodes.Switch,values));
  il.Append(il.Create(OpCodes.Ldc_R4,0f)); il.Append(il.Create(OpCodes.Ret));
  foreach(var value in values){il.Append(value); il.Append(il.Create(OpCodes.Ret));}

  // Select the stage containing the animated cumulative XP, including at exact boundaries.
  var stage=new MethodDefinition("OfflineRankStage",MethodAttributes.Private|MethodAttributes.Static,m.TypeSystem.Int32);
  stage.Parameters.Add(new ParameterDefinition(m.TypeSystem.Single));
  report.Methods.Add(stage);
  il=stage.Body.GetILProcessor();
  foreach(int index in Enumerable.Range(1,99).Reverse()){
   var lower=il.Create(OpCodes.Nop);
   il.Append(il.Create(OpCodes.Ldarg_0)); il.Append(il.Create(OpCodes.Ldc_R4,(float)thresholds[index]));
   il.Append(il.Create(OpCodes.Blt,lower)); il.Append(il.Create(OpCodes.Ldc_I4,index+1));
   il.Append(il.Create(OpCodes.Ret)); il.Append(lower);
  }
  il.Append(il.Create(OpCodes.Ldc_I4_1)); il.Append(il.Create(OpCodes.Ret));

  var progress=new MethodDefinition("OfflineRankProgress",MethodAttributes.Private|MethodAttributes.HideBySig,m.TypeSystem.Single);
  progress.Parameters.Add(new ParameterDefinition(m.TypeSystem.Single));
  report.Methods.Add(progress);
  var stepVar=new VariableDefinition(m.TypeSystem.Int32);
  var startVar=new VariableDefinition(m.TypeSystem.Single);
  progress.Body.Variables.Add(stepVar); progress.Body.Variables.Add(startVar);
  progress.Body.InitLocals=true;
  il=progress.Body.GetILProcessor();
  var full=il.Create(OpCodes.Ldc_R4,1f);
  var calculate=il.Create(OpCodes.Ldloc_0);
  foreach(var i in new[]{
    il.Create(OpCodes.Ldarg_1),il.Create(OpCodes.Call,stage),il.Create(OpCodes.Stloc_0),
    il.Create(OpCodes.Ldloc_0),il.Create(OpCodes.Ldc_I4,100),il.Create(OpCodes.Beq,full),
    il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,shown),il.Create(OpCodes.Ldloc_0),il.Create(OpCodes.Beq,calculate),
    il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldloc_0),il.Create(OpCodes.Call,label),
    il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldloc_0),il.Create(OpCodes.Stfld,shown),
    calculate,il.Create(OpCodes.Ldc_I4_1),il.Create(OpCodes.Sub),il.Create(OpCodes.Call,threshold),il.Create(OpCodes.Stloc_1),
    il.Create(OpCodes.Ldarg_1),il.Create(OpCodes.Ldloc_1),il.Create(OpCodes.Sub),
    il.Create(OpCodes.Ldloc_0),il.Create(OpCodes.Call,threshold),il.Create(OpCodes.Ldloc_1),il.Create(OpCodes.Sub),
    il.Create(OpCodes.Div),il.Create(OpCodes.Ret),full,il.Create(OpCodes.Ret)})il.Append(i);

  var read=new MethodDefinition("OfflineReportRankExperience",MethodAttributes.Private|MethodAttributes.HideBySig,m.TypeSystem.Single);
  read.Parameters.Add(new ParameterDefinition(m.TypeSystem.Int32));
  read.Parameters.Add(new ParameterDefinition(m.TypeSystem.Int32));
  read.Parameters.Add(new ParameterDefinition(m.TypeSystem.Single));
  report.Methods.Add(read);
  var check=report.Methods.Single(x=>x.Name=="CheckFieldsValue");
  var parse=(MethodReference)info.Body.Instructions.First(i=>i.Operand is MethodReference &&
       ((MethodReference)i.Operand).DeclaringType.FullName=="System.Single" && ((MethodReference)i.Operand).Name=="Parse").Operand;
  il=read.Body.GetILProcessor();
  var missing=il.Create(OpCodes.Pop);
  foreach(var i in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldarg_1),il.Create(OpCodes.Ldarg_2),
     il.Create(OpCodes.Call,check),il.Create(OpCodes.Dup),il.Create(OpCodes.Brfalse,missing),
     il.Create(OpCodes.Call,parse),il.Create(OpCodes.Ret),missing,il.Create(OpCodes.Ldarg_3),il.Create(OpCodes.Ret)})il.Append(i);

  var firstDiv=info.Body.Instructions.First(i=>i.Operand is FieldReference &&
                                      ((FieldReference)i.Operand).Name=="m_Upgrade_Exp").Previous;
  var start=firstDiv.Previous;
  var startLocal=(VariableDefinition)start.Operand;
  if(start.OpCode!=OpCodes.Ldloc_S)throw new Exception("Unexpected battle rank XP start");
  start.OpCode=OpCodes.Ldarg_0;start.Operand=null;
  il=info.Body.GetILProcessor();
  foreach(var i in new[]{il.Create(OpCodes.Ldarg_1),il.Create(OpCodes.Ldc_I4,42),il.Create(OpCodes.Ldloc,startLocal),
     il.Create(OpCodes.Call,read),il.Create(OpCodes.Dup),il.Create(OpCodes.Stloc,startLocal)})il.InsertBefore(firstDiv,i);

  var oldLabel=info.Body.Instructions.Single(i=>i.Operand==label);
  var finalLevel=oldLabel.Previous;
  var rankText=finalLevel.Previous;
  rankText.OpCode=OpCodes.Ldloc;rankText.Operand=startLocal;
  finalLevel.OpCode=OpCodes.Call;finalLevel.Operand=stage;
  // The previous battle's final XP can equal this battle's initial XP.
  var replayGuard=oldLabel.Next;
  for(int i=0;i<6;i++)replayGuard=replayGuard.Next;
  if(replayGuard.OpCode!=OpCodes.Beq && replayGuard.OpCode!=OpCodes.Beq_S)throw new Exception("Unexpected animation guard");
  replayGuard.OpCode=OpCodes.Pop;replayGuard.Operand=null;
  il.InsertAfter(replayGuard,il.Create(OpCodes.Pop));

  var invoke=info.Body.Instructions.Single(i=>object.Equals(i.Operand,"ZhanBaoJingYanChangeStart")).Previous;
  var invokeText=invoke.Next;
  foreach(var i in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldarg_1),il.Create(OpCodes.Ldc_I4,43),
     il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,target),il.Create(OpCodes.Call,read),
     il.Create(OpCodes.Stfld,target),il.Create(OpCodes.Ldarg_0)})il.InsertBefore(invokeText,i);

  foreach(var fn in new[]{info,tick}){
   il=fn.Body.GetILProcessor();
   var xp=new VariableDefinition(m.TypeSystem.Single);
   fn.Body.Variables.Add(xp);
   foreach(var div in fn.Body.Instructions.Where(i=>i.OpCode==OpCodes.Div && i.Previous.OpCode==OpCodes.Conv_R4 &&
              i.Previous.Previous.OpCode==OpCodes.Conv_R_Un && i.Previous.Previous.Previous.Operand is FieldReference &&
              ((FieldReference)i.Previous.Previous.Previous.Operand).Name=="m_Upgrade_Exp").ToArray()){
    var depotField=div.Previous.Previous.Previous;
    var depotLoad=depotField.Previous;
    depotLoad.OpCode=OpCodes.Stloc;depotLoad.Operand=xp;
    depotField.OpCode=OpCodes.Ldarg_0;depotField.Operand=null;
    div.Previous.Previous.OpCode=OpCodes.Ldloc;div.Previous.Previous.Operand=xp;
    div.Previous.OpCode=OpCodes.Nop;
    div.OpCode=OpCodes.Call;div.Operand=progress;
   }
  }

  var reset=refresh.Body.Instructions.Single(i=>i.OpCode==OpCodes.Stfld && i.Operand==current).Previous;
  reset.OpCode=OpCodes.Ldarg_0;reset.Operand=null;
  refresh.Body.GetILProcessor().InsertAfter(reset,Instruction.Create(OpCodes.Ldfld,current));

  // Snap the last frame to the earned total, so crossing a boundary displays the new stage.
  var stop=tick.Body.Instructions.Last(i=>i.Operand is MethodReference &&
                                      ((MethodReference)i.Operand).Name=="ZhanBaoJingYanChangeEnd");
  il=tick.Body.GetILProcessor();
  foreach(var i in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,target),
                       il.Create(OpCodes.Stfld,current),il.Create(OpCodes.Ldarg_0)})il.InsertBefore(stop,i);
 }
 static void EnableBioEntry(ModuleDefinition m){
  // The previous emulator client installed an eight-instruction guard.
  var check=m.GetType("TankUnity.OnClickPlayGame").Methods.Single(x=>x.Name=="Check" && x.Parameters.Count==1);
  var guard=check.Body.Instructions.Take(8).ToArray();
  if(guard[2].OpCode!=OpCodes.Bne_Un || guard[2].Operand!=check.Body.Instructions[8]
     || !object.Equals(guard[3].Operand,"生化模式暂未开放") || guard[7].OpCode!=OpCodes.Ret)
   throw new Exception("Expected unavailable-mode guard");
  foreach(var instruction in guard)check.Body.GetILProcessor().Remove(instruction);

  var hours=m.GetType("TankUnity.MoShiPanelUI").Methods.Single(x=>x.Name=="UpdateItemOpenTimeLabel");
  var label=hours.Body.Instructions.Single(i=>object.Equals(i.Operand,"暂未开放"));
  var branch=label.Previous.Previous.Previous;
  if(branch.OpCode!=OpCodes.Bne_Un || branch.Operand!=label.Next.Next.Next)
   throw new Exception("Expected unavailable-mode label");
  var resume=(Instruction)branch.Operand;
  for(var instruction=branch.Previous.Previous.Previous;instruction!=resume;){
   var following=instruction.Next;
   hours.Body.GetILProcessor().Remove(instruction);
   instruction=following;
  }
  HideBioFlagMarker(m);
 }

 static void PatchBioFireTiming(ModuleDefinition m){
  var button=m.GetType("TankUnity.OnClickFire");
  var player=m.GetType("TankUnity.PlayerController");
  var info=m.GetType("TankUnity.TankPlayerInfo");
  var tank=m.GetType("TankUnity.TankDataInfo");
  var good=m.GetType("TankUnity.ArenaGood");
  var update=button.Methods.Single(x=>x.Name=="Update");
  var tick=update.Body.Instructions.Single(i=>i.Operand is MethodReference &&
            ((MethodReference)i.Operand).Name=="updateTime");
  var owner=button.Fields.Single(f=>f.Name=="controller");
  var state=button.Fields.Single(f=>f.Name=="good");
  var mark=button.Fields.Single(f=>f.Name=="mMarkBg");
  var common=button.Fields.Single(f=>f.Name=="mCommonCool");
  var commonMark=button.Fields.Single(f=>f.Name=="mCommonCoolTime");
  var attack=button.Methods.Single(x=>x.Name=="OnClick");
  var exists=(MethodReference)update.Body.Instructions.First(i=>i.Operand is MethodReference &&
                   ((MethodReference)i.Operand).Name=="op_Inequality").Operand;
  var gameObject=(MethodReference)attack.Body.Instructions.First(i=>i.Operand is MethodReference &&
                   ((MethodReference)i.Operand).Name=="get_gameObject").Operand;
  var setActive=(MethodReference)attack.Body.Instructions.First(i=>i.Operand is MethodReference &&
                   ((MethodReference)i.Operand).Name=="SetActive").Operand;
  var getActive=m.ImportReference(new MethodReference("get_activeSelf",m.TypeSystem.Boolean,setActive.DeclaringType){HasThis=true});
  var fill=(MethodReference)update.Body.Instructions.First(i=>i.Operand is MethodReference &&
                   ((MethodReference)i.Operand).Name=="set_fillAmount").Operand;
  var hook=new MethodDefinition("RefreshBiochemicalFireTiming",
                                MethodAttributes.Private|MethodAttributes.HideBySig,m.TypeSystem.Void);
  button.Methods.Add(hook);
  var il=hook.Body.GetILProcessor();
  var done=il.Create(OpCodes.Ret);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,button.Fields.Single(f=>f.Name=="type"));
  il.Emit(OpCodes.Ldc_I4_4);
  il.Emit(OpCodes.Bne_Un,done);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,owner);
  il.Emit(OpCodes.Ldnull);
  il.Emit(OpCodes.Call,exists);
  il.Emit(OpCodes.Brfalse,done);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,owner);
  il.Emit(OpCodes.Ldfld,player.Fields.Single(f=>f.Name=="mIsMutation"));
  il.Emit(OpCodes.Brfalse,done);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,state);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,owner);
  il.Emit(OpCodes.Callvirt,player.Methods.Single(x=>x.Name=="GetCachedPlayer" && x.Parameters.Count==0));
  il.Emit(OpCodes.Ldfld,info.Fields.Single(f=>f.Name=="mTankInfo"));
  il.Emit(OpCodes.Ldfld,tank.Fields.Single(f=>f.Name=="FireCoolTime"));
  il.Emit(OpCodes.Stfld,good.Fields.Single(f=>f.Name=="cooltime"));
  // Discard cooldown offsets computed for the human tank, and keep the current shot timestamp.
  foreach(var name in new[]{"elapse","descCDValue"}){
   il.Emit(OpCodes.Ldarg_0);
   il.Emit(OpCodes.Ldfld,state);
   il.Emit(OpCodes.Ldc_R4,0f);
   il.Emit(OpCodes.Stfld,good.Fields.Single(f=>f.Name==name));
  }

  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,common);
  var checkNormalOverlay=il.Create(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Brfalse,checkNormalOverlay);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldc_I4_0);
  il.Emit(OpCodes.Stfld,common);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,commonMark);
  il.Emit(OpCodes.Ldnull);
  il.Emit(OpCodes.Call,exists);
  il.Emit(OpCodes.Brfalse,checkNormalOverlay);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,commonMark);
  il.Emit(OpCodes.Ldc_R4,0f);
  il.Emit(OpCodes.Callvirt,fill);

  il.Append(checkNormalOverlay);
  il.Emit(OpCodes.Ldfld,mark);
  il.Emit(OpCodes.Ldnull);
  il.Emit(OpCodes.Call,exists);
  il.Emit(OpCodes.Brfalse,done);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,mark);
  il.Emit(OpCodes.Callvirt,gameObject);
  il.Emit(OpCodes.Callvirt,getActive);
  il.Emit(OpCodes.Brtrue,done);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,mark);
  il.Emit(OpCodes.Callvirt,gameObject);
  il.Emit(OpCodes.Ldc_I4_1);
  il.Emit(OpCodes.Callvirt,setActive);
  il.Append(done);

  var load=tick.Previous.Previous;
  if(load.OpCode!=OpCodes.Ldarg_0 || tick.Previous.Operand!=state)
   throw new Exception("Unexpected fire button cooldown update");
  var body=update.Body.GetILProcessor();
  body.InsertBefore(load,body.Create(OpCodes.Ldarg_0));
  body.InsertBefore(load,body.Create(OpCodes.Call,hook));
  foreach(var branch in update.Body.Instructions.Where(i=>i.Operand==load))
   branch.Operand=load.Previous.Previous;
 }
 static void HideBioFlagMarker(ModuleDefinition m){
  var start=m.GetType("TankUnity.MapSetSize").Methods.Single(x=>x.Name=="Start");
  var before=start.Body.Instructions.Single(i=>i.Operand is MethodReference &&
                    ((MethodReference)i.Operand).Name=="InitMap").Next;
  var after=start.Body.Instructions.Single(i=>i.Operand is MethodReference &&
                    ((MethodReference)i.Operand).Name=="AddSpriteFlag").Next;
  var mode=m.GetType("TankUnity.ArenaPlayerManager").Fields.Single(x=>x.Name=="sMapMode");
  var il=start.Body.GetILProcessor();
  il.InsertBefore(before,il.Create(OpCodes.Ldsfld,mode));
  il.InsertBefore(before,il.Create(OpCodes.Ldc_I4_3));
  il.InsertBefore(before,il.Create(OpCodes.Beq,after));
 }
 static void PatchModeMenu(ModuleDefinition m){
  var depot=m.GetType("TankUnity.DepotUIDataUpdate");
  var wait=depot.Methods.Single(x=>x.Name=="UpdateDepotUI_WaitingTime");
  var flag=wait.Body.Instructions.Where(i=>i.Operand is FieldReference &&
                                       ((FieldReference)i.Operand).Name=="m_Curmode").ToArray();
  var tests=flag[1].Next.Next;
  var bio=flag[2];
  if(tests.OpCode!=OpCodes.Bne_Un || tests.Operand!=bio)throw new Exception("Unexpected mode labels");
  var label=depot.Fields.Single(f=>f.Name=="m_ModeType");
  var setText=(MethodReference)wait.Body.Instructions.Single(i=>object.Equals(i.Operand,"占旗模式")).Next.Next.Operand;
  var end=(Instruction)bio.Next.Next.Operand;
  var il=wait.Body.GetILProcessor();
  var three=il.Create(OpCodes.Ldarg_0);
  var capture=tests.Next;
  tests.OpCode=OpCodes.Beq; tests.Operand=three;
  foreach(var i in new[]{il.Create(OpCodes.Ldsfld,(FieldReference)flag[0].Operand),il.Create(OpCodes.Ldc_I4_5),
                        il.Create(OpCodes.Bne_Un,bio),three,il.Create(OpCodes.Ldfld,label),
                        il.Create(OpCodes.Ldstr,"三方混战"),il.Create(OpCodes.Callvirt,setText),il.Create(OpCodes.Br,end)})
   il.InsertBefore(capture,i);

 }
 static void PatchEncounterPanel(ModuleDefinition m){
  var panel=m.GetType("TankUnity.ResourceBattleUI");
  var init=panel.Methods.Single(x=>x.Name=="Init");
  var getObjects=panel.Methods.Single(x=>x.Name=="GetAllObject");
  var paths=getObjects.Body.Instructions.Single(i=>object.Equals(i.Operand,"Tips/Number_1"));
  var getTransform=(MethodReference)paths.Previous.Operand;
  var find=(MethodReference)paths.Next.Operand;
  var gameObject=(MethodReference)paths.Next.Next.Operand;
  var setActive=(MethodReference)init.Body.Instructions.First(i=>i.Operand is MethodReference && ((MethodReference)i.Operand).Name=="SetActive").Operand;
  var panelField=panel.Fields.Single(x=>x.Name=="m_ResourceBattlePanel");
  var hide=new MethodDefinition("HideUnusedEncounterDetails",MethodAttributes.Private|MethodAttributes.HideBySig,m.TypeSystem.Void);
  panel.Methods.Add(hide);
  var il=hide.Body.GetILProcessor();
  var end=il.Create(OpCodes.Ret);
  il.Append(il.Create(OpCodes.Ldarg_0));
  il.Append(il.Create(OpCodes.Ldfld,panelField));
  il.Append(il.Create(OpCodes.Brfalse,end));
  foreach(var path in new[]{"Tips/Label_1","Tips/Number_1","Tips/Label_5","Props"}){
   var missing=il.Create(OpCodes.Pop);
   var next=il.Create(OpCodes.Nop);
   foreach(var i in new[]{
       il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,panelField),il.Create(OpCodes.Callvirt,getTransform),
       il.Create(OpCodes.Ldstr,path),il.Create(OpCodes.Callvirt,find),il.Create(OpCodes.Dup),
       il.Create(OpCodes.Brfalse,missing),il.Create(OpCodes.Callvirt,gameObject),il.Create(OpCodes.Ldc_I4_0),
       il.Create(OpCodes.Callvirt,setActive),il.Create(OpCodes.Br,next),missing,next}) il.Append(i);
  }
  il.Append(end);
  il=init.Body.GetILProcessor();
  var first=init.Body.Instructions.First();
  il.InsertBefore(first,il.Create(OpCodes.Ldarg_0));
  il.InsertBefore(first,il.Create(OpCodes.Call,hide));
  // The caption says available attempts. Display remaining / total.
  var used=init.Body.Instructions.First(i=>i.Operand is MethodReference &&
                                           ((MethodReference)i.Operand).Name=="GetAttendTimeToday");
  var total=(MethodReference)init.Body.Instructions.First(i=>i.Operand is MethodReference &&
                                           ((MethodReference)i.Operand).Name=="GetMaxTimeEveryday").Operand;
  var info=panel.Fields.Single(x=>x.Name=="info");
  var box=used.Next;
  foreach(var i in new[]{il.Create(OpCodes.Neg),il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,info),
                         il.Create(OpCodes.Callvirt,total),il.Create(OpCodes.Add)}) il.InsertBefore(box,i);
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

 static void PatchMagazineDisplay(ModuleDefinition m){
  var fire=m.GetType("TankUnity.OnClickFire");
  var player=m.GetType("TankUnity.PlayerController");
  var data=m.GetType("TankUnity.TankDataInfo");
  var info=m.GetType("TankUnity.TankPlayerInfo");
  var clip=m.GetType("TankUnity.DanJiaControll");
  var good=m.GetType("TankUnity.ArenaGood");
  var remaining=new FieldDefinition("OfflineMagazineRemainingMs",FieldAttributes.Assembly,m.TypeSystem.Single);
  var total=new FieldDefinition("OfflineMagazineTotalMs",FieldAttributes.Assembly,m.TypeSystem.Single);
  data.Fields.Add(remaining); data.Fields.Add(total);
  var tankInfo=info.Fields.Single(f=>f.Name=="mTankInfo");
  var parse=info.Methods.Single(f=>f.Name=="ParsePlayerInfo");
  var prop=(MethodReference)parse.Body.Instructions.First(i=>i.Operand is MethodReference &&
            ((MethodReference)i.Operand).Name=="ParseProperty").Operand;
  var end=parse.Body.Instructions.Last();
  if(end.OpCode!=OpCodes.Ret)throw new Exception("Unexpected combat property parser");
  var il=parse.Body.GetILProcessor();
  var canParse=il.Create(OpCodes.Ldarg_1);
  foreach(var branch in parse.Body.Instructions.Where(i=>i.Operand==end))
   branch.Operand=canParse;
  il.InsertBefore(end,canParse);
  il.InsertBefore(end,il.Create(OpCodes.Brfalse,end));
  foreach(var binding in new[]{new{Id=1000,Field=remaining},new{Id=1001,Field=total}}){
   foreach(var instruction in new[]{il.Create(OpCodes.Ldc_I4,binding.Id),il.Create(OpCodes.Ldarg_1),
     il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,tankInfo),il.Create(OpCodes.Ldflda,binding.Field),
     il.Create(OpCodes.Call,prop),il.Create(OpCodes.Pop)})
    il.InsertBefore(end,instruction);
  }

  var duration=clip.Fields.Single(f=>f.Name=="coolTime");
  var elapsed=clip.Fields.Single(f=>f.Name=="curTime");
  var clipInfo=clip.Fields.Single(f=>f.Name=="mInfo");
  var speed=clip.Fields.Single(f=>f.Name=="Speed");
  var cd=clip.Fields.Single(f=>f.Name=="CD");
  var start=clip.Methods.Single(f=>f.Name=="StartCD");
  var startOps=start.Body.Instructions.Where(i=>i.Operand is MethodReference)
             .Select(i=>(MethodReference)i.Operand).ToArray();
  var gameObject=startOps.First(f=>f.Name=="get_gameObject");
  var transform=startOps.Single(f=>f.Name=="get_transform");
  var setPosition=startOps.Single(f=>f.Name=="set_localPosition");
  var positionCtor=(MethodReference)clip.Methods.Single(f=>f.Name=="Create").Body.Instructions
             .First(i=>i.OpCode==OpCodes.Newobj && ((MethodReference)i.Operand).DeclaringType.Name=="Vector3").Operand;
  var clamp=m.ImportReference(new MethodReference("Clamp",m.TypeSystem.Single,
    new TypeReference("UnityEngine","Mathf",m,gameObject.DeclaringType.Scope)));
  foreach(int index in new[]{0,1,2})clamp.Parameters.Add(new ParameterDefinition(m.TypeSystem.Single));
  var fraction=new MethodDefinition("ServerReloadFill",MethodAttributes.Assembly|MethodAttributes.HideBySig,m.TypeSystem.Single);
  clip.Methods.Add(fraction);
  il=fraction.Body.GetILProcessor();
  var render=il.Create(OpCodes.Ldarg_0);
  var ready=il.Create(OpCodes.Ldc_R4,1f);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,clipInfo);
  il.Emit(OpCodes.Ldfld,total);
  il.Emit(OpCodes.Ldc_R4,0f);
  il.Emit(OpCodes.Ble_Un,render);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,clipInfo);
  il.Emit(OpCodes.Ldfld,total);
  il.Emit(OpCodes.Ldc_R4,1000f);
  il.Emit(OpCodes.Div);
  il.Emit(OpCodes.Stfld,duration);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,duration);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,clipInfo);
  il.Emit(OpCodes.Ldfld,remaining);
  il.Emit(OpCodes.Ldc_R4,1000f);
  il.Emit(OpCodes.Div);
  il.Emit(OpCodes.Sub);
  il.Emit(OpCodes.Stfld,elapsed);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldc_R4,27.5f);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,duration);
  il.Emit(OpCodes.Div);
  il.Emit(OpCodes.Stfld,speed);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,cd);
  il.Emit(OpCodes.Callvirt,gameObject);
  il.Emit(OpCodes.Callvirt,transform);
  il.Emit(OpCodes.Ldc_R4,0f);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,elapsed);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,speed);
  il.Emit(OpCodes.Mul);
  il.Emit(OpCodes.Neg);
  il.Emit(OpCodes.Ldc_R4,0f);
  il.Emit(OpCodes.Newobj,positionCtor);
  il.Emit(OpCodes.Callvirt,setPosition);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,clipInfo);
  il.Emit(OpCodes.Ldc_R4,0f);
  il.Emit(OpCodes.Stfld,total);

  il.Append(render);
  il.Emit(OpCodes.Ldfld,duration);
  il.Emit(OpCodes.Ldc_R4,0f);
  il.Emit(OpCodes.Ble_Un,ready);
  il.Emit(OpCodes.Ldc_R4,1f);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,elapsed);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,duration);
  il.Emit(OpCodes.Div);
  il.Emit(OpCodes.Sub);
  // Keep a small segment visible if the timer reaches zero before the positive count.
  il.Emit(OpCodes.Ldc_R4,.06f);
  il.Emit(OpCodes.Ldc_R4,1f);
  il.Emit(OpCodes.Call,clamp);
  il.Emit(OpCodes.Ret);
  il.Append(ready);
  il.Emit(OpCodes.Ret);

  var update=fire.Methods.Single(f=>f.Name=="Update");
  var gameExists=(MethodReference)update.Body.Instructions.First(i=>i.Operand is MethodReference &&
               ((MethodReference)i.Operand).Name=="op_Inequality").Operand;
  var fill=(MethodReference)update.Body.Instructions.First(i=>i.Operand is MethodReference &&
               ((MethodReference)i.Operand).Name=="set_fillAmount").Operand;
  var owner=fire.Fields.Single(f=>f.Name=="controller");
  var magazine=fire.Fields.Single(f=>f.Name=="mDanJia");
  var state=fire.Fields.Single(f=>f.Name=="good");
  var hook=new MethodDefinition("DrawServerMagazineReload",MethodAttributes.Private|MethodAttributes.HideBySig,
                                m.TypeSystem.Boolean);
  fire.Methods.Add(hook);
  il=hook.Body.GetILProcessor();
  var skip=il.Create(OpCodes.Ldc_I4_0);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,fire.Fields.Single(f=>f.Name=="type"));
  il.Emit(OpCodes.Ldc_I4_4);
  il.Emit(OpCodes.Bne_Un,skip);
  foreach(var field in new[]{owner,magazine}){
   il.Emit(OpCodes.Ldarg_0);
   il.Emit(OpCodes.Ldfld,field);
   il.Emit(OpCodes.Ldnull);
   il.Emit(OpCodes.Call,gameExists);
   il.Emit(OpCodes.Brfalse,skip);
  }
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,owner);
  il.Emit(OpCodes.Callvirt,player.Methods.Single(f=>f.Name=="HasEmptyMagazine"));
  il.Emit(OpCodes.Brfalse,skip);
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldc_I4_0);
  il.Emit(OpCodes.Stfld,fire.Fields.Single(f=>f.Name=="enable"));
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,state);
  il.Emit(OpCodes.Ldc_I4_0);
  il.Emit(OpCodes.Stfld,good.Fields.Single(f=>f.Name=="canuse"));
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,fire.Fields.Single(f=>f.Name=="mMarkBg"));
  il.Emit(OpCodes.Ldarg_0);
  il.Emit(OpCodes.Ldfld,magazine);
  il.Emit(OpCodes.Callvirt,fraction);
  il.Emit(OpCodes.Callvirt,fill);
  il.Emit(OpCodes.Ldc_I4_1);
  il.Emit(OpCodes.Ret);
  il.Append(skip);
  il.Emit(OpCodes.Ret);

  var tick=update.Body.Instructions.Single(i=>i.Operand is MethodReference &&
           ((MethodReference)i.Operand).Name=="updateTime");
  var normal=tick.Previous.Previous;
  if(normal.OpCode!=OpCodes.Ldarg_0 || tick.Previous.Operand!=state)
   throw new Exception("Unexpected fire button update");
  il=update.Body.GetILProcessor();
  var enter=il.Create(OpCodes.Ldarg_0);
  foreach(var branch in update.Body.Instructions.Where(i=>i.Operand==normal))
   branch.Operand=enter;
  foreach(var instruction in new[]{enter,il.Create(OpCodes.Call,hook),
                                  il.Create(OpCodes.Brfalse,normal),il.Create(OpCodes.Ret)})
   il.InsertBefore(normal,instruction);

  var reload=fire.Methods.Single(f=>f.Name=="SetDanJiaCD");
  var reset=reload.Body.Instructions.Single(i=>i.Operand is MethodReference &&
             ((MethodReference)i.Operand).Name=="FinishServerReload").Next.Next;
  il=reload.Body.GetILProcessor();
  foreach(var field in new[]{"elapse","descCDValue"}){
   foreach(var instruction in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,state),
        il.Create(OpCodes.Ldc_R4,0f),il.Create(OpCodes.Stfld,good.Fields.Single(f=>f.Name==field))})
    il.InsertBefore(reset,instruction);
  }
 }

 static void PatchMagazineMiss(ModuleDefinition m){
  var bullet=m.GetType("TankUnity.SimpleBullet");
  var fire=bullet.Methods.Single(x=>x.Name=="Fire" && x.Parameters.Count==5);
  var magazine=m.GetType("TankUnity.FireType").Fields.Single(x=>x.Name=="FireType_1_Danjia");
  var owner=bullet.Fields.Single(x=>x.Name=="mOwner");
  var fireType=m.GetType("TankUnity.PlayerController").Fields.Single(x=>x.Name=="mFireType");
  // Reuse the normal no-target report, without marking the impact as ground or bunker.
  var layer=fire.Body.Instructions.Single(x=>x.OpCode==OpCodes.Ldc_I4_S &&
    (sbyte)x.Operand==10 && x.Previous.OpCode==OpCodes.Callvirt &&
    x.Previous.Operand is MethodReference &&
    ((MethodReference)x.Previous.Operand).Name=="get_layer");
  var impactReports=fire.Body.Instructions.Where(x=>x.OpCode==OpCodes.Callvirt &&
    x.Operand is MethodReference && ((MethodReference)x.Operand).Name=="OnFireHit").ToArray();
  if(impactReports.Length!=5)
   throw new Exception("Unexpected projectile impact handlers");
  var reportMiss=impactReports[3];
  for(int i=0;i<7;i++)reportMiss=reportMiss.Previous;
  if(reportMiss.OpCode!=OpCodes.Ldarg_0 || reportMiss.Next.Operand!=owner ||
     reportMiss.Next.Next.OpCode!=OpCodes.Ldnull)
   throw new Exception("Unexpected no-target shot handler");
  var skipReport=layer.Next.Next;
  if(skipReport.OpCode==OpCodes.Ldarg_0 && skipReport.Next.Operand==owner &&
     skipReport.Next.Next.Operand==fireType && skipReport.Next.Next.Next.Next.OpCode==OpCodes.Beq)
   return;
  if(skipReport.OpCode!=OpCodes.Br)
   throw new Exception("Unexpected collision branch");
  var il=fire.Body.GetILProcessor();
  il.InsertBefore(skipReport,il.Create(OpCodes.Ldarg_0));
  il.InsertBefore(skipReport,il.Create(OpCodes.Ldfld,owner));
  il.InsertBefore(skipReport,il.Create(OpCodes.Ldfld,fireType));
  il.InsertBefore(skipReport,il.Create(OpCodes.Ldc_I4,(int)magazine.Constant));
  il.InsertBefore(skipReport,il.Create(OpCodes.Beq,reportMiss));
 }

 static void PatchMagazineLaunch(ModuleDefinition m){
  var arena=m.GetType("TankUnity.ArenaPlayerController");
  var player=m.GetType("TankUnity.PlayerController");
  var info=m.GetType("TankUnity.TankPlayerInfo");
  var data=m.GetType("TankUnity.TankDataInfo");
  var fireType=player.Fields.Single(x=>x.Name=="mFireType");
  var pending=new FieldDefinition("OfflineMagazineShotPending",FieldAttributes.Private,m.TypeSystem.Boolean);
  arena.Fields.Add(pending);
  var sync=arena.Methods.Single(x=>x.Name=="UpdateSimpletCount");
  var il=sync.Body.GetILProcessor();
  var start=sync.Body.Instructions[0];
  foreach(var op in new[]{il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldc_I4_0),il.Create(OpCodes.Stfld,pending)})
   il.InsertBefore(start,op);

  // Prevent another local launch while its predecessor's count is in flight.
  var fire=arena.Methods.Single(x=>x.Name=="OnFire");
  il=fire.Body.GetILProcessor();
  start=fire.Body.Instructions[0];
  foreach(var op in new[]{il.Create(OpCodes.Ldarg_1),il.Create(OpCodes.Ldc_I4_M1),il.Create(OpCodes.Bne_Un,start),
    il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,pending),il.Create(OpCodes.Brfalse,start),il.Create(OpCodes.Ret)})
   il.InsertBefore(start,op);

  // ATTACK is emitted by a real launch, on both hit and miss. ATTACKOK is independent.
  var hit=arena.Methods.Single(x=>x.Name=="HitToRemote");
  var sent=hit.Body.Instructions.Single(i=>i.Operand is MethodReference &&
           ((MethodReference)i.Operand).Name=="SendToServerFire");
  var after=sent.Next;
  il=hit.Body.GetILProcessor();
  var rounds=data.Fields.Single(x=>x.Name=="SimpleCurCount");
  var tank=info.Fields.Single(x=>x.Name=="mTankInfo");
  var getPlayer=player.Methods.Single(x=>x.Name=="GetCachedPlayer");
  foreach(var op in new[]{il.Create(OpCodes.Ldarg_S,hit.Parameters[3]),il.Create(OpCodes.Ldc_I4_M1),
    il.Create(OpCodes.Bne_Un,after),il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldfld,fireType),
    il.Create(OpCodes.Ldc_I4_1),il.Create(OpCodes.Bne_Un,after),
    il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Callvirt,getPlayer),
    il.Create(OpCodes.Ldfld,tank),il.Create(OpCodes.Ldfld,rounds),il.Create(OpCodes.Conv_I4),
    il.Create(OpCodes.Ldc_I4_1),il.Create(OpCodes.Sub),il.Create(OpCodes.Call,sync),
    il.Create(OpCodes.Ldarg_0),il.Create(OpCodes.Ldc_I4_1),il.Create(OpCodes.Stfld,pending)})
   il.InsertBefore(after,op);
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


