import json
import runpy
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

e = SimpleNamespace(**runpy.run_path(sys.argv[1]))
with tempfile.TemporaryDirectory() as tmp:
    depot = Path("depot.json") if Path("depot.json").exists() else e.default_depot_path()
    state = e.DepotPartsState(e.load_depot(depot), Path(tmp)/"save.json",
                             json.loads(Path("parts-catalog.json").read_bytes()))
    def member(std, level, skills):
        return dict(std=std, level=level, exp=0, advanced=1, slots=len(skills),
                    selected=True, skills=skills)
    crew = {"commander":member(5101,80,[]),
            "gunner":member(3503,45,[(0,17,45,0)]),
            "leader":member(3530,60,[(0,29,60,0)])}
    stats = state.calculate_battle_loadout("117",1,(),crew,{})
    assert stats["commander"] == (250,80)
    assert stats["crew_passives"] == {17:45,29:60}
    assert stats["crew_skill_members"] == {250:5101,17:3503,29:3530}
    c = e.Conn(None,3,1,None,SimpleNamespace(write=lambda **kw:None),
               arena=("full",52,0),arena_appear=1,parts_state=state)
    sent, effects = [], []
    c.send = lambda packet,*a,**kw:sent.append(packet)
    c.practice_stats = lambda index:stats
    c.practice_health = lambda index:10000
    c.practice_camp = lambda index:1 if index==0 else 2
    c.practice_units = lambda:iter([(0,1,(0,0,0),0),(1,2,(10,0,0),0),(2,2,(20,0,0),0)])
    c.add_practice_crew_effect = lambda *args:effects.append(args)
    def notifications():
        return [tuple(e.required_field(pkt[4:],field,0) for field in range(1,5))
                for pkt in sent if pkt[2:4]==bytes([52,149])]
    c.cast_practice_commander_skill(0,100)
    c.cast_practice_commander_skill(0,101)
    c.cast_practice_commander_skill(1,100)
    assert notifications() == [(0,5101,250,80),(1,5101,250,80)]
    assert len(effects)==3  # second AI receives shared effect, only caster shows activation
    with patch("random.randrange",return_value=9999):
        c.trigger_practice_crew(0,e.CREW_HIT_SKILLS,102)
    assert len(notifications())==2
    with patch("random.randrange",return_value=0):
        c.trigger_practice_crew(0,e.CREW_HIT_SKILLS,103)
        c.trigger_practice_crew(0,e.CREW_HIT_SKILLS,104)
        c.trigger_practice_crew(1,e.CREW_KILL_SKILLS,105)
    assert notifications()==[(0,5101,250,80),(1,5101,250,80),(0,3530,29,60),(1,3503,17,45)]
    print("PASS member attribution, self/remote activation, shared effect, chance and cooldown")
