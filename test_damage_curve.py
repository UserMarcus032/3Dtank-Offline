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
cases = (
    (2, 2667, 943, 54, 2225),
    (2, 2667, 501, 54, 2432),
    (3, 8905, 3714, 66, 4395),
    (3, 8905, 3125, 66, 5110),
    (3, 8905, 3714, 102, 5987),
    (3, 8905, 3714, 100, 5928),
    (6, 8905, 3714, 66, 5397),
    (7, 8905, 3714, 66, 5898),
    (3, 100, 1000, 0, 1),
)
for tier, attack, armor, penetration, expected in cases:
    for plate in range(3):
        c.resolve_practice_shell(1, 0, plate, 0, 100)
        assert received[-1] == expected
    c.resolve_practice_shell(1, 0, 0, 1050, 100)
    assert received[-1] == max(1, expected * 80 // 100)
    c.resolve_practice_shell(1, 0, 0, 0, 100, flame=True)
    assert received[-1] == expected
    print("attack", attack, "armor", armor, "penetration", penetration, "damage", expected)
