from types import SimpleNamespace
import runpy
from unittest.mock import patch
e=runpy.run_path('localgame.py')
c=e['Conn'](None,3,1,None,SimpleNamespace(write=lambda **k:None),arena=('full',52,0),arena_appear=1)
c.arena_active.set()
c.arena_loadout={'prop':{0:10000}}
c.practice_player_hp=3000
c.practice_property=lambda *args:10000
c.send=lambda *a,**k:None
c.show_practice_hero_buff=lambda *a:None
spent=[]
c.spend_arena_carried_item=lambda item:spent.append(item) or ('item',19)
c.last_special_shot=100
def use(t):
 with patch('time.monotonic',return_value=t):
  c.use_practice_tool(e['pb_uint'](1,2050))
use(101.749)
assert spent==[2050] and c.practice_player_hp==4500 and c.last_special_shot==100
use(101.8)
use(131.74)
assert spent==[2050]
use(131.75)
assert spent==[2050,2050]
print('PASS 1.749s after shell, cooldown and healing')
