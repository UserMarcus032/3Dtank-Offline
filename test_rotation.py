import runpy, random, json, tempfile, time
from pathlib import Path
from types import SimpleNamespace
random.seed(124)
e=runpy.run_path('localgame.py')
d=Path('depot.json')
with tempfile.TemporaryDirectory(dir='.') as tmp:
 state=e['DepotPartsState'](e['load_depot'](d),Path(tmp)/'save.json',json.loads(Path('parts-catalog.json').read_bytes()))
 print(state.parked)
 cfg=json.loads(Path('practice-modes.json').read_bytes())
 for seq,key in enumerate(cfg['rotation']):
  scene,rule=cfg['matches'][key]
  c=e['Conn'](None,3,1,None,SimpleNamespace(write=lambda **k:None),arena=('full',52,0),arena_appear=1,parts_state=state)
  c.send=lambda *a,**kw:None
  c.arena_loadout=state.battle_loadout('3')
  c.configure_map(seq)
  c.setup_practice_bots()
  c.practice_player_hp=c.arena_loadout['prop'][0]
  c.camp_t0=1
  c.practice_battle_deadline=time.monotonic()+270
  c.practice_duration=270
  c.arena_active.set()
  c.send_practice_report()
  print(seq,c.map_rule,c.practice_spawn,[b.spawn for b in c.practice_bots.values()])
  if seq!=3:
   for pair in c.map_sites:
    for start in pair:
     assert c.practice_geometry.route(start,c.map_patrol[0],1.6),start
   for pt in c.map_patrol:
    assert c.practice_geometry.route(pt,c.map_patrol[0],1.6),pt
  start=time.monotonic()
  for n in range(100):
   now=start+n*.1
   c.update_practice_flag_orders(now)
   for bot in c.practice_bots.values():
    c.tick_practice_bot(bot,now,.1)
   c.update_practice_visibility(now)
   c.update_practice_capture(now)
  print('elapsed',round(time.monotonic()-start,3),'distance',[round(e['planar_distance'](b.spawn,b.position)) for b in c.practice_bots.values()])
  c.practice_kills=c.practice_damage_done=0
  for bot in c.practice_bots.values():
   bot.kills=bot.damage=0
  scored=c.practice_bots[max(c.practice_bots)]
  scored.kills=3
  assert c.practice_winning_camp()==scored.camp
  report=c.practice_settlement_frame()
  summary=e['required_field'](report[4:],1,2)
  assert e['required_field'](summary,3,0)==scene
  assert e['required_field'](summary,6,0)==(5 if seq==2 else 1)
  if rule=='encounter':
   assert len(c.practice_bots)==2*e['ENCOUNTER_TEAM_SIZE']-1
   assert all(bot.loadout['paint']==0 for bot in c.practice_bots.values())
  elif rule=='three':
   assert len(c.practice_bots)==5
  else:
   assert len(c.practice_bots)==2*c.capture_team_size-1
   if scene in (50,77,88):
    assert c.capture_team_size in (3,7)
  if seq==2:
   c.practice_bots[1].kills=3
   c.practice_bots[1].damage=999999
   assert c.practice_winning_camp()==2
   c.practice_bots[5].damage=999999
   assert c.practice_winning_camp()==0
   assert c.update_practice_capture(now) is None
  if seq==0:
   for pair in c.map_sites:
    for pos in pair:
     r=c.practice_geometry.route(pos,c.practice_geometry.point(235,195),1.6)
     assert r and c.inside_practice_flag(r[-1]),r[-1:]
  if seq<4: assert c.inside_practice_flag((233,0,194))==(seq==0)
  if seq>=4:
   assert bool(c.flag_center)==(rule=='capture')
   if c.flag_center:
    x,z=c.flag_center
    goals=[c.practice_geometry.point(round(x)+i,round(z)+j) for i in range(-8,9,2) for j in range(-8,9,2) if i*i+j*j<=72]
    goals=[g for g in goals if c.practice_geometry.clear_path(g,g,1.6)]
    for pair in c.map_sites:
     for spawn in pair:
      assert any(c.practice_geometry.route(spawn,g,1.6) for g in goals),scene
print('OK')
