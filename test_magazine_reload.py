import runpy
from types import SimpleNamespace
e=SimpleNamespace(**runpy.run_path("localgame.py"))
c=e.Conn(None,3,1,None,SimpleNamespace(write=lambda **kw:None),arena=("full",52,0),arena_appear=1)
c.arena_loadout={"magazine":(5,10000),"prop":{2:600,38:10000}}
c.practice_player_hp=10000
c.magazine_rounds=5
c.practice_property=lambda _,prop,now:c.arena_loadout["prop"][prop]
sent=[]
c.send=lambda packet,*a,**kw:sent.append(packet)
for i in range(5):
 assert c.spend_magazine_round(i*600,100+i*.6)
assert c.magazine_rounds==0 and abs(c.magazine_reload_at-112.4)<.0001
for i in range(30):
 assert not c.spend_magazine_round(3000+i*300,102.5+i*.3)
assert c.magazine_rounds==0 and not any(e.required_field(p[4:],1,0)==5 for p in sent)
assert c.spend_magazine_round(20000,112.4)
assert c.magazine_rounds==4
counts=[e.required_field(p[4:],1,0) for p in sent]
assert counts==[4,3,2,1,0,5,4],counts
print("PASS H35 5 rounds; reload 10s; 30 blocked shots; authoritative 5 then 4")
