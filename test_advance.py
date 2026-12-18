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
 def member(std,level=1,selected=False):
  return dict(std=std,level=level,advanced=0,slots=0,selected=selected,skills=[],exp=0)
 def req(*ids):
  return e.pb_bytes(1,'localcrew10')+b''.join(e.pb_bytes(2,i) for i in ids)+e.pb_uint(3,0)
 def snapshot():
  return e.deepcopy((s.medals,s.balances,s.crew))
 def reject(*ids):
  before=snapshot()
  try:s.crew_request(8,req(*ids),out.append)
  except (OSError,ValueError):pass
  else:raise AssertionError('invalid accepted')
  assert snapshot()==before
 out=[]
 s.balances=(419995,0,0)
 s.medals=500
 s.crew['members']={'localcrew10':member(3530,55,True),'localcrew487':member(3530)}
 donor='localcrew487'
 reject('localcrew10');reject('missing')
 s.crew['members'][donor]['selected']=True
 reject(donor)
 s.crew['members'][donor]['selected']=False
 s.medals=99;reject(donor);s.medals=500
 s.balances=(9999,0,0);reject(donor);s.balances=(419995,0,0)
 save=s.save
 def fail():raise OSError('test')
 s.save=fail;reject(donor);s.save=save
 c=e.Conn(None,2,1,None,SimpleNamespace(packets=0,write=lambda **kw:None),parts_state=s)
 c.depot_done=True
 c.send=lambda pkt,*a,**k:out.append(pkt)
 c.on_packet(e.frame(40,8,req(donor)))
 assert [tuple(p[2:4]) for p in out][-3:]==[(21,119),(40,2),(40,13)]
 s=load()
 assert s.medals==400 and s.balances[0]==409995 and donor not in s.crew['members']
 assert e.decode_crew_member(f(out[-1][4:],1,2))[1]==s.crew['members']['localcrew10']
 reject(donor)
 for std,steps in e.CREW_ADVANCE.items():
  s.balances=(150000,0,0)
  s.medals=sum(r[2] for r in steps)
  s.crew['members']={'localcrew10':member(std)}
  for stage,(level,num,medals,coins) in enumerate(steps):
   ids=[str(i) for i in range(num)]
   for i in ids:s.crew['members'][i]=member(1406 if std==1401 else std)
   s.crew['members']['localcrew10']['level']=level-1
   reject(*ids)
   s.crew['members']['localcrew10']['level']=level
   if num>1:reject(*([ids[0]]*num))
   s.crew_request(8,req(*ids),out.append)
   m=s.crew['members']['localcrew10']
   assert m['advanced']==m['slots']==len(set(v[3] for v in m['skills']))==stage+1
  assert s.medals==s.balances[0]==0
  reject()
 print('PASS 51 x 4 stages, live request format, replay, validation, rollback, save')
