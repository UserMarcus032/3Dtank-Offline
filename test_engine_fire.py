import runpy
from types import SimpleNamespace
from unittest.mock import patch
e=SimpleNamespace(**runpy.run_path("localgame.py"))
c=e.Conn(None,3,1,None,SimpleNamespace(write=lambda **kw:None),arena=("full",52,0),arena_appear=1)
c.arena_active.set()
c.practice_player_hp=10000
c.arena_loadout={"prop":{0:10000,15:5},"crew_resistances":{}}
sent=[]
c.send=lambda packet,*a,**kw:sent.append(packet)
with patch("random.randrange",return_value=5):
    c.roll_practice_engine_fire(1,0,100)
assert not c.practice_engine_fires
with patch("random.randrange",return_value=4):
    c.roll_practice_engine_fire(1,0,100)
    c.roll_practice_engine_fire(1,0,100.1)
assert len(c.practice_engine_fires)==6 and sum(r[3] for r in c.practice_engine_fires)==1200
assert 3 in c.practice_hero_buffs and c.practice_hero_buffs[3][1]==106
assert any(p[2:4]==bytes([52,146]) and e.required_field(p[4:],2,0)==4 for p in sent)
c.practice_burns=[(1,0,102,400)]
c.extinguish_practice_engine_fire(0)
assert not c.practice_engine_fires and len(c.practice_burns)==1 and 3 not in c.practice_hero_buffs
c.arena_loadout["crew_resistances"][3]=5000
with patch("random.randrange",return_value=0):
    c.roll_practice_engine_fire(1,0,110)
assert len(c.practice_engine_fires)==3 and sum(r[3] for r in c.practice_engine_fires)==600
c.send_practice_player_damage=lambda *args:None
c.cleanse_practice_unit(0,111)
assert not c.practice_engine_fires and not c.practice_burns
print("PASS 0.05% threshold, 6s/12%, no stacking, independent incendiary, resistance and cleanse")
