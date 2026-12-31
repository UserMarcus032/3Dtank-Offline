import json, tempfile, time, random, sys, runpy
from pathlib import Path
from types import SimpleNamespace
e=SimpleNamespace(**runpy.run_path(sys.argv[1] if len(sys.argv)>1 else 'localgame.py'))
random.seed(77)
with tempfile.TemporaryDirectory(dir='.') as d:
 def load():
  return e.DepotPartsState(e.load_depot(Path('depot.json') if Path('depot.json').exists() else e.default_depot_path()),Path(d)/'save.json',json.loads(Path('parts-catalog.json').read_bytes()))
 s=load()
 f=e.required_field
 out=lambda *args,**kw:None
 offers={f(v,2,0):f(v,4,0) for i,w,v,_ in e.protobuf_fields(s.ammo_shop_frame()[4:]) if i==1}
 s.balances=(20000,0,0)
 for pos,item in enumerate([2090,1050]):
  for pack in (0,1):
   s.purchase_ammo(b''.join(e.pb_uint(i,v) for i,v in enumerate([item,item,2,0,pack,pos],1)),out)
   assert f(s.carried_slot(pos),3,0)==item if pack else s.shop_items[str(item)]>=2
 assert offers[2090]==1000 and offers[1050]==1500 and s.balances[0]==10000
 s=load()
 assert s.balances[0]==10000
 c=e.Conn(None,3,1,None,SimpleNamespace(write=lambda **k:None),arena=('full',52,0),arena_appear=1,parts_state=s)
 c.send=out
 s.parked[0]='3'
 c.arena_loadout=s.battle_loadout('3')
 c.configure_map(2)
 c.setup_practice_bots()
 c.practice_player_hp=5000
 c.arena_active.set()
 now=time.monotonic()
 c.practice_player_damage={2:now+4,3:now+3,7:now+2}
 c.practice_player_effects={1010:now+2,1040:now+6,2040:now+10,2000:now+8}
 c.practice_burns=[(1,0,now+1,42),(0,1,now+1,40)]
 c.use_practice_tool(e.pb_uint(1,2090))
 c.last_special_shot=0
 c.use_practice_tool(e.pb_uint(1,2090))
 assert not c.practice_player_damage and set(c.practice_player_effects)=={2040,2000}
 assert len(c.practice_burns)==1 and c.practice_burns[0][1]==1
 assert f(load().carried_slot(0),4,0)==1 and c.practice_player_hp==5000
 print('PASS prices, purchase, persisted use, cooldown, cleanse')
 c.apply_practice_damage=lambda *a:True
 c.trigger_practice_crew=out
 c.arena_loadout['prop'].update({9:0,10:0,11:0})
 calls=[]
 c.roll_practice_injury=lambda *a:calls.append(a)
 for ammo in e.PRACTICE_AMMO_TYPES-{0}:
  c.resolve_practice_shell(1,0,0,ammo,now)
 c.resolve_practice_shell(1,0,0,0,now,flame=True)
 assert not calls
 c.resolve_practice_shell(1,0,0,0,now)
 assert len(calls)==1
 print('PASS item exclusions and standard hit')
 for tier in range(1,8):
  for _ in range(30):
   a=s.bot_battle_loadout(tier,'test',c.practice_geometry.hulls)
   assert a['tier']==tier and a['shape'] not in (1010002,1020004,1032003) and not 500<=a['standard']<=530
 print('PASS non-mutation 210 picks')

 # Match the original slowdown shell table and its expiry on both target types.
 assert e.SLOW_SHELL_ITEM in offers and e.SLOW_SHELL_ITEM in e.PRACTICE_AMMO_TYPES
 now=time.monotonic()
 damage=[]
 c.apply_practice_damage=lambda source,target,amount,at: damage.append(amount) or True
 for target in (0,1):
  source=1-target
  c.cleanse_practice_unit(target,now)
  before=c.practice_property(target,18,now)
  assert before>0
  c.resolve_practice_shell(source,target,0,0,now)
  c.resolve_practice_shell(source,target,0,e.SLOW_SHELL_ITEM,now)
  assert damage[-1]==max(1,damage[-2]*30//100)
  assert c.practice_effects(target)[e.SLOW_SHELL_ITEM]==now+5
  assert c.practice_property(target,18,now+4.99)==round(before*0.25)
  assert c.practice_property(target,18,now+5)==before
  c.cleanse_practice_unit(target,now+1)
  assert c.practice_property(target,18,now+1)==before
 print('PASS slowdown shell damage, movement penalty, expiry and cleanse for player and bot')
 c.send=lambda packet, **kw: notices.append(packet)
 notices=[]
 c.last_tool_use=c.last_special_shot=float('-inf')
 c.use_practice_tool(e.pb_uint(1,e.FIRE_EXTINGUISHER_ITEM))
 c.use_practice_tool(e.pb_uint(1,2020))
 assert not notices
 assert c.practice_tool_ready_at.get(e.FIRE_EXTINGUISHER_ITEM) is None
 print('PASS ineligible tools do not consume inventory or emit a message')
