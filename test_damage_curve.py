import runpy
from types import SimpleNamespace
e=SimpleNamespace(**runpy.run_path("localgame.py"))
c=e.Conn(None,3,1,None,SimpleNamespace(write=lambda **kw:None),arena=("full",52,0),arena_appear=1)
c.practice_invincible_until=0
c.practice_bots={}
c.practice_crew_effects={}
c.practice_effects=lambda index:{}
c.practice_crew_modifier=lambda *args:0
c.practice_property=lambda index,prop,now:attack
c.practice_stats=lambda index:{"tier":tier,"penetration":penetration,"prop":{0:40000,3:armor,4:armor,5:armor,9:0,10:0,11:0}}
c.trigger_practice_crew=lambda *args:None
c.roll_practice_injury=lambda *args:None
c.roll_practice_engine_fire=lambda *args:None
received=[]
c.apply_practice_damage=lambda source,target,amount,now:received.append(amount) or True
for tier,attack,armor,penetration in ((1,1000,400,42),(3,2000,1000,66),(6,3064,6511,198),(7,19818,7378,102),(7,19818,8091,102),(10,999999,20000,150)):
    k=40*tier**3
    effective=armor*125/(125+penetration)
    expected=max(1,round(attack*k/(k+effective)))
    for plate in range(3):
        c.resolve_practice_shell(1,0,plate,0,100)
        assert received[-1]==expected
    c.resolve_practice_shell(1,0,0,1050,100)
    assert received[-1]==max(1,expected*80//100)
    c.resolve_practice_shell(1,0,0,0,100,flame=True)
    assert received[-1]==expected
    print("tier",tier,"K",k,"penetration",penetration,"normal",expected)
