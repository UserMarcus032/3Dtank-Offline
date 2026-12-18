import sys,zipfile,tempfile,subprocess,struct,hashlib
from pathlib import Path
from cryptography.hazmat.primitives.serialization.pkcs7 import load_der_pkcs7_certificates
from cryptography.hazmat.primitives import hashes
old=Path(sys.argv[1])
new=Path('Offline-Alpha13-ARM.apk')
def check(p,root):
 with zipfile.ZipFile(p) as z:
  cert=load_der_pkcs7_certificates(z.read(next(n for n in z.namelist() if n.endswith('.RSA'))))[0].fingerprint(hashes.SHA256())
  b=z.read('AndroidManifest.xml')
  base=8+struct.unpack_from('<I',b,28)[0]
  names=[]
  for j in range(struct.unpack_from('<I',b,16)[0]):
   a=base+struct.unpack_from('<I',b,36+j*4)[0]
   names.append(b[a+2:a+2+2*struct.unpack_from('<H',b,a)[0]].decode('utf-16le'))
  i=8
  while i<len(b):
   t,h,n=struct.unpack_from('<HHI',b,i)
   if t==258 and names[struct.unpack_from('<I',b,i+20)[0]]=='manifest':
    fields={}
    for j in range(struct.unpack_from('<H',b,i+28)[0]):
     off=i+36+j*20
     fields[names[struct.unpack_from('<I',b,off+4)[0]]]=struct.unpack_from('<I',b,off+16)[0]
    break
   i+=n
  for entry in z.namelist():
   if entry.startswith('assets/local/'):z.extract(entry,root)
  print(p,cert.hex(),names[fields['package']],fields['versionCode'])
  return cert,names[fields['package']],fields['versionCode']
code="""
import json,localgame as e,os
from pathlib import Path
p=Path('parts-state.json')
def load():return e.DepotPartsState(e.load_depot(Path('depot.json')),p,json.loads(Path('parts-catalog.json').read_bytes()))
s=load()
"""
with tempfile.TemporaryDirectory() as tmp:
 d=Path(tmp)/'assets/local'
 def run(s):subprocess.run([sys.executable,'-B','-c',s],cwd=d,check=True)
 a=check(old,tmp)
 run(code+"""
s.balances=(987654,12345,987)
s.research_exp=3456
s.parked[0]='118'
s.crew['members']['localcrew45']=dict(std=3530,level=40,advanced=0,slots=0,selected=False,skills=[],exp=0)
s.crew['next']=46
s.shop_items={'9013':3}
s.save()
""")
 data=(d/'parts-state.json').read_bytes()
 b=check(new,tmp)
 assert a[:2]==b[:2] and a[2]<b[2] and data==(d/'parts-state.json').read_bytes()
 boot=(d/'boot.py').read_text()
 backup='import os\n'+boot[boot.index('def backup_for_upgrade'):boot.index('import localgame')]
 run(backup+code+"""
for _ in range(2):
 assert s.balances==(987654,12345,987) and s.parked[0]=='118' and s.research_exp==3456
 assert s.crew['members']['localcrew45']['level']==40 and s.shop_items['9013']==3
 s.save()
 s=load()
s.balances=(1,2,3)
s.save()
"""+backup)
 assert (d/'parts-state.before-arm13.json').read_bytes()==data
 print('PASS upgrade + unchanged backup')
