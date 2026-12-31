import runpy
import sys
from types import SimpleNamespace
e=SimpleNamespace(**runpy.run_path(sys.argv[1] if len(sys.argv)>1 else "localgame.py"))
c=e.Conn(None,3,1,None,SimpleNamespace(write=lambda **kw:None),arena=("full",52,0),arena_appear=1)
c.arena_loadout={"magazine":(5,10000),"prop":{0:10000,2:600,38:10000}}
c.practice_player_hp=10000
c.magazine_rounds=5
sent=[]
def counts():
 return [e.required_field(p[4:],1,0) for p in sent if tuple(p[2:4]) == (52,133)]
def timing(packet):
 assert tuple(packet[2:4])==(53,2)
 return {e.required_field(row,1,0):e.required_field(row,2,0)
         for field,wire,row,_ in e.protobuf_fields(packet[4:]) if (field,wire)==(1,2)}

c.send=lambda packet,*a,**kw:sent.append(packet)
for i in range(5):
 assert c.spend_magazine_round(i*600,100+i*.6)
assert c.magazine_rounds==0 and abs(c.magazine_reload_at-112.4)<.0001
for i in range(30):
 assert not c.spend_magazine_round(3000+i*300,102.5+i*.3)
assert c.magazine_rounds==0 and 5 not in counts()
assert c.spend_magazine_round(20000,112.4)
assert c.magazine_rounds==4
assert counts()==[4,3,2,1,0,5,4],counts()
assert timing(sent[5]) == {1000:10000,1001:10000}

# The initial timer and a retime use the server deadline, never the
# short cooldown. The only signal that refills rounds is still 52/133.
sent.clear()
c.magazine_rounds=1
c.magazine_last_tick=None
assert c.spend_magazine_round(0,200.)
c.practice_crew_properties_changed=lambda *args:None
c.add_practice_crew_effect(0,"test_reload",10,8,{2:-2500},0,204.)
assert timing(sent[-1])=={1000:4500,1001:7500}
assert not c.spend_magazine_round(2500,208.49)
assert counts()==[0]
c.finish_magazine_reload(208.5)
assert counts()==[0,5]
assert c.magazine_reload_started_at is None
# Retiming on skill expiry preserves the fraction already loaded.
sent.clear()
c.practice_crew_effects.clear()
c.magazine_rounds=1
c.magazine_last_tick=None
c.add_practice_crew_effect(0,"test_reload",10,2,{2:-2500},0,300.)
assert c.spend_magazine_round(200,300.)
assert not c.spend_magazine_round(200,300.1)
c.remove_practice_crew_effect(0,"test_reload",302.)
assert timing(sent[-1])=={1000:7333,1001:10000}
assert not c.spend_magazine_round(200,310.)
assert counts()==[0,5]

# Drive the normal shot handler with five launches and no hit reports.
sent.clear()
c.arena_loadout.update({"flame":None,"artillery":False})
c.practice_crew_effects.clear()
c.practice_player_hp=10000
c.magazine_rounds=5
c.magazine_last_tick=None
c.arena_active.set()
for tick in range(1000,1005):
    body=(e.pb_uint(1,tick)+e.pb_uint(2,0xffffffff)+e.pb_bytes(3,b"")+
          e.pb_float(4,0)+e.pb_uint(5,0)+e.pb_uint(6,1))
    c.handle_arena_shot(body)
assert counts()==[4,3,2,1,0]
assert c.practice_pending_hit is None
assert c.practice_shots==5

# Use the roster rank on both sides of a kill announcement.
c.practice_stats=lambda index: {"name":f"AI {index}","rank_level":31+index,"tier":3}
c.send_practice_kill_announcement(1,2,1)
assert b"[level=32][level=33]" in sent[-1]

print("PASS H35 5 rounds; reload 10s; 30 blocked shots; authoritative 5 then 4")
