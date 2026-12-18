from pathlib import Path
import runpy,json,tempfile
e=runpy.run_path('localgame.py')
u=e['pb_uint']
with tempfile.TemporaryDirectory() as d:
 path=Path(d)/'save.json'
 def load():return e['DepotPartsState'](e['load_depot'](e['default_depot_path']()),path,json.loads(Path('parts-catalog.json').read_bytes()))
 s=load()
 x=s.research_exp
 s.save_task_events({'battles':1})
 packets=[]
 body=u(1,11)+u(2,1)
 s.claim_task(body,packets.append)
 assert {(21,103),(21,104),(21,107),(37,0)}<={tuple(p[2:4]) for p in packets}
 s.claim_task(body,packets.append)
 s=load()
 assert (s.research_exp,s.military_profile()[1])==(x+500,500)
 s.save_task_events({'battles':2})
 s=load()
 assert (s.research_exp,s.military_profile()[1])==(x+931,931)
 vip=s.vip_recharge
 s.save=lambda: (_ for _ in ()).throw(OSError())
 try:s.claim_task(u(1,11)+u(2,2),packets.append)
 except OSError:pass
 assert (s.vip_recharge,s.military_profile()[1],s.research_exp)==(vip,931,x+931)
 data=json.loads(path.read_bytes())
 data['_tasks']={'claimed':list(range(1001,1013))+[2001],'today':{'battles':5,'kills':33,'wins':5,'recruit':388}}
 path.write_text(json.dumps(data))
 s=load()
 s.save()
 s=load()
 assert (s.vip_recharge,s.military_profile()[1],s.research_exp)==(vip+575,19657,x+931)
 print('PASS manual, daily, duplicate, rollback, backfill',s.military_profile())
