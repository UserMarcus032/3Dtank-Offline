import json, runpy, tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

e = SimpleNamespace(**runpy.run_path("localgame.py"))
with tempfile.TemporaryDirectory() as tmp:
    state = e.DepotPartsState(e.load_depot(e.default_depot_path()), Path(tmp)/"save.json",
                             json.loads(Path("parts-catalog.json").read_bytes()))
    state.balances = (0, 100000, 0)
    packets = []
    for level, threshold in enumerate(e.VIP_THRESHOLDS):
        state.vip_recharge = threshold
        state.fuel = state.fuel_now()
        state.fuel["bought"] = 0
        for n in range(3 + level):
            state.purchase_fuel(packets.append)
        try:
            state.purchase_fuel(packets.append)
        except ValueError:
            pass
        else:
            raise AssertionError("Fuel cap exceeded")
        status = packets[-1][4:]
        assert e.required_field(status,4,0)==3+level and e.required_field(status,5,0)==0
    assert state.balances[1] == 100000 - sum(range(3,3+len(e.VIP_THRESHOLDS)))*e.FUEL_PRICE
    print("PASS all VIP levels: fuel quota, balances and status")

c = e.Conn(None,3,1,None,SimpleNamespace(write=lambda **k:None),arena=("full",52,0),arena_appear=1)
c.arena_active.set()
c.arena_loadout = {"prop":{0:10000}, "artillery":False, "flame":None, "magazine":None}
c.practice_player_hp = 3000
c.practice_player_position = (10,0.73,10)
c.practice_property = lambda *args:10000
sent, spent, cleansed, damage = [], [], [], []
c.send = lambda packet,*a,**kw:sent.append(packet)
c.spend_arena_carried_item = lambda item:spent.append(item) or ("item", 19)
c.show_practice_hero_buff = lambda *a:None
c.cleanse_practice_unit = lambda *a:cleansed.append(a)
c.practice_units = lambda:iter([(0,1,c.practice_player_position,0),(1,2,(12,0.73,10),0),(2,1,(11,0.73,10),0)])
c.practice_camp = lambda i:2 if i==1 else 1
c.practice_geometry = SimpleNamespace(clear_path=lambda *a:True)
c.practice_stats = lambda i:{"prop":{0:10000}}
c.apply_practice_damage = lambda source,target,amount,now:damage.append((source,target,amount))
for code,bank in ((2,c.practice_player_damage),(1020,c.practice_player_effects)):
    bank[code] = 999
    assert c.practice_player_can_fire(100) == (code == 2)
    with patch("time.monotonic",return_value=100):
        c.last_special_shot=97.9
        c.last_tool_use = -100
        c.practice_tool_ready_at = {}
        c.use_practice_tool(e.pb_uint(1,2090))
    assert spent[-1]==2090
    bank.clear()
assert c.practice_player_can_fire(100)
c.practice_player_damage[8] = 999
assert c.practice_player_can_fire(100)
c.practice_player_damage = {2: 999}
c.last_tool_use = -100
c.last_special_shot = 97.9
with patch("time.monotonic",return_value=100):
    c.use_practice_tool(e.pb_uint(1,3000))
    c.use_practice_tool(e.pb_uint(1,3000))
assert spent.count(3000)==1 and len(c.practice_mines)==1
assert any(p[2:4]==bytes((52,113)) for p in sent)
c.tick_practice_mines(100.1)
assert not damage
c.tick_practice_mines(100.6)
assert damage==[(0,1,5000)] and not c.practice_mines
assert any(p[2:4]==bytes((52,112)) for p in sent)
print("PASS barrel damage, silence, cleanse, mine placement, cooldown, trigger, friendly immunity")
