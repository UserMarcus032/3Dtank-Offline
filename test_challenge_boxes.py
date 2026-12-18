from pathlib import Path
import runpy,json,tempfile
e=runpy.run_path('localgame.py')
u=e['pb_uint']; f=e['required_field']
def rows(b,k):return [v for i,w,v,_ in e['protobuf_fields'](b) if i==k and w==2]
with tempfile.TemporaryDirectory() as d:
 def load():return e['DepotPartsState'](e['load_depot'](e['default_depot_path']()),Path(d)/'save.json',json.loads(Path('parts-catalog.json').read_bytes()))
 s=load()
 group=next(b for b in rows(s.task_list_frame()[4:],1) if f(b,1,0)==7)
 rewards={f(b,1,0):{f(t,1,0):f(t,2,0) for t in rows(b,11)} for b in rows(group,4)}
 assert {k:v[9011] for k,v in rewards.items() if 9011 in v}=={4001:1,4002:2,4003:3,4004:4,4005:5}
 s.save_task_events({'kills':5})
 coins=s.balances[0]; base=s.shop_items.get('9011',0)
 for i,item in enumerate([8024,8027,8030,8026,8032],1):
  before=s.shop_items.get(str(item),0)
  for _ in range(2):s.claim_task(u(1,7)+u(2,4000+i),lambda *args,**kwargs: None)
  assert s.shop_items[str(item)]==before+5
  assert s.shop_items['9011']==base+i*(i+1)//2
 s=load()
 assert s.shop_items['9011']==base+15 and s.balances[0]==coins+5000
 print('PASS',rewards)
