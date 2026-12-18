import json, tempfile, time, random, sys, runpy
from pathlib import Path
from types import SimpleNamespace
e=SimpleNamespace(**runpy.run_path(sys.argv[1] if len(sys.argv)>1 else 'localgame.py'))
random.seed(77)
with tempfile.TemporaryDirectory(dir='.') as d:
 def load():
  return e.DepotPartsState(e.load_depot(Path('depot.json') if Path('depot.json').exists() else e.default_depot_path()),Path(d)/'save.json',json.loads(Path('parts-catalog.json').read_bytes()))
 s=load()
 f=e.required_field
 initial=s.medals
 def boxes():
  return [(f(v,1,2),f(v,4,0)) for i,w,v,_ in e.protobuf_fields(s.warehouse_frame()[4:]) if (i,w)==(2,2) and f(v,3,0)==9025]
 assert not boxes()
 for i in range(1,11):
  rewards=s.save_task_events({'wins':1})
  assert rewards.get(9025,0)==3*int(i==5)
  s=load()
  assert sum(n for _,n in boxes())==3*int(i>=5)
 s.tasks['medal_box_day']=s.tasks['day']='2000-01-01'
 s.save_task_events({'wins':5})
 assert boxes()[0][1]==6
 out=[]
 s.warehouse_transaction(False,0,boxes()[0][0],6,out.append)
 assert any(pkt[2:4]==bytes([21,119]) and f(pkt[4:],1,0)==initial+30 for pkt in out)
 s=load()
 assert s.medals==initial+30 and not boxes()
 s.tasks.pop('medal_box_day')
 s.save()
 s=load()
 s=load()
 assert boxes()[0][1]==3
 s.warehouse_transaction(False,0,boxes()[0][0],3,out.append)
 s.tasks.pop('medal_box_count')
 s.save()
 s=load()
 s=load()
 assert boxes()[0][1]==2
 print('PASS medals: 5th win, no duplicates, next day, open six boxes, update, reload, migration')

