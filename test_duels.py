import runpy, random, json, tempfile, time
from pathlib import Path
from types import SimpleNamespace
random.seed(124)
e=runpy.run_path('localgame.py')
d=Path('depot.json')
with tempfile.TemporaryDirectory(dir='.') as tmp:
 state=e['DepotPartsState'](e['load_depot'](d),Path(tmp)/'save.json',json.loads(Path('parts-catalog.json').read_bytes()))
 print(state.parked)
 for seq in [0]:
  c=e['Conn'](None,3,1,None,SimpleNamespace(write=lambda **k:None),arena=('full',52,0),arena_appear=1,parts_state=state)
  c.send=lambda *a,**kw:None
  c.arena_loadout=state.battle_loadout('3')
  c.arena_loadout['requested_mode']=5
  c.configure_map(seq)
  assert c.map_rule=='three'
  c.setup_practice_bots()
  c.practice_player_hp=c.arena_loadout['prop'][0]
  c.practice_capture=None
  c.practice_battle_deadline=time.monotonic()+270
  c.practice_duration=270
  c.arena_active.set()
  c.send_practice_report()
  now=time.monotonic()
  g=c.practice_geometry
  b=c.practice_bots[4]
  for i,unit in c.practice_bots.items():
   unit.position=g.point(100+i*30,180)
   unit.loadout.update(type=0,flame=None,magazine=None,artillery=0)
   unit.inventory={}
  c.practice_player_position=g.point(361,40)
  c.practice_bots[1].position=g.point(370,40)
  b.position=g.point(361,55)
  b.yaw=b.turret=180
  c.record_practice_engagement(1,0,now)
  assert (0,1) in c.close_duels
  units=list(c.practice_units())
  enemies=[(15,0,c.practice_player_position,0),(18,1,c.practice_bots[1].position,0)]
  def pick(t=0,seen=enemies,ready=enemies):
   return c.duel_support_target(b,units,seen,ready,now+t)
  assert pick() and not pick(ready=[]) and not pick(seen=enemies[:1])
  assert not c.duel_support_target(c.practice_bots[1],units,enemies,enemies,now)
  c.map_rule='capture'
  assert not pick()
  c.map_rule='three'
  c.move_practice_bot(b,enemies[0],now,0.1,180,ranged_support=True)
  print(b.position,b.navigation_goal)
  assert b.position[2]>55
  b.position=g.point(361,82)
  b.velocity=0
  c.move_practice_bot(b,enemies[0][:0]+(42,)+enemies[0][1:],now,0.1,180,ranged_support=True)
  assert b.position==g.point(361,82) and not b.path
  assert not pick(8)
  print('PASS duel selection, visibility, distance, retreat, expiration')
  b.position=g.point(361,55)
  b.velocity=0
  b.yaw=b.turret=180
  b.next_fire=0
  sent=[]
  c.send=lambda packet,*a,**kw:sent.append(packet)
  for n in range(60):
   c.record_practice_engagement(1,0,now+10+n*.1)
   c.tick_practice_bot(b,now+10+n*.1,.1)
   if b.next_fire:break
  print(n,b.position,b.navigation_goal,b.combat_target,b.next_fire)
  assert b.position[2]>55 and b.next_fire and any(pkt[2:4]==bytes([52,130]) for pkt in sent)
