import runpy, random, json, tempfile, time
from pathlib import Path
from types import SimpleNamespace
random.seed(124)
e=runpy.run_path('localgame.py')
d=Path(e['default_depot_path']())
with tempfile.TemporaryDirectory(dir='.') as tmp:
 state=e['DepotPartsState'](e['load_depot'](d),Path(tmp)/'save.json',json.loads(Path('parts-catalog.json').read_bytes()))
 print(state.parked)
 for seq in [0]:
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

  now=time.monotonic()
  b=c.practice_bots[1]
  g=c.practice_geometry
  b.position=g.point(361,52)
  b.yaw=b.turret=90
  b.inventory={}
  b.loadout.update(type=2,flame=None,magazine=None,artillery=0)
  c.practice_player_position=g.point(361,40)
  c.practice_bots[2].position=g.point(270,180)
  c.practice_bots[3].position=g.point(150,240)
  b.effects[3]=now+15
  b.cover_plan=e["HeavyCoverPlan"](0,c.practice_player_position,now,shelter=g.point(365,55),returning=True)
  sent=[]
  c.send=lambda packet,*a,**kw:sent.append(packet)
  for n in range(120):
   c.tick_practice_bot(b,now+n*.1,.1)
   if b.next_fire:break
  print('track',n,b.position,b.yaw,b.turret,b.next_fire)
  assert b.position==g.point(361,52) and b.yaw==90 and abs(b.turret-180)<3 and b.next_fire>now
  assert any(p[2:4]==bytes([52,130]) for p in sent)
  b.effects[1010]=now+30
  b.next_fire=0
  c.tick_practice_bot(b,now+12,.1)
  assert not b.next_fire and b.aim_target is None
  b.effects.clear()
  b.combat_target=None
  other=c.practice_bots[3]
  c.arena_loadout.update(flame=None,magazine=None,artillery=0)
  for key in ['artillery','magazine','flame']:
   other.loadout.update(flame=None,magazine=None,artillery=0)
   other.loadout[key]=1
   for dist1,dist2,expected in [(10,12,3),(14,20,3),(15,30,0),(8,40,0),(50,60,3)]:
    b.combat_target=None
    assert c.choose_practice_bot_target(b,[(dist1,0,None,0),(dist2,3,None,0)],now)[1]==expected
  print("priority OK")
  c.practice_engagements.clear()
  c.team_contacts.clear()
  c.team_contacts[b.index]=(0,c.practice_player_position,now)
  teammate=c.practice_bots[2]
  assert c.practice_support_waypoint(teammate,list(c.practice_units()),now,False)
  assert teammate.support_ally==b.index
  c.team_contacts.clear()
  c.practice_battle_deadline=now+80
  assert not c.practice_support_waypoint(teammate,list(c.practice_units()),now+20,False)
  print("support OK")
  b.kills=0
  c.practice_roam_waypoint(b,1.6,now)
  assert b.patrol_phase=="center"
  b.kills=1
  c.practice_roam_waypoint(b,1.6,now+1)
  assert b.patrol_phase=="advance"
  assert all(e['planar_distance'](p,c.practice_spawn)<e['planar_distance'](p,c.practice_target_position) for p in b.roam_patrol)
  print('patrol OK')

