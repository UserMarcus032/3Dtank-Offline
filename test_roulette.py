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
 from collections import Counter
 c=e.Conn(None,2,1,None,SimpleNamespace(packets=0,write=lambda **kw:None),parts_state=s)
 c.depot_done=True
 packets=[]
 c.send=lambda pkt,*a,**k:packets.append(pkt)
 def request(kind,cmd,arg=None):
  packets.clear()
  c.on_packet(e.frame(kind,cmd,b'' if arg is None else e.pb_uint(1,arg)))
 def body(kind,cmd):
  return next(p[4:] for p in packets if tuple(p[2:4])==(kind,cmd))
 def stock(state):
  amounts=Counter()
  for i,w,v,_ in e.protobuf_fields(state.warehouse_frame()[4:]):
   if (i,w)==(2,2): amounts[f(v,3,0)]+=f(v,4,0)
  return amounts
 s.balances=(50000,5000,0)
 s.open_roulette_module(c.send)
 assert f(body(65,1),1,0)==50
 for tier,ticket in enumerate(e.ROULETTE_TICKETS):
  qty=stock(s)[ticket]
  request(69,1,920004+tier)
  assert stock(s)[ticket]==qty+10
  s.add_warehouse_item(ticket,1)
  request(66,1,tier+1)
  board=body(66,2)
  assert f(board,7,0)==ticket and f(board,9,0)==ticket
  assert sum(i==4 for i,w,v,_ in e.protobuf_fields(board))==14
  request(66,5)
  assert body(66,2)!=board
  for cmd,count in [(2,1),(4,10)]:
   expected=stock(s)
   request(66,cmd)
   indexes=[v for i,w,v,_ in e.protobuf_fields(body(66,3 if count==1 else 6))]
   assert len(indexes)==count
   expected[ticket]-=count
   for idx in indexes:
    key,amount=s.roulette_board(tier,s.roulette)[idx]
    expected[key]+=amount
   assert stock(s)==expected==stock(load())
   if cmd==2: request(66,3)
   assert body(69,4)
   request(66,3)
   assert len(packets)==1 and stock(s)==expected
 assert load().roulette['shots']==[11]*3
 assert s.balances==(44500,4290,0)
 s.roulette['shots'][2]=100
 request(66,2)
 assert stock(s)==expected and s.roulette['shots'][2]==100
 print('PASS three tabs, ticket packs, refresh, 1/10, result, persistence, cap')
