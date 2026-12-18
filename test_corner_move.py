import json,runpy,tempfile,time
from pathlib import Path
from types import SimpleNamespace
e=runpy.run_path("localgame.py")
with tempfile.TemporaryDirectory() as tmp:
 s=e["DepotPartsState"](e["load_depot"](e["default_depot_path"]()),Path(tmp)/"save.json",json.loads(Path("parts-catalog.json").read_bytes()))
 c=e["Conn"](None,3,1,None,SimpleNamespace(write=lambda **k:None),arena=("full",52,0),arena_appear=1,parts_state=s)
 c.send=lambda *a,**kw:None
 c.arena_loadout=s.calculate_battle_loadout("196",0,(),{}, {})
 c.arena_loadout.update(tank_id="196")
 c.configure_map(5)
 assert c.arena[1]==66
 c.setup_practice_bots()
 c.practice_player_hp=c.arena_loadout["prop"][0]
 c.practice_player_position=(210.628,.83,203.869)
 c.practice_bots[1].position=(94.75,.83,38.72)
 c.practice_bots[2].position=(121.07,.83,65.15)
 bot=c.practice_bots[3]
 bot.loadout=s.calculate_battle_loadout("61",4,(),{}, {})
 bot.position=(214.5703974854757,.83,166.93483477805714)
 start=bot.position
 bot.yaw=219
 bot.velocity=0
 bot.path=[]
 bot.navigation_goal=None
 bot.blocked_since=100
 bot.escape_until=0
 now=102
 for i in range(100):
  c.move_practice_bot(bot,None,now+i*.1,.1,bot.yaw,search_goal=(190,.83,140))
 print("replayed move",start,"->",bot.position,"distance",e["planar_distance"](start,bot.position))
 assert e["planar_distance"](start,bot.position)>8
