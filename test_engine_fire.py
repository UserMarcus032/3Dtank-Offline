import runpy
import sys
from types import SimpleNamespace
from unittest.mock import patch
e=SimpleNamespace(**runpy.run_path(sys.argv[1] if len(sys.argv) > 1 else "localgame.py"))
c=e.Conn(None,3,1,None,SimpleNamespace(write=lambda **kw:None),arena=("full",52,0),arena_appear=1)
c.arena_active.set()
c.practice_player_hp=10000
c.arena_loadout={"prop":{0:10000,14:0,15:5,16:0},"crew_resistances":{},"crew_roles":set()}
sent=[]
c.send=lambda packet,*a,**kw:sent.append(packet)
with patch("random.randrange",return_value=5):
    c.roll_practice_injury(1,0,100)
assert not c.practice_engine_fires
with patch("random.randrange",return_value=4):
    c.roll_practice_injury(1,0,100)
    c.roll_practice_injury(1,0,100.1)
assert len(c.practice_engine_fires)==6 and sum(r[3] for r in c.practice_engine_fires)==1200
assert 3 in c.practice_hero_buffs and c.practice_hero_buffs[3][1]==106
assert any(p[2:4]==bytes([52,146]) and e.required_field(p[4:],2,0)==4 for p in sent)
c.practice_burns=[(1,0,102,400)]
c.extinguish_practice_engine_fire(0)
assert not c.practice_engine_fires and len(c.practice_burns)==1 and 3 not in c.practice_hero_buffs
c.arena_loadout["crew_resistances"][3]=5000
with patch("random.randrange",return_value=0):
    c.roll_practice_injury(1,0,110)
assert len(c.practice_engine_fires)==3 and sum(r[3] for r in c.practice_engine_fires)==600
c.send_practice_player_damage=lambda *args:None
c.cleanse_practice_unit(0,111)
assert not c.practice_engine_fires and not c.practice_burns
print("PASS 0.05% threshold, 6s/12%, no stacking, independent incendiary, resistance and cleanse")

c.arena_loadout = {"prop": {0: 10000, 14: 10000, 15: 10000, 16: 10000},
                   "crew_resistances": {}, "crew_roles": {0, 1, 2}}
with patch("random.randrange", return_value=0) as roll, patch("random.choice", side_effect=[3,6,7,4,2]):
    c.roll_practice_injury(1,0,200)
    assert c.practice_player_damage == {3:206,6:205}
    assert not c.practice_engine_fires
    assert roll.call_count == 4
    c.roll_practice_injury(1,0,201)
    assert roll.call_count == 4
    assert c.practice_player_damage == {3:206,6:205}
    c.roll_practice_injury(1,0,205)
    assert roll.call_count == 5 and c.practice_player_damage[7] == 210
    c.roll_practice_injury(1,0,206)
    assert roll.call_count == 8 and len(c.practice_engine_fires) == 6
    assert not any(c.practice_player_damage.get(i,0) > 206 for i in (2,3))
    c.roll_practice_injury(1,0,207)
    assert roll.call_count == 8
    c.extinguish_practice_engine_fire(0)
    c.roll_practice_injury(1,0,208)
    assert c.practice_player_damage[2] == 213 and c.practice_player_damage[7] == 210
    assert roll.call_count == 11
    c.cleanse_practice_unit(0,209)
    assert not c.practice_player_damage and not c.practice_engine_fires

bot = SimpleNamespace(hp=10000,loadout=c.arena_loadout,effects={},visuals={})
c.practice_bots[1] = bot
with patch("random.randrange", return_value=0), patch("random.choice",side_effect=[2,8,3,7]):
    c.roll_practice_injury(0,1,300)
    c.roll_practice_injury(0,1,301)
    c.roll_practice_injury(1,0,301)
assert bot.effects == {2:305,8:305}
assert c.practice_player_damage == {3:307,7:306}
print("PASS independent component/crew pools, per-target locks, expiry, extinguishing and cleansing")
