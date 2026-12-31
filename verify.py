import sys,os,zipfile,subprocess,tempfile,shutil,time,socket,json
from pathlib import Path
apk=Path(sys.argv[1] if len(sys.argv)>1 else 'Offline-Alpha13-ARM.apk').resolve()
with tempfile.TemporaryDirectory(dir='.') as tmp:
 root=Path(tmp).resolve()
 with zipfile.ZipFile(apk) as z:
  assert z.testzip()==None
  import struct
  libs=[n for n in z.namelist() if n.startswith('lib/') and n.endswith('.so')]
  assert len(libs)==6 and all(n.startswith('lib/armeabi-v7a/') and z.read(n)[4]==1 and z.read(n)[18:20]==bytes([40,0]) for n in libs)
  elf=z.read('assets/local/bin/python3.13')
  assert elf[:5]==b'\x7fELF\x02' and elf[18:20]==bytes([183,0])
  phoff=struct.unpack_from('<Q',elf,32)[0]
  size,count=struct.unpack_from('<HH',elf,54)
  assert count and all(struct.unpack_from('<I',elf,phoff+i*size)[0]!=3 for i in range(count))
  assert 'com.offline.game.arm003'.encode('utf-16le') in z.read('AndroidManifest.xml')
  print('PASS ARMv7 Unity + standalone AArch64 runtime')
  for n in z.namelist():
   if n.startswith('assets/local/'):
    z.extract(n,root)
    assert not any(k in n for k in ('parts-state','baseline','history','.p12','pass','.jsonl'))
    if n.endswith(('.py','.json')):assert not any(w in z.read(n).lower() for w in [b'PRIVATE KEY'.lower(),b'github_pat_'])
  assert b'LocalBoot' in z.read('assets/bin/Data/Managed/Assembly-CSharp.dll')
 root=root/'assets/local'
 sys.path.insert(0,str(root))
 import localgame as e
 f=e.required_field
 def load():return e.DepotPartsState(e.load_depot(root/'depot.json'),root/'parts-state.json',json.loads((root/'parts-catalog.json').read_bytes()))
 s=load()
 assert len(s.owned_tanks)==127 and s.balances==(0,0,0) and not s.crew['members'] and not s.parts and not s.paint_owned and not s.carried_items and not s.vip_recharge and not s.research_exp and not any(s.evolution_levels.values())
 for t in s.owned_tanks:
  s.parked[0]=t
  a=s.battle_loadout(t)
  assert not a['parts'] and not a['paint'] and not a['crew']
 print('PASS clean 127',s.base_player_name,s.military_profile())
 def packet(c):
  def read(n):
   b=b''
   while len(b)<n:
    chunk=c.recv(n-len(b))
    if not chunk:raise EOFError
    b+=chunk
   return b
  header=read(4);return header[2:],read(int.from_bytes(header[:2],'little')-4)
 proc=subprocess.Popen([getattr(sys,"_base_executable",sys.executable),'-B','-S',str(root/'boot.py'),str(os.getpid())],cwd=root)
 try:
  for _ in range(80):
   if proc.poll()!=None:raise RuntimeError((root/'startup.log').read_text())
   if (root/'ready').exists():break
   time.sleep(.05)
  port=int((root/'ready').read_text())
  with socket.create_connection(('127.0.0.1',port),4) as c:
   assert [tuple(packet(c)[0]) for _ in range(3)]==[(2,100),(2,104),(2,103)]
  with socket.create_connection(('127.0.0.1',port+1),8) as c:
   assert tuple(packet(c)[0])==(20,101)
   c.sendall(e.frame(20,2));packet(c);packet(c)
   c.sendall(e.frame(20,1,e.pb_bytes(1,'1001')+e.pb_bytes(2,'key1001')))
   seen={}
   for _ in range(90):
    kind,body=packet(c)
    k=tuple(kind);seen[k]=body
    if k==(39,0):assert len(list(e.protobuf_fields(body)))==1
    if (37,0) in seen and (41,0) in seen and (36,2) in seen:break
   assert len([1 for i,w,v,r in e.protobuf_fields(seen[35,0]) if i==1])==127
   assert not any(i==1 for i,w,v,r in e.protobuf_fields(seen[40,0]))
   profile=f(seen[21,100],1,2)
   print('PASS login/garage',f(profile,3,2),f(profile,22,2),f(profile,7,0),len(seen))
   assert all(f(profile,k,0)==0 for k in (5,6,8,9,10,12,24,26))
   assert f(profile,7,0)==6 and f(seen[38,1],1,0)==0
   ids={f(v,1,0) for i,w,v,_ in e.protobuf_fields(seen[36,2]) if i==1}
   assert ids=={e.SUPPLY_PACK_ID_BASE+int(t) for t in e.SUPPLY_TIERS}|{e.COIN_EXCHANGE_ID_BASE+i+1 for i in range(len(e.COIN_EXCHANGES))}
   def check_tasks():
    for _ in range(45):
     kind,body=packet(c)
     if tuple(kind)==(60,1):
      counts={f(v,1,0):sum(i==4 for i,_,_,_ in e.protobuf_fields(v)) for _,_,v,_ in e.protobuf_fields(body)}
      assert counts=={11:130,12:145,9:4,10:0,6:6,7:10},counts
      print('PASS tasks',counts)
      return
    raise AssertionError("Missing task snapshot")
   check_tasks()
   c.sendall(e.frame(60,1))
   check_tasks()
   for item,expected in [(e.SUPPLY_PACK_ID_BASE+6,(1080,60,0)),(e.COIN_EXCHANGE_ID_BASE+1,(2484,40,0))]:
    c.sendall(e.frame(36,3,e.pb_uint(1,item)))
    for _ in range(60):
     packet(c)
     saved=load()
     if saved.balances==expected:break
    assert saved.balances==expected and saved.vip_recharge==60
    print('PASS 36/2 catalog',len(ids),'36/3',item,expected)
 finally:
  proc.terminate();proc.wait()
  print((root/'startup.log').read_text()[-400:])
 s=load();s.parked[0]='118';s.save();assert load().parked[0]=='118'
 print('PASS save')







